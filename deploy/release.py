"""研页源码发布客户端和 ECS 受限入口，仅依赖 Python 标准库。"""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path("/root/yanye")
STORE = Path("/root/yanye-releases")
COMMAND = "/usr/local/sbin/yanye-release"
SERVICES = ("agent", "api", "web")
LIMIT = 12 * 1024 * 1024
TREES = {
    "backend/app": {".py"},
    "search_agent/agent": {".py"},
    "search_mcp/mcp_server": {".py"},
    "web/src": {".vue", ".ts", ".css", ".svg"},
}
REQUIRED = {
    "backend/app/main.py",
    "search_agent/agent/app.py",
    "search_mcp/mcp_server/__main__.py",
    "web/src/main.ts",
    "web/index.html",
}
FIXED = {
    "Dockerfile",
    ".dockerignore",
    "compose.yaml",
    "deploy/nginx.conf",
    "deploy/init.sql",
    "backend/alembic.ini",
    "web/package.json",
    "web/package-lock.json",
    "web/tsconfig.json",
    "web/vite.config.ts",
    "web/public/leaf.svg",
    *(
        f"{folder}/{name}"
        for folder in ("backend", "search_agent", "search_mcp")
        for name in ("uv.lock", "pyproject.toml")
    ),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def allowed(name):
    if name == "web/index.html":
        return True
    return (
        bool(
            re.fullmatch(
                r"(?:[A-Za-z0-9_-]+/)+[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+", name
            )
        )
        and "__pycache__" not in name
        and any(
            name.startswith(tree + "/") and Path(name).suffix in extensions
            for tree, extensions in TREES.items()
        )
    )


def read_file(root, name):
    path = root / name
    require(
        path.resolve() == root.resolve() / name
        and not path.is_symlink()
        and path.is_file()
        and path.stat().st_size <= LIMIT,
        f"文件异常 {name}",
    )
    return path.read_bytes()


def fixed(root):
    names = FIXED | {
        p.relative_to(root).as_posix()
        for p in (root / "backend/migrations").rglob("*")
        if p.suffix in {".py", ".mako"} and "__pycache__" not in p.parts
    }
    return {n: read_file(root, n) for n in sorted(names)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pack(root):
    names = {"web/index.html"}
    for tree in TREES:
        for p in (root / tree).rglob("*"):
            name = p.relative_to(root).as_posix()
            if "__pycache__" in p.parts or p.suffix == ".pyc":
                continue
            require(not p.is_symlink(), f"不接受链接 {name}")
            if p.is_file():
                require(allowed(name), f"源码中有未批准的文件 {name}")
                names.add(name)
    require(REQUIRED <= names, "缺少应用入口")
    sources = {n: base64.b64encode(read_file(root, n)).decode() for n in sorted(names)}
    pins = {n: digest(v) for n, v in fixed(root).items()}
    data = json.dumps([pins, sources], separators=(",", ":")).encode()
    require(len(data) <= LIMIT, "发布包过大")
    return digest(data).encode() + b"\n" + data


def unpack(packet, root):
    checksum, _, data = packet.partition(b"\n")
    require(len(data) <= LIMIT and digest(data).encode() == checksum, "校验失败")
    pins, files = json.loads(data)
    require(
        isinstance(files, dict) and REQUIRED <= files.keys() and len(files) <= 2000,
        "源码清单异常",
    )
    trusted = fixed(root)
    require(
        pins == {n: digest(v) for n, v in trusted.items()},
        "部署配置、依赖或迁移与服务器不同，请管理员单独审核",
    )
    for name, value in files.items():
        require(allowed(name) and isinstance(value, str), "拒绝未授权路径或内容")
        trusted[name] = base64.b64decode(value, validate=True)
    return digest(data), trusted


def docker(*args):
    return subprocess.check_output(
        ["/usr/bin/docker", *args], cwd=ROOT, stdin=subprocess.DEVNULL, text=True
    ).strip()


def snapshot():
    images = {}
    for service in SERVICES:
        image = docker("inspect", "--format", "{{.Image}}", f"yanye-{service}-1")
        require(re.fullmatch("sha256:[a-f0-9]{64}", image), "无法确认当前镜像")
        tag = f"yanye-{service}:saved-{image[7:23]}"
        docker("tag", image, tag)
        images[service] = tag
    return images


def switch(folder, images):
    require(set(images) == set(SERVICES), "镜像列表不完整")
    for service, tag in images.items():
        require(re.fullmatch(f"yanye-{service}:[a-z0-9-]+", tag), "镜像标记异常")
        docker("image", "inspect", "--format", "{{.Id}}", tag)
    override = folder / "images.json"
    override.write_text(
        json.dumps({"services": {s: {"image": tag} for s, tag in images.items()}})
    )
    docker(
        "compose",
        "-p",
        "yanye",
        "-f",
        str(ROOT / "compose.yaml"),
        "-f",
        str(override),
        "up",
        "-d",
        "--no-build",
        "--no-deps",
        "--pull",
        "never",
        "--wait",
        "--wait-timeout",
        "180",
        *SERVICES,
    )
    connection = HTTPConnection("127.0.0.1", 18080, timeout=6)
    try:
        connection.request("GET", "/api/v1/health")
        response = connection.getresponse()
        require(
            response.status == 200
            and json.loads(response.read(4096)).get("status") == "ok",
            "网关健康检查失败",
        )
    finally:
        connection.close()


def activate(folder, images):
    previous = snapshot()
    (folder / "previous.json").write_text(json.dumps(previous))
    try:
        switch(folder, images)
    except Exception:
        print("切换失败，正在恢复原应用镜像", flush=True)
        recovery = folder / "recovery"
        recovery.mkdir()
        switch(recovery, previous)
        print("原应用镜像已恢复", flush=True)
        raise
    (folder / "success").touch()


def release(action, packet):
    import fcntl

    os.umask(0o077)
    STORE.mkdir(exist_ok=True)
    with (STORE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if action == "rollback":
            records = sorted(STORE.glob("*/success"))
            require(records, "没有已成功发布的版本")
            images = json.loads((records[-1].parent / "previous.json").read_text())
            version = "rollback"
        else:
            version, files = unpack(packet, ROOT)
            print(f"服务器已校验 {version}，共 {len(files)} 个文件", flush=True)
            if action == "check":
                return
            require(action == "publish", "未知操作")
            require(shutil.disk_usage(STORE).free >= 4 * 1024**3, "磁盘余量不足 4 GiB")
        folder = STORE / f"{time.time_ns()}-{version[:16]}"
        folder.mkdir()
        if action == "publish":
            context = folder / "src"
            for name, content in files.items():
                target = context / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                target.chmod(0o644)
            for path in context.rglob("*"):
                if path.is_dir():
                    path.chmod(0o755)
            images = {}
            for service in SERVICES:
                print(f"构建 {service}", flush=True)
                tag = f"yanye-{service}:{folder.name}"
                docker("build", "--target", service, "-t", tag, str(context))
                images[service] = tag
        activate(folder, images)
        print(f"切换成功 {folder.name}")


def install():
    require(os.getuid() == 0, "需要管理员执行一次安装")
    require(Path(__file__).resolve() == Path(COMMAND), "请从固定安装路径运行")
    rule = Path("/etc/sudoers.d/yanye-release")
    require(not rule.exists(), "已有授权，请管理员核查")
    unpack(pack(ROOT), ROOT)
    spec = "".join(
        f"deploy ALL=(root) NOPASSWD: NOSETENV: {COMMAND} {action}\n"
        for action in ("check", "publish", "rollback")
    )
    subprocess.run(["/usr/sbin/visudo", "-cf", "-"], input=spec.encode(), check=True)
    with rule.open("x") as output:
        output.write(spec)
    rule.chmod(0o440)
    print("发布入口已安装")


def client():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["plan", "check", "publish", "rollback", "stage"]
    )
    parser.add_argument("--host", default=os.getenv("YANYE_HOST"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    packet = b""
    if args.action not in ("rollback", "stage"):
        packet = pack(root)
        version, files = unpack(packet, root)
        print(f"本地版本 {version}，共 {len(files)} 个文件", flush=True)
        if args.action == "plan":
            return
    require(
        args.host and re.fullmatch("[a-zA-Z0-9.-]+", args.host), "请设置 YANYE_HOST"
    )
    ssh = Path.home() / ".ssh"
    options = [
        "ssh",
        "-T",
        "-i",
        str(ssh / "yanye_deploy"),
        "-o",
        "IdentitiesOnly=yes",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UserKnownHostsFile=~/.ssh/yanye_known_hosts",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "HostKeyAlgorithms=ssh-ed25519",
        "-o",
        "ServerAliveInterval=30",
        "deploy@" + args.host,
    ]
    if args.action == "stage":
        packet = b"#!/usr/bin/python3 -I\n" + Path(__file__).read_bytes().replace(
            b"\r\n", b"\n"
        )
        checksum = digest(packet)
        name = f"yanye-release-{checksum[:12]}"
        print(f"安装文件 {name}  SHA256 {checksum}", flush=True)
        command = (
            f"set -euC; umask 077; if ! test -e {name}; then cat > {name}; fi; "
            f"echo '{checksum}  {name}' | sha256sum -c -; "
            f"python3 -I -c 'import ast; ast.parse(open(\"{name}\").read())'"
        )
    else:
        command = f"sudo -n {COMMAND} {args.action}"
    subprocess.run([*options, command], input=packet, check=True)


if __name__ == "__main__":
    try:
        if Path(__file__).resolve() == Path(COMMAND):
            os.environ.clear()
            os.environ.update(
                PATH="/usr/sbin:/usr/bin:/sbin:/bin", HOME="/root", LANG="C.UTF-8"
            )
            os.chdir(ROOT)
            os.umask(0o077)
            require(len(sys.argv) == 2, "需要一个操作参数")
            mode = sys.argv[1]
            if mode == "install":
                install()
            else:
                payload = (
                    b"" if mode == "rollback" else sys.stdin.buffer.read(LIMIT + 66)
                )
                release(mode, payload)
        else:
            client()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"发布工具停止 {error}")

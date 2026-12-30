"""检查路由、业务服务与数据访问的依赖方向，避免新接口绕过业务规则。"""

import ast
from pathlib import Path


def test_module_boundaries():
    modules = Path(__file__).resolve().parents[1] / "backend/app/modules"
    for path in modules.glob("*/*.py"):
        layer = path.stem
        if layer not in {"router", "service", "repository"}:
            continue
        tree = ast.parse(path.read_text(encoding="utf8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                parts = (node.module or "").split(".")
                names = {alias.name for alias in node.names}
                if layer == "router":
                    assert parts[0] != "sqlalchemy", path
                    assert "repository" not in names.union(parts), path
                else:
                    assert parts[0] not in {"fastapi", "starlette"}, path
                    assert "router" not in names.union(parts), path
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                target = node.func.value
                if isinstance(target, ast.Name) and target.id == "db":
                    assert layer != "router", path
                    if layer == "repository":
                        assert node.func.attr not in {"commit", "rollback"}, path
                    if layer == "service":
                        # expire_all 只刷新会话缓存，供网络调用后重新读取；事务控制仍由服务层负责。
                        assert node.func.attr in {
                            "commit",
                            "rollback",
                            "flush",
                            "expire_all",
                        }, path

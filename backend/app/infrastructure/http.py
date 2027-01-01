"""公网 HTTPS 出站请求，禁止环境代理、地址重绑定及凭据重定向。"""

import http.client
import ipaddress
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit


class ExternalError(Exception):
    def __init__(self, code="UNAVAILABLE", message="外部服务暂不可用"):
        self.code, self.message = code, message


def validate_url(url, *, base=False):
    try:
        p = urlsplit(url)
        host = p.hostname
        if (
            not host
            or not url.isascii()
            or p.scheme != "https"
            or p.username is not None
            or p.port not in (None, 443)
            or p.fragment
            or (base and p.query)
            or any(ord(c) < 33 or ord(c) == 127 or c == "\\" for c in url)
            or "%" in host
            or host.rstrip(".").endswith((".local", ".localhost"))
            or "." not in host
        ):
            raise ValueError
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return p
        check_address(addr)
        return p
    except ValueError:
        raise ExternalError(
            "INVALID_ADDRESS", "仅支持公网 HTTPS 地址（443 端口）"
        ) from None


def check_address(addr):
    if (
        not addr.is_global
        or addr.is_multicast
        or addr.is_reserved
        or (
            addr.version == 6
            and (
                addr.ipv4_mapped
                or addr.sixtofour
                or addr.teredo
                or addr in ipaddress.ip_network("64:ff9b::/96")
            )
        )
    ):
        raise ExternalError("INVALID_ADDRESS", "禁止访问非公网地址")


class PublicConnection(http.client.HTTPSConnection):
    def connect(self):
        addresses = socket.getaddrinfo(self.host, 443, type=socket.SOCK_STREAM)
        for entry in addresses:
            check_address(ipaddress.ip_address(entry[4][0]))
        # 直接连接已验证的 IP，TLS 仍使用原始域名校验证书。
        last = OSError()
        for family, typ, proto, _, address in addresses:
            sock = socket.socket(family, typ, proto)
            try:
                sock.settimeout(self.timeout)
                sock.connect(address)
                self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                sock.close()
                last = exc
        raise last


def request(url, limit, *, data=None, key=None, timeout=15, on_chunk=None):
    end = time.monotonic() + max(45, timeout)
    headers = {"User-Agent": "ThesisAssistant/0.2", "Accept-Encoding": "identity"}
    if key is not None:
        headers["Authorization"] = f"Bearer {key}"
    if data is not None:
        headers.update({"Content-Type": "application/json"})
    try:
        for _ in range(4):
            p = validate_url(url)
            conn = PublicConnection(
                p.hostname, timeout=timeout, context=ssl.create_default_context()
            )
            try:
                path = (p.path or "/") + ("?" + p.query if p.query else "")
                conn.request("POST" if data is not None else "GET", path, data, headers)
                with conn.getresponse() as response:
                    status = response.status
                    if (
                        data is None
                        and key is None
                        and status in (301, 302, 303, 307, 308)
                    ):
                        url = urljoin(url, response.getheader("Location", ""))
                        continue
                    if status != 200:
                        if (
                            key is not None
                            and data is None
                            and status in (404, 405, 501)
                        ):
                            raise ExternalError("NO_CATALOG", "未找到模型列表接口")
                        if status in (401, 403):
                            raise ExternalError(
                                "AUTH_FAILED", "认证失败，请检查密钥和权限"
                            )
                        if data is not None and status in (400, 422):
                            raise ExternalError(
                                "MODEL_PARAMETERS",
                                "模型拒绝请求，请核对模型名称、兼容协议和思考模式参数",
                            )
                        if status in (400, 404, 422):
                            raise ExternalError(
                                "MODEL_UNAVAILABLE", "资源不可用，请检查地址或模型名称"
                            )
                        if status == 429:
                            raise ExternalError("RATE_LIMIT", "服务限流或余额不足")
                        raise ExternalError()
                    if response.length is not None and response.length > limit:
                        raise ExternalError("FILE_TOO_LARGE", "响应超过大小上限")
                    result = bytearray()
                    while chunk := response.read1(65536):
                        if time.monotonic() > end:
                            raise TimeoutError()
                        if len(result) + len(chunk) > limit:
                            raise ExternalError("FILE_TOO_LARGE", "响应超过大小上限")
                        result.extend(chunk)
                        if on_chunk:
                            try:
                                on_chunk(chunk)
                            except ValueError as exc:
                                raise ExternalError(
                                    "INCOMPATIBLE", "模型流式响应格式或内容校验失败"
                                ) from exc
                    return bytes(result)
            finally:
                conn.close()
    except TimeoutError:
        raise ExternalError("TIMEOUT", "连接超时") from None
    except (OSError, ValueError, http.client.HTTPException):
        raise ExternalError() from None
    raise ExternalError("REDIRECT_LIMIT", "重定向次数过多")

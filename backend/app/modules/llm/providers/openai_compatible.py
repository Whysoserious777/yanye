from app.infrastructure.http import ExternalError, validate_url


class Compatible:
    """自定义接口只发送通用参数，不自动尝试其他厂商。"""

    limit_field = "max_tokens"
    host = None

    def accepts(self, host, path):
        return self.host is None or (host == self.host and path == "/v1")

    def endpoint(self, base_url):
        base = base_url.rstrip("/")
        parsed = validate_url(base, base=True)
        if "?" in base or "#" in base or parsed.path.endswith("/chat/completions"):
            raise ExternalError(
                "INVALID_ADDRESS", "请填写基础地址，无需附加接口路径或查询参数"
            )
        if not self.accepts(parsed.hostname, parsed.path):
            raise ExternalError(
                "INVALID_ADDRESS",
                "地址与所选厂商不匹配，请核对官方地址或选择自定义接口",
            )
        return base + "/chat/completions"

    def options(self, model):
        return {}

    def payload(self, model, messages, maximum):
        return {
            "model": model,
            "messages": messages,
            self.limit_field: maximum,
            "stream": False,
            **self.options(model),
        }

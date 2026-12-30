from .openai_compatible import Compatible


class DeepSeek(Compatible):
    host = "api.deepseek.com"

    def accepts(self, host, path):
        return host == self.host and path in ("", "/v1")

    def options(self, model):
        # 扩词和筛选需要短答案，避免思考占满输出额度。
        return {"thinking": {"type": "disabled"}}

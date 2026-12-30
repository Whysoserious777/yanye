import re

from .openai_compatible import Compatible


class Qwen(Compatible):
    def accepts(self, host, path):
        return path == "/compatible-mode/v1" and (
            host
            in {
                "dashscope.aliyuncs.com",
                "dashscope-intl.aliyuncs.com",
                "dashscope-us.aliyuncs.com",
            }
            or bool(
                re.fullmatch(
                    r"[a-z0-9-]+\.(cn-beijing|us-east-1|ap-southeast-1|ap-northeast-1)\.maas\.aliyuncs\.com",
                    host,
                )
            )
        )

    def options(self, model):
        # 仅为已知支持切换的混合思考模型设置开关。
        if model.lower() in {
            "qwen3-8b",
            "qwen3-14b",
            "qwen3-32b",
            "qwen3-30b-a3b",
            "qwen3-235b-a22b",
            "qwen-plus",
            "qwen-turbo",
            "qwen-flash",
        }:
            return {"enable_thinking": False}
        return {}

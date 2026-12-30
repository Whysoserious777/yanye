from app.infrastructure.http import ExternalError

from .deepseek import DeepSeek
from .openai import OpenAI
from .openai_compatible import Compatible
from .qwen import Qwen

_PROVIDERS = {
    "openai": OpenAI(),
    "deepseek": DeepSeek(),
    "qwen": Qwen(),
    "custom": Compatible(),
}


def get_provider(name: str) -> Compatible:
    if name not in _PROVIDERS:
        raise ExternalError("UNKNOWN_PROVIDER", "暂不支持该服务商")
    return _PROVIDERS[name]

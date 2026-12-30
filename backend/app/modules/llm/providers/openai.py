from .openai_compatible import Compatible


class OpenAI(Compatible):
    host = "api.openai.com"
    limit_field = "max_completion_tokens"

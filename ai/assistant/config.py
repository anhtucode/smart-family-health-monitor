from dataclasses import dataclass
import os
from urllib.parse import urlsplit


def origin(value: str) -> str:
    parsed = urlsplit(value)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query
            or parsed.fragment or parsed.path not in {"", "/"}
            or not (parsed.scheme == "https" or parsed.scheme == "http" and local)):
        raise ValueError("Origin must be HTTPS or loopback HTTP, with no credentials or path")
    _ = parsed.port
    return value.rstrip("/")


@dataclass(frozen=True)
class Settings:
    service_key: str
    backend_origin: str = "http://127.0.0.1:8080"
    ollama_origin: str = "http://127.0.0.1:11434"
    chat_model: str = ""
    ca_file: str | None = None
    embedding_model: str = ""
    embedding_model_id: str = ""
    embedding_dimensions: int = 0
    chat_thinking: bool | None = None
    chat_context_tokens: int | None = None
    intent_thinking: bool | None = None

    def __post_init__(self):
        if len(self.service_key) < 32 or not self.service_key.isascii():
            raise ValueError("AI_SERVICE_KEY must contain at least 32 ASCII characters")
        origin(self.backend_origin)
        origin(self.ollama_origin)
        if self.chat_thinking is not None and type(self.chat_thinking) is not bool:
            raise ValueError("AI_CHAT_THINKING must be true or false when set")
        if self.intent_thinking is not None and type(self.intent_thinking) is not bool:
            raise ValueError("AI_INTENT_THINKING must be true or false when set")
        if self.chat_context_tokens is not None and (type(self.chat_context_tokens) is not int or not 4096 <= self.chat_context_tokens <= 65536):
            raise ValueError("AI_CHAT_CONTEXT_TOKENS must be between 4096 and 65536")
        if any([self.embedding_model, self.embedding_model_id, self.embedding_dimensions]):
            if not self.embedding_model or not self.embedding_model_id or len(self.embedding_model_id) > 200 or not 1 <= self.embedding_dimensions <= 4096:
                raise ValueError("Configure embedding model, immutable model ID and dimensions together")

    @classmethod
    def from_env(cls):
        thinking = os.environ.get("AI_CHAT_THINKING", "").strip().lower()
        if thinking not in {"", "true", "false"}:
            raise ValueError("AI_CHAT_THINKING must be true or false when set")
        context = os.environ.get("AI_CHAT_CONTEXT_TOKENS", "").strip()
        intent_thinking = os.environ.get("AI_INTENT_THINKING", "").strip().lower()
        if intent_thinking not in {"", "true", "false"}:
            raise ValueError("AI_INTENT_THINKING must be true or false when set")
        return cls(service_key=os.environ.get("AI_SERVICE_KEY", ""),
                   backend_origin=os.environ.get("BACKEND_ORIGIN", "http://127.0.0.1:8080"),
                   ollama_origin=os.environ.get("OLLAMA_ORIGIN", "http://127.0.0.1:11434"),
                   chat_model=os.environ.get("AI_CHAT_MODEL", ""),
                   ca_file=os.environ.get("AI_CA_FILE") or None,
                   embedding_model=os.environ.get("AI_EMBEDDING_MODEL", ""),
                   embedding_model_id=os.environ.get("AI_EMBEDDING_MODEL_ID", ""),
                   embedding_dimensions=int(os.environ.get("AI_EMBEDDING_DIMENSIONS", "0")),
                   chat_thinking=None if not thinking else thinking == "true",
                   chat_context_tokens=None if not context else int(context),
                   intent_thinking=None if not intent_thinking else intent_thinking == "true")

import math
from typing import Protocol
from fastapi import HTTPException


class EmbeddingProvider(Protocol):
    def configured(self) -> bool: ...
    async def embed(self, texts: list[str], model_id: str, dimensions: int) -> list[list[float]]: ...


def validate_vectors(vectors, count, dimensions):
    if not isinstance(vectors, list) or len(vectors) != count:
        raise HTTPException(502, "Embedding sai số lượng đoạn.")
    for vector in vectors:
        if not isinstance(vector, list) or len(vector) != dimensions:
            raise HTTPException(502, "Embedding sai số chiều.")
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or abs(v) > 1e10 for v in vector):
            raise HTTPException(502, "Embedding không hữu hạn.")
        if not any(v != 0 for v in vector):
            raise HTTPException(502, "Embedding toàn 0 không có hướng cosine.")
    return vectors


class OllamaEmbeddingProvider:
    def __init__(self, settings, transport):
        self.settings, self.transport = settings, transport

    def configured(self):
        return bool(self.settings.embedding_model and self.settings.embedding_model_id and self.settings.embedding_dimensions)

    async def embed(self, texts, model_id, dimensions):
        if not self.configured():
            raise HTTPException(503, "Chưa cấu hình embedding model; không tạo vector giả.")
        if model_id != self.settings.embedding_model_id or dimensions != self.settings.embedding_dimensions:
            raise HTTPException(400, "Embedding model ID/số chiều không khớp cấu hình.")
        response = await self.transport.request("POST", self.settings.ollama_origin.rstrip("/") + "/api/embed",
            body={"model": self.settings.embedding_model, "input": texts,
                  "dimensions": dimensions, "truncate": False}, seconds=60, max_bytes=2 * 1024 * 1024)
        return validate_vectors(response.get("embeddings"), len(texts), dimensions)

import math
from uuid import UUID
from pydantic import Field, ValidationError
from fastapi import HTTPException
from .models import StrictModel


class RetrievedChunk(StrictModel):
    chunk_id: UUID
    document_id: UUID
    chunk_index: int = Field(ge=0)
    content: str = Field(min_length=1, max_length=2000)
    source_page: int | None = Field(default=None, ge=1)
    title: str = Field(min_length=1, max_length=300)
    publisher: str | None = Field(default=None, max_length=300)
    source_url: str | None = None
    version: str = Field(min_length=1, max_length=80)
    similarity: float = Field(ge=-1, le=1, allow_inf_nan=False)


class RAGService:
    def __init__(self, settings, provider, embeddings, tools):
        self.settings, self.provider, self.embeddings, self.tools = settings, provider, embeddings, tools

    async def answer(self, question, authorization):
        unavailable = "Chưa có đủ nguồn kiến thức đã duyệt và có hiệu lực để trả lời. Không suy diễn chẩn đoán hoặc đơn thuốc."
        if not self.embeddings.configured():
            return "Kho RAG chưa cấu hình embedding; chưa thể truy xuất nguồn đã duyệt.", []
        try:
            vector = (await self.embeddings.embed([question.question], self.settings.embedding_model_id,
                                                  self.settings.embedding_dimensions))[0]
            result = await self.tools.knowledge_search(authorization, self.settings.embedding_model_id,
                                                       self.settings.embedding_dimensions, vector)
        except HTTPException as exc:
            if exc.status_code == 503:
                return "Kho RAG hoặc embedding chưa sẵn sàng; chưa có nguồn đã duyệt để giải thích.", []
            raise
        try:
            if result.get("model_id") != self.settings.embedding_model_id or result.get("dimensions") != self.settings.embedding_dimensions:
                raise ValueError("Mismatched retrieval model")
            chunks = [RetrievedChunk.model_validate(row) for row in result["items"]]
            if len(chunks) > 5 or len({c.chunk_id for c in chunks}) != len(chunks):
                raise ValueError("Invalid retrieval count")
        except (KeyError, TypeError, ValueError, ValidationError) as exc:
            raise HTTPException(502, "Nguồn truy xuất không hợp lệ.") from exc
        if not chunks:
            return unavailable, []
        claims = await self.provider.synthesize(question.question, chunks)
        allowed = {c.chunk_id for c in chunks}
        if any(source not in allowed for claim in claims.claims for source in claim.source_ids):
            raise HTTPException(502, "AI tạo trích dẫn ngoài các đoạn đã truy xuất.")
        if not claims.claims:
            return unavailable, []
        ordered = list(dict.fromkeys(source for claim in claims.claims for source in claim.source_ids))
        # A withdrawal during generation discards the knowledge section; never present obsolete sources as current.
        try:
            checked = await self.tools.check_sources(authorization, ordered)
            if {UUID(row["chunk_id"]) for row in checked["items"]} != set(ordered):
                raise HTTPException(502, "Nguồn kiểm tra không khớp.")
        except HTTPException as exc:
            if exc.status_code == 409:
                return "Nguồn kiến thức vừa ngừng hiệu lực; cần hỏi lại sau khi kho tài liệu được cập nhật.", []
            raise
        positions = {source: i + 1 for i, source in enumerate(ordered)}
        text = "\n\n".join(claim.text.strip() + " " + " ".join(f"[{positions[s]}]" for s in dict.fromkeys(claim.source_ids)) for claim in claims.claims)
        return text, ordered

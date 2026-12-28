from contextlib import asynccontextmanager
import asyncio
import hmac
import re
from fastapi import FastAPI, Header, HTTPException, Request
from .config import Settings
from .models import Question, Answer, EmbeddingRequest
from .transport import JsonTransport
from .provider import OllamaProvider
from .tools import HealthToolClient
from .orchestrator import AIOrchestrator
from .embedding import OllamaEmbeddingProvider
from .rag import RAGService


def create_app(settings=None, provider=None, tool_transport=None, model_transport=None, embedding_provider=None):
    settings = settings or Settings.from_env()
    backend = JsonTransport(settings.ca_file, tool_transport)
    model = JsonTransport(settings.ca_file, model_transport)
    llm = provider or OllamaProvider(settings, model)
    tools = HealthToolClient(settings, backend)
    embeddings = embedding_provider or OllamaEmbeddingProvider(settings, model)
    orchestrator = AIOrchestrator(llm, tools, RAGService(settings, llm, embeddings, tools))

    @asynccontextmanager
    async def lifespan(app):
        yield
        await backend.close()
        await model.close()

    app = FastAPI(title="Smart Family Health — private AI service", docs_url=None,
                  redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware("http")
    async def body_limit(request: Request, call_next):
        if request.url.path not in {"/v1/answer", "/v1/embed"}:
            return await call_next(request)
        from starlette.responses import JSONResponse
        headers = {"Cache-Control": "no-store"}
        if not hmac.compare_digest(request.headers.get("x-ai-service-key", "").encode(), settings.service_key.encode()):
            return JSONResponse({"detail": "Không có quyền gọi dịch vụ AI."}, status_code=401, headers=headers)
        # Buffer at most 96 KiB, including requests with missing/dishonest Content-Length.
        body = bytearray()
        try:
            async with asyncio.timeout(5):
                async for part in request.stream():
                    if len(body) + len(part) > 98304:
                        return JSONResponse({"detail": "Yêu cầu quá lớn."}, status_code=413, headers=headers)
                    body.extend(part)
        except TimeoutError:
            return JSONResponse({"detail": "Quá thời gian nhận yêu cầu."}, status_code=408, headers=headers)
        request._body = bytes(body)  # Starlette's cached request replays this bounded body to FastAPI.
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        return {"status": "UP", "model_configured": bool(settings.chat_model), "embedding_configured": embeddings.configured()}

    @app.post("/v1/embed")
    async def embed(request: EmbeddingRequest):
        vectors = await embeddings.embed(request.texts, request.model_id, request.dimensions)
        return {"model_id": request.model_id, "dimensions": request.dimensions, "vectors": vectors}

    @app.post("/v1/answer", response_model=Answer)
    async def answer(question: Question, authorization: str = Header(default=""),
                     x_ai_service_key: str = Header(default="")):
        if not hmac.compare_digest(x_ai_service_key.encode(), settings.service_key.encode()):
            raise HTTPException(401, "Không có quyền gọi dịch vụ AI.")
        if not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", authorization):
            raise HTTPException(401, "Thiếu phiên người dùng hợp lệ.")
        try:
            async with asyncio.timeout(100):
                return await orchestrator.answer(question, authorization)
        except TimeoutError as exc:
            raise HTTPException(503, "AI quá thời gian xử lý; không tạo câu trả lời thay thế.") from exc
    return app

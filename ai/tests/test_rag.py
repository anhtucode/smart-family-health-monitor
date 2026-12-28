import asyncio
import json
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from assistant.app import create_app
from assistant.config import Settings
from assistant.models import Plan, GroundedAnswer, HealthNarration
from assistant.embedding import validate_vectors
from assistant.transport import JsonTransport
from test_assistant import KEY, TOKEN, HEADERS, P, call, stats

MODEL = "embedding-test:revision-1"
C1, C2, DOCUMENT = uuid4(), uuid4(), uuid4()


def settings():
    return Settings(service_key=KEY, chat_model="chat-fixture", embedding_model="embed-fixture",
                    embedding_model_id=MODEL, embedding_dimensions=3)


def chunk(identifier=C1, page=2):
    return {"chunk_id": str(identifier), "document_id": str(DOCUMENT), "chunk_index": 0,
            "content": "PPG requires sensor contact; poor contact reduces signal quality.",
            "source_page": page, "title": "Sensor measurement", "publisher": "Reviewed source",
            "source_url": "https://example.test/document", "version": "1.0", "similarity": 0.82}


class Model:
    def __init__(self, *, hybrid=False, fabricated=False, empty=False):
        self.hybrid, self.fabricated, self.empty = hybrid, fabricated, empty
        self.context = []

    async def plan(self, question):
        return Plan.model_validate({"calls": [call()] if self.hybrid else [], "knowledge_requested": True})

    async def describe_health(self,question,sources):
        return HealthNarration(text='Kết quả chỉ phản ánh các mẫu được ghi nhận.',source_ids=[source['source_id'] for source in sources])

    async def synthesize(self, question, chunks):
        self.context = chunks
        return GroundedAnswer.model_validate({"claims": [] if self.empty else [
            {"text": "Đo PPG cần tiếp xúc cảm biến ổn định.", "source_ids": [str(uuid4() if self.fabricated else chunks[0].chunk_id)]}]})


class Embeddings:
    def __init__(self):
        self.inputs = []

    def configured(self):
        return True

    async def embed(self, texts, model_id, dimensions):
        assert model_id == MODEL and dimensions == 3
        self.inputs.extend(texts)
        return [[1.0, 0.5, 0.0] for _ in texts]


class Backend:
    def __init__(self, *, no_sources=False, withdrawn=False, status=200):
        self.no_sources, self.withdrawn, self.status = no_sources, withdrawn, status
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        assert request.headers["authorization"] == "Bearer " + TOKEN
        path = request.url.path
        if path == "/api/auth/me":
            return httpx.Response(200, json={"user_id": str(uuid4())})
        if path.endswith("/permissions"):
            return httpx.Response(200, json={"VIEW_HEALTH": True})
        if path == "/api/knowledge/search":
            args = json.loads(request.content)
            assert args["model_id"] == MODEL and args["dimensions"] == 3 and args["limit"] == 5
            assert args["embedding"] == [1.0, 0.5, 0.0]
            assert "question" not in args
            return httpx.Response(self.status, json={"items": [] if self.no_sources else [chunk()],
                                                  "model_id": MODEL, "dimensions": 3})
        if path == "/api/knowledge/sources/check":
            return httpx.Response(409 if self.withdrawn else 200, json={"items": [{"chunk_id": str(C1)}]})
        assert path == "/api/ai/tools/getHealthStatistics"
        return httpx.Response(200, json={"tool": "getHealthStatistics", "profile_id": str(P), "data": stats()})


def app_client(model=None, backend=None, embedding=None, model_transport=None):
    return TestClient(create_app(settings(), provider=model, tool_transport=httpx.MockTransport(backend or Backend()),
                                embedding_provider=embedding, model_transport=model_transport))


def ask(c, hybrid=False):
    return c.post("/v1/answer", headers=HEADERS, json={"question": "Vì sao đo PPG cần tiếp xúc ổn định?",
                  "profile_ids": [str(P)] if hybrid else [], "history": []})


def test_rag_uses_retrieved_ids_preserves_source_page_and_rechecks_before_returning():
    model, embeddings, backend = Model(), Embeddings(), Backend()
    with app_client(model, backend, embeddings) as c:
        result = ask(c)
    assert result.status_code == 200
    assert result.json()["status"] == "COMPLETED"
    assert result.json()["source_chunk_ids"] == [str(C1)]
    assert "[1]" in result.json()["answer"]
    assert model.context[0].source_page == 2
    assert embeddings.inputs == ["Vì sao đo PPG cần tiếp xúc ổn định?"]
    assert len([r for r in backend.requests if r.url.path.endswith("/sources/check")]) == 1


def test_hybrid_keeps_actual_health_values_out_of_model_synthesis():
    model = Model(hybrid=True)
    with app_client(model, Backend(), Embeddings()) as c:
        result = ask(c, hybrid=True).json()
    assert result["referenced_profile_ids"] == [str(P)]
    assert "85 bpm" in result["answer"] and "[1]" in result["answer"]
    assert "85" not in json.dumps([c.model_dump(mode="json") for c in model.context])


class StatisticsOnly(Model):
    async def plan(self, question):
        return Plan.model_validate({"calls": [call()], "knowledge_requested": False})


@pytest.mark.parametrize("connector", [
    ". Đồng thời giải thích theo tài liệu: ",
    " và hãy giải thích dựa trên nguồn tham khảo ",
    "?\nVui lòng cho biết theo nguồn đã duyệt: ",
])
def test_explicit_document_question_survives_health_only_plan(connector):
    intro = "Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn từ 2026-12-12T12:27:21Z đến trước 2026-12-12T12:27:23Z"
    topic = "khi cảm biến không tiếp xúc, ứng dụng phải hiển thị số đo trực tiếp như thế nào?"
    embedding, backend = Embeddings(), Backend()
    with app_client(StatisticsOnly(), backend, embedding) as client:
        result = client.post("/v1/answer", headers=HEADERS, json={
            "question": intro + connector + topic, "profile_ids": [str(P)], "history": []}).json()
    assert result["status"] == "COMPLETED"
    assert result["referenced_profile_ids"] == [str(P)]
    assert "85 bpm" in result["answer"] and "[1]" in result["answer"]
    assert result["source_chunk_ids"] == [str(C1)]
    assert embedding.inputs == [topic]
    assert sum('/ai/tools/' in r.url.path for r in backend.requests) == 1


@pytest.mark.parametrize("suffix", [
    " và không cần giải thích theo tài liệu về PPG.",
    ". Đừng giải thích theo tài liệu về PPG.",
    ". Chỉ trả số liệu.",
    " và giải thích theo tài liệu.",
])
def test_statistics_without_document_topic_does_not_trigger_extra_retrieval(suffix):
    embedding = Embeddings()
    with app_client(StatisticsOnly(), Backend(), embedding) as client:
        result = client.post("/v1/answer", headers=HEADERS, json={
            "question": "Thống kê số đo" + suffix, "profile_ids": [str(P)], "history": []}).json()
    assert result["status"] == "COMPLETED" and "85 bpm" in result["answer"]
    assert result["source_chunk_ids"] == [] and not embedding.inputs


def test_explicit_document_question_with_no_source_preserves_statistics_and_reports_gap():
    with app_client(StatisticsOnly(), Backend(no_sources=True), Embeddings()) as client:
        result = client.post("/v1/answer", headers=HEADERS, json={
            "question": "Thống kê số đo và giải thích theo tài liệu nguyên lý đo PPG.",
            "profile_ids": [str(P)], "history": []}).json()
    assert result["status"] == "KNOWLEDGE_UNAVAILABLE" and "85 bpm" in result["answer"]
    assert not result["source_chunk_ids"]


def test_model_cannot_fabricate_citation_and_withdrawal_discards_knowledge_section():
    with app_client(Model(fabricated=True), Backend(), Embeddings()) as c:
        response = ask(c)
    assert response.status_code == 502
    with app_client(Model(), Backend(withdrawn=True), Embeddings()) as c:
        response = ask(c)
    assert response.status_code == 200
    assert response.json()["status"] == "KNOWLEDGE_UNAVAILABLE"
    assert response.json()["source_chunk_ids"] == []
    assert "Đo PPG cần" not in response.json()["answer"]


@pytest.mark.parametrize("no_sources,empty_claims", [(True, False), (False, True)])
def test_no_relevant_or_supported_source_is_explicit(no_sources, empty_claims):
    with app_client(Model(empty=empty_claims), Backend(no_sources=no_sources), Embeddings()) as c:
        result = ask(c).json()
    assert result["status"] == "KNOWLEDGE_UNAVAILABLE" and result["source_chunk_ids"] == []


@pytest.mark.parametrize("code", [401, 403])
def test_denied_knowledge_requests_do_not_turn_into_an_answer(code):
    with app_client(Model(), Backend(status=code), Embeddings()) as c:
        assert ask(c).status_code == code


def test_unavailable_vector_runtime_is_reported_while_hybrid_health_is_still_factual():
    with app_client(Model(hybrid=True), Backend(status=503), Embeddings()) as c:
        response = ask(c, hybrid=True)
    assert response.status_code == 200
    assert response.json()["status"] == "KNOWLEDGE_UNAVAILABLE"
    assert "85 bpm" in response.json()["answer"]


@pytest.mark.parametrize("vectors", [[], [[1.0]], [[0.0, 0.0, 0.0]], [[float('nan'), 1.0, 0.0]],
                                    [[float('inf'), 1.0, 0.0]], [[True, 0.0, 1.0]]])
def test_embeddings_reject_mismatched_zero_nonfinite_or_boolean_vectors(vectors):
    with pytest.raises(HTTPException):
        validate_vectors(vectors, 1, 3)


def test_real_embedding_adapter_uses_pinned_identity_no_truncation_and_no_user_bearer():
    requests = []
    def ollama(request):
        requests.append(request)
        assert request.url.path == "/api/embed" and "authorization" not in request.headers
        body = json.loads(request.content)
        assert body == {"model": "embed-fixture", "input": ["Reviewed chunk"], "dimensions": 3, "truncate": False}
        return httpx.Response(200, json={"embeddings": [[1.0, 0.5, 0.0]]})
    with app_client(Model(), model_transport=httpx.MockTransport(ollama)) as c:
        assert c.post("/v1/embed", json={"texts": ["Reviewed chunk"], "model_id": MODEL, "dimensions": 3}).status_code == 401
        response = c.post("/v1/embed", headers={"X-AI-Service-Key": KEY},
                          json={"texts": ["Reviewed chunk"], "model_id": MODEL, "dimensions": 3})
        assert response.status_code == 200 and response.json()["vectors"] == [[1.0, 0.5, 0.0]]
        assert c.post("/v1/embed", headers={"X-AI-Service-Key": KEY},
                      json={"texts": ["Reviewed chunk"], "model_id": "other-model", "dimensions": 3}).status_code == 400
    assert len(requests) == 1


def test_synthesis_adapter_has_no_tool_or_sql_authority_and_rejects_ungrounded_schema():
    def ollama(request):
        payload = json.loads(request.content)
        assert "tools" not in payload and TOKEN not in request.content.decode()
        if payload["format"].get("title") == "Intent":
            content = {"mode": "EXPLAIN_KNOWLEDGE"}
        else:
            assert payload["format"].get("title") == "GroundedAnswer"
            context = json.loads(payload["messages"][1]["content"])
            assert context["chunks"][0]["source_page"] == 2
            content = {"answer": "Unsupported free text without sources"}
        return httpx.Response(200, json={"done": True, "message": {"content": json.dumps(content)}})
    with app_client(None, Backend(), Embeddings(), httpx.MockTransport(ollama)) as c:
        assert ask(c).status_code == 502


def test_total_transport_deadline_includes_body_and_configuration_rejects_partial_embedding_identity():
    async def slow(request):
        await asyncio.sleep(0.1)
        return httpx.Response(200, json={})
    async def run():
        transport = JsonTransport(transport=httpx.MockTransport(slow))
        try:
            with pytest.raises(HTTPException) as exc:
                await transport.request("GET", "http://127.0.0.1/test", seconds=0.01)
            assert exc.value.status_code == 503
        finally:
            await transport.close()
    asyncio.run(run())
    with pytest.raises(ValueError):
        Settings(service_key=KEY, embedding_model="only-name")

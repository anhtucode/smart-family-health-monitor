import json
from uuid import uuid4
import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from assistant.app import create_app
from assistant.config import Settings
from assistant.models import Plan, HealthNarration

KEY = "k" * 32
TOKEN = "t" * 43
P, OTHER = uuid4(), uuid4()
HEADERS = {"X-AI-Service-Key": KEY, "Authorization": "Bearer " + TOKEN}
FROM, TO = "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z"


class Provider:
    def __init__(self, calls=(), **flags):
        self.value = Plan.model_validate({"calls": list(calls), **flags})
        self.seen = []
        self.health_seen=[]

    async def plan(self, question):
        self.seen.append(question)
        return self.value

    async def describe_health(self,question,sources):
        self.health_seen.append((question,sources))
        return HealthNarration(text='Kết quả chỉ phản ánh các mẫu được ghi nhận.',source_ids=[source['source_id'] for source in sources])


def call(name="getHealthStatistics", profile=P, **args):
    arguments = {"profileId": str(profile)}
    if name != "getLatestHealthData":
        arguments.update({"from": FROM, "to": TO})
    arguments.update(args)
    return {"name": name, "arguments": arguments}


def stats(**updates):
    data = {"from": FROM, "to": TO, "data_state": "AVAILABLE", "observed_count": 4,
            "valid_count": 2, "heart_rate_avg": 85, "spo2_avg": 97.5}
    data.update(updates)
    return data


class Backend:
    def __init__(self, data=None):
        self.data = stats() if data is None else data
        self.requests = []
        self.allowed = True
        self.revoked_after_tool = False
        self.session_valid = True
        self.tool_status = 200

    def __call__(self, request):
        self.requests.append(request)
        assert request.url.host == "127.0.0.1"
        assert request.headers["authorization"] == HEADERS["Authorization"]
        assert "x-ai-service-key" not in request.headers
        if request.url.path == "/api/auth/me":
            return httpx.Response(200 if self.session_valid else 401, json={"user_id": str(uuid4())})
        if request.url.path.endswith("/permissions"):
            return httpx.Response(200, json={"VIEW_HEALTH": self.allowed})
        assert request.url.path.startswith("/api/ai/tools/")
        args = json.loads(request.content)
        assert TOKEN not in request.content.decode()
        tool = request.url.path.split("/")[-1]
        if self.revoked_after_tool:
            self.allowed = False
        return httpx.Response(self.tool_status, json={"tool": tool, "profile_id": args["profileId"], "data": self.data})


def client(provider, backend=None, model_transport=None):
    return TestClient(create_app(Settings(service_key=KEY, chat_model="test-model"), provider=provider,
            tool_transport=httpx.MockTransport(backend or Backend()), model_transport=model_transport))


def post(c, **updates):
    payload = {"question": "Nhịp tim trung bình 1 ngày?", "profile_ids": [str(P)], "history": []}
    payload.update(updates)
    return c.post("/v1/answer", json=payload, headers=HEADERS)


def test_valid_health_query_uses_backend_values_and_keeps_token_out_of_model():
    model, backend = Provider([call()]), Backend()
    with client(model, backend) as c:
        response = post(c)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "COMPLETED"
    assert "85 bpm" in result["answer"] and "97.5%" in result["answer"]
    assert result["referenced_profile_ids"] == [str(P)]
    assert TOKEN not in model.seen[0].model_dump_json()
    assert response.headers["cache-control"] == "no-store"


def test_entire_plan_is_validated_before_any_tool_outside_selected_profiles():
    model, backend = Provider([call(), call(profile=OTHER)]), Backend()
    with client(model, backend) as c:
        assert post(c).status_code == 403
    assert not any("/tools/" in r.url.path for r in backend.requests)


@pytest.mark.parametrize("session_valid,allowed", [(False, True), (True, False)])
def test_missing_session_or_selected_permission_is_denied_before_model(session_valid, allowed):
    model, backend = Provider([call()]), Backend()
    backend.session_valid, backend.allowed = session_valid, allowed
    with client(model, backend) as c:
        assert post(c).status_code in {401, 403}
    assert not model.seen


def test_revocation_during_tool_discards_the_entire_answer():
    backend = Backend()
    backend.revoked_after_tool = True
    with client(Provider([call()]), backend) as c:
        response = post(c)
    assert response.status_code == 403
    assert "85" not in response.text


@pytest.mark.parametrize("state", ["NO_DATA", "NO_VALID_DATA"])
def test_absent_or_invalid_data_does_not_become_zero_or_an_average(state):
    with client(Provider([call()]), Backend(stats(data_state=state, heart_rate_avg=None, spo2_avg=None))) as c:
        result = post(c).json()
    assert state in result["answer"] and "85 bpm" not in result["answer"] and "0 bpm" not in result["answer"]


def test_stale_latest_never_displays_a_cached_measurement():
    data = {"data_state": "STALE", "measurement": {"heart_rate": 85, "spo2": 97.5}}
    provider=Provider([call("getLatestHealthData")])
    with client(provider, Backend(data)) as c:
        result = post(c).json()
    assert "STALE" in result["answer"] and "85 bpm" not in result["answer"] and "97.5%" not in result["answer"]
    assert provider.health_seen[0][1][0]['data']['measurement'] is None


def test_missing_profile_is_a_clarification_and_never_a_guessed_relative():
    backend = Backend()
    with client(Provider(needs_clarification=True), backend) as c:
        response = post(c, profile_ids=[], question="Ông của tôi hôm nay thế nào?")
    assert response.json()["status"] == "NEEDS_CLARIFICATION"
    assert not any("/tools/" in r.url.path for r in backend.requests)


def test_knowledge_request_reports_no_approved_sources_instead_of_fabricating_citations():
    with client(Provider(knowledge_requested=True)) as c:
        result = post(c, question="Chỉ số SpO2 có ý nghĩa gì?").json()
    assert result["status"] == "KNOWLEDGE_UNAVAILABLE"
    assert result["referenced_profile_ids"] == []
    assert "chưa" in result["answer"]


def test_duplicate_calls_do_not_double_query_and_backend_denial_is_not_fallback_data():
    backend = Backend()
    with client(Provider([call(), call()]), backend) as c:
        assert post(c).status_code == 200
    assert len([r for r in backend.requests if "/tools/" in r.url.path]) == 1
    backend.tool_status = 403
    with client(Provider([call()]), backend) as c:
        response = post(c)
    assert response.status_code == 403 and "85" not in response.text


def test_history_marks_truncation_and_does_not_interpret_invalid_samples():
    data = {"items": [{"measured_at": FROM, "quality": "INVALID", "contact_detected": False,
                        "heart_rate": 999, "spo2": 999}], "has_more": True}
    with client(Provider([call("getHealthHistory")]), Backend(data)) as c:
        result = post(c).json()
    assert "bị cắt" in result["answer"] and "999" not in result["answer"]


def test_service_auth_body_limits_unknown_fields_and_timezone_are_enforced():
    model = Provider([call()])
    with client(model) as c:
        assert c.post("/v1/answer", json={}).status_code == 401
        assert c.post("/v1/answer", content=b"x" * 100000, headers=HEADERS).status_code == 413
        assert post(c, arbitrary_sql="SELECT 1").status_code == 422
        assert c.post("/v1/answer", json={"question": "Hi", "profile_ids": []},
                      headers={"X-AI-Service-Key": KEY, "Authorization": "Bearer bad"}).status_code == 401
    assert not model.seen
    with pytest.raises(ValueError):
        Plan.model_validate({"calls": [call(**{"from": "2026-12-01T00:00:00"})]})


@pytest.mark.parametrize("bad_call", [call(limit=201), call(**{"from": "2026-10-01T00:00:00Z"}),
                                      {"name": "runSql", "arguments": {"profileId": str(P)}}, call(sql="SELECT 1")])
def test_untrusted_model_plan_cannot_expand_tool_protocol(bad_call):
    with pytest.raises(ValueError):
        Plan.model_validate({"calls": [bad_call]})


def test_real_ollama_adapter_sends_structured_schema_and_rejects_free_text():
    seen = []
    response_text = json.dumps({"calls": [call()]})
    def model_server(request):
        nonlocal response_text
        assert request.url.path == "/api/chat"
        assert "authorization" not in request.headers
        payload = json.loads(request.content)
        assert payload["stream"] is False and payload["format"]["additionalProperties"] is False
        assert TOKEN not in request.content.decode()
        seen.append(payload)
        title=payload['format']['title']
        content = json.dumps({'text':'Kết quả chỉ phản ánh các mẫu được ghi nhận.','source_ids':['H0']}) if title=='HealthNarration' else json.dumps({"mode":"READ_PERSONAL_DATA"}) if title=="Intent" and response_text.startswith('{') else response_text
        return httpx.Response(200, json={"done": True, "message": {"content": content}})
    with client(None, model_transport=httpx.MockTransport(model_server)) as c:
        assert post(c).status_code == 200
        response_text = "Here is a made-up measurement of 999"
        response = post(c)
        assert response.status_code == 502 and "999" not in response.text
    assert len(seen) == 4


def test_network_origin_rejects_credentials_paths_and_unencrypted_remote_hosts():
    for url in ["http://example.com", "https://user:pass@example.com", "https://example.com/api", "file:///tmp/model"]:
        with pytest.raises(ValueError):
            Settings(service_key=KEY, ollama_origin=url)


def test_redirect_and_oversized_response_do_not_leak_authentication():
    def redirect(request):
        return httpx.Response(302, headers={"Location": "https://attacker.example/"})
    app = create_app(Settings(service_key=KEY), provider=Provider([call()]), tool_transport=httpx.MockTransport(redirect))
    with TestClient(app) as c:
        assert post(c).status_code == 503
    def huge(request):
        return httpx.Response(200, content=b"x" * 65537)
    app = create_app(Settings(service_key=KEY), provider=Provider([call()]), tool_transport=httpx.MockTransport(huge))
    with TestClient(app) as c:
        assert post(c).status_code == 502

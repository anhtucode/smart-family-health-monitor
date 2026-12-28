import asyncio
import json
from uuid import uuid4
import httpx
import pytest
from assistant.config import Settings
from assistant.models import Question
from assistant.provider import OllamaProvider
from assistant.transport import JsonTransport


@pytest.mark.parametrize('thinking,context', [('yes','8192'),('false','1024'),('false','65537'),('false','1.5')])
def test_invalid_local_model_controls_fail_before_sending_requests(monkeypatch,thinking,context):
    monkeypatch.setenv('AI_SERVICE_KEY','k'*32)
    monkeypatch.setenv('AI_CHAT_THINKING',thinking)
    monkeypatch.setenv('AI_CHAT_CONTEXT_TOKENS',context)
    with pytest.raises(ValueError):Settings.from_env()


def test_optional_model_controls_preserve_default_provider_behavior(monkeypatch):
    monkeypatch.setenv('AI_SERVICE_KEY','k'*32)
    monkeypatch.delenv('AI_CHAT_THINKING',raising=False)
    monkeypatch.delenv('AI_CHAT_CONTEXT_TOKENS',raising=False)
    config=Settings.from_env()
    assert config.chat_thinking is None and config.chat_context_tokens is None


def test_local_model_controls_apply_to_plan_and_grounded_generation_without_credentials(monkeypatch):
    monkeypatch.setenv('AI_SERVICE_KEY','private-service-key-'+'x'*32)
    monkeypatch.setenv('AI_CHAT_THINKING','false')
    monkeypatch.setenv('AI_INTENT_THINKING','true')
    monkeypatch.setenv('AI_CHAT_CONTEXT_TOKENS','8192')
    monkeypatch.setenv('AI_CHAT_MODEL','local-model')
    settings=Settings.from_env();seen=[]
    def model(request):
        body=json.loads(request.content);seen.append(body)
        assert body['think'] is (body['format']['title']=='Intent') and body['options']['num_ctx']==8192
        if body['format']['title']=='Intent':assert body['options']['num_predict']==1024
        assert request.headers.get('authorization') is None
        assert request.headers.get('x-ai-service-key') is None
        assert settings.service_key not in request.content.decode()
        result={'mode':'READ_PERSONAL_DATA'} if body['format']['title']=='Intent' else {'claims':[]}
        return httpx.Response(200,json={'done':True,'message':{'content':json.dumps(result)}})
    async def run():
        transport=JsonTransport(transport=httpx.MockTransport(model))
        try:
            provider=OllamaProvider(settings,transport)
            assert (await provider.plan(Question(question='Hồ sơ nào?',profile_ids=[]))).needs_clarification
            assert not (await provider.synthesize('Không có nguồn',[])).claims
        finally:await transport.close()
    asyncio.run(run());assert len(seen)==2


def test_invalid_intent_reasoning_flag_fails_before_service_start(monkeypatch):
    monkeypatch.setenv('AI_SERVICE_KEY','k'*32)
    monkeypatch.setenv('AI_INTENT_THINKING','sometimes')
    with pytest.raises(ValueError):Settings.from_env()

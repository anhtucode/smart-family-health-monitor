import asyncio
import json
import httpx
import pytest
from assistant.config import Settings
from assistant.models import HealthNarration, ToolCall
from assistant.provider import OllamaProvider
from assistant.health_narration import health_sources
from assistant.transport import JsonTransport
from test_assistant import Provider, Backend, client, post, call, stats, P, KEY, TOKEN


class NarratingProvider(Provider):
    def __init__(self,text='Kết quả phản ánh các mẫu được ghi nhận.',source_ids=None):
        super().__init__([call()]);self.text=text;self.ids=source_ids

    async def describe_health(self,question,sources):
        self.health_seen.append((question,sources))
        return HealthNarration(text=self.text,source_ids=self.ids if self.ids is not None else [s['source_id'] for s in sources])


def test_authorized_backend_facts_reach_health_model_without_unrelated_fields_or_credentials():
    provider=NarratingProvider()
    with client(provider,Backend(stats(credential_hash='private-unrelated-value',user_id='private-user-field'))) as c:
        response=post(c)
    assert response.status_code==200
    body=response.json()['answer']
    assert '85 bpm' in body and '97.5%' in body and 'Diễn giải:\nKết quả phản ánh' in body
    payload=json.dumps(provider.health_seen,ensure_ascii=False)
    assert 'heart_rate_avg' in payload and '85' in payload
    assert all(secret not in payload for secret in [KEY,TOKEN,'credential_hash','private-unrelated-value','private-user-field'])


@pytest.mark.parametrize('text',[
    'Nhịp tim là 999 bpm.',
    'Nhịp tim là tám mươi lăm.',
    'Giá trị cao hơn kỳ trước.',
    'Các chỉ số bình thường.',
    'Hãy dùng thuốc.',
    'Xem https://example.test/claim.',
])
def test_model_cannot_replace_numeric_facts_or_add_trends_clinical_advice_or_external_sources(text):
    with client(NarratingProvider(text)) as c:response=post(c)
    assert response.status_code==502
    assert text not in response.text


@pytest.mark.parametrize('ids',[['H4'],['H0','H0']])
def test_health_narration_must_bind_exactly_to_the_executed_sources(ids):
    with client(NarratingProvider(source_ids=ids)) as c:response=post(c)
    assert response.status_code==502


def test_revocation_after_read_prevents_sending_the_results_to_the_narration_model():
    provider=NarratingProvider();backend=Backend();backend.revoked_after_tool=True
    with client(provider,backend) as c:response=post(c)
    assert response.status_code==403 and not provider.health_seen


def test_revocation_during_narration_prevents_returning_the_numeric_answer():
    backend=Backend()
    class Revoking(NarratingProvider):
        async def describe_health(self,question,sources):
            value=await super().describe_health(question,sources)
            backend.allowed=False
            return value
    provider=Revoking()
    with client(provider,backend) as c:response=post(c)
    assert response.status_code==403 and provider.health_seen
    assert '85 bpm' not in response.text


def test_history_narration_cannot_compute_population_statistics_from_a_truncated_list():
    provider=Provider([call('getHealthHistory')])
    data={'data_state':'AVAILABLE','from':'2026-12-01T00:00:00Z','to':'2026-12-02T00:00:00Z','has_more':True,
          'items':[{'measured_at':'2026-12-01T12:00:00Z','heart_rate':123,'spo2':97,'quality':'VALID','contact_detected':True}]}
    with client(provider,Backend(data)) as c:response=post(c)
    assert response.status_code==200
    model_data=provider.health_seen[0][1][0]['data']
    assert model_data['has_more'] and model_data['returned_count']==1 and 'items' not in model_data
    assert '123' not in json.dumps(model_data)


def test_actual_ollama_health_narration_protocol_receives_results_without_bearer_or_service_key():
    sources=health_sources([(ToolCall.model_validate(call()),{'data':stats()})])
    def server(request):
        body=json.loads(request.content)
        assert body['format']['title']=='HealthNarration' and body['format']['properties']['source_ids']['items']['enum']==['H0']
        assert 'authorization' not in request.headers and 'x-ai-service-key' not in request.headers
        assert KEY not in request.content.decode() and TOKEN not in request.content.decode()
        content=json.loads(body['messages'][1]['content'])
        assert 'question' not in content
        assert content['health_sources'][0]['data']['heart_rate_avg']==85
        return httpx.Response(200,json={'done':True,'message':{'content':json.dumps({'text':'SpO₂ được trình bày từ kết quả đã ghi nhận.','source_ids':['H0']})}})
    async def run():
        transport=JsonTransport(transport=httpx.MockTransport(server))
        try:return await OllamaProvider(Settings(service_key=KEY,chat_model='fixture'),transport).describe_health('Summary',sources)
        finally:await transport.close()
    assert asyncio.run(run()).source_ids==['H0']

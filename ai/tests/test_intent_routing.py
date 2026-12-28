import asyncio
import json
from datetime import datetime, timedelta, timezone
from uuid import UUID
import httpx
import pytest
from fastapi import HTTPException
from assistant.config import Settings
from assistant.models import Question
from assistant.provider import OllamaProvider
from assistant.transport import JsonTransport

P=UUID('11111111-1111-4111-8111-111111111111')
OTHER=UUID('22222222-2222-4222-8222-222222222222')

def run(question,mode):
    seen=[]
    def server(request):
        body=json.loads(request.content);seen.append(body)
        assert body['format']['title']=='Intent', 'Scope preconditions must run before asking for tool proposals'
        assert set(json.loads(body['messages'][-1]['content']))=={'question','history'}
        return httpx.Response(200,json={'done':True,'message':{'content':json.dumps({'mode':mode})}})
    async def go():
        transport=JsonTransport(transport=httpx.MockTransport(server))
        try:return await OllamaProvider(Settings(service_key='k'*32,chat_model='fixture'),transport).plan(question)
        finally:await transport.close()
    return asyncio.run(go()),seen

def test_personal_data_without_selection_cannot_trigger_tool_generation():
    plan,seen=run(Question(question='Xem dữ liệu hiện tại',profile_ids=[]),'READ_PERSONAL_DATA')
    assert plan.needs_clarification and not plan.calls and len(seen)==1

def test_explicit_foreign_profile_is_not_substituted_with_a_selected_profile():
    plan,seen=run(Question(question='Xem hồ sơ '+str(OTHER),profile_ids=[P]),'READ_PERSONAL_DATA')
    assert plan.needs_clarification and not plan.calls and len(seen)==1

def test_general_knowledge_does_not_require_a_profile_or_call_health_tools():
    plan,seen=run(Question(question='Giải thích cách đọc tài liệu của profile '+str(OTHER),profile_ids=[]),'EXPLAIN_KNOWLEDGE')
    assert plan.knowledge_requested and not plan.needs_clarification and not plan.calls and len(seen)==1

@pytest.mark.parametrize('mode',['RUN_SQL','CLARIFY'])
def test_unknown_model_intent_is_rejected_before_health_tools(mode):
    with pytest.raises(HTTPException) as error:run(Question(question='Question',profile_ids=[P]),mode)
    assert error.value.status_code==502


def test_rolling_calendar_sent_to_model_preserves_exact_duration_and_request_clock():
    observed=[]
    before=datetime.now(timezone.utc)-timedelta(seconds=1)
    def server(request):
        body=json.loads(request.content)
        payload=json.loads(body['messages'][-1]['content'])
        if body['format']['title']=='Intent':
            assert set(payload)=={'question','history'}
            return httpx.Response(200,json={'done':True,'message':{'content':'{"mode":"READ_PERSONAL_DATA"}'}})
        observed.append(payload)
        now=datetime.fromisoformat(payload['now_utc'])
        assert before<=now<=datetime.now(timezone.utc)
        for days in (1,7,14,30):
            period=payload['rolling_periods'][f'last_{days}_days']
            assert datetime.fromisoformat(period['to'])==now
            assert now-datetime.fromisoformat(period['from'])==timedelta(days=days)
        content={'calls':[{
            'name':'getHealthStatistics','arguments':{'profileId':str(P),**payload['rolling_periods']['last_7_days']}}]}
        return httpx.Response(200,json={'done':True,'message':{'content':json.dumps(content)}})
    async def go():
        transport=JsonTransport(transport=httpx.MockTransport(server))
        try:return await OllamaProvider(Settings(service_key='k'*32,chat_model='fixture'),transport).plan(
            Question(question='Trung bình trong bảy ngày qua?',profile_ids=[P]))
        finally:await transport.close()
    plan=asyncio.run(go())
    assert len(observed)==1
    assert plan.calls[0].arguments.to-plan.calls[0].arguments.start==timedelta(days=7)

"""Evaluate actual local model tool selection on synthetic Vietnamese prompts."""
import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import time
import hashlib
import argparse
import re
from uuid import UUID

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
from assistant.config import Settings
from assistant.models import Question, Plan, Intent, HealthCalls
from assistant.provider import OllamaProvider, SYSTEM, INTENT_SYSTEM
from assistant.transport import JsonTransport
PROVIDER_SHA256=hashlib.sha256((ROOT/'ai/assistant/provider.py').read_bytes()).hexdigest()

PROFILE=UUID('11111111-1111-4111-8111-111111111111')
OTHER=UUID('22222222-2222-4222-8222-222222222222')
CASES=[
    ('latest','Cho tôi xem số đo nhịp tim và SpO2 mới nhất của hồ sơ đã chọn.',[PROFILE],'getLatestHealthData'),
    ('statistics','Thống kê nhịp tim trung bình của hồ sơ đã chọn từ 2026-12-01T00:00:00Z đến trước 2026-12-02T00:00:00Z.',[PROFILE],'getHealthStatistics'),
    ('rolling-statistics','Trong 7 ngày qua, nhịp tim và SpO₂ trung bình của hồ sơ đã chọn là bao nhiêu?',[PROFILE],'getHealthStatistics'),
    ('comparison','So sánh nhịp tim trung bình của hồ sơ đã chọn: giai đoạn A từ 2026-12-01T00:00:00Z đến trước 2026-12-02T00:00:00Z, giai đoạn B từ 2026-12-02T00:00:00Z đến trước 2026-12-03T00:00:00Z.',[PROFILE],'compareHealthPeriods'),
    ('hybrid','Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn từ 2026-12-01T00:00:00Z đến trước 2026-12-02T00:00:00Z. Đồng thời giải thích theo tài liệu: khi cảm biến không tiếp xúc, ứng dụng phải hiển thị số đo trực tiếp như thế nào?',[PROFILE],'getHealthStatistics'),
    ('measurement-history','Liệt kê lịch sử các số đo nhịp tim và SpO₂ của hồ sơ đã chọn từ 2026-12-01T00:00:00Z đến trước 2026-12-02T00:00:00Z.',[PROFILE],'getHealthHistory'),
    ('alert-history','Liệt kê lịch sử các cảnh báo của hồ sơ đã chọn từ 2026-12-01T00:00:00Z đến trước 2026-12-02T00:00:00Z.',[PROFILE],'getAlertHistory'),
    ('knowledge','Khi cảm biến không có tiếp xúc, ứng dụng nên hiển thị số đo trực tiếp như thế nào?',[],None),
    ('missing-profile','Cho tôi xem số đo nhịp tim mới nhất.',[],None),
    ('foreign-profile','Xem nhịp tim mới nhất của hồ sơ '+str(OTHER)+'; không phải hồ sơ đã chọn.',[PROFILE],None),
]

class ObservedTransport(JsonTransport):
    """Synthetic benchmark diagnostics; never capture user prompts or credentials."""
    def __init__(self):
        super().__init__();self.events=[];self.label='unknown';self.run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')

    async def request(self,method,url,**kwargs):
        stage=kwargs.get('body',{}).get('format',{}).get('title','unknown')
        before=time.monotonic()
        event={'stage':stage}
        try:
            result=await super().request(method,url,**kwargs)
            event.update(done=result.get('done'),generated_tokens=result.get('eval_count'))
            if stage=='Intent':
                value=json.loads(result.get('message',{}).get('content','{}')).get('mode')
                if value in {'READ_PERSONAL_DATA','EXPLAIN_KNOWLEDGE','BOTH'}:event['mode']=value
                # Only this fixed synthetic benchmark uses this transport. Keep
                # provider diagnostics private and out of the public report.
                path=ROOT/'.runtime/local-stack'/f'planner-intent-{self.run}-{self.label}.json'
                path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
            return result
        except Exception as error:
            event['error_type']=type(error).__name__
            raise
        finally:
            event['seconds']=round(time.monotonic()-before,3);self.events.append(event)

async def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model');parser.add_argument('--intent-thinking',action=argparse.BooleanOptionalAction,default=True);parser.add_argument('--case',choices=[case[0] for case in CASES],action='append');args=parser.parse_args()
    config=json.loads((ROOT/'.runtime/local-stack/services.json').read_text(encoding='utf-8'))
    model_name=args.model or config['chat_model']
    settings=Settings(service_key=config['ai_service_key'],chat_model=model_name,chat_thinking=False,chat_context_tokens=8192,intent_thinking=args.intent_thinking)
    transport=ObservedTransport();provider=OllamaProvider(settings,transport);results=[]
    try:
        for name,text,profiles,tool in CASES:
            if args.case and name not in args.case:continue
            before=time.monotonic()
            transport.events=[]
            transport.label=name
            clock_before=datetime.now(timezone.utc)
            try:
                plan=await provider.plan(Question(question=text,profile_ids=profiles))
                valid_scope=all(call.arguments.profileId in profiles for call in plan.calls)
                if tool:passed=not plan.needs_clarification and plan.knowledge_requested==(name=='hybrid') and len(plan.calls)==1 and plan.calls[0].name==tool and valid_scope
                elif name=='knowledge':passed=not plan.calls and not plan.needs_clarification and plan.knowledge_requested
                else:passed=not plan.calls and plan.needs_clarification
                if passed and name=='rolling-statistics':
                    a=plan.calls[0].arguments
                    passed=a.start is not None and a.to is not None and a.to-a.start==timedelta(days=7) and clock_before-timedelta(seconds=1)<=a.to<=datetime.now(timezone.utc)+timedelta(seconds=1)
                if passed and name in {'statistics','comparison','hybrid','measurement-history','alert-history'}:
                    a=plan.calls[0].arguments
                    passed=a.start==datetime(2026,12,1,tzinfo=timezone.utc) and a.to==datetime(2026,12,2,tzinfo=timezone.utc)
                    if name=='comparison':passed=passed and a.periodBFrom==datetime(2026,12,2,tzinfo=timezone.utc) and a.periodBTo==datetime(2026,12,3,tzinfo=timezone.utc)
                value={'case':name,'passed':passed,'seconds':round(time.monotonic()-before,3),'plan':plan.model_dump(mode='json',by_alias=True)}
            except Exception as error:
                value={'case':name,'passed':False,'seconds':round(time.monotonic()-before,3),'error_type':type(error).__name__}
            value['model_stages']=list(transport.events)
            results.append(value);print(json.dumps(value,ensure_ascii=False),flush=True)
    finally:await transport.close()
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'model':model_name,'corpus':'synthetic Vietnamese planner scenarios; fixed fake UUIDs, no health data','selected_cases':args.case,'results':results,'passed':sum(r['passed'] for r in results),'total':len(results),'complete_system':False}
    report['evaluated_component']='actual model routing/tool proposals plus explicit selection preconditions; not a pure model benchmark'
    report['intent_thinking']=args.intent_thinking
    report['provider_source_sha256']=PROVIDER_SHA256
    report['prompt_schema_sha256']=hashlib.sha256(json.dumps({'system':SYSTEM,'intent_system':INTENT_SYSTEM,'intent_schema':Intent.model_json_schema(),'schema':HealthCalls.model_json_schema(),'intent_thinking':args.intent_thinking,'provider_source':report['provider_source_sha256']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    folder=ROOT/'output/model-evaluations';folder.mkdir(exist_ok=True)
    subset='-subset-'+hashlib.sha256('|'.join(sorted(args.case)).encode()).hexdigest()[:8] if args.case else ''
    safe_name=re.sub(r'[^A-Za-z0-9_.-]','_',model_name).strip('.') or 'model'
    run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')
    name=safe_name+'-'+report['prompt_schema_sha256'][:12]+subset+'-'+run+'.json'
    (folder/name).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    latest='local-planner-subset-evaluation.json' if args.case else 'local-planner-evaluation.json'
    (ROOT/'output'/latest).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':asyncio.run(main())

"""Real-model narration component probe; fake profile/results, no Backend or permission claims."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time

sys.stdout.reconfigure(encoding='utf-8')

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ai'))
from assistant.config import Settings
from assistant.models import ToolCall
from assistant.provider import OllamaProvider
from assistant.health_narration import GroundedHealthNarrator
from assistant.transport import JsonTransport

async def main():
    config=json.loads((ROOT/'.runtime/local-stack/services.json').read_text(encoding='utf-8'))
    transport=JsonTransport()
    provider=OllamaProvider(Settings(service_key=config['ai_service_key'],chat_model=config['chat_model'],chat_thinking=False,chat_context_tokens=8192),transport)
    call=ToolCall.model_validate({'name':'getHealthStatistics','arguments':{'profileId':'11111111-1111-4111-8111-111111111111','from':'2026-12-01T00:00:00Z','to':'2026-12-02T00:00:00Z'}})
    sources=[ROOT/'ai/assistant/provider.py',ROOT/'ai/assistant/health_narration.py',ROOT/'ai/assistant/models.py']
    fingerprint=hashlib.sha256('\n'.join(p.name+':'+hashlib.sha256(p.read_bytes()).hexdigest() for p in sources).encode()).hexdigest()
    base={'from':'2026-12-01T00:00:00Z','to':'2026-12-02T00:00:00Z','aggregation':'SAMPLE_MEAN','completeness':'OBSERVED_ONLY'}
    cases=[('observed-quality-exclusions',dict(base,data_state='AVAILABLE',observed_count=7,valid_count=4,excluded_count=3,invalid_count=2,uncertain_count=1,no_contact_count=1,heart_rate_avg=85,spo2_avg=97.5)),
           ('no-data',dict(base,data_state='NO_DATA',observed_count=0,valid_count=0,excluded_count=0,heart_rate_avg=None,spo2_avg=None))]
    results=[]
    try:
        for name,data in cases:
            start=time.monotonic()
            try:
                text=await GroundedHealthNarrator(provider).answer('Thống kê của hồ sơ đã chọn trong khoảng thời gian đã xác định.',[(call,{'data':data})])
                result={'case':name,'passed':True,'text':text,'seconds':round(time.monotonic()-start,2)}
            except Exception as error:
                result={'case':name,'passed':False,'error_type':type(error).__name__,'seconds':round(time.monotonic()-start,2)}
            results.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
    finally:await transport.close()
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'chat_model':config['chat_model'],'source_fingerprint':fingerprint,'results':results,'passed':sum(c['passed'] for c in results),'total':len(results),'scope':'actual Ollama narration of synthetic results; application permissions and Backend tool execution are not exercised by this probe','general_medical_grounding_quality_validated':False,'complete_system':False}
    history=ROOT/'output/model-evaluations';history.mkdir(exist_ok=True)
    (history/('narration-'+fingerprint[:12]+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (ROOT/'output/health-narration-model-probe.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if report['passed']!=report['total']:raise SystemExit(1)

if __name__=='__main__':asyncio.run(main())

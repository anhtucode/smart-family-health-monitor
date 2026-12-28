"""Actual local-model inference probe using synthetic technical text only."""
from datetime import datetime, timezone
import http.client
import json
import math
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]

def main():
    config=json.loads((ROOT/'.runtime/local-stack/services.json').read_text(encoding='utf-8'))
    texts=['Khi không có tiếp xúc cảm biến, ứng dụng không hiển thị số đo trực tiếp.',
           'Dữ liệu tổng hợp chỉ dùng kiểm thử, không chứng minh độ chính xác cảm biến.']
    connection=http.client.HTTPConnection('127.0.0.1',8090,timeout=90)
    before=time.monotonic()
    try:
        connection.request('POST','/v1/embed',body=json.dumps({'texts':texts,'model_id':config['embedding_model_id'],'dimensions':768},ensure_ascii=False).encode(),headers={'Content-Type':'application/json','X-AI-Service-Key':config['ai_service_key']})
        response=connection.getresponse();data=json.loads(response.read(2*1024*1024))
        if response.status!=200:raise RuntimeError('Actual embedding inference returned HTTP '+str(response.status)+': '+str(data.get('detail','')))
    finally:connection.close()
    vectors=data['vectors']
    if len(vectors)!=2 or any(len(v)!=768 or not all(math.isfinite(x) for x in v) or sum(x*x for x in v)==0 for v in vectors):raise RuntimeError('Actual embedding output failed dimension/finite/nonzero validation')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'embedding_inference_verified':True,'embedding_model_id':config['embedding_model_id'],'dimensions':768,'text_count':2,'seconds':round(time.monotonic()-before,3),'data':'synthetic technical Vietnamese sentences only','chat_inference_verified':False,'retrieval_workflow_verified':False,'complete_system':False}
    (ROOT/'output/local-model-inference.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as e:print(str(e) if isinstance(e,RuntimeError) else 'Actual local model probe failed; inspect private AI/Ollama logs.',file=sys.stderr);raise SystemExit(1)

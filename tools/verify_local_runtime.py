"""Verify live local services and narrowly scoped actual-model workflow evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import UUID
import local_backend as backend
import local_database as database
import local_ai as ai
import local_ollama as ollama
import local_mqtt as mqtt

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def require(value,message):
    if not value:raise RuntimeError(message)

def main():
    config=json.loads((PRIVATE/'services.json').read_text(encoding='utf-8'))
    require(backend.record() and backend.health(),'Live project Backend HTTPS is not ready')
    db=database.status(database.load())
    require(db.get('running') and db.get('pgvector')=='0.8.6' and db.get('actual_cosine_operator_verified'),'Live pgvector is not verified')
    require(db.get('successful_flyway_versions')==[str(i) for i in range(1,11)],'Full application migrations including V9 are not verified')
    require(not db['application_role_superuser'] and db['listen_addresses']=='127.0.0.1','Unexpected database role/bind settings')
    require(ai.current() and ai.health() and ollama.owned(),'Live project FastAPI/Ollama services are not ready')
    require(ai.matches_running_source(),'Live AI process is not bound to the current source/model configuration')
    tags={entry['name']:entry for entry in ollama.api('/api/tags').get('models',[])}
    models=json.loads((PRIVATE/'models.json').read_text(encoding='utf-8'))['models']
    for model in models:require(tags.get(model['local_alias'],{}).get('digest')==model['manifest_sha256'],'Pinned local model alias changed')
    workflow=json.loads((ROOT/'output/local-ai-workflow-verification.json').read_text(encoding='utf-8'))
    require(workflow.get('actual_backend_fastapi_ollama_pgvector') and workflow.get('checks_passed')==11,'Actual model/vector workflow checks are incomplete')
    require(workflow.get('fixture_cleanup_database_verified'),'Temporary fixture access/session cleanup was not audited')
    require(workflow.get('ai_source_fingerprint')==ai.source_fingerprint(),'RAG workflow belongs to a different AI source')
    require(workflow.get('runner_sha256')==digest(ROOT/'tools/live_ai_check.py'),'RAG workflow runner changed after its check')
    health=json.loads((ROOT/'output/local-ai-health-verification.json').read_text(encoding='utf-8'))
    require(health.get('checks_passed')==10 and health.get('actual_model_questions')==4 and health.get('actual_backend_mqtt_postgresql_ollama_pgvector'),'Nonempty health/statistics/comparison/hybrid model checks are incomplete')
    require(health.get('fixture_database_and_broker_cleanup_verified'),'Health model fixture cleanup was not audited')
    require(health.get('ai_source_fingerprint')==ai.source_fingerprint(),'Health workflow belongs to a different AI source')
    require(health.get('runner_sha256')==digest(ROOT/'tools/live_ai_health_check.py'),'Health workflow runner changed after its check')
    planner=json.loads((ROOT/'output/local-planner-evaluation.json').read_text(encoding='utf-8'))
    require(planner.get('total')==10 and planner.get('passed')==10 and not planner.get('selected_cases'),'Full local planner evaluation is incomplete')
    require(planner.get('provider_source_sha256')==digest(ROOT/'ai/assistant/provider.py'),'Planner provider changed after its evaluation')
    require((ROOT/'tools/evaluate_local_planner.py').stat().st_mtime<=datetime.fromisoformat(planner['generated_at']).timestamp(),'Planner evaluation cases changed after their check')
    selected_tools={call['name'] for result in planner['results'] if result.get('passed') for call in result.get('plan',{}).get('calls',[])}
    require(selected_tools=={'getLatestHealthData','getHealthHistory','getHealthStatistics','compareHealthPeriods','getAlertHistory'},'Actual planner evaluation did not cover all five approved tools')
    require(planner.get('model')==config['chat_model'] and planner.get('intent_thinking')==config['intent_thinking'],'Planner evaluation used a different model/configuration')
    require(workflow['chat_model']==config['chat_model'] and workflow['embedding_model_id']==config['embedding_model_id'],'Live models differ from those used in the actual workflow')
    tested=datetime.fromisoformat(workflow['generated_at']).timestamp()
    application_sources=[p for folder in ('ai/assistant','backend/src/main') for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in {'.py','.java','.yml','.sql'}]
    require(max(p.stat().st_mtime for p in application_sources)<=tested,'Application source changed after the actual workflow check')
    fixture=json.loads((PRIVATE/'last-ai-workflow-response.json').read_text(encoding='utf-8'))
    document=str(UUID(fixture['response']['citations'][0]['document_id']))
    actual=database.sql(database.load(),"SELECT count(*),bool_and(vector_dims(embedding)=768),bool_and(embedding_dimensions=768) FROM document_chunks WHERE document_id='"+document+"'::uuid;",'family_health',app=True).split('|')
    require(len(actual)==3 and int(actual[0])>=1 and actual[1:]==['t','t'],'The actual fixture has no verified typed pgvector rows')
    column=database.sql(database.load(),"SELECT udt_name FROM information_schema.columns WHERE table_schema='public' AND table_name='document_chunks' AND column_name='embedding';",'family_health',app=True)
    require(column=='vector','Production embedding column is not the pgvector type')
    client=json.loads((ROOT/'output/local-client-verification.json').read_text(encoding='utf-8'))
    require(client.get('checks_passed')==10 and client.get('actual_https') and client.get('actual_wss'),'Actual Dart network checks are incomplete')
    require((ROOT/'client/lib/api.dart').stat().st_mtime<=datetime.fromisoformat(client['generated_at']).timestamp(),'NativeHealthApi source changed after its real-network check')
    artifact=json.loads((PRIVATE/'backend-artifact.json').read_text(encoding='utf-8'))
    require(artifact['process']==backend.record() and artifact['ai_enabled'],'Live Backend artifact/configuration not bound to this process')
    require(digest(ROOT/artifact['path'])==artifact['sha256'],'Running Backend artifact bytes changed')
    require(workflow.get('backend_jar_sha256')==artifact['sha256'],'Actual workflow evidence belongs to a different Backend artifact')
    require(health.get('backend_jar_sha256')==artifact['sha256'],'Health workflow belongs to a different Backend artifact')
    require(health.get('chat_model')==config['chat_model'] and health.get('embedding_model_id')==config['embedding_model_id'],'Health workflow used different models')
    pdf=json.loads((ROOT/'output/local-pdf-rag-verification.json').read_text(encoding='utf-8'))
    require(pdf.get('checks_passed')==11 and pdf.get('actual_backend_fastapi_ollama_pgvector_pdf') and pdf.get('citation_pages')==[2],'Actual PDF RAG/page-citation checks are incomplete')
    require(pdf.get('fixture_cleanup_database_verified'),'PDF fixture cleanup was not audited')
    require(pdf.get('ai_source_fingerprint')==ai.source_fingerprint() and pdf.get('backend_jar_sha256')==artifact['sha256'],'PDF evidence belongs to a different application artifact')
    require(pdf.get('runner_sha256')==digest(ROOT/'tools/live_pdf_rag_check.py') and pdf.get('helper_sha256')==digest(ROOT/'tools/live_ai_check.py'),'PDF workflow code changed after its check')
    require(pdf.get('chat_model')==config['chat_model'] and pdf.get('embedding_model_id')==config['embedding_model_id'],'PDF workflow used different models')
    require(pdf.get('source_pdf_sha256')==digest(ROOT/'output/pdf-rag-fixture.pdf') and pdf.get('preview_page_2_sha256')==digest(ROOT/'output/pdf-rag-page-2.png'),'PDF fixture/preview changed after verification')
    iot=None
    if artifact.get('mqtt_enabled'):
        mqtt.verify_binary()
        require(mqtt.current() and mqtt.health(mqtt.settings()),'The project MQTT/TLS broker is not ready')
        iot=json.loads((ROOT/'output/local-iot-workflow-verification.json').read_text(encoding='utf-8'))
        require(iot.get('checks_passed')==10 and iot.get('actual_mosquitto_backend_postgresql_raw_dart_wss'),'Actual Mosquitto workflow checks are incomplete')
        require(iot.get('fixture_database_and_broker_cleanup_verified'),'IoT fixture cleanup was not audited')
        require(iot['backend_jar_sha256']==artifact['sha256'],'IoT evidence belongs to a different Backend artifact')
        spec=json.loads((ROOT/'tools/mosquitto-runtime.json').read_text(encoding='utf-8'))
        require(iot['broker_archive_sha256']==spec['archive']['sha256'],'IoT evidence belongs to a different broker package')
        iot_tested=datetime.fromisoformat(iot['generated_at']).timestamp()
        require(max((ROOT/name).stat().st_mtime for name in ('tools/live_iot_check.py','tools/live_iot_stream_check.dart','tools/local_mqtt.py','client/lib/api.dart'))<=iot_tested,'IoT/Dart workflow source changed after its check')
    report={'generated_at':datetime.now(timezone.utc).isoformat(),'backend_https_up':True,'backend_jar_sha256':artifact['sha256'],'postgresql':db['postgresql'],'pgvector':db['pgvector'],'flyway_versions':db['successful_flyway_versions'],'application_role_superuser':False,'actual_vector_column_and_rows_verified':True,'actual_dart_https_wss_checks_passed':10,'actual_model_workflow_checks_passed':11,'actual_chat_tool_selection_verified':True,'actual_embedding_inference_verified':True,'actual_rag_ingestion_search_citations_withdrawal_verified':True,'fixture_cleanup_database_verified':True,'models':models,'source_fingerprint':hashlib.sha256('\n'.join(str(p.relative_to(ROOT))+':'+digest(p) for p in sorted(application_sources)).encode()).hexdigest(),'corpus':'one synthetic technical TXT document; no real health data','general_medical_grounding_quality_validated':False,'native_flutter_ui_built':False,'real_push_delivery_verified':False,'physical_sensor_verified':False,'internet_deployment_verified':False,'complete_system':False}
    from windows_evidence import verified_windows, workflow_evidence
    built, native = verified_windows(artifact['sha256'])
    report.update(workflow_evidence(artifact['sha256']))
    report.update(native_flutter_ui_built=built,windows_release_first_frame=built,
                  windows_native_qa_forms_https_wss_verified=native,android_apk_verified=False)
    report.update(actual_health_workflow_checks_passed=10,actual_health_model_questions=4,
                  actual_post_tool_model_narration_verified=True,actual_planner_checks_passed=10,
                  actual_planner_tools_verified=sorted(selected_tools),
                  health_fixture_cleanup_database_broker_verified=True,
                  ai_source_fingerprint=ai.source_fingerprint())
    report.update(actual_pdf_rag_workflow_checks_passed=11,actual_pdf_citation_pages_verified=[2],
                  actual_pdf_source_preview_withdrawal_verified=True,pdf_fixture_cleanup_database_verified=True)
    report['corpus']='synthetic technical TXT fixtures and one two-page English PDF; no real health data or medical corpus'
    if iot:
        report.update(mosquitto_tls_up=True,actual_mosquitto_workflow_checks_passed=10,actual_raw_ppg_checksum_and_stop_manifest_verified=True,iot_fixture_cleanup_database_broker_verified=True)
    (ROOT/'output/local-runtime-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'Local HTTPS/WSS, PostgreSQL V1-V10/pgvector and technical RAG verified. Windows release={built}, Windows forms QA={native}. Android, medical quality, Push and hardware remain unverified.')

if __name__=='__main__':main()

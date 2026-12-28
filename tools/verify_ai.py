"""Report only evidence demonstrated by fresh AI tests; never equate fixtures with a real LLM."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
sources = [*list((root/'ai/assistant').rglob('*.py')), *list((root/'ai/tests').rglob('*.py')),
           root/'ai/requirements.txt', root/'ai/requirements.in', root/'scripts/ai.ps1']
latest = max(p.stat().st_mtime_ns for p in sources)
python_report = root/'output/ai-tests.xml'
wire_report = root/'backend/target/surefire-reports/TEST-vn.familyhealth.AiWireIntegrationTest.xml'

def passed(path, newest):
    if not path.exists() or path.stat().st_mtime_ns < newest:
        raise SystemExit(f'Stale or missing evidence: {path.relative_to(root)}')
    doc = ET.parse(path).getroot()
    suites = [doc] if doc.tag == 'testsuite' else list(doc.findall('testsuite'))
    if not suites or any(int(s.attrib.get(k, 0)) for s in suites for k in ['errors','failures','skipped']):
        raise SystemExit('Failing or skipped AI tests')
    return sum(int(s.attrib['tests']) for s in suites)

python_count = passed(python_report, latest)
wire_count = passed(wire_report, max(latest, (root/'backend/src/test/java/vn/familyhealth/AiWireIntegrationTest.java').stat().st_mtime_ns))

def require_cases(path, names):
    actual = {case.attrib['name'].split('[', 1)[0] for case in ET.parse(path).getroot().iter('testcase')}
    missing = set(names) - actual
    if missing:
        raise SystemExit('Missing required evidence: ' + ', '.join(sorted(missing)))

require_cases(python_report, [
    'test_rag_uses_retrieved_ids_preserves_source_page_and_rechecks_before_returning',
    'test_hybrid_keeps_actual_health_values_out_of_model_synthesis',
    'test_explicit_document_question_survives_health_only_plan',
    'test_statistics_without_document_topic_does_not_trigger_extra_retrieval',
    'test_explicit_document_question_with_no_source_preserves_statistics_and_reports_gap',
    'test_model_cannot_fabricate_citation_and_withdrawal_discards_knowledge_section',
    'test_real_embedding_adapter_uses_pinned_identity_no_truncation_and_no_user_bearer',
    'test_denied_knowledge_requests_do_not_turn_into_an_answer',
    'test_revocation_after_read_prevents_sending_the_results_to_the_narration_model',
    'test_revocation_during_narration_prevents_returning_the_numeric_answer',
    'test_actual_ollama_health_narration_protocol_receives_results_without_bearer_or_service_key',
    'test_rolling_calendar_sent_to_model_preserves_exact_duration_and_request_clock',
])
require_cases(wire_report, [
    'realServicesReturnBackendStatisticsAndPersistOwnedMessages',
    'maliciousPlanCannotEscapeSelectedProfileOverTheRealNetwork',
    'revokeWhileModelIsPlanningPreventsToolAnswerAndRedactsQuestion',
    'realFastApiEmbeddingProtocolChecksModelIdentityDimensionsAndBatchCount',
])
report = {
    'generated_at': datetime.now(timezone.utc).isoformat(),
    'python_tests_passed': python_count,
    'java_fastapi_wire_tests_passed': wire_count,
    'source_fingerprint': hashlib.sha256('\n'.join(f'{p.relative_to(root).as_posix()} {hashlib.sha256(p.read_bytes()).hexdigest()}' for p in sorted(sources)).encode()).hexdigest(),
    'actual_fastapi_backend_postgresql_network': True,
    'ollama_in_wire_tests': 'HTTP protocol fixture, not a real model',
    'actual_llm_model_verified': False,
    'pgvector_migration_verified': False,
    'rag_ingestion_retrieval_citations_verified': False,
    'rag_embedding_retrieval_citation_contracts_tested': True,
    'actual_vector_indexing_search_verified': False,
    'chat_native_ui_verified': False,
    'persistent_ai_runtime_running_at_verification': False,
    'actual_nonempty_health_and_hybrid_workflow_verified': False,
    'post_tool_model_narration_contracts_tested': True,
    'actual_pdf_rag_and_page_citations_verified': False,
    'complete_system': False,
}

live_path=root/'output/local-runtime-verification.json'
if live_path.is_file():
    live=json.loads(live_path.read_text(encoding='utf-8'))
    main_sources=[p for p in (root/'ai/assistant').rglob('*.py')]
    if live_path.stat().st_mtime_ns>=max(p.stat().st_mtime_ns for p in main_sources) and live.get('actual_model_workflow_checks_passed')==11 and live.get('fixture_cleanup_database_verified'):
        report.update(actual_llm_model_verified=True,pgvector_migration_verified=True,
                      rag_ingestion_retrieval_citations_verified=True,actual_vector_indexing_search_verified=True)
        report['actual_model_evidence']='output/local-runtime-verification.json; synthetic technical TXT/Health workflows and a separate PDF workflow when flagged; not a medical evaluation'
        report['general_medical_grounding_quality_validated']=False
        from windows_evidence import workflow_evidence
        jar = root/'backend/target/backend-0.1.0-SNAPSHOT.jar'
        if jar.is_file() and live.get('windows_native_assistant_verified') is True:
            jar_hash = hashlib.sha256(jar.read_bytes()).hexdigest()
            if jar_hash == live.get('backend_jar_sha256') and workflow_evidence(jar_hash)['windows_native_assistant_verified']:
                report['chat_native_ui_verified']=True
                report['native_ui_scope']='Windows x64 separate AOT test only, injected login, technical PDF and synthetic MQTT'
                report['windows_chat_evidence']='output/windows-assistant-verification.json'
        if live.get('actual_pdf_rag_workflow_checks_passed')==11 and live.get('pdf_fixture_cleanup_database_verified'):
            report['actual_pdf_rag_and_page_citations_verified']=True
            report['actual_pdf_source_preview_withdrawal_verified']=live.get('actual_pdf_source_preview_withdrawal_verified') is True
        if live.get('actual_health_workflow_checks_passed')==10 and live.get('actual_health_model_questions')==4 and live.get('health_fixture_cleanup_database_broker_verified'):
            report['actual_nonempty_health_and_hybrid_workflow_verified']=True
            report['actual_post_tool_model_narration_verified']=live.get('actual_post_tool_model_narration_verified') is True
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(live['generated_at'])).total_seconds()
        if 0<=age<=300 and live.get('backend_https_up'):
            report['persistent_ai_runtime_running_at_verification']=True
            report['runtime_verified_at']=live['generated_at']
target = root/'output/ai-verification.json'
target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(f'{python_count} Python and {wire_count} Java/FastAPI wire tests passed. Actual-model evidence is reported separately; general medical quality remains unverified.')

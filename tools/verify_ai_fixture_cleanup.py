"""Audit only the exact synthetic document/accounts referenced by the last local AI check."""
from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import UUID
import local_database

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.runtime/local-stack'

def main():
    fixture=json.loads((PRIVATE/'last-ai-workflow-response.json').read_text(encoding='utf-8'))
    report=json.loads((ROOT/'output/local-ai-workflow-verification.json').read_text(encoding='utf-8'))
    document_ids={str(UUID(c['document_id'])) for c in fixture['response']['citations']}
    if len(document_ids)!=1:raise RuntimeError('Expected one synthetic document from the workflow check')
    document=next(iter(document_ids));message=str(UUID(fixture['response']['message_id']));config=local_database.load()
    if report.get('fixture_document_id')!=document or report.get('fixture_assistant_message_id')!=message:
        raise RuntimeError('Public workflow evidence does not match the exact private fixture')
    if not report.get('cleanup_commands_succeeded'):raise RuntimeError('Workflow cleanup commands did not all succeed')
    # UUID parsing and literal fixture labels bound these metadata-only queries
    # to the test's own records, never arbitrary user profiles or health content.
    result=local_database.sql(config,"SELECT d.effective,u.knowledge_admin,(SELECT count(*) FROM auth_sessions s WHERE s.user_id=u.user_id AND s.revoked_at IS NULL AND s.expires_at>now()) FROM knowledge_documents d JOIN user_accounts u ON u.user_id=d.uploaded_by WHERE d.document_id='"+document+"'::uuid AND d.publisher='Smart Family Health — synthetic test fixture' AND u.email LIKE 'local-ai-%@example.test';",'family_health',app=True)
    if result!='f|f|0':raise RuntimeError('Synthetic document/admin/session cleanup is incomplete')
    reader=local_database.sql(config,"SELECT (SELECT count(*) FROM auth_sessions s WHERE s.revoked_at IS NULL AND s.expires_at>now() AND s.user_id=c.user_id) FROM ai_messages m JOIN ai_conversations c ON c.conversation_id=m.conversation_id JOIN user_accounts u ON u.user_id=c.user_id WHERE m.message_id='"+message+"'::uuid AND u.email LIKE 'local-ai-%@example.test';",'family_health',app=True)
    if reader!='0':raise RuntimeError('Synthetic reader could not be identified or its session remained active')
    report['fixture_cleanup_database_verified']=True
    report['fixture_cleanup_verified_at']=datetime.now(timezone.utc).isoformat()
    (ROOT/'output/local-ai-workflow-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Verified in PostgreSQL: synthetic document withdrawn, temporary admin revoked, synthetic owner/reader sessions logged out.')

if __name__=='__main__':main()

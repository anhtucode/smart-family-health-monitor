-- Domain metadata is independent of the vector extension. V9 adds the production vector column.
CREATE TABLE ai_conversations (
    conversation_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    title VARCHAR(200) NOT NULL,
    archived BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE ai_messages (
    message_id UUID PRIMARY KEY,
    conversation_id UUID NOT NULL REFERENCES ai_conversations(conversation_id),
    role VARCHAR(16) NOT NULL CHECK(role IN ('USER','ASSISTANT','TOOL')),
    content TEXT NOT NULL,
    referenced_profile_ids JSONB NOT NULL DEFAULT '[]',
    status VARCHAR(32) NOT NULL DEFAULT 'COMPLETED',
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX messages_by_conversation ON ai_messages(conversation_id,created_at,message_id);
CREATE TABLE knowledge_documents (
    document_id UUID PRIMARY KEY,
    uploaded_by UUID NOT NULL REFERENCES user_accounts(user_id),
    approved_by UUID REFERENCES user_accounts(user_id),
    title VARCHAR(300) NOT NULL,
    source_url TEXT,
    publisher VARCHAR(300),
    version VARCHAR(80) NOT NULL,
    storage_ref TEXT NOT NULL,
    approval_state VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK(approval_state IN ('PENDING','APPROVED','REJECTED','REVOKED')),
    index_state VARCHAR(16) NOT NULL DEFAULT 'NOT_INDEXED' CHECK(index_state IN ('NOT_INDEXED','INDEXING','INDEXED','FAILED')),
    effective BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK(NOT effective OR (approval_state='APPROVED' AND index_state='INDEXED' AND approved_by IS NOT NULL))
);
CREATE TABLE document_chunks (
    chunk_id UUID PRIMARY KEY,
    document_id UUID NOT NULL REFERENCES knowledge_documents(document_id),
    chunk_index INTEGER NOT NULL CHECK(chunk_index >= 0),
    content TEXT NOT NULL CHECK(length(content) > 0),
    source_page INTEGER CHECK(source_page > 0),
    embedding_model VARCHAR(200) NOT NULL,
    embedding_dimensions INTEGER NOT NULL CHECK(embedding_dimensions > 0),
    UNIQUE(document_id,chunk_index)
);
CREATE TABLE message_sources (
    source_id UUID PRIMARY KEY,
    message_id UUID NOT NULL REFERENCES ai_messages(message_id),
    chunk_id UUID NOT NULL REFERENCES document_chunks(chunk_id),
    UNIQUE(message_id,chunk_id)
);
-- audit_logs is created in V1 because all modules write audit events.

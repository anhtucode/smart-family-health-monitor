CREATE EXTENSION IF NOT EXISTS vector;
ALTER TABLE document_chunks ADD COLUMN embedding vector NOT NULL;
ALTER TABLE document_chunks ADD CONSTRAINT chunk_vector_dimensions CHECK(vector_dims(embedding)=embedding_dimensions);

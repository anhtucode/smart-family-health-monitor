ALTER TABLE ppg_recordings ADD COLUMN last_chunk_sequence BIGINT CHECK(last_chunk_sequence>=0);
ALTER TABLE ppg_recordings ADD COLUMN expected_sample_count BIGINT CHECK(expected_sample_count>0);
ALTER TABLE ppg_chunks ADD COLUMN payload_hash VARCHAR(64);
-- Missing chunks have unknown offsets/times, never invented sample locations.
ALTER TABLE ppg_chunks ALTER COLUMN start_sample_offset DROP NOT NULL;
ALTER TABLE ppg_chunks ALTER COLUMN measured_start_at DROP NOT NULL;
ALTER TABLE ppg_chunks ADD CONSTRAINT stored_chunk_has_coordinates CHECK(storage_state<>'STORED' OR (start_sample_offset IS NOT NULL AND measured_start_at IS NOT NULL));

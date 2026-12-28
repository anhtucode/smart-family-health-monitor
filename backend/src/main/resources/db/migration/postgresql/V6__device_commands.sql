-- A proposed session UUID is sent to the device before an ACTIVE session exists.
ALTER TABLE monitoring_commands ADD COLUMN requested_session_id UUID;
ALTER TABLE monitoring_commands ADD COLUMN expires_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE monitoring_commands ADD COLUMN last_published_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE monitoring_commands ADD COLUMN failure_reason VARCHAR(80);
UPDATE monitoring_commands SET expires_at=requested_at + INTERVAL '15 seconds';
ALTER TABLE monitoring_commands ALTER COLUMN expires_at SET NOT NULL;
ALTER TABLE devices ADD COLUMN last_status_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE devices ADD COLUMN connection_id UUID;
ALTER TABLE health_measurements ADD COLUMN payload_hash VARCHAR(64);
ALTER TABLE health_measurements ADD CONSTRAINT finite_positive_hr CHECK(heart_rate IS NULL OR (heart_rate > 0 AND heart_rate < 'Infinity'::float8));
ALTER TABLE monitoring_sessions ADD CONSTRAINT session_end_matches_state CHECK((state='ACTIVE' AND ended_at IS NULL) OR (state<>'ACTIVE' AND ended_at IS NOT NULL));
CREATE INDEX pending_command_expiry ON monitoring_commands(expires_at) WHERE state='PENDING';

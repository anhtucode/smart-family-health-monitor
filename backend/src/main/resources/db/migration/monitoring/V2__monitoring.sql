CREATE TABLE devices (
    device_id UUID PRIMARY KEY,
    serial_number VARCHAR(120) NOT NULL UNIQUE,
    credential_hash VARCHAR(64) NOT NULL,
    claimed_by UUID REFERENCES user_accounts(user_id),
    connection_state VARCHAR(16) NOT NULL DEFAULT 'OFFLINE' CHECK (connection_state IN ('ONLINE','OFFLINE')),
    firmware_version VARCHAR(80),
    last_connected_at TIMESTAMP WITH TIME ZONE,
    last_seen_at TIMESTAMP WITH TIME ZONE
);
CREATE TABLE device_enrollment_tokens (
    token_id UUID PRIMARY KEY,
    device_id UUID NOT NULL REFERENCES devices(device_id),
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    claimed_at TIMESTAMP WITH TIME ZONE
);
CREATE TABLE device_assignments (
    assignment_id UUID PRIMARY KEY,
    device_id UUID NOT NULL REFERENCES devices(device_id),
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    assigned_at TIMESTAMP WITH TIME ZONE NOT NULL,
    ended_at TIMESTAMP WITH TIME ZONE,
    CHECK(ended_at IS NULL OR ended_at >= assigned_at)
);
CREATE UNIQUE INDEX one_active_assignment_per_device ON device_assignments(device_id) WHERE ended_at IS NULL;
CREATE UNIQUE INDEX one_active_assignment_per_profile ON device_assignments(profile_id) WHERE ended_at IS NULL;
CREATE TABLE monitoring_sessions (
    session_id UUID PRIMARY KEY,
    assignment_id UUID NOT NULL REFERENCES device_assignments(assignment_id),
    state VARCHAR(16) NOT NULL CHECK(state IN ('ACTIVE','COMPLETED','INTERRUPTED')),
    started_at TIMESTAMP WITH TIME ZONE NOT NULL,
    ended_at TIMESTAMP WITH TIME ZONE,
    CHECK(ended_at IS NULL OR ended_at >= started_at)
);
CREATE UNIQUE INDEX one_active_session ON monitoring_sessions(assignment_id) WHERE state='ACTIVE';
CREATE TABLE health_measurements (
    measurement_id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES monitoring_sessions(session_id),
    device_id UUID NOT NULL REFERENCES devices(device_id),
    message_id VARCHAR(120) NOT NULL,
    sequence_no BIGINT NOT NULL CHECK(sequence_no >= 0),
    measured_at TIMESTAMP WITH TIME ZONE NOT NULL,
    received_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    heart_rate DOUBLE PRECISION,
    spo2 DOUBLE PRECISION CHECK(spo2 IS NULL OR (spo2 >= 0 AND spo2 <= 100)),
    quality VARCHAR(16) NOT NULL CHECK(quality IN ('VALID','INVALID','UNCERTAIN')),
    contact_detected BOOLEAN NOT NULL,
    CHECK(quality <> 'VALID' OR (contact_detected AND heart_rate IS NOT NULL AND spo2 IS NOT NULL)),
    UNIQUE(device_id,session_id,sequence_no)
);
CREATE INDEX measurements_by_session_time ON health_measurements(session_id,measured_at);
CREATE TABLE ppg_recordings (
    recording_id UUID PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES monitoring_sessions(session_id),
    sample_rate_hz DOUBLE PRECISION NOT NULL CHECK(sample_rate_hz > 0),
    start_time TIMESTAMP WITH TIME ZONE NOT NULL,
    total_sample_count BIGINT NOT NULL DEFAULT 0 CHECK(total_sample_count >= 0)
);
CREATE TABLE ppg_chunks (
    chunk_id UUID PRIMARY KEY,
    recording_id UUID NOT NULL REFERENCES ppg_recordings(recording_id),
    chunk_sequence BIGINT NOT NULL CHECK(chunk_sequence >= 0),
    start_sample_offset BIGINT NOT NULL CHECK(start_sample_offset >= 0),
    sample_count INTEGER NOT NULL CHECK(sample_count >= 0),
    measured_start_at TIMESTAMP WITH TIME ZONE NOT NULL,
    checksum VARCHAR(64),
    storage_ref TEXT,
    storage_state VARCHAR(16) NOT NULL CHECK(storage_state IN ('PENDING','STORED','FAILED','MISSING')),
    CHECK(storage_state <> 'STORED' OR (storage_ref IS NOT NULL AND checksum IS NOT NULL AND sample_count > 0)),
    UNIQUE(recording_id,chunk_sequence)
);
-- Pending command is distinct from MonitoringSession lifecycle.
CREATE TABLE monitoring_commands (
    command_id UUID PRIMARY KEY,
    assignment_id UUID NOT NULL REFERENCES device_assignments(assignment_id),
    command_type VARCHAR(8) NOT NULL CHECK(command_type IN ('START','STOP')),
    state VARCHAR(16) NOT NULL CHECK(state IN ('PENDING','ACKNOWLEDGED','FAILED','TIMED_OUT')),
    requested_by UUID NOT NULL REFERENCES user_accounts(user_id),
    session_id UUID REFERENCES monitoring_sessions(session_id),
    requested_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    acknowledged_at TIMESTAMP WITH TIME ZONE
);
CREATE UNIQUE INDEX one_pending_command ON monitoring_commands(assignment_id) WHERE state='PENDING';

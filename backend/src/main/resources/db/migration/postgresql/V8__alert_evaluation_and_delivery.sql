ALTER TABLE alert_rules ADD COLUMN effective_from TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP;
ALTER TABLE alert_rules ADD COLUMN breach_started_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE alert_rules ADD COLUMN breach_side VARCHAR(8) CHECK(breach_side IN ('LOW','HIGH'));
ALTER TABLE alert_rules ADD COLUMN last_evaluated_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE alert_rules ADD COLUMN last_sequence_no BIGINT;
ALTER TABLE alert_rules ADD COLUMN last_session_id UUID REFERENCES monitoring_sessions(session_id);
ALTER TABLE alert_rules ADD CONSTRAINT finite_alert_min CHECK(min_value IS NULL OR (min_value>'-Infinity'::float8 AND min_value<'Infinity'::float8));
ALTER TABLE alert_rules ADD CONSTRAINT finite_alert_max CHECK(max_value IS NULL OR (max_value>'-Infinity'::float8 AND max_value<'Infinity'::float8));
ALTER TABLE alert_events ADD COLUMN session_id UUID REFERENCES monitoring_sessions(session_id);
ALTER TABLE alert_events ADD COLUMN last_observed_at TIMESTAMP WITH TIME ZONE;
ALTER TABLE alert_events ADD COLUMN clear_reason VARCHAR(40);
CREATE INDEX alerts_by_profile_time ON alert_events(profile_id,triggered_at,alert_id);
ALTER TABLE notifications DROP CONSTRAINT notifications_delivery_state_check;
ALTER TABLE notifications ADD CONSTRAINT notifications_delivery_state_check CHECK(delivery_state IN ('PENDING','SENT','FAILED','NO_ENDPOINT','UNCONFIGURED','CANCELLED'));
ALTER TABLE push_endpoints ADD COLUMN endpoint_hash VARCHAR(64);
ALTER TABLE push_endpoints ADD COLUMN auth_session_id UUID REFERENCES auth_sessions(session_id);
CREATE UNIQUE INDEX push_token_identity ON push_endpoints(platform,endpoint_hash) WHERE endpoint_hash IS NOT NULL;
-- Technical outbox: separate delivery state per installation, independent of in-app read/ack.
CREATE TABLE push_deliveries (
    delivery_id UUID PRIMARY KEY,
    notification_id UUID NOT NULL REFERENCES notifications(notification_id),
    endpoint_id UUID NOT NULL REFERENCES push_endpoints(endpoint_id),
    state VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK(state IN ('PENDING','SENT','FAILED','CANCELLED','UNCONFIGURED')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count>=0),
    next_attempt_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_attempt_at TIMESTAMP WITH TIME ZONE,
    error_code VARCHAR(80),
    provider_message_id TEXT,
    UNIQUE(notification_id,endpoint_id)
);
CREATE INDEX due_push_deliveries ON push_deliveries(next_attempt_at) WHERE state='PENDING';

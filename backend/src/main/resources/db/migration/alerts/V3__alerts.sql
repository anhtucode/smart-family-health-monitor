CREATE TABLE alert_rules (
    rule_id UUID PRIMARY KEY,
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    metric VARCHAR(16) NOT NULL CHECK(metric IN ('HEART_RATE','SPO2')),
    min_value DOUBLE PRECISION,
    max_value DOUBLE PRECISION,
    duration_seconds INTEGER NOT NULL CHECK(duration_seconds >= 0),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
    CHECK(min_value IS NOT NULL OR max_value IS NOT NULL),
    CHECK(min_value IS NULL OR max_value IS NULL OR min_value < max_value)
);
CREATE TABLE alert_events (
    alert_id UUID PRIMARY KEY,
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    rule_id UUID REFERENCES alert_rules(rule_id),
    event_type VARCHAR(24) NOT NULL CHECK(event_type IN ('PHYSIOLOGICAL','OFFLINE','NO_CONTACT')),
    lifecycle_state VARCHAR(16) NOT NULL CHECK(lifecycle_state IN ('ACTIVE','CLEARED')),
    triggered_at TIMESTAMP WITH TIME ZONE NOT NULL,
    cleared_at TIMESTAMP WITH TIME ZONE,
    last_measurement_id UUID REFERENCES health_measurements(measurement_id),
    rule_snapshot JSONB,
    CHECK(lifecycle_state <> 'CLEARED' OR cleared_at IS NOT NULL)
);
CREATE UNIQUE INDEX one_active_rule_event ON alert_events(rule_id) WHERE lifecycle_state='ACTIVE' AND rule_id IS NOT NULL;
CREATE UNIQUE INDEX one_active_device_status_event ON alert_events(profile_id,event_type) WHERE lifecycle_state='ACTIVE' AND rule_id IS NULL;
CREATE TABLE notifications (
    notification_id UUID PRIMARY KEY,
    alert_id UUID NOT NULL REFERENCES alert_events(alert_id),
    recipient_user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at TIMESTAMP WITH TIME ZONE,
    acknowledged_at TIMESTAMP WITH TIME ZONE,
    delivery_state VARCHAR(16) NOT NULL DEFAULT 'PENDING' CHECK(delivery_state IN ('PENDING','SENT','FAILED','NO_ENDPOINT')),
    UNIQUE(alert_id,recipient_user_id)
);
CREATE INDEX notifications_by_recipient ON notifications(recipient_user_id,created_at);
CREATE TABLE push_endpoints (
    endpoint_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    endpoint_or_token TEXT NOT NULL,
    platform VARCHAR(16) NOT NULL CHECK(platform IN ('ANDROID','WINDOWS')),
    active BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id,platform,endpoint_or_token)
);

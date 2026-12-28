-- A message cannot point at a session belonging to a different device.
-- Application ingestion also checks measured_at against the effective assignment interval.
CREATE FUNCTION validate_measurement_device() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM monitoring_sessions s JOIN device_assignments a ON a.assignment_id=s.assignment_id
        WHERE s.session_id=NEW.session_id AND a.device_id=NEW.device_id
          AND NEW.measured_at >= a.assigned_at
          AND (a.ended_at IS NULL OR NEW.measured_at <= a.ended_at)
          AND NEW.measured_at >= s.started_at
          AND (s.ended_at IS NULL OR NEW.measured_at <= s.ended_at)
    ) THEN
        RAISE EXCEPTION 'Measurement does not match effective session/assignment' USING ERRCODE='23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER measurement_device_context BEFORE INSERT OR UPDATE ON health_measurements
FOR EACH ROW EXECUTE FUNCTION validate_measurement_device();

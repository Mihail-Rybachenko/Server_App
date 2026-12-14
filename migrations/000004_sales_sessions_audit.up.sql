BEGIN;
CREATE INDEX venues_page ON venues (created_at DESC, id DESC);
CREATE INDEX events_page ON events (created_at DESC, id DESC);
CREATE INDEX organizer_page ON events (organizer_id, created_at DESC, id DESC);
CREATE INDEX published_page ON events (created_at DESC, id DESC) WHERE status='published';
CREATE INDEX tickets_page ON tickets (user_id, created_at DESC, id DESC);

CREATE TABLE sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    digest BYTEA NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL DEFAULT now() + interval '7 days'
);
CREATE INDEX sessions_user ON sessions(user_id);
CREATE INDEX sessions_expiry ON sessions(expires_at);

CREATE TABLE admin_audit (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    actor_id UUID NOT NULL,
    request_id UUID NOT NULL,
    action TEXT NOT NULL,
    resource TEXT NOT NULL,
    resource_id UUID NOT NULL,
    before_data JSONB,
    after_data JSONB
);
CREATE FUNCTION audit_changes() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    actor UUID := NULLIF(current_setting('app.admin', true), '')::uuid;
BEGIN
    IF actor IS NOT NULL THEN
        INSERT INTO admin_audit(actor_id, request_id, action, resource, resource_id, before_data, after_data)
        VALUES (actor, current_setting('app.request')::uuid, TG_OP, TG_TABLE_NAME,
                COALESCE(NEW.id, OLD.id), to_jsonb(OLD), to_jsonb(NEW));
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER audit_venues AFTER INSERT OR UPDATE OR DELETE ON venues
    FOR EACH ROW EXECUTE FUNCTION audit_changes();
CREATE TRIGGER audit_events AFTER INSERT OR UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION audit_changes();
CREATE TRIGGER audit_seats AFTER INSERT OR UPDATE OR DELETE ON seats
    FOR EACH ROW EXECUTE FUNCTION audit_changes();
CREATE TRIGGER audit_tickets AFTER INSERT OR UPDATE OR DELETE ON tickets
    FOR EACH ROW EXECUTE FUNCTION audit_changes();

CREATE FUNCTION cancel_tickets() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE tickets SET status='cancelled' WHERE event_id=NEW.id AND status <> 'cancelled';
    RETURN NULL;
END $$;
CREATE TRIGGER cancel_event_tickets AFTER UPDATE OF status ON events
    FOR EACH ROW WHEN (NEW.status='cancelled') EXECUTE FUNCTION cancel_tickets();
COMMIT;

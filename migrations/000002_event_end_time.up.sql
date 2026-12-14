ALTER TABLE events ADD COLUMN ends_at TIMESTAMPTZ;
ALTER TABLE events ADD CONSTRAINT ck_events_period
    CHECK (ends_at IS NULL OR ends_at > starts_at);

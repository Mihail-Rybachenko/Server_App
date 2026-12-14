-- Refuse a lossy rollback: administrator accounts must be handled explicitly.
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE role = 'admin') THEN
        RAISE EXCEPTION 'Cannot remove admin role while administrator accounts exist';
    END IF;
END $$;
DROP INDEX uq_users_email_lower;
ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('user', 'organizer'));

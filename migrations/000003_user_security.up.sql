ALTER TABLE users DROP CONSTRAINT users_role_check;
ALTER TABLE users ADD CONSTRAINT users_role_check
    CHECK (role IN ('user', 'organizer', 'admin'));
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));

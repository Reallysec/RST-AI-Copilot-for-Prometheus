-- Accounts. user_db.py also runs this CREATE on its write path to self-heal a
-- dropped table; keep the two shapes identical.
CREATE TABLE IF NOT EXISTS rst_users (
    username      TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL,
    disabled      BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Roles were admin/analyst/viewer upstream; this product uses admin/operator/viewer.
UPDATE rst_users SET role = 'operator', updated_at = now() WHERE role = 'analyst';

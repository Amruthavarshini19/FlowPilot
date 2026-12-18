-- Runs once, the first time the postgres volume is created.
-- The main database comes from POSTGRES_DB; this adds a separate one for tests.
CREATE DATABASE flowpilot_test OWNER flowpilot;

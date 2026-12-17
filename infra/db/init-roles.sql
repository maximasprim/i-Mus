-- Runs once, when the dev database volume is first created (docker-entrypoint-initdb.d), as the postgres superuser.
-- The app connects as "app", which is NOT a superuser and does NOT bypass row-level security, so local runs enforce the same
-- tenant isolation as production. (A superuser, which is what POSTGRES_USER makes, skips RLS and would hide isolation bugs.)
CREATE ROLE app LOGIN PASSWORD 'app' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE DATABASE commerce OWNER app;

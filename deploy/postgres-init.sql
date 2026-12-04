\getenv migrator_password BLAZEAUDIT_MIGRATOR_PASSWORD
\getenv runtime_password BLAZEAUDIT_RUNTIME_PASSWORD

SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET password_encryption = 'scram-sha-256';

SELECT format('CREATE ROLE blazeaudit_migrator LOGIN PASSWORD %L', :'migrator_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_migrator')
\gexec

SELECT format('CREATE ROLE blazeaudit_runtime LOGIN PASSWORD %L', :'runtime_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_runtime')
\gexec

SELECT 'CREATE ROLE blazeaudit_reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'blazeaudit_reader')
\gexec

SELECT 'CREATE DATABASE blazeaudit_db OWNER blazeaudit_migrator'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'blazeaudit_db')
\gexec

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_database
        WHERE datname = 'blazeaudit_db' AND pg_get_userbyid(datdba) = 'blazeaudit_migrator'
    ) THEN
        RAISE EXCEPTION 'blazeaudit_db has an unexpected owner';
    END IF;
END
$$;

REVOKE CONNECT, TEMPORARY ON DATABASE blazeaudit_db FROM PUBLIC;
GRANT CONNECT ON DATABASE blazeaudit_db TO blazeaudit_migrator, blazeaudit_runtime, blazeaudit_reader;

\connect blazeaudit_db
SELECT 'GRANT USAGE ON SCHEMA blazeaudit_read TO blazeaudit_reader'
WHERE to_regnamespace('blazeaudit_read') IS NOT NULL
\gexec
SELECT 'GRANT SELECT ON ALL TABLES IN SCHEMA blazeaudit_read TO blazeaudit_reader'
WHERE to_regnamespace('blazeaudit_read') IS NOT NULL
\gexec

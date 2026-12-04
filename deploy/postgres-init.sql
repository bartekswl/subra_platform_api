\getenv migrator_password BLAZEAUDIT_MIGRATOR_PASSWORD
\getenv runtime_password BLAZEAUDIT_RUNTIME_PASSWORD

CREATE ROLE blazeaudit_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE blazeaudit_runtime LOGIN PASSWORD :'runtime_password';
ALTER DATABASE blazeaudit_db OWNER TO blazeaudit_migrator;
REVOKE CONNECT ON DATABASE postgres, template1, blazeaudit_db FROM PUBLIC;
GRANT CONNECT ON DATABASE blazeaudit_db TO blazeaudit_migrator, blazeaudit_runtime;

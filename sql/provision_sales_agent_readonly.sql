\set ON_ERROR_STOP on

\if :{?target_db}
\else
\echo "Set the psql variable target_db to the intended database name."
DO $$ BEGIN
    RAISE EXCEPTION 'The psql variable target_db is required';
END $$;
\endif

SELECT (:'target_db' <> '') AS target_db_is_nonempty
\gset
\if :target_db_is_nonempty
\else
\echo "The psql variable target_db must not be empty."
DO $$ BEGIN
    RAISE EXCEPTION 'The psql variable target_db must not be empty';
END $$;
\endif

SELECT (current_database() = :'target_db') AS target_db_matches
\gset
\if :target_db_matches
\else
\echo "Connected database does not match target_db; no changes made."
DO $$ BEGIN
    RAISE EXCEPTION
        'Connected database does not match target_db; no changes made';
END $$;
\endif

BEGIN;

SELECT pg_advisory_xact_lock(hashtext('ecommerce_sales_reader:provision'));

DO $$
DECLARE
    reader_oid oid;
    has_privileged_attributes boolean;
BEGIN
    SELECT oid
    INTO reader_oid
    FROM pg_roles
    WHERE rolname = 'ecommerce_sales_reader';

    IF reader_oid IS NOT NULL THEN
        SELECT rolsuper
            OR rolcreatedb
            OR rolcreaterole
            OR rolreplication
            OR rolbypassrls
        INTO has_privileged_attributes
        FROM pg_roles
        WHERE oid = reader_oid;

        IF has_privileged_attributes THEN
            RAISE EXCEPTION
                'Refusing to alter privileged role ecommerce_sales_reader; audit it first';
        END IF;

        IF EXISTS (
            SELECT 1
            FROM pg_auth_members
            WHERE member = reader_oid
               OR roleid = reader_oid
        ) THEN
            RAISE EXCEPTION
                'Refusing ecommerce_sales_reader with existing role memberships';
        END IF;

        IF EXISTS (
            SELECT 1
            FROM pg_database
            WHERE datname = current_database()
              AND datdba = reader_oid
        ) OR EXISTS (
            SELECT 1
            FROM pg_shdepend
            WHERE refclassid = 'pg_authid'::regclass
              AND refobjid = reader_oid
              AND deptype = 'o'
              AND dbid = (
                  SELECT oid
                  FROM pg_database
                  WHERE datname = current_database()
              )
        ) THEN
            RAISE EXCEPTION
                'Refusing ecommerce_sales_reader that owns objects in the target database';
        END IF;
    ELSE
        CREATE ROLE ecommerce_sales_reader
            LOGIN
            NOSUPERUSER
            NOCREATEDB
            NOCREATEROLE
            NOINHERIT
            NOREPLICATION
            NOBYPASSRLS;
    END IF;
END
$$;

ALTER ROLE ecommerce_sales_reader
    LOGIN
    NOSUPERUSER
    NOCREATEDB
    NOCREATEROLE
    NOINHERIT
    NOREPLICATION
    NOBYPASSRLS;

REVOKE ALL PRIVILEGES ON DATABASE :"target_db"
    FROM ecommerce_sales_reader;
GRANT CONNECT ON DATABASE :"target_db"
    TO ecommerce_sales_reader;

REVOKE ALL PRIVILEGES ON SCHEMA analytics_marts
    FROM ecommerce_sales_reader;
GRANT USAGE ON SCHEMA analytics_marts
    TO ecommerce_sales_reader;

REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA analytics_marts
    FROM ecommerce_sales_reader;
GRANT SELECT ON TABLE analytics_marts.fct_daily_sales
    TO ecommerce_sales_reader;

COMMIT;

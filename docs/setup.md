# Local Development Setup and Execution

## Environment Configuration

Create a `.env` file based on `.env.example`.

Example:

```dotenv
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=ecommerce
POSTGRES_USER=ecommerce
POSTGRES_PASSWORD=ecommerce
POSTGRES_READONLY_USER=ecommerce_sales_reader
POSTGRES_READONLY_PASSWORD=

PGADMIN_EMAIL=admin@admin.com
PGADMIN_PASSWORD=admin

LLM_PROVIDER=ollama
OLLAMA_MODEL=qwen3:8b
OLLAMA_BASE_URL=http://localhost:11434
```

Inside Docker, the Ollama endpoint must point to the host:

```text
http://host.docker.internal:11434
```

Never commit real credentials or secrets to Git.

The sales agent uses only `POSTGRES_READONLY_USER` and
`POSTGRES_READONLY_PASSWORD` for its dedicated PostgreSQL reader account. It
shares the host, port, and database settings above but never falls back to
`POSTGRES_USER` or `POSTGRES_PASSWORD`. Leave the reader password unset until
the role has been provisioned and assigned a password.

---

## Local Development Setup

## Requirements

Recommended environment:

- Python 3.12
- uv
- Docker Desktop
- Docker Compose
- Ollama
- Git

For GPU-accelerated local inference, a compatible NVIDIA GPU is recommended but not required for understanding the architecture.

---

## Python Environment

Create the environment:

```bash
uv sync
```

Activate it on Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

---

## Ollama Setup

Install Ollama and download the model:

```bash
ollama pull qwen3:8b
```

Verify the model:

```bash
ollama list
```

The local API should be available at:

```text
http://localhost:11434
```

---

## Start the Platform

Start the Docker services:

```bash
docker compose up -d
```

Check containers:

```bash
docker compose ps
```

The environment includes services for:

- PostgreSQL;
- pgAdmin;
- Airflow metadata database;
- Airflow scheduler;
- Airflow API/web services.

---

## Running dbt

Validate the dbt connection:

```bash
uv run dbt debug \
  --project-dir dbt/ecommerce \
  --profiles-dir dbt/profiles
```

Build analytical models and run tests:

```bash
uv run dbt build \
  --project-dir dbt/ecommerce \
  --profiles-dir dbt/profiles
```

Run snapshots:

```bash
uv run dbt snapshot \
  --project-dir dbt/ecommerce \
  --profiles-dir dbt/profiles
```

---

## Running the AI Business Brief Locally

The Business Brief can be executed independently:

```bash
uv run python -m ecommerce_intelligence.ai.business_brief
```

This process:

1. reads validated analytical metrics;
2. builds the business context;
3. applies deterministic business rules;
4. calls the configured LLM provider;
5. validates the structured output;
6. persists the result in PostgreSQL.

## Sales Agent Read-Only Database Access

Build the dbt marts before provisioning the reader role. Connect as a database
administrator/owner to the intended database and run the least-privilege
provisioning script from the repository root. In PowerShell:

```powershell
psql -h $env:POSTGRES_HOST -p $env:POSTGRES_PORT -U $env:POSTGRES_USER -d $env:POSTGRES_DB -v target_db="$env:POSTGRES_DB" -f sql/provision_sales_agent_readonly.sql
```

The script enables `ON_ERROR_STOP`, rejects an undefined/empty `target_db`, and
checks that it matches `current_database()` before starting a transaction. The
provisioning changes are transactional and use an advisory lock, so failures
roll back and concurrent/repeated runs are safe. It creates the dedicated
`ecommerce_sales_reader` role or enforces `LOGIN`, `NOINHERIT`, `NOSUPERUSER`,
`NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, and `NOBYPASSRLS`. It refuses an
existing reader role with any elevated role attribute, role memberships, or
ownership in the target database; audit and resolve such a role manually
instead of letting the script silently alter it.

The script configures only the reader role's direct grants: database
`CONNECT`, schema `USAGE`, and table `SELECT` for
`analytics_marts.fct_daily_sales`; it removes that role's other direct table
grants in `analytics_marts`. It never sets or contains a password, and does not
change `PUBLIC` privileges or grants belonging to other roles. Assign a
dedicated secret interactively with `\password ecommerce_sales_reader`, then
set `POSTGRES_READONLY_PASSWORD` in the local, untracked `.env`. Use a secret
distinct from the existing write account.

These are direct grants, not a complete audit of effective PostgreSQL access.
Privileges granted to `PUBLIC`, default privileges, and grants to the reader
in other schemas are outside this script's scope and can provide additional
access. Use a newly dedicated role and audit those ACLs; do not assume the
script removes or overrides them. The agent additionally opens read-only
transactions, but that is a secondary safeguard, not a substitute for
least-privilege database grants.

The dbt model is materialized as a table. A dbt rebuild may replace the table
and remove its table-level `SELECT` grant; database `CONNECT` and schema
`USAGE` are separate grants and are not tied to that table. Re-run
`sql/provision_sales_agent_readonly.sql` after any rebuild of
`fct_daily_sales` to restore the `SELECT` grant. The script also resets this
role's direct table grants in `analytics_marts` on each run.

Run the structured-plan agent with an explicit year, or an unambiguous relative
year:

```powershell
uv run python -m ecommerce_intelligence.ai.tool_calling "What were net sales in September 2024?"
uv run python -m ecommerce_intelligence.ai.tool_calling "Compare December 2024 with January 2025."
uv run python -m ecommerce_intelligence.ai.tool_calling "What were net sales last year?"
```

If a sales question has no unambiguous year, the agent asks for clarification
and performs no database query. The amount is not labeled with a currency
because the current dbt metric does not declare one.

### Isolated PostgreSQL integration test

The repository integration test is opt-in. Use a disposable PostgreSQL 17
instance on loopback with an empty `ecommerce_test` database; it refuses other
database names, non-loopback hosts, existing `analytics_marts` schemas, and
servers outside major version 17. It creates synthetic fixtures and a
temporary reader role and application-grant probe role, runs the actual
provisioning script, and checks missing/empty/mismatched database targets,
rollback, repeatability, role hardening, membership/ownership rejection,
preserved credentials, intended and unauthorized table access, and denied
writes. It then removes only the schema and roles it created. It never uses
the application's `.env` for its admin connection. The test requires `psql`
on `PATH`; when using a disposable Docker PostgreSQL container without a host
`psql`, set
`SALES_TEST_PSQL_CONTAINER` to that same container's name (its local socket
must allow the test admin user).

Set these variables only in the test shell:

```powershell
$env:RUN_SALES_POSTGRES_INTEGRATION = "1"
$env:SALES_TEST_ISOLATED = "1"
$env:SALES_TEST_HOST = "127.0.0.1"
$env:SALES_TEST_PORT = "55432"
$env:SALES_TEST_DATABASE = "ecommerce_test"
$env:SALES_TEST_ADMIN_USER = "postgres"
$env:SALES_TEST_ADMIN_PASSWORD = "<temporary-container-password>"
# Optional when psql is available only inside the disposable PostgreSQL container:
$env:SALES_TEST_PSQL_CONTAINER = "<disposable-postgres-container-name>"
```

Then run the focused integration test:

```powershell
uv run pytest tests/test_sales_repository_integration.py -v
```

Without the explicit opt-in and test-only connection settings, the integration
test is skipped; the normal unit suite does not connect to a database.

---

## Running through Airflow

The main DAG is `ecommerce_intelligence_pipeline`, defined in `airflow/dags/ecommerce_pipeline.py`.

After starting Docker Compose, check DAG discovery and the configured executor:

```powershell
docker compose exec airflow-scheduler airflow dags list
docker compose exec airflow-scheduler airflow config get-value core executor
```

The validated development setup uses `LocalExecutor`; no dedicated Celery worker is required. The DAG can be triggered manually through the Airflow UI at `http://localhost:8080`.

The incremental ingestion modules can also be run locally, independently of Airflow:

```powershell
uv run python -m ecommerce_intelligence.generator.generate_incremental
uv run python -m ecommerce_intelligence.transform.prepare_staging
uv run python -m ecommerce_intelligence.load.load_upsert
```

For a fresh database, use the existing initial-generation and `ecommerce_intelligence.load.load_raw` bootstrap path first. Do not substitute the incremental generator for the initial dataset creation process.

The DAG is configured for daily scheduling (`0 6 * * *`). Confirm the intended timezone and unpause the DAG only when automatic execution is desired. Successful manual runs validate the workflow but do not, by themselves, confirm that a scheduled run has occurred.

---

## Multi-platform configuration

Configure and bootstrap Databricks before running the current DAG; see [portability](portability.md). Azure is optional and disabled by default. For Azure resources, identity, environment variables and manual execution see [Azure integration](azure.md). Rebuild the Airflow image after dependency changes with `docker compose build`, then recreate the services with `docker compose up -d`.

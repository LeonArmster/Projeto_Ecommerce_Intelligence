# E-commerce Intelligence Platform

[![Python Tests](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/pytest.yml/badge.svg)](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/pytest.yml)

[![dbt CI](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/dbt-ci.yml/badge.svg)](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/dbt-ci.yml) [![dbt Docs](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/dbt-docs.yml/badge.svg)](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/actions/workflows/dbt-docs.yml)

> An end-to-end platform combining Data Engineering, Analytics Engineering and local Generative AI using synthetic e-commerce data.

## Overview

**Data generation → ingestion → transformation → data quality → analytics → AI interpretation → orchestration.**

The platform generates and incrementally maintains a multi-million-row synthetic e-commerce dataset, processes it through PostgreSQL and Databricks using a shared dbt project, and optionally replicates Parquet data to Azure Data Lake Storage Gen2 through Azure Data Factory, orchestrates the pipeline with Apache Airflow, and generates structured business insights with a local LLM.

## Architecture

```mermaid
flowchart TD
    A[Apache Airflow] --> B[Incremental Python generator]
    B --> C[Shared Parquet dataset]
    C --> D[CSV staging]
    C --> E[Unity Catalog volume]
    D --> F[PostgreSQL RAW UPSERT]
    E --> G[Databricks Delta RAW MERGE]
    F --> H[dbt build - PostgreSQL]
    G --> I[dbt build - Databricks]
    C --> M{Azure enabled?}
    M -->|Yes| N[ADLS Gen2 RAW]
    N --> O[Azure Data Factory]
    O --> P[ADLS Gen2 PROCESSED]
    P --> Q[Metadata reconciliation]
    C --> Q
    H --> J[Streamlit dashboard]
    H --> K[Business rules and Ollama]
    K --> L[Validated AI brief in PostgreSQL]
```

- **Initial load:** Python generation → Parquet → CSV staging → PostgreSQL RAW (TRUNCATE + COPY).
- **Recurring pipeline:** one shared generation task followed by parallel PostgreSQL, Databricks and optional Azure TaskGroups. Both run dbt models, snapshots and tests; AI and dashboard consumption remain on PostgreSQL.
- **Databricks bootstrap:** upload the shared Parquet dataset to a Unity Catalog volume and initialize Delta RAW tables before incremental MERGE.

[Historical V1 architecture source](docs/architecture/architecture-v1.md) · [Ingestion details](docs/ingestion.md) · [Airflow orchestration](docs/orchestration.md)

## Technology Stack

| Area | Technologies |
|---|---|
| Language and packaging | Python 3.12, uv |
| Data generation and storage | Faker, NumPy, Pandas, Parquet, CSV |
| Database | PostgreSQL 17, pgAdmin, Databricks, Delta Lake, Unity Catalog |
| Analytics Engineering | dbt, SQL, snapshots, data-quality tests |
| Orchestration | Apache Airflow, Azure Data Factory |
| Cloud storage and identity | ADLS Gen2, Microsoft Entra ID, RBAC |
| Infrastructure | Docker, Docker Compose |
| Business Intelligence | Streamlit |
| Local AI | Ollama, Qwen3 8B, JSON Schema |
| Tests and delivery | pytest, GitHub Actions, Git, GitHub Pages, Azure Static Web Apps |

## Quick Start

Requirements: Python 3.12, uv, Docker Desktop / Docker Compose, Ollama and Git.

```bash
git clone https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence.git
cd Projeto_Ecommerce_Intelligence
cp .env.example .env
uv sync
ollama pull qwen3:8b
docker compose up -d
```

Configure `.env` for your environment before running, including Databricks host, HTTP path, warehouse ID and PAT. The current DAG requires both warehouses. Azure is optional and disabled by default; see [Azure setup](docs/azure.md). Initialize the `ecommerce` catalog, RAW schema and `landing` volume and bootstrap RAW tables before triggering it. See [portability](docs/portability.md). The host Ollama endpoint is `http://localhost:11434`; Docker containers use `http://host.docker.internal:11434`.

**A fresh database requires the documented initial bootstrap/full-load workflow before incremental runs.** See [local setup](docs/setup.md) and [ingestion](docs/ingestion.md).

```bash
uv run dbt debug --project-dir dbt/ecommerce --profiles-dir dbt/profiles
uv run dbt build --project-dir dbt/ecommerce --profiles-dir dbt/profiles
```

Trigger `ecommerce_intelligence_pipeline` through the Airflow UI at `http://localhost:8080` after confirming the initial load. The DAG has a daily 06:00 schedule in its configured timezone; manual execution is also supported.

## Results and Evidence

- Initial synthetic dataset: approximately **6.4 million records** across seven entities (baseline estimate, not a live count).
- Successful end-to-end incremental Airflow execution, including dbt data-quality checks and local AI Business Brief persistence.
- One synchronized RAW incremental run: **0 affected rows across five tables in 10.75 seconds** (observed run, not a benchmark).
- The Business Brief uses validated metrics, deterministic rules, and
  structured JSON. The structured-plan sales agent reads the dbt
  `fct_daily_sales` mart through a dedicated read-only PostgreSQL role and
  calculates results deterministically. See [AI setup and metric semantics](docs/ai-layer.md)
  and [local setup](docs/setup.md).
- The sales-agent evaluator has 30 bilingual golden cases and deterministic
  offline tests; live runs are opt-in and separate from CI. Two initial live
  runs scored 51/60 case-runs (85%). A later 90-attempt sample recorded 72/90
  raw passes (80%); two scoring false negatives imply potential corrected
  scoring of 74/90 (82.22%), not a rewritten historical result. These samples
  are preliminary, not definitive benchmarks. See the [evaluation methodology
  and observations](docs/ai-layer.md#opt-in-sales-agent-evaluation) and
  [engineering lessons](docs/agent-lessons.md#90-attempt-live-reliability-observations).

![Airflow DAG execution](docs/images/complete_dag.png)

*The screenshot documents a successful execution; task labels and settings may differ from the current incremental configuration.*

## V2 — Analytics Engineering & Business Intelligence

V2 adds dimensional models, customer behavior, product and logistics marts, repeat purchase metrics, monthly cohort retention and a lightweight consumption layer. A targeted dbt build passed all 153 selected nodes with both default and historical customer reference dates. Results use synthetic data and are not market benchmarks.

## V3 — Multi-platform data pipeline

- 1,035,000 orders in each warehouse after a shared incremental run.
- 24 dbt models, 2 snapshots and 205 data tests per target; observed builds passed 231 nodes on each target before the final contract-preservation correction.
- 27 aggregate metrics reconciled to two decimal places on the preceding 1,033,000-order dataset.
- Observed eight-task Airflow run: 4m 33s. This is an execution observation, not a benchmark.
- Azure: seven Parquet entities, 6,880,803 rows per layer, matching logical schemas across local, RAW and PROCESSED; metadata reconciliation took 3.01 seconds.
- Final observed Azure-enabled DAG: 12/12 successful tasks in 3m 31s. Disabled mode: nine successful and three skipped tasks in 4m.
- Same-day generator replay produced no new records or pending-state updates in the observed run.
- Azure SQL is deferred due to provisioning restrictions; Azure is a storage and orchestration integration, not a third dbt warehouse. BigQuery remains backlog. V3.0.0 is released.

## Business Dashboard

A lightweight Streamlit dashboard consumes the dbt analytical marts. See [dashboard setup](dashboard/README.md).

## Documentation

### Live analytics documentation

- [GitHub Pages — dbt Docs](https://leonarmster.github.io/Projeto_Ecommerce_Intelligence/)
- [Azure Static Web Apps — dbt Docs](https://black-plant-02ac5790f.8.azurestaticapps.net)

Explore lineage, model grains, business definitions, column descriptions, snapshots, data tests and the Streamlit dashboard exposure. The isolated PostgreSQL CI build contains 24 models, 2 snapshots and 206 data tests; the local physical documentation audit covered all 316 columns across 33 relations. Both sites are published from the same validated synthetic-data artifacts after pushes to `main`. See [publication architecture](docs/dbt.md#automated-documentation-publication).

### Technical guides

- [Setup and local execution](docs/setup.md)
- [Synthetic data, bootstrap and incremental ingestion](docs/ingestion.md)
- [dbt staging, intermediate, marts, snapshots and tests](docs/dbt.md)
- [AI Business Brief and educational structured-plan agent](docs/ai-layer.md)
- [Airflow DAG, end-to-end execution and observability](docs/orchestration.md)
- [Azure integration and FinOps](docs/azure.md)
- [Cross-warehouse portability](docs/portability.md)
- [Design decisions and known limitations](docs/limitations.md)
- [Status and long-term roadmap](docs/roadmap.md)
- [Engineering principles and vision](docs/principles.md)

## Releases and Roadmap

- [v1.0.0 — Initial End-to-End Data Platform](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/releases/tag/v1.0.0)
- [v3.0.0 — Multi-platform Data Pipeline](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/releases/tag/v3.0.0)
- [v2.0.0 — Analytics Engineering & Business Intelligence](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/releases/tag/v2.0.0)
- [Issues and planned improvements](https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/issues)
- [Project roadmap](docs/roadmap.md)

## License and Author

Synthetic data is used for educational and portfolio purposes. This section does not grant a software license; consult the repository for licensing terms.

**Leonardo de Souza Silva** — Data & Analytics professional focused on Analytics Engineering, Data Engineering, Machine Learning and AI-driven analytical solutions.

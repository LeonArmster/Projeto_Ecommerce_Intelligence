# Project Status and Roadmap

## V1 Status

Version 1 establishes the platform foundation.

Completed capabilities include:

- synthetic data generation, including incremental transactional updates;
- multi-million-row dataset;
- Parquet storage;
- PostgreSQL initial bulk ingestion and idempotent transactional RAW UPSERTs;
- dbt staging models;
- dbt intermediate models;
- analytical marts;
- dbt data-quality tests;
- incremental models;
- dbt snapshots;
- Docker environment;
- Apache Airflow orchestration with a validated incremental DAG and daily schedule configuration;
- local LLM integration;
- provider abstraction;
- deterministic AI business rules;
- structured AI output;
- PostgreSQL AI persistence;
- idempotent AI writes;
- Docker-to-host Ollama communication;
- successful end-to-end incremental pipeline execution;
- basic operational observability.

---

## Roadmap

| Milestone | Status |
|---|---|
| V1 — Data platform and local AI foundation | Complete |
| V2 — Advanced analytics engineering and BI | Released v2.0.0 |
| V2.1 — Engineering quality and documentation | Complete (engineering scope) |
| V3 — Multi-platform pipeline | Released v3.0.0 |
| V3.1 — Dashboard | Delivered early in V2 |
| V4 — AI Analyst | Next |

V3 delivers shared dbt models on PostgreSQL and Databricks, Delta MERGE, Unity Catalog, optional ADLS Gen2 and Azure Data Factory integration, metadata reconciliation and Airflow FinOps controls. Azure SQL is deferred; BigQuery is backlog.

## Completed — essential engineering quality

- Documentation cleanup and material regression lessons.
- Focused regression tests, Ruff, Python CI and required PR checks.
- Deterministic synthetic CI dataset, isolated PostgreSQL dbt build and artifacts.
- Complete model, source and snapshot column documentation (316/316 in the local physical audit), plus Streamlit exposure.
- Automated documentation publication to GitHub Pages and Azure Static Web Apps from one build.

- [GitHub Pages — dbt Docs](https://leonarmster.github.io/Projeto_Ecommerce_Intelligence/)
- [Azure Static Web Apps — dbt Docs](https://black-plant-02ac5790f.8.azurestaticapps.net)

The next implementation milestone is V4. No additional warehouse, infrastructure delivery or intermediate release is required.

## Implemented Educational Sales-Agent Prototype

The structured-plan sales demo is an educational prototype using fixed
synthetic September-November data. It makes one structured planning call and
performs retrieval, evidence validation and financial calculations in Python.
It does not query PostgreSQL or dbt marts, and it does not change the V4 status.
The native Tool Calling adapter remains available, but the demo's sales
execution path uses structured planning.

## V4 — AI Analyst

Extend the existing Business Brief with controlled analytical investigation
using local AI and existing dbt marts. The prototype above is not a
PostgreSQL-backed analyst. Planned steps:

- Preserve the existing provider abstraction and use Ollama initially; keep agent logic independent of REST-based model providers. Additional adapters require an explicit integration contract and approval.
- Generate semantic schema cards from dbt metadata.
- Implement controlled list_marts, describe_mart, get_metric and run_query tools.
- Enforce read-only SQL, allowlisted relations, query limits, timeouts and restricted database credentials; evaluate SQL parsing with sqlglot.
- Integrate allowlisted, read-only PostgreSQL retrieval with validated evidence and deterministic calculations; preserve execution limits and traceability.
- Evaluate on approximately 30 questions, measuring execution accuracy, refusal behavior, latency, tokens and cost.
- Consider MCP only if it provides a clear integration benefit.

## Backlog

Delivery-risk ML (feature marts, CatBoost/XGBoost, tracking and SHAP), additional customer intelligence, API/application layer, BigQuery, AWS/GCP, Azure SQL, production security and cloud deployment. Prioritize by learning value, business purpose and cost.

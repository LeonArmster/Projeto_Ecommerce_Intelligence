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
| V2.1 — Engineering quality and documentation | Partially delivered; ongoing |
| V3 — Multi-platform pipeline | Released v3.0.0 |
| V3.1 — Dashboard | Delivered early in V2 |
| V4 — AI Analyst | Next |

V3 delivers shared dbt models on PostgreSQL and Databricks, Delta MERGE, Unity Catalog, optional ADLS Gen2 and Azure Data Factory integration, metadata reconciliation and Airflow FinOps controls. Azure SQL is deferred; BigQuery is backlog.

## Next — essential engineering quality

1. Documentation cleanup and material regression lessons.
2. Focused regression tests, Ruff and minimal Python CI improvements.
3. Deterministic synthetic CI dataset, PostgreSQL dbt build and artifacts.
4. Publish dbt docs on GitHub Pages and document dashboard exposures.

Avoid arbitrary coverage targets, full legacy formatting, cloud CI and dashboard expansion. Basic main protection is useful after checks are stable. Then proceed to V4; no additional warehouse is required.

## V4 — AI Analyst

Extend the existing Business Brief with controlled analytical investigation using local AI and existing dbt marts. Planned steps:

- Generate semantic schema cards from dbt metadata.
- Implement controlled list_marts, describe_mart, get_metric and run_query tools.
- Enforce read-only SQL, allowlisted relations, query limits, timeouts and restricted database credentials; evaluate SQL parsing with sqlglot.
- Implement a simple Python tool-calling loop with execution traces and evidence-grounded responses.
- Evaluate on approximately 30 questions, measuring execution accuracy, refusal behavior, latency, tokens and cost.
- Consider MCP only if it provides a clear integration benefit.

## Backlog

Delivery-risk ML (feature marts, CatBoost/XGBoost, tracking and SHAP), additional customer intelligence, API/application layer, BigQuery, AWS/GCP, Azure SQL, production security and cloud deployment. Prioritize by learning value, business purpose and cost.

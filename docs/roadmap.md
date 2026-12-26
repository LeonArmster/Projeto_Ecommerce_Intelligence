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
| V4 — AI Analyst | In progress |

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

## Implemented Structured-Plan Sales-Agent Integration

The sales agent uses one structured planning call, then queries
`analytics_marts.fct_daily_sales` through external parameterized SQL and a
dedicated read-only role. Python validates the periods and evidence and performs
calculations with `Decimal`; it asks for the year when the request is ambiguous.
The native Tool Calling adapter remains available, but the sales execution path
uses structured planning. This focused integration does not complete the wider
V4 analyst milestone.

## V4 — AI Analyst

Extend the existing Business Brief with controlled analytical investigation
using local AI and existing dbt marts. The sales integration above is not a
general-purpose analyst. Planned steps:

- Preserve the existing provider abstraction and use Ollama initially; keep agent logic independent of REST-based model providers. Additional adapters require an explicit integration contract and approval.
- Generate semantic schema cards from dbt metadata.
- Implement controlled list_marts, describe_mart, get_metric and run_query tools.
- Enforce read-only SQL, allowlisted relations, query limits, timeouts and restricted database credentials; evaluate SQL parsing with sqlglot.
- Extend the established read-only PostgreSQL/evidence pattern to additional
  governed metrics with bounded queries and traceability.
- Evaluation framework implemented with a bilingual 30-case dataset, structured
  scoring and CSV reports. Two initial live runs recorded 51/60 successful
  case-runs (85%). A later three-run sample recorded 72/90 raw passes (80%);
  two confirmed scoring false negatives produce potential corrected scoring of
  74/90 (82.22%), not a changed historical report. These observations are
  preliminary, not statistically conclusive. Keep live evaluation opt-in and
  outside default CI; see [evaluation findings](ai-layer.md#opt-in-sales-agent-evaluation).
- Consider MCP only if it provides a clear integration benefit.

## Backlog

Delivery-risk ML (feature marts, CatBoost/XGBoost, tracking and SHAP), additional customer intelligence, API/application layer, BigQuery, AWS/GCP, Azure SQL, production security and cloud deployment. Prioritize by learning value, business purpose and cost.

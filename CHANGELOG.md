# Changelog

Notable project changes are recorded here. This project uses versioned GitHub releases; entries describe features actually delivered, not future plans.

## Versioning policy

The repository's GitHub release tags use `vMAJOR.MINOR.PATCH` (for example, `v1.0.0`). Python package metadata is independent of platform release tags; update it when packaging requires it. Keep changes under `[Unreleased]` until published. Historical tags are not rewritten.

The `v1.0.0` tag predates this metadata alignment; updating the current package metadata does not modify that historical tag.

## [Unreleased]

Documentation and engineering cleanup.

## [v3.0.0] — 2026-12-04

- Shared PostgreSQL and Databricks dbt models, Delta MERGE and Unity Catalog.
- Optional ADLS Gen2 and Data Factory branch, resource-scoped identity and metadata reconciliation.
- Parallel Airflow orchestration and FinOps controls.

## [v2.0.0] — 2026-11-23

- Customer, product and logistics analytics, repeat purchase and cohort retention.
- Streamlit dashboard consuming analytical marts.

## [v1.1.0] — 2026-11-23

### Added
- Lightweight repository documentation, quality tooling and pipeline baseline for the v1.1 development cycle.
- Python unit tests and GitHub Actions checks.
- Engineering conventions (`AGENTS.md`), Ruff and pre-commit guidance.
- Reproducible local pipeline baseline in `docs/baseline.md`.

## [v1.0.0] — 2026-11-21

First stable end-to-end E-Commerce Intelligence platform release.

### Added
- Synthetic e-commerce data generation across seven entities, with Parquet storage and CSV staging.
- Initial PostgreSQL bulk load and incremental, idempotent RAW ingestion using staging tables, `COPY` and `ON CONFLICT`.
- dbt staging, intermediate and marts layers, incremental order facts, daily sales metrics, snapshots and data-quality tests.
- Docker Compose environment and Airflow orchestration for ingestion, transformations, quality gates and AI reporting.
- Local Ollama / Qwen3 8B AI Business Briefs using deterministic KPIs, severity rules, JSON Schema validation and idempotent PostgreSQL persistence.

### Known limitations at release
- Incremental ingestion still processes historical CSV files.
- Synthetic-data integrity can be refined further.
- Local AI depends on host Ollama availability.
- Automated Python tests and CI were planned for subsequent development (and have since been introduced in the unreleased v1.1 cycle).

[v1.1.0]: https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/releases/tag/v1.1.0
[v1.0.0]: https://github.com/LeonArmster/Projeto_Ecommerce_Intelligence/releases/tag/v1.0.0

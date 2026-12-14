# AI Business Intelligence Layer

## AI Business Intelligence Layer

The first AI capability of the platform is the **AI Business Brief**.

Its purpose is to transform validated business metrics into a concise executive interpretation.

The architecture deliberately separates deterministic computation from generative interpretation.

```text
dbt
 │
 ├── calculates metrics
 └── calculates variations
          │
          ▼
Business Context
          │
          ▼
Business Rules
 │
 ├── direction
 └── severity
          │
          ▼
LLM
 │
 ├── interpretation
 ├── synthesis
 └── investigation recommendations
          │
          ▼
Structured Output
```

The LLM does **not** calculate core business metrics.

Those calculations belong to the analytical platform.

---

## Business Context

The Business Context layer retrieves validated metrics from PostgreSQL and prepares them for AI consumption.

It contains three categories of information:

```text
context
│
├── metrics
│   ├── net_amount
│   ├── valid_orders
│   ├── delay_rate
│   └── ...
│
├── metadata
│   ├── analysis_granularity
│   └── comparison_type
│
└── deterministic signals
    └── metric_signals
        ├── direction
        └── severity
```

For V1:

```text
analysis_granularity = daily
comparison_type = previous_day
```

This prevents the LLM from incorrectly inferring temporal granularity.

---

## Deterministic Business Rules

Not every analytical decision should be delegated to an LLM.

Metric direction and severity are calculated deterministically in Python.

Example:

```json
{
  "metric": "delay_rate_change_pp",
  "value": -2.83,
  "direction": "down",
  "severity": "medium"
}
```

This design provides reproducibility.

The same metric variation always produces the same classification regardless of which LLM is being used.

The LLM is responsible for **interpretation**, not deterministic classification.

---

## Local LLM with Ollama

The project uses **Ollama** as the local LLM runtime.

Current model:

```text
Qwen3 8B
```

Benefits of local inference for this project include:

- no API inference cost;
- local experimentation;
- data remains within the local environment;
- provider-independent architecture;
- GPU acceleration.

The development machine can use an NVIDIA GPU for local inference.

The architecture does not depend directly on Ollama.

Instead, the application uses an LLM provider abstraction.

```text
Business Brief
      │
      ▼
LLMProvider
      │
      ├── Ollama
      │
      ├── Future Databricks Provider
      │
      └── Future Cloud Provider
```

This makes the AI layer replaceable without changing the analytical pipeline.

## Structured-Plan Sales Agent

The sales agent makes one provider-neutral `LLMProvider.generate()` call to
produce a strict plan, then executes its allowlisted operations deterministically
in Python. The model never generates SQL, sales amounts, formulas, or final
answers. Python validates the complete plan before accessing data and uses one
batched PostgreSQL query for all unique requested year/month periods.

The only data source is `analytics_marts.fct_daily_sales`, queried through the
external parameterized SQL file `sql/sales_by_period.sql`. Net sales are the
sum of item `net_amount` after discounts, excluding cancelled orders and
including processing orders, as defined by the existing dbt model. This is not
`payment_amount`. The dbt documentation does not identify a currency, so the
agent does not label amounts with one.

Every period includes a calendar year and month. Explicit years and
unambiguous relative phrases such as “last year” are supported. If the year
cannot be resolved, the agent asks which calendar year to use and does not
query PostgreSQL. Cross-year chronological comparisons, including December
through January, are supported.

Supported operations are `monthly_sales`, `total_sales`,
`average_monthly_sales`, `percentage_growth`, and
`month_over_month_growth`. The latter requires consecutive chronological
periods; percentage growth uses exactly two chronological periods. Duplicate
periods, invalid shapes, unsupported years, and non-chronological requests are
rejected before data access. A plan is limited to 10 operations and 120 unique
periods per database query.

The repository returns explicit `no_data` evidence when a requested period has
no mart rows. Such periods are unavailable, never zero; a zero is reported only
when the mart contains rows whose observed aggregate is zero. Incomplete
amounts and database errors are surfaced rather than converted to zero or
missing-data evidence. All monetary calculations use `Decimal`; displayed
amounts are rounded to two decimal places with `ROUND_HALF_UP`, without
claiming a currency. Growth from a zero baseline is reported as not
calculable.

The agent connects with `POSTGRES_READONLY_USER` and
`POSTGRES_READONLY_PASSWORD`, never the existing write credentials. The
provisioning script grants the dedicated role direct `SELECT` on
`analytics_marts.fct_daily_sales`, and connections set both a read-only default
and a read-only transaction. This does not neutralize privileges from
`PUBLIC`, default ACLs, or grants in other schemas; audit effective access as
described in [local setup](setup.md#sales-agent-read-only-database-access).
Reapply table grants after dbt rebuilds.

Run locally with Ollama running and the configured model pulled:

```powershell
uv run python -m ecommerce_intelligence.ai.tool_calling "What were net sales in September 2024?"
uv run python -m ecommerce_intelligence.ai.tool_calling --debug "Compare December 2024 with January 2025."
uv run python -m ecommerce_intelligence.ai.tool_calling "What were net sales in September?"
```

The final example asks for a year clarification without querying the database.
The optional `--debug` flag logs the provider/model, model-call duration,
validated plan, unique requested periods, batch retrieval, evidence validation,
calculation outcomes, and elapsed time to stderr. It does not log prompts or
credentials. Automated unit tests use fake providers and an injected sales
lookup, so they do not require PostgreSQL or live inference. The separately
opt-in integration test is documented in [local setup](setup.md).

Five preliminary live evaluations using Qwen3 8B and PostgreSQL are summarized
in the [engineering lessons and benchmark](agent-lessons.md). Their results
were checked against independent PostgreSQL reference queries, but the small
sample is not a general model-quality or performance benchmark.

---

## Docker to Ollama Communication

Airflow runs inside Docker while Ollama runs on the host machine.

The communication path is:

```text
Airflow Container
       │
       ▼
host.docker.internal
       │
       ▼
Host Machine
       │
       ▼
Ollama :11434
       │
       ▼
Qwen3 8B
```

Docker Compose maps the host gateway so containers can resolve:

```text
host.docker.internal
```

The Ollama endpoint used by Airflow is therefore:

```text
http://host.docker.internal:11434
```

while local Python development can use:

```text
http://localhost:11434
```

The application code remains unchanged because the endpoint is controlled through environment variables.

---

## Structured AI Output

The AI does not return arbitrary free-form text.

A JSON Schema defines the expected response contract.

Conceptually:

```json
{
  "executive_summary": "...",
  "signals": [
    {
      "metric": "delay_rate_change_pp",
      "description": "..."
    }
  ],
  "attention_points": [
    "..."
  ],
  "investigations": [
    "..."
  ]
}
```

Structured output makes AI responses usable by software rather than only readable by humans.

The result can therefore be:

- stored in PostgreSQL;
- exposed through an API;
- displayed in a dashboard;
- consumed by another application;
- compared across different LLM providers.

---

## AI Guardrails

The Business Brief prompt follows explicit analytical constraints.

The model must:

- use only provided indicators;
- avoid recalculating validated metrics;
- avoid inventing information;
- avoid unsupported causal claims;
- distinguish facts from hypotheses;
- respect percentage and percentage-point semantics;
- respect the provided temporal granularity;
- recommend investigations rather than invent conclusions.

For example, instead of claiming:

> Delivery performance improved because the logistics team implemented a new process.

the expected behavior is:

> Delivery performance improved compared with the previous period. The available indicators do not identify the cause of this change, so additional investigation is required.

This distinction is fundamental to the AI architecture of the project.

---

## AI Persistence and Traceability

Generated Business Briefs are stored in PostgreSQL.

The `ai.business_briefs` table stores:

```text
reference_date
provider
model_name
context_data
brief_data
generation_duration_seconds
generated_at
```

Both the analytical context and AI output are stored as JSONB.

This provides traceability:

```text
Which data was used?
        │
        ▼
Which business rules were applied?
        │
        ▼
Which provider generated the result?
        │
        ▼
Which model was used?
        │
        ▼
What output was generated?
```

This architecture also makes future model comparisons possible.

---

## Idempotency

AI persistence is designed to support retries safely.

The logical key is:

```text
reference_date
+
provider
+
model_name
```

The PostgreSQL persistence layer uses an UPSERT strategy.

Therefore, retrying the same execution updates the existing Business Brief instead of creating duplicate records.

This is especially important when the AI task runs under Airflow retry policies.

---

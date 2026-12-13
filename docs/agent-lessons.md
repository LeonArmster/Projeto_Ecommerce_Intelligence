# Engineering lessons

Record material failures and permanent safeguards, not every prompt or typo. Pending safeguards are not claimed as implemented.

| Date | Failure | Cause | Safeguard | Status |
|---|---|---|---|---|
| 2026-11 | Parquet timestamp incompatibility | Precision mismatch across platforms | Microsecond normalization and regression tests in `tests/test_parquet_io.py` | Implemented |
| 2026-11 | Warehouse dataset divergence | Unsynchronized source snapshots | Shared Parquet source and aggregate reconciliation | Validated manually; not row-level proof |
| 2026-11 | Customer AOV omitted | Model contract regression | Restore metric and add business-rule regression test | Restored; regression test passed on PostgreSQL; Databricks pending |
| 2026-12 | Azure validation import failure | Incorrect constant name | Correct import and add import smoke test | Automated import smoke test passed locally |
| 2026-12 | Native Tool Calling did not ensure required sales retrieval | The model could return a plan without invoking a function | Keep native adapter support, but use one structured plan and an explicit allowlisted Python executor for this demo | Implemented for synthetic sales; live model behavior remains separate |
| 2026-12 | Sales claims could exceed available evidence | Tool execution alone was treated as proof | Validate results into an execution-scoped evidence ledger; render values only from validated records | Implemented and covered by tests |
| 2026-12 | Model-generated arithmetic is difficult to reproduce | Financial calculations were mixed with language-model interpretation | Calculate totals, averages and growth in Python with `Decimal`; reject incomplete evidence | Implemented and covered by tests |
| 2026-12 | Model failures were hard to diagnose | Aggregate output did not identify calls, plan decisions or execution time | Log per-call duration, sanitized plans, evidence and counters without logging prompts or reasoning | Implemented behind `--debug` |
| 2026-12 | Passing fake-provider tests did not establish Qwen3 planning quality | Unit tests verify contracts, not model intent selection or latency | Keep unit tests for deterministic behavior and evaluate representative questions against the actual local model separately | Live evaluation required; not run in CI |
| 2026-12 | Month-over-month range was rejected | Python applied an exact-two-month rule to both growth operations and calculated only one pair | Define `percentage_growth` as exactly two months; define month-over-month as a consecutive range and calculate every adjacent pair | Regression tests pass; live Qwen3 re-evaluation pending |
| 2026-12 | Architectural assumptions survived unit tests but failed realistic requests | The planned interface was not exercised end-to-end with a complex question | Validate architecture with realistic executions as well as unit tests before claiming model-level reliability | Required for each model/prompt change |

Keep credentials outside Git; rotate any exposed credentials. Use actual execution evidence and check installed CLI versions before recommending commands.

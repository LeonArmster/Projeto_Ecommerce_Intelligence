# Engineering lessons

Record material failures and permanent safeguards, not every prompt or typo. Pending safeguards are not claimed as implemented.

| Date | Failure | Cause | Safeguard | Status |
|---|---|---|---|---|
| 2026-11 | Parquet timestamp incompatibility | Precision mismatch across platforms | Microsecond normalization and regression tests in `tests/test_parquet_io.py` | Implemented |
| 2026-11 | Warehouse dataset divergence | Unsynchronized source snapshots | Shared Parquet source and aggregate reconciliation | Validated manually; not row-level proof |
| 2026-11 | Customer AOV omitted | Model contract regression | Restore metric and add business-rule regression test | Restored; regression test passed on PostgreSQL; Databricks pending |
| 2026-12 | Azure validation import failure | Incorrect constant name | Correct import and add import smoke test | Automated import smoke test passed locally |
| 2026-12 | Native Tool Calling did not ensure required sales retrieval | The model could return a plan without invoking a function | Keep native adapter support, but use one structured plan and an explicit allowlisted Python executor for dbt-backed sales | Implemented and covered by offline tests; live model evaluation remains separate |
| 2026-12 | Sales claims could exceed available evidence | Tool execution alone was treated as proof | Validate results into an execution-scoped evidence ledger; render values only from validated records | Implemented and covered by tests |
| 2026-12 | Model-generated arithmetic is difficult to reproduce | Financial calculations were mixed with language-model interpretation | Calculate totals, averages and growth in Python with `Decimal`; reject incomplete evidence | Implemented and covered by tests |
| 2026-12 | Model failures were hard to diagnose | Aggregate output did not identify calls, plan decisions or execution time | Log per-call duration, sanitized plans, evidence and counters without logging prompts or reasoning | Implemented behind `--debug` |
| 2026-12 | Database retrieval was coupled to agent planning | The agent needed live data without making model or SQL behavior part of its calculation logic | Use a repository boundary for fixed, parameterized mart queries; inject the lookup in offline contract tests | Implemented; unit and isolated PostgreSQL integration tests pass |
| 2026-12 | Read-only application settings alone do not guarantee least privilege | A client-side read-only transaction does not constrain every session or inherited database grant | Use a dedicated database role, no writer-credential fallback, read-only transactions, and audit memberships, ownership, `PUBLIC`, and effective ACLs | Implemented; provisioning limits direct grants and documents ACLs outside its scope |
| 2026-12 | Fetching periods separately would add database round trips | An analytical plan can require several months and operations | Deduplicate all requested year/month pairs and retrieve them with one parameterized query | Implemented and covered by unit and integration tests |
| 2026-12 | Agent-generated values need an independent correctness check | A plausible response is not evidence that the metric or arithmetic is correct | Validate live results against independent PostgreSQL reference queries; retain offline contract tests for contracts, not model interpretation | Five preliminary checks and two 30-case live evaluation runs reported; see benchmark below |
| 2026-12 | Passing fake-provider tests did not establish Qwen3 planning quality | Unit tests verify contracts, not model intent selection or latency | Keep deterministic offline tests separate from explicit live model evaluation | Framework implemented; two 30-case runs recorded below, not run in CI |
| 2026-12 | Month-over-month range was rejected | Python applied an exact-two-month rule to both growth operations and calculated only one pair | Define `percentage_growth` as exactly two months; define month-over-month as a consecutive range and calculate every adjacent pair | Regression tests pass; five live evaluations include monthly comparisons |
| 2026-12 | Sales plans sometimes split one requested total into separate monthly totals or ask for an already explicit year | The model can select multiple individual operations or misread explicit temporal context | Score plan operations and periods independently; retain the exact question, structured plan and failure code in each live report | Observed in both 30-case runs; model-level reliability remains under evaluation |
| 2026-12 | Inference dominated observed end-to-end latency | The provider call consumed over 99.9% of measured execution time in a five-evaluation sample | Record inference as the observed bottleneck; gather a larger representative sample before attempting performance optimization | Preliminary observation only; not a general performance baseline |

Keep credentials outside Git; rotate any exposed credentials. Use actual execution evidence and check installed CLI versions before recommending commands.

## Preliminary live sales-agent benchmark

Five live evaluations using Qwen3 8B and PostgreSQL were reported successful.
The numerical outputs below were independently checked against PostgreSQL
reference queries:

| Evaluation result | Observed output |
|---|---:|
| October 2026 net sales (currency unspecified) | 181822029.38 |
| September to October 2026 growth | 6.44% |
| Q3 2026 net sales total (currency unspecified) | 504874258.93 |
| Q3 2026 average monthly net sales (currency unspecified) | 168291419.64 |
| July to August 2026 growth | -1.43% |
| August to September 2026 growth | 3.01% |
| Missing period | Correctly reported unavailable |
| Ambiguous year | Correctly triggered clarification |

Mean end-to-end execution time was **30.54 seconds** across the five
evaluations. Model calls accounted for **more than 99.9%** of measured
execution time. This identifies inference as the observed bottleneck for this
small sample; no optimization is implied or performed.

Treat these figures as preliminary observations, not a generalizable
performance or reliability benchmark. The sample contains only five
evaluations and does not establish a latency distribution, repeatability
across hardware/model settings, or broad intent accuracy. Offline fake-provider
tests validate the agent contract and deterministic calculations; they do not
evaluate real-model interpretation. The broader live evaluation baseline is
recorded below and remains preliminary; see the [V4 roadmap](roadmap.md).

## Two-run 30-case live evaluation baseline

Two live runs were performed with unchanged application code, model, and
configuration, using the version-controlled 30-case sales-agent evaluation
set. These are reported run observations, not results regenerated by tests:

| Run | Passed | Success rate | Mean latency | P95 latency |
|---|---:|---:|---:|---:|
| 1 | 23/30 | 76.67% | 18.45 s | 63.49 s |
| 2 | 28/30 | 93.33% | 17.24 s | 59.89 s |
| Combined case-runs | 51/60 | 85.00% | — | — |

Across the two runs, 23 cases passed both times, two failed both times, and
five changed outcome. The recurring observed failure patterns were:

- returning separate monthly totals when the question requested one combined
  total;
- asking for year clarification even though the question stated the year.

Two runs are insufficient for definitive conclusions about model quality,
repeatability, latency, or improvement. The five preliminary evaluations above
are a separate earlier check. Deterministic offline tests exercise parsing,
execution, and scoring with fake providers and synthetic fixtures; they do not
call the model and cannot establish live planning accuracy. Conversely, these
live runs do not replace offline regression tests. The live evaluator is
explicitly opt-in and is excluded from default CI.

## 90-attempt live reliability observations

Three live runs of the same 30-case dataset produced **72/90 raw operational
passes (80.00%)**, with **20 always-passed cases**, **seven inconsistent
cases**, **three always-failed cases**, and **zero provider errors**. These are
the statuses recorded in the original reports.

Two raw failures for `growth-monthly-range-en` used separate January-February
and February-March operations, with the exact expected results of **+25.00%**
and **-100.00%**. The evaluator required one grouped operation, causing these
confirmed semantic false negatives. Both raw rows had valid plans and complete
evidence, but were classified `WRONG_OPERATION;WRONG_PERIOD;WRONG_RESULT`.
Focused offline tests now accept grouped or split forms only when every expected
chronological adjacent pair appears exactly once with the same verified status
and Decimal value; evidence checks remain in force. This does not relax totals,
averages, or other metric matching.

**Potential corrected scoring**, if those two observed attempts are rescored
under the corrected rule, is **74/90 (82.22%)**, with **21 always-passed**,
**six inconsistent**, and **three always-failed** cases. This is a calculated
reclassification, not the raw report result; original CSVs were not modified
or regenerated, and no statistical-significance claim is made.

One attempt for `aggregate-faturamento-pt` recorded **651.48 seconds** and
**26,195 completion tokens**. It is an observed extreme in this sample, not a
general latency or token-consumption baseline.

Historical detailed CSVs without dataset and fixture fingerprints remain
readable by the offline comparator, but are now explicitly classified as
descriptive and unverified. They do not count as primary verified matches.

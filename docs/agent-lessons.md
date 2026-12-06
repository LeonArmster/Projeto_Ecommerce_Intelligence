# Engineering lessons

Record material failures and permanent safeguards, not every prompt or typo. Pending safeguards are not claimed as implemented.

| Date | Failure | Cause | Safeguard | Status |
|---|---|---|---|---|
| 2026-11 | Parquet timestamp incompatibility | Precision mismatch across platforms | Microsecond normalization and regression tests in `tests/test_parquet_io.py` | Implemented |
| 2026-11 | Warehouse dataset divergence | Unsynchronized source snapshots | Shared Parquet source and aggregate reconciliation | Validated manually; not row-level proof |
| 2026-11 | Customer AOV omitted | Model contract regression | Restore metric and add business-rule regression test | Restored; regression test passed on PostgreSQL; Databricks pending |
| 2026-12 | Azure validation import failure | Incorrect constant name | Correct import and add import smoke test | Automated import smoke test passed locally |

Keep credentials outside Git; rotate any exposed credentials. Use actual execution evidence and check installed CLI versions before recommending commands.

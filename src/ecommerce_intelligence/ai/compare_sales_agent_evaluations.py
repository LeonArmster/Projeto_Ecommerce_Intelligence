"""Offline comparison of detailed sales-agent evaluation CSV reports."""

import argparse
import csv
import hashlib
import json
import math
import statistics
import uuid
from pathlib import Path
from typing import Any

from ecommerce_intelligence.ai.evaluation import (
    _write_csv,
    is_provider_error,
    is_semantic_failure,
)

_REQUIRED_COLUMNS = frozenset({"case_id", "overall_success"})
_VERIFICATION_COLUMNS = (
    "category",
    "question",
    "reference_date",
    "expected_structured_outcome",
    "dataset_fingerprint",
    "fixture_fingerprint",
)


def compare_reports(
    baseline_paths: tuple[Path, ...],
    candidate_paths: tuple[Path, ...],
    output_dir: Path,
) -> tuple[Path, Path, dict[str, Any]]:
    baseline, baseline_diagnostics = _load_group(baseline_paths)
    candidate, candidate_diagnostics = _load_group(candidate_paths)
    case_rows, primary_rows = _compare_groups(baseline, candidate)
    summary = _summarize_comparison(
        case_rows,
        primary_rows,
        baseline_diagnostics,
        candidate_diagnostics,
    )

    comparison_id = uuid.uuid4().hex
    summary["comparison_id"] = comparison_id
    output_dir.mkdir(parents=True, exist_ok=True)
    cases_path = output_dir / f"sales-agent-comparison-cases-{comparison_id}.csv"
    summary_path = output_dir / f"sales-agent-comparison-summary-{comparison_id}.csv"
    _write_csv(cases_path, case_rows or [_empty_comparison_row()])
    _write_csv(summary_path, [summary])
    return cases_path, summary_path, summary


def _load_group(
    paths: tuple[Path, ...],
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, int]]:
    cases: dict[str, list[dict[str, Any]]] = {}
    seen_paths: set[Path] = set()
    seen_run_ids: set[str] = set()
    seen_attempts: set[tuple[str, str]] = set()
    duplicate_input_files = 0
    duplicate_run_ids: set[str] = set()
    duplicate_attempt_count = 0

    for input_path in paths:
        path = input_path.resolve()
        if path in seen_paths:
            duplicate_input_files += 1
            continue
        seen_paths.add(path)
        if not path.is_file():
            raise ValueError(f"Detailed report does not exist: {input_path}")
        with path.open(encoding="utf-8-sig", newline="") as source:
            reader = csv.DictReader(source)
            fieldnames = set(reader.fieldnames or ())
            missing = _REQUIRED_COLUMNS - fieldnames
            if missing:
                raise ValueError(
                    f"{input_path} is missing required columns: "
                    f"{', '.join(sorted(missing))}"
                )
            rows = list(reader)

        row_run_ids = {
            (row.get("run_id") or "").strip()
            for row in rows
            if (row.get("run_id") or "").strip()
        }
        prior_run_ids = row_run_ids & seen_run_ids
        duplicate_run_ids.update(prior_run_ids)
        legacy_id = "legacy-" + hashlib.sha256(str(path).encode("utf-8")).hexdigest()

        for row in rows:
            case_id = (row.get("case_id") or "").strip()
            if not case_id:
                raise ValueError(f"{input_path} contains a row without case_id.")
            row["overall_success"] = _parse_bool(
                row.get("overall_success", ""),
                input_path,
                case_id,
            )
            run_id = (row.get("run_id") or "").strip() or legacy_id
            attempt_key = (run_id, case_id)
            if run_id in prior_run_ids:
                if attempt_key in seen_attempts:
                    duplicate_attempt_count += 1
                continue
            if attempt_key in seen_attempts:
                duplicate_attempt_count += 1
                continue
            seen_attempts.add(attempt_key)
            cases.setdefault(case_id, []).append(row)
        seen_run_ids.update(row_run_ids)

    return cases, {
        "duplicate_input_file_count": duplicate_input_files,
        "duplicate_run_id_count": len(duplicate_run_ids),
        "duplicate_case_attempt_count": duplicate_attempt_count,
    }


def _parse_bool(value: str, path: Path, case_id: str) -> bool:
    normalized = (value or "").strip().lower()
    if normalized in {"true", "1"}:
        return True
    if normalized in {"false", "0"}:
        return False
    raise ValueError(
        f"{path} has invalid overall_success for case {case_id}: {value!r}"
    )


def _compare_groups(
    baseline: dict[str, list[dict[str, Any]]],
    candidate: dict[str, list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    all_ids = sorted(set(baseline) | set(candidate))
    rows = []
    primary = []
    for case_id in all_ids:
        base_rows = baseline.get(case_id, [])
        candidate_rows = candidate.get(case_id, [])
        if not base_rows:
            rows.append(
                {
                    "case_id": case_id,
                    "comparison_status": "UNMATCHED_CANDIDATE_ONLY",
                }
            )
            continue
        if not candidate_rows:
            rows.append(
                {
                    "case_id": case_id,
                    "comparison_status": "UNMATCHED_BASELINE_ONLY",
                }
            )
            continue

        verification_status = _verification_status(base_rows, candidate_rows)
        base_stats = _case_statistics(base_rows)
        candidate_stats = _case_statistics(candidate_rows)
        if verification_status == "INCOMPATIBLE":
            classification = "INCOMPATIBLE"
        else:
            classification = _outcome_classification(
                base_stats["operational_pass_rate"],
                candidate_stats["operational_pass_rate"],
            )
        status = (
            "COMPATIBLE_PRIMARY"
            if verification_status == "COMPATIBLE"
            else "UNVERIFIED_DESCRIPTIVE"
            if verification_status == "UNVERIFIED"
            else "INCOMPATIBLE"
        )
        row = {
            "case_id": case_id,
            "comparison_status": status,
            "outcome_classification": classification,
            "baseline_attempt_count": base_stats["attempt_count"],
            "candidate_attempt_count": candidate_stats["attempt_count"],
            "baseline_operational_success_count": base_stats["success_count"],
            "candidate_operational_success_count": candidate_stats["success_count"],
            "baseline_operational_pass_rate": base_stats["operational_pass_rate"],
            "candidate_operational_pass_rate": candidate_stats["operational_pass_rate"],
            "operational_pass_rate_change_pp": _percentage_point_change(
                base_stats["operational_pass_rate"],
                candidate_stats["operational_pass_rate"],
            ),
            "baseline_provider_error_count": base_stats["provider_error_count"],
            "candidate_provider_error_count": candidate_stats["provider_error_count"],
            "baseline_semantic_attempt_count": base_stats["semantic_attempt_count"],
            "candidate_semantic_attempt_count": candidate_stats[
                "semantic_attempt_count"
            ],
            "baseline_semantic_unclassified_failure_count": base_stats[
                "semantic_unclassified_failure_count"
            ],
            "candidate_semantic_unclassified_failure_count": candidate_stats[
                "semantic_unclassified_failure_count"
            ],
            "baseline_semantic_only_pass_rate": base_stats["semantic_only_pass_rate"],
            "candidate_semantic_only_pass_rate": candidate_stats[
                "semantic_only_pass_rate"
            ],
            "baseline_latency_sample_count": base_stats["latency_sample_count"],
            "candidate_latency_sample_count": candidate_stats["latency_sample_count"],
            "baseline_latency_mean_seconds": base_stats["latency_mean_seconds"],
            "candidate_latency_mean_seconds": candidate_stats["latency_mean_seconds"],
            "latency_change_seconds": _difference(
                base_stats["latency_mean_seconds"],
                candidate_stats["latency_mean_seconds"],
            ),
            "latency_change_pct": _relative_change(
                base_stats["latency_mean_seconds"],
                candidate_stats["latency_mean_seconds"],
            ),
            "baseline_prompt_tokens_sample_count": base_stats[
                "prompt_tokens_sample_count"
            ],
            "candidate_prompt_tokens_sample_count": candidate_stats[
                "prompt_tokens_sample_count"
            ],
            "baseline_prompt_tokens_mean": base_stats["prompt_tokens_mean"],
            "candidate_prompt_tokens_mean": candidate_stats["prompt_tokens_mean"],
            "prompt_tokens_change": _difference(
                base_stats["prompt_tokens_mean"],
                candidate_stats["prompt_tokens_mean"],
            ),
            "prompt_tokens_change_pct": _relative_change(
                base_stats["prompt_tokens_mean"],
                candidate_stats["prompt_tokens_mean"],
            ),
            "baseline_completion_tokens_sample_count": base_stats[
                "completion_tokens_sample_count"
            ],
            "candidate_completion_tokens_sample_count": candidate_stats[
                "completion_tokens_sample_count"
            ],
            "baseline_completion_tokens_mean": base_stats["completion_tokens_mean"],
            "candidate_completion_tokens_mean": candidate_stats[
                "completion_tokens_mean"
            ],
            "completion_tokens_change": _difference(
                base_stats["completion_tokens_mean"],
                candidate_stats["completion_tokens_mean"],
            ),
            "completion_tokens_change_pct": _relative_change(
                base_stats["completion_tokens_mean"],
                candidate_stats["completion_tokens_mean"],
            ),
            "baseline_total_tokens_sample_count": base_stats[
                "total_tokens_sample_count"
            ],
            "candidate_total_tokens_sample_count": candidate_stats[
                "total_tokens_sample_count"
            ],
            "baseline_total_tokens_mean": base_stats["total_tokens_mean"],
            "candidate_total_tokens_mean": candidate_stats["total_tokens_mean"],
            "total_tokens_change": _difference(
                base_stats["total_tokens_mean"],
                candidate_stats["total_tokens_mean"],
            ),
            "total_tokens_change_pct": _relative_change(
                base_stats["total_tokens_mean"],
                candidate_stats["total_tokens_mean"],
            ),
        }
        rows.append(row)
        if status == "COMPATIBLE_PRIMARY":
            primary.append(row)
    return rows, primary


def _verification_status(
    baseline: list[dict[str, Any]],
    candidate: list[dict[str, Any]],
) -> str:
    baseline_values, baseline_missing, baseline_conflict = _verification_values(
        baseline
    )
    candidate_values, candidate_missing, candidate_conflict = _verification_values(
        candidate
    )
    if baseline_conflict or candidate_conflict:
        return "INCOMPATIBLE"
    for field in _VERIFICATION_COLUMNS:
        left = baseline_values[field]
        right = candidate_values[field]
        if left and right and left != right:
            return "INCOMPATIBLE"
    if baseline_missing or candidate_missing:
        return "UNVERIFIED"
    return "COMPATIBLE"


def _verification_values(
    rows: list[dict[str, Any]],
) -> tuple[dict[str, set[str]], bool, bool]:
    values = {field: set() for field in _VERIFICATION_COLUMNS}
    missing = False
    for row in rows:
        for field in _VERIFICATION_COLUMNS:
            value = (row.get(field) or "").strip()
            if not value:
                missing = True
            else:
                values[field].add(_canonical_value(field, value))
    conflict = any(len(field_values) > 1 for field_values in values.values())
    return values, missing, conflict


def _canonical_value(field: str, value: str) -> str:
    if field != "expected_structured_outcome":
        return value
    try:
        return json.dumps(json.loads(value), sort_keys=True, separators=(",", ":"))
    except json.JSONDecodeError:
        return value


def _case_statistics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    success_count = sum(bool(row["overall_success"]) for row in rows)
    provider_error_count = sum(is_provider_error(row) for row in rows)
    semantic_unclassified_failures = sum(
        not bool(row["overall_success"])
        and not (row.get("failure_classifications") or "").strip()
        for row in rows
    )
    semantic_rows = [
        row for row in rows if bool(row["overall_success"]) or is_semantic_failure(row)
    ]
    semantic_successes = sum(bool(row["overall_success"]) for row in semantic_rows)
    latency = _numeric_values(rows, "end_to_end_latency_seconds")
    prompt_tokens = _numeric_values(rows, "prompt_tokens")
    completion_tokens = _numeric_values(rows, "completion_tokens")
    total_tokens = [
        float(row["prompt_tokens"]) + float(row["completion_tokens"])
        for row in rows
        if row.get("prompt_tokens") not in (None, "")
        and row.get("completion_tokens") not in (None, "")
    ]
    return {
        "attempt_count": len(rows),
        "success_count": success_count,
        "operational_pass_rate": success_count / len(rows) if rows else None,
        "provider_error_count": provider_error_count,
        "semantic_attempt_count": len(semantic_rows),
        "semantic_only_pass_rate": (
            semantic_successes / len(semantic_rows)
            if semantic_rows and not semantic_unclassified_failures
            else None
        ),
        "semantic_unclassified_failure_count": semantic_unclassified_failures,
        "latency_sample_count": len(latency),
        "latency_mean_seconds": statistics.mean(latency) if latency else None,
        "prompt_tokens_sample_count": len(prompt_tokens),
        "prompt_tokens_mean": statistics.mean(prompt_tokens) if prompt_tokens else None,
        "completion_tokens_sample_count": len(completion_tokens),
        "completion_tokens_mean": (
            statistics.mean(completion_tokens) if completion_tokens else None
        ),
        "total_tokens_sample_count": len(total_tokens),
        "total_tokens_mean": statistics.mean(total_tokens) if total_tokens else None,
    }


def _numeric_values(rows: list[dict[str, Any]], name: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get(name, "")
        if value in (None, ""):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"Invalid numeric value in {name}: {value!r}") from error
        if not math.isfinite(number):
            raise ValueError(f"Non-finite numeric value in {name}: {value!r}")
        values.append(number)
    return values


def _outcome_classification(
    baseline_rate: float | None,
    candidate_rate: float | None,
) -> str:
    if baseline_rate is None or candidate_rate is None:
        return "MISSING_OBSERVATIONS"
    if candidate_rate > baseline_rate:
        return "OBSERVED_IMPROVEMENT"
    if candidate_rate < baseline_rate:
        return "OBSERVED_REGRESSION"
    if baseline_rate == candidate_rate == 1:
        return "UNCHANGED_SUCCESS"
    if baseline_rate == candidate_rate == 0:
        return "UNCHANGED_FAILURE"
    return "UNCHANGED_MIXED"


def _percentage_point_change(
    baseline_rate: float | None,
    candidate_rate: float | None,
) -> float | None:
    if baseline_rate is None or candidate_rate is None:
        return None
    return (candidate_rate - baseline_rate) * 100


def _difference(
    baseline_value: float | None, candidate_value: float | None
) -> float | None:
    if baseline_value is None or candidate_value is None:
        return None
    return candidate_value - baseline_value


def _relative_change(
    baseline_value: float | None,
    candidate_value: float | None,
) -> float | None:
    if baseline_value in (None, 0) or candidate_value is None:
        return None
    return (candidate_value - baseline_value) / baseline_value * 100


def _mean_case_rate(rows: list[dict[str, Any]], field: str) -> float | None:
    values = [row[field] for row in rows if row.get(field) is not None]
    return statistics.mean(values) if values else None


def _summarize_comparison(
    case_rows: list[dict[str, Any]],
    primary_rows: list[dict[str, Any]],
    baseline_diagnostics: dict[str, int],
    candidate_diagnostics: dict[str, int],
) -> dict[str, Any]:
    baseline_attempts = sum(row["baseline_attempt_count"] for row in primary_rows)
    candidate_attempts = sum(row["candidate_attempt_count"] for row in primary_rows)
    baseline_successes = sum(
        row["baseline_operational_success_count"] for row in primary_rows
    )
    candidate_successes = sum(
        row["candidate_operational_success_count"] for row in primary_rows
    )
    baseline_provider_errors = sum(
        row["baseline_provider_error_count"] for row in primary_rows
    )
    candidate_provider_errors = sum(
        row["candidate_provider_error_count"] for row in primary_rows
    )
    baseline_semantic_attempts = sum(
        row["baseline_semantic_attempt_count"] for row in primary_rows
    )
    candidate_semantic_attempts = sum(
        row["candidate_semantic_attempt_count"] for row in primary_rows
    )
    metric_pairs = {
        "latency": (
            "baseline_latency_mean_seconds",
            "candidate_latency_mean_seconds",
        ),
        "prompt_tokens": (
            "baseline_prompt_tokens_mean",
            "candidate_prompt_tokens_mean",
        ),
        "completion_tokens": (
            "baseline_completion_tokens_mean",
            "candidate_completion_tokens_mean",
        ),
        "total_tokens": (
            "baseline_total_tokens_mean",
            "candidate_total_tokens_mean",
        ),
        "semantic": (
            "baseline_semantic_only_pass_rate",
            "candidate_semantic_only_pass_rate",
        ),
    }
    summary: dict[str, Any] = {
        "comparison_basis": (
            "verified fingerprint-compatible matched cases; equal weight per case"
        ),
        "primary_matched_case_count": len(primary_rows),
        "descriptive_unverified_case_count": sum(
            row.get("comparison_status") == "UNVERIFIED_DESCRIPTIVE"
            for row in case_rows
        ),
        "incompatible_case_count": sum(
            row.get("comparison_status") == "INCOMPATIBLE" for row in case_rows
        ),
        "unmatched_baseline_only_case_count": sum(
            row.get("comparison_status") == "UNMATCHED_BASELINE_ONLY"
            for row in case_rows
        ),
        "unmatched_candidate_only_case_count": sum(
            row.get("comparison_status") == "UNMATCHED_CANDIDATE_ONLY"
            for row in case_rows
        ),
        "observed_improvement_count": sum(
            row.get("outcome_classification") == "OBSERVED_IMPROVEMENT"
            and row.get("comparison_status") == "COMPATIBLE_PRIMARY"
            for row in case_rows
        ),
        "observed_regression_count": sum(
            row.get("outcome_classification") == "OBSERVED_REGRESSION"
            and row.get("comparison_status") == "COMPATIBLE_PRIMARY"
            for row in case_rows
        ),
        "unchanged_success_count": sum(
            row.get("outcome_classification") == "UNCHANGED_SUCCESS"
            and row.get("comparison_status") == "COMPATIBLE_PRIMARY"
            for row in case_rows
        ),
        "unchanged_failure_count": sum(
            row.get("outcome_classification") == "UNCHANGED_FAILURE"
            and row.get("comparison_status") == "COMPATIBLE_PRIMARY"
            for row in case_rows
        ),
        "unchanged_mixed_count": sum(
            row.get("outcome_classification") == "UNCHANGED_MIXED"
            and row.get("comparison_status") == "COMPATIBLE_PRIMARY"
            for row in case_rows
        ),
        "baseline_attempt_count": baseline_attempts,
        "candidate_attempt_count": candidate_attempts,
        "baseline_operational_success_count": baseline_successes,
        "candidate_operational_success_count": candidate_successes,
        "baseline_provider_error_count": baseline_provider_errors,
        "candidate_provider_error_count": candidate_provider_errors,
        "baseline_semantic_attempt_count": baseline_semantic_attempts,
        "candidate_semantic_attempt_count": candidate_semantic_attempts,
        "baseline_case_weighted_operational_pass_rate": _mean_case_rate(
            primary_rows,
            "baseline_operational_pass_rate",
        ),
        "candidate_case_weighted_operational_pass_rate": _mean_case_rate(
            primary_rows,
            "candidate_operational_pass_rate",
        ),
        "case_weighted_operational_pass_rate_change_pp": _percentage_point_change(
            _mean_case_rate(primary_rows, "baseline_operational_pass_rate"),
            _mean_case_rate(primary_rows, "candidate_operational_pass_rate"),
        ),
        "baseline_attempt_weighted_operational_pass_rate": (
            baseline_successes / baseline_attempts if baseline_attempts else None
        ),
        "candidate_attempt_weighted_operational_pass_rate": (
            candidate_successes / candidate_attempts if candidate_attempts else None
        ),
        "duplicate_input_file_count": (
            baseline_diagnostics["duplicate_input_file_count"]
            + candidate_diagnostics["duplicate_input_file_count"]
        ),
        "duplicate_run_id_count": (
            baseline_diagnostics["duplicate_run_id_count"]
            + candidate_diagnostics["duplicate_run_id_count"]
        ),
        "duplicate_case_attempt_count": (
            baseline_diagnostics["duplicate_case_attempt_count"]
            + candidate_diagnostics["duplicate_case_attempt_count"]
        ),
        "significance_claim": "none; differences are observed descriptive changes",
    }
    for metric, (baseline_field, candidate_field) in metric_pairs.items():
        paired = [
            row
            for row in primary_rows
            if row.get(baseline_field) is not None
            and row.get(candidate_field) is not None
        ]
        baseline_mean = _mean_case_rate(paired, baseline_field)
        candidate_mean = _mean_case_rate(paired, candidate_field)
        summary[f"{metric}_paired_case_count"] = len(paired)
        summary[f"baseline_case_weighted_{metric}_mean"] = baseline_mean
        summary[f"candidate_case_weighted_{metric}_mean"] = candidate_mean
        if metric == "semantic":
            summary["baseline_semantic_sample_count"] = sum(
                row["baseline_semantic_attempt_count"] for row in primary_rows
            )
            summary["candidate_semantic_sample_count"] = sum(
                row["candidate_semantic_attempt_count"] for row in primary_rows
            )
            summary["case_weighted_semantic_pass_rate_change_pp"] = (
                _percentage_point_change(baseline_mean, candidate_mean)
            )
        else:
            if metric == "latency":
                sample_field = "latency_sample_count"
            elif metric == "prompt_tokens":
                sample_field = "prompt_tokens_sample_count"
            elif metric == "completion_tokens":
                sample_field = "completion_tokens_sample_count"
            else:
                sample_field = "total_tokens_sample_count"
            summary[f"baseline_{metric}_sample_count"] = sum(
                row[f"baseline_{sample_field}"] for row in primary_rows
            )
            summary[f"candidate_{metric}_sample_count"] = sum(
                row[f"candidate_{sample_field}"] for row in primary_rows
            )
            summary[f"{metric}_mean_change"] = _difference(
                baseline_mean,
                candidate_mean,
            )
            summary[f"{metric}_mean_change_pct"] = _relative_change(
                baseline_mean,
                candidate_mean,
            )
    return summary


def _empty_comparison_row() -> dict[str, str]:
    return {"case_id": "", "comparison_status": "NO_MATCHED_CASES"}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Compare sales-agent detailed evaluation CSVs offline."
    )
    parser.add_argument(
        "--baseline",
        nargs="+",
        required=True,
        type=Path,
        help="One or more baseline detailed CSV reports.",
    )
    parser.add_argument(
        "--candidate",
        nargs="+",
        required=True,
        type=Path,
        help="One or more candidate detailed CSV reports.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("evaluation-results"),
        help="Directory for comparison CSV reports.",
    )
    args = parser.parse_args()
    try:
        case_path, summary_path, summary = compare_reports(
            tuple(args.baseline),
            tuple(args.candidate),
            args.output_dir,
        )
    except ValueError as error:
        parser.error(str(error))
    print(
        "Compared "
        f"{summary['primary_matched_case_count']} verified compatible matched cases, "
        f"{summary['descriptive_unverified_case_count']} descriptive unverified cases; "
        f"{summary['observed_improvement_count']} observed improvements and "
        f"{summary['observed_regression_count']} observed regressions."
    )
    print(f"Case comparison CSV: {case_path}")
    print(f"Comparison summary CSV: {summary_path}")


if __name__ == "__main__":
    main()

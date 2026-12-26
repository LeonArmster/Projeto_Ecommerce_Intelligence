import csv

import pytest

from ecommerce_intelligence.ai.compare_sales_agent_evaluations import compare_reports


def _detail_row(
    case_number: int,
    success: bool,
    run_id: str,
    *,
    reference_date: str = "2026-03-15",
    failure: str = "",
) -> dict[str, str]:
    return {
        "case_id": f"case-{case_number:02d}",
        "category": "synthetic",
        "question": f"Synthetic question {case_number}",
        "reference_date": reference_date,
        "expected_structured_outcome": '{"expected":true}',
        "dataset_fingerprint": "dataset-v1",
        "fixture_fingerprint": "fixtures-v1",
        "overall_success": str(success),
        "failure_classifications": failure,
        "run_id": run_id,
        "end_to_end_latency_seconds": "1.5",
        "prompt_tokens": "12",
        "completion_tokens": "8",
    }


def _write_report(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_historical_baseline_candidate_comparison_reproduces_observed_changes(
    tmp_path,
):
    baseline = _write_report(
        tmp_path / "baseline.csv",
        [
            _detail_row(
                number,
                number <= 23,
                "baseline-run",
                failure="" if number <= 23 else "WRONG_RESULT",
            )
            for number in range(1, 31)
        ],
    )
    candidate = _write_report(
        tmp_path / "candidate.csv",
        [
            _detail_row(
                number,
                number <= 28,
                "candidate-run",
                failure="" if number <= 28 else "WRONG_RESULT",
            )
            for number in range(1, 31)
        ],
    )

    _, _, summary = compare_reports(
        (baseline, baseline),
        (candidate,),
        tmp_path / "out",
    )

    assert summary["primary_matched_case_count"] == 30
    assert summary["unchanged_success_count"] == 23
    assert summary["unchanged_failure_count"] == 2
    assert summary["observed_improvement_count"] == 5
    assert summary["observed_regression_count"] == 0
    assert summary["case_weighted_operational_pass_rate_change_pp"] == pytest.approx(
        16.6666666667
    )
    assert summary["baseline_attempt_count"] == 30
    assert summary["candidate_attempt_count"] == 30
    assert summary["duplicate_input_file_count"] == 1
    assert "none" in summary["significance_claim"]


def test_comparison_weights_matched_cases_equally_across_repeat_counts(tmp_path):
    baseline_first = _write_report(
        tmp_path / "base-1.csv",
        [
            _detail_row(1, True, "base-1"),
            _detail_row(2, False, "base-1", failure="WRONG_RESULT"),
        ],
    )
    baseline_second = _write_report(
        tmp_path / "base-2.csv",
        [_detail_row(2, False, "base-2", failure="WRONG_RESULT")],
    )
    candidate_first = _write_report(
        tmp_path / "candidate-1.csv",
        [
            _detail_row(1, True, "candidate-1"),
            _detail_row(2, False, "candidate-1", failure="WRONG_RESULT"),
        ],
    )
    candidate_second = _write_report(
        tmp_path / "candidate-2.csv",
        [_detail_row(1, True, "candidate-2")],
    )

    _, _, summary = compare_reports(
        (baseline_first, baseline_second),
        (candidate_first, candidate_second),
        tmp_path / "out",
    )

    assert summary["baseline_attempt_count"] == 3
    assert summary["candidate_attempt_count"] == 3
    assert summary["case_weighted_operational_pass_rate_change_pp"] == pytest.approx(0)


def test_legacy_reports_are_descriptive_unverified_not_primary(tmp_path):
    baseline = _write_report(
        tmp_path / "legacy-base.csv",
        [{"case_id": "case-01", "overall_success": "True"}],
    )
    candidate = _write_report(
        tmp_path / "legacy-candidate.csv",
        [
            {"case_id": "case-01", "overall_success": "False"},
            {"case_id": "case-02", "overall_success": "True"},
        ],
    )

    case_path, _, summary = compare_reports(
        (baseline,),
        (candidate,),
        tmp_path / "out",
    )
    with case_path.open(encoding="utf-8-sig", newline="") as source:
        case_rows = list(csv.DictReader(source))

    assert summary["primary_matched_case_count"] == 0
    assert summary["descriptive_unverified_case_count"] == 1
    assert summary["unmatched_candidate_only_case_count"] == 1
    assert case_rows[0]["comparison_status"] == "UNVERIFIED_DESCRIPTIVE"
    assert case_rows[0]["outcome_classification"] == "OBSERVED_REGRESSION"
    assert case_rows[0]["baseline_semantic_only_pass_rate"] == "1.0"
    assert case_rows[0]["candidate_semantic_only_pass_rate"] == ""
    assert case_rows[0]["baseline_semantic_unclassified_failure_count"] == "0"
    assert case_rows[0]["candidate_semantic_unclassified_failure_count"] == "1"
    assert case_rows[1]["comparison_status"] == "UNMATCHED_CANDIDATE_ONLY"


def test_missing_fingerprints_are_descriptive_legacy_not_verified(tmp_path):
    baseline_row = _detail_row(1, True, "base")
    candidate_row = _detail_row(1, False, "candidate")
    for row in (baseline_row, candidate_row):
        row.pop("dataset_fingerprint")
        row.pop("fixture_fingerprint")
    baseline = _write_report(tmp_path / "legacy-base.csv", [baseline_row])
    candidate = _write_report(tmp_path / "legacy-candidate.csv", [candidate_row])

    case_path, _, summary = compare_reports(
        (baseline,),
        (candidate,),
        tmp_path / "out",
    )
    with case_path.open(encoding="utf-8-sig", newline="") as source:
        case_row = next(csv.DictReader(source))

    assert summary["primary_matched_case_count"] == 0
    assert summary["descriptive_unverified_case_count"] == 1
    assert case_row["comparison_status"] == "UNVERIFIED_DESCRIPTIVE"
    assert case_row["outcome_classification"] == "OBSERVED_REGRESSION"


@pytest.mark.parametrize("fingerprint", ["dataset_fingerprint", "fixture_fingerprint"])
def test_fingerprint_mismatch_is_incompatible(tmp_path, fingerprint):
    baseline_row = _detail_row(1, True, "base")
    candidate_row = _detail_row(1, False, "candidate")
    candidate_row[fingerprint] = "different"
    baseline = _write_report(tmp_path / "base.csv", [baseline_row])
    candidate = _write_report(tmp_path / "candidate.csv", [candidate_row])

    case_path, _, summary = compare_reports(
        (baseline,),
        (candidate,),
        tmp_path / "out",
    )
    with case_path.open(encoding="utf-8-sig", newline="") as source:
        case_row = next(csv.DictReader(source))

    assert summary["primary_matched_case_count"] == 0
    assert summary["incompatible_case_count"] == 1
    assert case_row["comparison_status"] == "INCOMPATIBLE"


def test_reference_date_mismatch_is_incompatible(tmp_path):
    baseline = _write_report(
        tmp_path / "base.csv",
        [_detail_row(1, True, "base", reference_date="2026-03-15")],
    )
    candidate = _write_report(
        tmp_path / "candidate.csv",
        [_detail_row(1, False, "candidate", reference_date="2026-03-16")],
    )

    case_path, _, summary = compare_reports(
        (baseline,),
        (candidate,),
        tmp_path / "out",
    )
    with case_path.open(encoding="utf-8-sig", newline="") as source:
        case_row = next(csv.DictReader(source))

    assert summary["incompatible_case_count"] == 1
    assert summary["primary_matched_case_count"] == 0
    assert case_row["comparison_status"] == "INCOMPATIBLE"


def test_duplicate_run_ids_and_case_attempts_are_reported_not_counted_twice(
    tmp_path,
):
    first = _write_report(
        tmp_path / "first.csv",
        [_detail_row(1, True, "shared-run")],
    )
    repeated = _write_report(
        tmp_path / "repeated.csv",
        [_detail_row(1, True, "shared-run")],
    )
    candidate = _write_report(
        tmp_path / "candidate.csv",
        [_detail_row(1, True, "candidate-run")],
    )

    _, _, summary = compare_reports(
        (first, repeated),
        (candidate,),
        tmp_path / "out",
    )

    assert summary["duplicate_run_id_count"] == 1
    assert summary["duplicate_case_attempt_count"] == 1
    assert summary["baseline_attempt_count"] == 1


def test_missing_tokens_and_zero_baselines_have_explicit_sample_counts(tmp_path):
    baseline_row = _detail_row(1, True, "base")
    baseline_row.update(
        end_to_end_latency_seconds="0",
        prompt_tokens="",
        completion_tokens="",
    )
    candidate_row = _detail_row(1, True, "candidate")
    candidate_row.update(
        end_to_end_latency_seconds="2",
        prompt_tokens="10",
        completion_tokens="5",
    )
    baseline = _write_report(tmp_path / "base.csv", [baseline_row])
    candidate = _write_report(tmp_path / "candidate.csv", [candidate_row])

    _, _, summary = compare_reports(
        (baseline,),
        (candidate,),
        tmp_path / "out",
    )

    assert summary["baseline_latency_sample_count"] == 1
    assert summary["candidate_latency_sample_count"] == 1
    assert summary["latency_mean_change"] == pytest.approx(2)
    assert summary["latency_mean_change_pct"] is None
    assert summary["baseline_prompt_tokens_sample_count"] == 0
    assert summary["candidate_prompt_tokens_sample_count"] == 1
    assert summary["prompt_tokens_mean_change"] is None
    assert summary["baseline_total_tokens_sample_count"] == 0
    assert summary["candidate_total_tokens_sample_count"] == 1


def test_comparison_cli_accepts_historical_detailed_csvs(
    tmp_path,
    monkeypatch,
):
    import sys

    import ecommerce_intelligence.ai.compare_sales_agent_evaluations as cli

    baseline = _write_report(
        tmp_path / "legacy-base.csv",
        [{"case_id": "case-01", "overall_success": "True"}],
    )
    candidate = _write_report(
        tmp_path / "legacy-candidate.csv",
        [{"case_id": "case-01", "overall_success": "False"}],
    )
    output_dir = tmp_path / "output"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compare_sales_agent_evaluations",
            "--baseline",
            str(baseline),
            "--candidate",
            str(candidate),
            "--output-dir",
            str(output_dir),
        ],
    )

    cli.main()

    assert len(list(output_dir.glob("sales-agent-comparison-summary-*.csv"))) == 1

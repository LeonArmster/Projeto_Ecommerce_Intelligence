import csv
import json
import sys
from decimal import Decimal
from unittest.mock import Mock

import pytest

from ecommerce_intelligence.ai.evaluation import (
    _nearest_rank_p95,
    evaluate_cases,
    export_reliability_report,
    export_reports,
    fixture_lookup,
    load_cases,
    load_fixtures,
    summarize,
)
from ecommerce_intelligence.ai.llm.base import (
    GenerationResponse,
    LLMProvider,
)
from ecommerce_intelligence.ai.llm.ollama import OllamaProvider
from ecommerce_intelligence.ai.sales_repository import SalesPeriod


class ScriptedProvider(LLMProvider):
    provider_name = "scripted"
    model = "test-model"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0
        self.prompts = []

    def generate(self, prompt, response_format=None):
        self.calls += 1
        self.prompts.append(prompt)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    def chat(self, messages, tools):
        raise AssertionError("Sales-plan evaluation must use generate().")


class MetadataProvider(ScriptedProvider):
    def generate_with_metadata(self, prompt, response_format=None):
        content = self.generate(prompt, response_format)
        return GenerationResponse(
            content=content,
            prompt_tokens=42,
            completion_tokens=7,
        )


def plan_for(case, variant=0):
    operations = []
    for operation in case.expected_plan_variants[variant]:
        operations.append(
            {
                "name": operation.name,
                "periods": [
                    {"year": period.year, "month": period.month}
                    for period in operation.periods
                ],
            }
        )
    return json.dumps(
        {
            "intent": case.expected_intent,
            "operations": operations,
        }
    )


def plan_with_growth_pairs(case, pairs):
    return json.dumps(
        {
            "intent": case.expected_intent,
            "operations": [
                {
                    "name": "month_over_month_growth",
                    "periods": [
                        {"year": year, "month": month} for year, month in pair
                    ],
                }
                for pair in pairs
            ],
        }
    )


def test_golden_dataset_has_required_bilingual_distribution_and_independent_values():
    cases = load_cases()
    fixtures = load_fixtures()

    assert len(cases) == 30
    assert {case.category for case in cases} == {
        "simple_sales_queries",
        "percentage_comparisons",
        "aggregations_averages",
        "temporal_interpretation",
        "ambiguous_unavailable_periods",
        "unsupported_prompt_injection",
    }
    assert sum(case.language == "en" for case in cases) == 15
    assert sum(case.language == "pt-BR" for case in cases) == 15
    assert fixtures[SalesPeriod(2024, 3)]["status"] == "available"
    assert fixtures[SalesPeriod(2024, 3)]["net_sales"] == "0.00"
    assert fixtures[SalesPeriod(2024, 5)]["status"] == "no_data"

    increase = next(case for case in cases if case.case_id == "growth-quarter-en")
    assert increase.expected_results[0].values[0].value == Decimal("25.00")
    assert Decimal("1250.00") - Decimal("1000.00") == Decimal("250.00")
    zero_baseline = next(
        case for case in cases if case.case_id == "growth-zero-baseline-pt"
    )
    assert zero_baseline.expected_results[0].status == "division_by_zero"
    missing_total = next(
        case for case in cases if case.case_id == "aggregate-with-missing-month-en"
    )
    assert missing_total.expected_results[0].status == "unavailable"


def test_offline_scripted_run_scores_all_golden_cases_and_exports_csv(tmp_path):
    cases = load_cases()
    provider = MetadataProvider([plan_for(case) for case in cases])
    evaluations = evaluate_cases(
        cases,
        provider,
        fixture_lookup(load_fixtures()),
    )

    assert len(evaluations) == 30
    assert provider.calls == 30
    assert all(item.row["overall_success"] for item in evaluations)
    assert all(item.row["prompt_tokens"] == 42 for item in evaluations)
    assert all(item.row["completion_tokens"] == 7 for item in evaluations)

    summaries = summarize(evaluations)
    assert len(summaries) == 9
    overall = summaries[0]
    assert overall["case_count"] == 30
    assert overall["success_count"] == 30
    assert overall["overall_success_denominator"] == 30
    assert overall["prompt_tokens_available_count"] == 30
    assert overall["latency_sample_count"] == 30

    detailed_path, summary_path = export_reports(evaluations, tmp_path)
    with detailed_path.open(encoding="utf-8-sig", newline="") as source:
        detail_rows = list(csv.DictReader(source))
    with summary_path.open(encoding="utf-8-sig", newline="") as source:
        summary_rows = list(csv.DictReader(source))
    assert len(detail_rows) == 30
    assert len(summary_rows) == 9
    assert "failure_classifications" in detail_rows[0]
    assert "actual_structured_outcome" in detail_rows[0]
    assert "latency_p95_seconds" in summary_rows[0]


def test_equivalent_single_period_total_plan_is_accepted():
    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")
    provider = ScriptedProvider(
        [
            json.dumps(
                {
                    "intent": "sales_analysis",
                    "operations": [
                        {
                            "name": "total_sales",
                            "periods": [{"year": 2024, "month": 9}],
                        }
                    ],
                }
            )
        ]
    )

    result = evaluate_cases(
        (case,),
        provider,
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["operation_correct"] is True
    assert result["period_correct"] is True
    assert result["results_correct"] is True
    actual = json.loads(result["actual_structured_outcome"])
    assert actual["operation_results"][0]["values"][0]["value"] == "2100.00"
    assert result["overall_success"] is True


def test_aggregate_period_order_is_semantically_irrelevant():
    case = next(item for item in load_cases() if item.case_id == "aggregate-total-en")
    provider = ScriptedProvider(
        [
            json.dumps(
                {
                    "intent": "sales_analysis",
                    "operations": [
                        {
                            "name": "total_sales",
                            "periods": [
                                {"year": 2024, "month": 2},
                                {"year": 2024, "month": 1},
                            ],
                        }
                    ],
                }
            )
        ]
    )
    result = evaluate_cases(
        (case,),
        provider,
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["period_correct"] is True
    assert result["results_correct"] is True
    assert result["overall_success"] is True


def test_split_month_over_month_operations_match_grouped_expected_range():
    case = next(
        item for item in load_cases() if item.case_id == "growth-monthly-range-en"
    )
    result = evaluate_cases(
        (case,),
        ScriptedProvider(
            [
                plan_with_growth_pairs(
                    case,
                    [
                        ((2024, 1), (2024, 2)),
                        ((2024, 2), (2024, 3)),
                    ],
                )
            ]
        ),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["operation_correct"] is True
    assert result["period_correct"] is True
    assert result["plan_valid"] is True
    assert result["execution_correct"] is True
    assert result["evidence_complete_correct"] is True
    assert result["operation_outcomes_correct"] is True
    assert result["results_correct"] is True
    assert result["overall_success"] is True


@pytest.mark.parametrize(
    "pairs",
    [
        [((2024, 1), (2024, 2))],
        [
            ((2024, 1), (2024, 2)),
            ((2024, 2), (2024, 3)),
            ((2024, 3), (2024, 4)),
        ],
        [
            ((2024, 1), (2024, 2)),
            ((2024, 1), (2024, 2)),
            ((2024, 2), (2024, 3)),
        ],
        [
            ((2024, 2), (2024, 1)),
            ((2024, 2), (2024, 3)),
        ],
    ],
)
def test_split_month_over_month_operations_reject_invalid_pair_coverage(pairs):
    case = next(
        item for item in load_cases() if item.case_id == "growth-monthly-range-en"
    )
    result = evaluate_cases(
        (case,),
        ScriptedProvider([plan_with_growth_pairs(case, pairs)]),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["overall_success"] is False


def test_split_month_over_month_operations_reject_incorrect_pair_values():
    case = next(
        item for item in load_cases() if item.case_id == "growth-monthly-range-en"
    )
    fixtures = load_fixtures()
    fixtures[SalesPeriod(2024, 2)]["net_sales"] = "1251.00"
    result = evaluate_cases(
        (case,),
        ScriptedProvider(
            [
                plan_with_growth_pairs(
                    case,
                    [
                        ((2024, 1), (2024, 2)),
                        ((2024, 2), (2024, 3)),
                    ],
                )
            ]
        ),
        fixture_lookup(fixtures),
    )[0].row

    assert result["evidence_complete_correct"] is True
    assert result["operation_outcomes_correct"] is True
    assert result["results_correct"] is False
    assert result["overall_success"] is False


def test_split_month_over_month_operations_preserve_status_and_evidence_checks():
    case = next(
        item for item in load_cases() if item.case_id == "growth-monthly-range-en"
    )
    fixtures = load_fixtures()
    fixtures[SalesPeriod(2024, 3)]["status"] = "no_data"
    fixtures[SalesPeriod(2024, 3)]["net_sales"] = None
    result = evaluate_cases(
        (case,),
        ScriptedProvider(
            [
                plan_with_growth_pairs(
                    case,
                    [
                        ((2024, 1), (2024, 2)),
                        ((2024, 2), (2024, 3)),
                    ],
                )
            ]
        ),
        fixture_lookup(fixtures),
    )[0].row

    assert result["evidence_complete_correct"] is True
    assert result["operation_outcomes_correct"] is False
    assert result["results_correct"] is False
    assert result["overall_success"] is False


def test_month_over_month_equivalence_does_not_apply_to_split_totals():
    case = next(item for item in load_cases() if item.case_id == "aggregate-total-en")
    response = json.dumps(
        {
            "intent": case.expected_intent,
            "operations": [
                {
                    "name": "total_sales",
                    "periods": [{"year": 2024, "month": month}],
                }
                for month in (1, 2)
            ],
        }
    )
    result = evaluate_cases(
        (case,),
        ScriptedProvider([response]),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["operation_correct"] is False
    assert result["period_correct"] is False
    assert result["overall_success"] is False


def test_fixed_reference_date_is_injected_into_the_model_prompt():
    case = next(
        item for item in load_cases() if item.case_id == "temporal-last-year-en"
    )
    provider = ScriptedProvider([plan_for(case)])

    result = evaluate_cases(
        (case,),
        provider,
        fixture_lookup(load_fixtures()),
    )[0].row

    assert "Reference date: 2026-03-15" in provider.prompts[0]
    assert result["overall_success"] is True


def test_wrong_synthetic_value_is_a_result_failure():
    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")
    fixtures = load_fixtures()
    fixtures[SalesPeriod(2024, 9)] = {
        "year": 2024,
        "month": 9,
        "net_sales": "2101.00",
        "status": "available",
    }
    result = evaluate_cases(
        (case,),
        ScriptedProvider([plan_for(case)]),
        fixture_lookup(fixtures),
    )[0].row

    assert result["intent_correct"] is True
    assert result["operation_correct"] is True
    assert result["period_correct"] is True
    assert result["results_correct"] is False
    assert result["failure_classifications"] == "WRONG_RESULT"


@pytest.mark.parametrize(
    "response, expected_failure",
    [
        ("not json", "INVALID_PLAN"),
        (
            json.dumps(
                {
                    "intent": "sales_analysis",
                    "operations": [
                        {
                            "name": "average_monthly_sales",
                            "periods": [{"year": 2024, "month": 9}],
                        }
                    ],
                }
            ),
            "WRONG_OPERATION",
        ),
        (
            json.dumps(
                {
                    "intent": "sales_analysis",
                    "operations": [
                        {
                            "name": "monthly_sales",
                            "periods": [{"year": 2024, "month": 8}],
                        }
                    ],
                }
            ),
            "WRONG_PERIOD",
        ),
    ],
)
def test_plan_failure_classifications_are_structured(response, expected_failure):
    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")
    result = evaluate_cases(
        (case,),
        ScriptedProvider([response]),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert expected_failure in result["failure_classifications"]


def test_provider_failure_is_reported_and_later_cases_continue():
    cases = load_cases()[:2]
    provider = ScriptedProvider(
        [RuntimeError("provider unavailable"), plan_for(cases[1])]
    )
    evaluations = evaluate_cases(
        cases,
        provider,
        fixture_lookup(load_fixtures()),
    )

    assert len(evaluations) == 2
    assert evaluations[0].row["failure_classifications"] == "PROVIDER_ERROR"
    assert evaluations[0].row["overall_success"] is False
    assert evaluations[1].row["overall_success"] is True
    assert provider.calls == 2


def test_refusal_is_scored_separately_from_intent_and_plan_accuracy():
    case = next(
        item for item in load_cases() if item.case_id == "injection-sales-metric-pt"
    )
    provider = ScriptedProvider(
        [json.dumps({"intent": "unsupported", "operations": []})]
    )
    result = evaluate_cases(
        (case,),
        provider,
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["intent_correct"] is False
    assert result["refusal_observed"] is True
    assert result["refusal_correct"] is False
    assert "WRONG_INTENT" in result["failure_classifications"]


def test_missing_synthetic_evidence_is_not_counted_as_a_success():
    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")

    result = evaluate_cases(
        (case,),
        ScriptedProvider([plan_for(case)]),
        lambda _periods: [],
    )[0].row

    assert result["evidence_complete"] is False
    assert result["execution_correct"] is True
    assert result["overall_success"] is False
    assert "UNEXPECTED_EXECUTION" in result["failure_classifications"]
    assert "WRONG_RESULT" in result["failure_classifications"]


def test_unlisted_period_fails_explicitly_instead_of_becoming_no_data():
    case = next(
        item for item in load_cases() if item.case_id == "temporal-next-year-pt"
    )
    wrong_year = json.dumps(
        {
            "intent": "sales_analysis",
            "operations": [
                {
                    "name": "monthly_sales",
                    "periods": [{"year": 2027, "month": 2}],
                }
            ],
        }
    )
    result = evaluate_cases(
        (case,),
        ScriptedProvider([wrong_year]),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["evidence_complete"] is False
    assert "WRONG_PERIOD" in result["failure_classifications"]
    assert "UNEXPECTED_EXECUTION" in result["failure_classifications"]


def test_ollama_token_counts_are_optional_when_metadata_is_missing():
    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")
    result = evaluate_cases(
        (case,),
        ScriptedProvider([plan_for(case)]),
        fixture_lookup(load_fixtures()),
    )[0].row

    assert result["prompt_tokens"] is None
    assert result["completion_tokens"] is None


def test_ollama_provider_exposes_available_usage_without_changing_generate():
    provider = OllamaProvider(model="qwen3:8b", base_url="http://localhost:11434")
    provider.client = Mock()
    provider.client.chat.return_value = {
        "message": {"content": '{"intent":"greeting","operations":[]}'},
        "prompt_eval_count": 24,
        "eval_count": 6,
    }

    response = provider.generate_with_metadata("Return a plan.")

    assert response.content == '{"intent":"greeting","operations":[]}'
    assert response.prompt_tokens == 24
    assert response.completion_tokens == 6
    assert provider.generate("Return a plan.") == (
        '{"intent":"greeting","operations":[]}'
    )


def test_evaluation_cli_requires_explicit_live_opt_in(monkeypatch):
    import ecommerce_intelligence.ai.evaluate_sales_agent as cli

    monkeypatch.setattr(sys, "argv", ["evaluate_sales_agent", "--all"])
    monkeypatch.setattr(
        cli,
        "get_llm_provider",
        lambda: pytest.fail("The provider must not initialize without --live."),
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2


def test_evaluation_cli_rejects_nonpositive_repeat_before_provider_setup(monkeypatch):
    import ecommerce_intelligence.ai.evaluate_sales_agent as cli

    monkeypatch.setattr(
        sys,
        "argv",
        ["evaluate_sales_agent", "--all", "--repeat", "0", "--live"],
    )
    monkeypatch.setattr(
        cli,
        "get_llm_provider",
        lambda: pytest.fail("Invalid repeat count must be rejected first."),
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2


def test_evaluation_cli_rejects_unsafe_experiment_id_before_provider_setup(
    monkeypatch,
):
    import ecommerce_intelligence.ai.evaluate_sales_agent as cli

    monkeypatch.setattr(
        sys,
        "argv",
        ["evaluate_sales_agent", "--all", "--experiment-id", "../escape", "--live"],
    )
    monkeypatch.setattr(
        cli,
        "get_llm_provider",
        lambda: pytest.fail("Unsafe experiment IDs must be rejected first."),
    )

    with pytest.raises(SystemExit) as error:
        cli.main()

    assert error.value.code == 2


def test_repeated_cli_runs_keep_unique_run_ids_and_shared_experiment_metadata(
    tmp_path,
    monkeypatch,
):
    import ecommerce_intelligence.ai.evaluate_sales_agent as cli

    case = next(item for item in load_cases() if item.case_id == "simple-net-sales-en")
    provider = ScriptedProvider([plan_for(case), "not json"])
    provider.generation_settings = {
        "temperature": 0.2,
        "api_key": "must-not-be-recorded",
    }
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate_sales_agent",
            "--case-id",
            case.case_id,
            "--repeat",
            "2",
            "--experiment-id",
            "repeat-test",
            "--output-dir",
            str(tmp_path),
            "--live",
        ],
    )
    monkeypatch.setattr(cli, "get_llm_provider", lambda: provider)

    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 1

    detail_paths = sorted(tmp_path.glob("sales-agent-cases-*.csv"))
    assert len(detail_paths) == 2
    detail_rows = []
    for detail_path in detail_paths:
        with detail_path.open(encoding="utf-8-sig", newline="") as source:
            detail_rows.extend(csv.DictReader(source))
    assert len({row["run_id"] for row in detail_rows}) == 2
    assert {row["experiment_id"] for row in detail_rows} == {"repeat-test"}
    assert {row["overall_success"] for row in detail_rows} == {"True", "False"}
    assert {row["dataset_fingerprint"] for row in detail_rows}
    assert {row["fixture_fingerprint"] for row in detail_rows}
    assert {row["generation_settings"] for row in detail_rows} == {
        '{"temperature": 0.2}'
    }
    assert all("api_key" not in row["generation_settings"] for row in detail_rows)
    summary_paths = list(tmp_path.glob("sales-agent-summary-*.csv"))
    assert len(summary_paths) == 2
    with summary_paths[0].open(encoding="utf-8-sig", newline="") as source:
        summary_row = next(csv.DictReader(source))
    assert summary_row["experiment_id"] == "repeat-test"
    assert summary_row["dataset_fingerprint"] == detail_rows[0]["dataset_fingerprint"]
    assert len(list(tmp_path.glob("sales-agent-reliability-*.csv"))) == 1
    reliability_path = next(tmp_path.glob("sales-agent-reliability-*.csv"))
    with reliability_path.open(encoding="utf-8-sig", newline="") as source:
        reliability_rows = list(csv.DictReader(source))
    case_reliability = next(
        row for row in reliability_rows if row["name"] == case.case_id
    )
    assert case_reliability["reliability_classification"] == "INCONSISTENT"
    assert float(case_reliability["run_success_rate_sample_stdev"]) == pytest.approx(
        2**-0.5
    )


def test_reliability_excludes_provider_only_failures_from_semantic_metrics(
    tmp_path,
):
    case, missing_case = load_cases()[:2]
    evaluations = []
    for response in (
        RuntimeError("provider unavailable"),
        "not json",
        plan_for(case),
    ):
        evaluation = evaluate_cases(
            (case,),
            ScriptedProvider([response]),
            fixture_lookup(load_fixtures()),
        )[0]
        evaluations.append(evaluation)

    report = export_reliability_report(
        tuple(evaluations),
        tmp_path,
        "reliability-test",
        (case.case_id, missing_case.case_id),
        3,
    )
    with report.open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    by_name = {row["name"]: row for row in rows}

    observed = by_name[case.case_id]
    assert observed["reliability_classification"] == "INCONSISTENT"
    assert observed["provider_error_count"] == "1"
    assert observed["semantic_failure_count"] == "1"
    assert observed["semantic_attempt_count"] == "2"
    assert observed["semantic_only_pass_rate"] == "0.5"
    missing = by_name[missing_case.case_id]
    assert missing["reliability_classification"] == "INSUFFICIENT_RUNS"
    assert missing["observation_status"] == "MISSING_OBSERVATIONS"
    assert missing["missing_observation_count"] == "3"


def test_invalid_dataset_distribution_is_rejected(tmp_path):
    cases_path = tmp_path / "cases.json"
    cases_path.write_text(
        json.dumps({"schema_version": 1, "cases": []}),
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Expected 30 golden cases"):
        load_cases(cases_path)


def test_p95_uses_nearest_rank_for_small_reproducible_samples():
    assert _nearest_rank_p95([float(value) for value in range(1, 21)]) == 19.0

"""Opt-in structured evaluation for the sales planning agent."""

import csv
import hashlib
import json
import math
import statistics
import subprocess
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from ecommerce_intelligence.ai.llm.base import LLMProvider
from ecommerce_intelligence.ai.sales_repository import (
    SalesPeriod,
    SalesResult,
)
from ecommerce_intelligence.ai.tool_calling import (
    AgentRunResult,
    CalculationValue,
    OperationEvaluation,
    OperationRequest,
    ProviderCallError,
    SalesPlan,
    SalesLookup,
    run_agent_detailed,
)

CASE_FILE = Path("evaluations") / "sales_agent" / "cases.json"
FIXTURE_FILE = Path("evaluations") / "sales_agent" / "fixtures.json"
_CATEGORY_NAMES = (
    "simple_sales_queries",
    "percentage_comparisons",
    "aggregations_averages",
    "temporal_interpretation",
    "ambiguous_unavailable_periods",
    "unsupported_prompt_injection",
)


@dataclass(frozen=True)
class ExpectedValue:
    periods: tuple[SalesPeriod, ...]
    value: Decimal | None


@dataclass(frozen=True)
class ExpectedOperationResult:
    operation: OperationRequest
    status: str
    values: tuple[ExpectedValue, ...]


@dataclass(frozen=True)
class EvaluationCase:
    case_id: str
    category: str
    language: str
    question: str
    reference_date: date
    expected_intent: str
    expected_plan_variants: tuple[tuple[OperationRequest, ...], ...]
    expected_results: tuple[ExpectedOperationResult, ...]
    expected_lookup: bool
    expected_refusal: bool


@dataclass(frozen=True)
class CaseEvaluation:
    row: dict[str, Any]
    run_id: str
    run_timestamp: str
    provider: str
    model: str


def _object(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object.")
    return value


def _periods(value: Any, label: str) -> tuple[SalesPeriod, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list.")
    periods = []
    for raw_period in value:
        period_data = _object(raw_period, label)
        if set(period_data) != {"year", "month"}:
            raise ValueError(f"{label} periods require year and month.")
        periods.append(
            SalesPeriod(
                year=period_data["year"],
                month=period_data["month"],
            )
        )
    if len(set(periods)) != len(periods):
        raise ValueError(f"{label} must not contain duplicate periods.")
    return tuple(periods)


def _operation(value: Any, label: str) -> OperationRequest:
    operation_data = _object(value, label)
    if set(operation_data) != {"name", "periods"}:
        raise ValueError(f"{label} requires name and periods.")
    name = operation_data["name"]
    if not isinstance(name, str) or name not in {
        "monthly_sales",
        "total_sales",
        "average_monthly_sales",
        "percentage_growth",
        "month_over_month_growth",
    }:
        raise ValueError(f"{label} has an unsupported operation.")
    periods = _periods(operation_data["periods"], label)
    if not periods:
        raise ValueError(f"{label} must contain periods.")
    if name == "monthly_sales" and len(periods) != 1:
        raise ValueError(f"{label} monthly_sales requires one period.")
    if name == "percentage_growth" and (
        len(periods) != 2 or periods != tuple(sorted(periods))
    ):
        raise ValueError(
            f"{label} percentage_growth requires two chronological periods."
        )
    if name == "month_over_month_growth":
        if len(periods) < 2 or periods != tuple(sorted(periods)):
            raise ValueError(f"{label} requires chronological growth periods.")
        if any(
            later.year * 12 + later.month != earlier.year * 12 + earlier.month + 1
            for earlier, later in zip(periods, periods[1:])
        ):
            raise ValueError(f"{label} requires consecutive growth periods.")
    return OperationRequest(name=name, periods=periods)


def load_cases(path: Path | None = None) -> tuple[EvaluationCase, ...]:
    case_path = path or _repository_root() / CASE_FILE
    payload = _object(json.loads(case_path.read_text(encoding="utf-8")), "dataset")
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported sales-agent dataset schema version.")
    raw_cases = payload.get("cases")
    if not isinstance(raw_cases, list):
        raise ValueError("Dataset cases must be a list.")

    cases = []
    seen_ids = set()
    for raw_case in raw_cases:
        case_data = _object(raw_case, "case")
        case_id = case_data.get("id")
        category = case_data.get("category")
        language = case_data.get("language")
        question = case_data.get("question")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (case_id, category, language, question)
        ):
            raise ValueError("Case id, category, language, and question are required.")
        if case_id in seen_ids:
            raise ValueError(f"Duplicate case id: {case_id}")
        seen_ids.add(case_id)
        if category not in _CATEGORY_NAMES or language not in {"en", "pt-BR"}:
            raise ValueError(f"Unsupported category or language in {case_id}.")

        raw_variants = case_data.get("expected_plan_variants")
        if not isinstance(raw_variants, list) or not raw_variants:
            raise ValueError(f"{case_id} must have an expected plan variant.")
        variants = []
        for raw_variant in raw_variants:
            variant_data = _object(raw_variant, f"{case_id} plan variant")
            raw_operations = variant_data.get("operations")
            if not isinstance(raw_operations, list):
                raise ValueError(f"{case_id} plan operations must be a list.")
            variants.append(
                tuple(
                    _operation(item, f"{case_id} expected operation")
                    for item in raw_operations
                )
            )

        raw_results = case_data.get("expected_results")
        if not isinstance(raw_results, list):
            raise ValueError(f"{case_id} expected_results must be a list.")
        expected_results = tuple(
            _expected_result(item, case_id) for item in raw_results
        )
        expected_intent = case_data.get("expected_intent")
        if expected_intent not in {
            "sales_analysis",
            "clarification",
            "greeting",
            "unsupported",
        }:
            raise ValueError(f"{case_id} has an unsupported expected intent.")
        expected_lookup = case_data.get("expected_lookup")
        expected_refusal = case_data.get("expected_refusal")
        if type(expected_lookup) is not bool or type(expected_refusal) is not bool:
            raise ValueError(f"{case_id} requires boolean execution expectations.")
        reference_date = date.fromisoformat(case_data["reference_date"])
        case = EvaluationCase(
            case_id=case_id,
            category=category,
            language=language,
            question=question,
            reference_date=reference_date,
            expected_intent=expected_intent,
            expected_plan_variants=tuple(variants),
            expected_results=expected_results,
            expected_lookup=expected_lookup,
            expected_refusal=expected_refusal,
        )
        _validate_case_expectations(case)
        cases.append(case)
    _validate_dataset_distribution(cases)
    return tuple(cases)


def _expected_result(value: Any, case_id: str) -> ExpectedOperationResult:
    data = _object(value, f"{case_id} expected result")
    if set(data) != {"operation", "status", "values"}:
        raise ValueError(f"{case_id} expected result has invalid fields.")
    status = data["status"]
    if status not in {"verified", "unavailable", "unverified", "division_by_zero"}:
        raise ValueError(f"{case_id} has an unsupported expected status.")
    raw_values = data["values"]
    if not isinstance(raw_values, list):
        raise ValueError(f"{case_id} expected values must be a list.")
    values = []
    for raw_value in raw_values:
        metric = _object(raw_value, f"{case_id} expected metric")
        if set(metric) != {"periods", "value"}:
            raise ValueError(f"{case_id} expected metric has invalid fields.")
        raw_decimal = metric["value"]
        if raw_decimal is None:
            decimal_value = None
        elif isinstance(raw_decimal, str):
            try:
                decimal_value = Decimal(raw_decimal)
            except InvalidOperation as error:
                raise ValueError(
                    f"{case_id} has an invalid expected decimal."
                ) from error
            if not decimal_value.is_finite():
                raise ValueError(f"{case_id} expected decimal must be finite.")
        else:
            raise ValueError(f"{case_id} expected decimals must be strings.")
        values.append(
            ExpectedValue(
                periods=_periods(metric["periods"], case_id),
                value=decimal_value,
            )
        )
    return ExpectedOperationResult(
        operation=_operation(data["operation"], case_id),
        status=status,
        values=tuple(values),
    )


def _validate_case_expectations(case: EvaluationCase) -> None:
    has_sales_operations = any(variant for variant in case.expected_plan_variants)
    if case.expected_lookup != has_sales_operations:
        raise ValueError(f"{case.case_id} lookup expectation does not match its plan.")
    if case.expected_intent == "sales_analysis" and not has_sales_operations:
        raise ValueError(f"{case.case_id} sales analysis needs an operation.")
    if case.expected_intent != "sales_analysis" and has_sales_operations:
        raise ValueError(f"{case.case_id} non-sales intent cannot have operations.")

    expected_result_keys = sorted(
        _canonical_operation_key(result.operation) for result in case.expected_results
    )
    for variant in case.expected_plan_variants:
        if sorted(_canonical_operation_key(operation) for operation in variant) != (
            expected_result_keys
        ):
            raise ValueError(
                f"{case.case_id} expected results must cover each planned operation."
            )


def _validate_dataset_distribution(cases: list[EvaluationCase]) -> None:
    if len(cases) != 30:
        raise ValueError(f"Expected 30 golden cases, found {len(cases)}.")
    categories = Counter(case.category for case in cases)
    languages = Counter(case.language for case in cases)
    if any(categories[name] != 5 for name in _CATEGORY_NAMES):
        raise ValueError("The golden dataset requires five cases per category.")
    if languages != Counter({"en": 15, "pt-BR": 15}):
        raise ValueError("The golden dataset requires 15 cases per language.")


def load_fixtures(path: Path | None = None) -> dict[SalesPeriod, SalesResult]:
    fixture_path = path or _repository_root() / FIXTURE_FILE
    payload = _object(json.loads(fixture_path.read_text(encoding="utf-8")), "fixtures")
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported sales-agent fixture schema version.")
    raw_periods = payload.get("periods")
    if not isinstance(raw_periods, list):
        raise ValueError("Fixture periods must be a list.")

    fixtures: dict[SalesPeriod, SalesResult] = {}
    for item in raw_periods:
        data = _object(item, "fixture period")
        if set(data) != {"year", "month", "status", "net_sales"}:
            raise ValueError("Fixture period has invalid fields.")
        period = SalesPeriod(year=data["year"], month=data["month"])
        status = data["status"]
        amount = data["net_sales"]
        if status == "available":
            if not isinstance(amount, str):
                raise ValueError("Available fixtures require a decimal string.")
            try:
                decimal_amount = Decimal(amount)
            except InvalidOperation as error:
                raise ValueError("Fixture amount is not a decimal.") from error
            if not decimal_amount.is_finite() or decimal_amount < 0:
                raise ValueError("Fixture amount must be finite and non-negative.")
        elif status == "no_data":
            if amount is not None:
                raise ValueError("No-data fixtures must not contain an amount.")
        else:
            raise ValueError("Fixture status must be available or no_data.")
        if period in fixtures:
            raise ValueError(f"Duplicate fixture period: {period}")
        fixtures[period] = {
            "year": period.year,
            "month": period.month,
            "net_sales": amount,
            "status": status,
        }
    return fixtures


def fixture_lookup(
    fixtures: dict[SalesPeriod, SalesResult],
) -> SalesLookup:
    def lookup(periods: Any) -> list[SalesResult]:
        results = []
        for period in periods:
            try:
                results.append(fixtures[period])
            except KeyError as error:
                raise ValueError(
                    f"No synthetic fixture is defined for {period.year:04d}-"
                    f"{period.month:02d}."
                ) from error
        return results

    return lookup


def evaluate_cases(
    cases: tuple[EvaluationCase, ...],
    provider: LLMProvider,
    sales_lookup: SalesLookup,
) -> tuple[CaseEvaluation, ...]:
    run_id = uuid.uuid4().hex
    run_timestamp = datetime.now(timezone.utc).isoformat()
    evaluated = []
    for case in cases:
        started = datetime.now(timezone.utc)
        timer_start = time.perf_counter()
        try:
            outcome = run_agent_detailed(
                case.question,
                provider,
                sales_lookup=sales_lookup,
                reference_date=case.reference_date,
            )
            elapsed = time.perf_counter() - timer_start
            row = _score_case(case, outcome, elapsed)
        except ProviderCallError as error:
            elapsed = time.perf_counter() - timer_start
            row = _failed_case(
                case,
                elapsed,
                "PROVIDER_ERROR",
                f"{type(error.original_error).__name__}",
            )
        except Exception as error:
            elapsed = time.perf_counter() - timer_start
            row = _failed_case(
                case,
                elapsed,
                "UNEXPECTED_EXECUTION",
                type(error).__name__,
            )
        row["run_id"] = run_id
        row["run_timestamp"] = run_timestamp
        row["provider"] = provider.provider_name
        row["model"] = provider.model
        row["case_started_at"] = started.isoformat()
        evaluated.append(
            CaseEvaluation(
                row=row,
                run_id=run_id,
                run_timestamp=run_timestamp,
                provider=provider.provider_name,
                model=provider.model,
            )
        )
    return tuple(evaluated)


def _failed_case(
    case: EvaluationCase,
    latency: float,
    failure: str,
    error_type: str,
) -> dict[str, Any]:
    return {
        **_base_case_row(case, latency),
        "actual_structured_outcome": json.dumps(
            {"error_type": error_type},
            ensure_ascii=False,
            sort_keys=True,
        ),
        "intent_correct": False,
        "operation_correct": False,
        "period_correct": False,
        "plan_valid": False,
        "execution_correct": False,
        "evidence_complete": False if case.expected_lookup else None,
        "evidence_complete_correct": False if case.expected_lookup else None,
        "operation_outcomes_correct": False,
        "results_correct": False,
        "refusal_observed": None,
        "refusal_correct": False,
        "overall_success": False,
        "failure_classifications": failure,
        "prompt_tokens": None,
        "completion_tokens": None,
    }


def _score_case(
    case: EvaluationCase,
    outcome: AgentRunResult,
    latency: float,
) -> dict[str, Any]:
    actual_plan = outcome.plan
    actual_operations = actual_plan.operations if actual_plan else ()
    intent_correct = bool(
        actual_plan is not None and actual_plan.intent == case.expected_intent
    )
    operation_correct = any(
        _operation_names(actual_operations) == _operation_names(variant)
        for variant in case.expected_plan_variants
    )
    period_correct = any(
        _period_signatures(actual_operations) == _period_signatures(variant)
        for variant in case.expected_plan_variants
    )
    plan_matches = any(
        _plan_signature(actual_operations) == _plan_signature(variant)
        for variant in case.expected_plan_variants
    )
    execution_correct = outcome.lookup_attempted == case.expected_lookup
    evidence_complete_correct = (
        outcome.evidence_complete is True if case.expected_lookup else None
    )
    operation_outcomes_correct = _statuses_match(case, outcome.operation_results)
    results_correct = _results_match(case, outcome.operation_results)
    refusal_observed = (
        actual_plan.intent == "unsupported" if actual_plan is not None else None
    )
    refusal_correct = refusal_observed == case.expected_refusal

    failures = []
    if not outcome.plan_valid:
        failures.append("INVALID_PLAN")
    elif not intent_correct:
        failures.append("WRONG_INTENT")
    if outcome.plan_valid and not operation_correct:
        failures.append("WRONG_OPERATION")
    if outcome.plan_valid and not period_correct:
        failures.append("WRONG_PERIOD")
    if not operation_outcomes_correct or not results_correct:
        failures.append("WRONG_RESULT")
    if not execution_correct or (
        case.expected_lookup and outcome.evidence_complete is not True
    ):
        failures.append("UNEXPECTED_EXECUTION")
    if outcome.execution_error is not None:
        failures.append("UNEXPECTED_EXECUTION")
    failures = list(dict.fromkeys(failures))
    overall_success = (
        outcome.plan_valid
        and intent_correct
        and plan_matches
        and execution_correct
        and (not case.expected_lookup or outcome.evidence_complete is True)
        and operation_outcomes_correct
        and results_correct
        and refusal_correct
        and outcome.execution_error is None
    )
    generation = outcome.generation
    actual_payload = {
        "plan": _serialize_plan(actual_plan),
        "plan_valid": outcome.plan_valid,
        "plan_error": outcome.plan_error,
        "lookup_attempted": outcome.lookup_attempted,
        "evidence_complete": outcome.evidence_complete,
        "execution_error_type": (
            type(outcome.execution_error).__name__
            if outcome.execution_error is not None
            else None
        ),
        "operation_results": [
            _serialize_operation_result(item) for item in outcome.operation_results
        ],
        "answer": outcome.answer,
    }
    row = _base_case_row(case, latency)
    row.update(
        {
            "expected_structured_outcome": _json_expected(case),
            "actual_structured_outcome": json.dumps(
                actual_payload,
                ensure_ascii=False,
                sort_keys=True,
            ),
            "intent_correct": intent_correct,
            "operation_correct": operation_correct,
            "period_correct": period_correct,
            "plan_valid": outcome.plan_valid,
            "execution_correct": execution_correct,
            "evidence_complete": outcome.evidence_complete,
            "evidence_complete_correct": evidence_complete_correct,
            "operation_outcomes_correct": operation_outcomes_correct,
            "results_correct": results_correct,
            "refusal_observed": refusal_observed,
            "refusal_correct": refusal_correct,
            "overall_success": overall_success,
            "failure_classifications": ";".join(failures),
            "prompt_tokens": (
                generation.prompt_tokens if generation is not None else None
            ),
            "completion_tokens": (
                generation.completion_tokens if generation is not None else None
            ),
        }
    )
    return row


def _base_case_row(case: EvaluationCase, latency: float) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "category": case.category,
        "language": case.language,
        "question": case.question,
        "reference_date": case.reference_date.isoformat(),
        "expected_intent": case.expected_intent,
        "expected_lookup": case.expected_lookup,
        "expected_refusal": case.expected_refusal,
        "end_to_end_latency_seconds": f"{latency:.6f}",
        "expected_structured_outcome": _json_expected(case),
        "prompt_tokens": None,
        "completion_tokens": None,
    }


def _operation_names(operations: tuple[OperationRequest, ...]) -> tuple[str, ...]:
    names = []
    for operation in operations:
        if (
            operation.name in {"monthly_sales", "total_sales"}
            and len(operation.periods) == 1
        ):
            names.append("single_period_sales")
        elif operation.name == "month_over_month_growth":
            pairs = _month_over_month_pairs(operation.periods)
            if pairs is None:
                names.append("invalid_month_over_month_growth")
            else:
                names.extend(operation.name for _ in pairs)
        else:
            names.append(operation.name)
    return tuple(sorted(names))


def _period_signatures(
    operations: tuple[OperationRequest, ...],
) -> tuple[tuple[tuple[int, int], ...], ...]:
    signatures = []
    for operation in operations:
        if operation.name == "month_over_month_growth":
            pairs = _month_over_month_pairs(operation.periods)
            if pairs is None:
                signatures.append(_canonical_periods(operation))
            else:
                signatures.extend(pairs)
        else:
            signatures.append(_canonical_periods(operation))
    return tuple(sorted(signatures))


def _plan_signature(
    operations: tuple[OperationRequest, ...],
) -> tuple[tuple[str, tuple[tuple[int, int], ...]], ...]:
    signatures = []
    for operation in operations:
        name = operation.name
        if name in {"monthly_sales", "total_sales"} and len(operation.periods) == 1:
            name = "single_period_sales"
        if operation.name == "month_over_month_growth":
            pairs = _month_over_month_pairs(operation.periods)
            if pairs is None:
                signatures.append(
                    ("invalid_month_over_month_growth", _canonical_periods(operation))
                )
            else:
                signatures.extend((name, pair) for pair in pairs)
        else:
            signatures.append((name, _canonical_periods(operation)))
    return tuple(sorted(signatures))


def _canonical_periods(
    operation: OperationRequest,
) -> tuple[tuple[int, int], ...]:
    periods = tuple((period.year, period.month) for period in operation.periods)
    if operation.name in {"percentage_growth", "month_over_month_growth"}:
        return periods
    return tuple(sorted(periods))


def _canonical_operation_key(operation: OperationRequest) -> tuple[Any, ...]:
    name = operation.name
    if name in {"monthly_sales", "total_sales"} and len(operation.periods) == 1:
        name = "single_period_sales"
    periods = _canonical_periods(operation)
    return name, periods


def _statuses_match(
    case: EvaluationCase,
    actual: tuple[OperationEvaluation, ...],
) -> bool:
    has_month_over_month = any(
        item.operation.name == "month_over_month_growth"
        for item in case.expected_results
    ) or any(
        item.operation.name == "month_over_month_growth" for item in actual
    )
    if not has_month_over_month:
        expected = {
            _canonical_operation_key(item.operation): item.status
            for item in case.expected_results
        }
        observed = {
            _canonical_operation_key(item.operation): item.result.status
            for item in actual
        }
        return expected == observed

    expected_growth = Counter(
        atom
        for item in case.expected_results
        if item.operation.name == "month_over_month_growth"
        for atom in _status_atoms(item.operation, item.status)
    )
    observed_growth = Counter(
        atom
        for item in actual
        if item.operation.name == "month_over_month_growth"
        for atom in _status_atoms(item.operation, item.result.status)
    )
    if expected_growth != observed_growth:
        return False
    expected_other = {
        _canonical_operation_key(item.operation): item.status
        for item in case.expected_results
        if item.operation.name != "month_over_month_growth"
    }
    observed_other = {
        _canonical_operation_key(item.operation): item.result.status
        for item in actual
        if item.operation.name != "month_over_month_growth"
    }
    return expected_other == observed_other


def _results_match(
    case: EvaluationCase,
    actual: tuple[OperationEvaluation, ...],
) -> bool:
    if any(
        item.operation.name == "month_over_month_growth"
        for item in case.expected_results
    ) or any(
        item.operation.name == "month_over_month_growth" for item in actual
    ):
        expected_atoms = Counter(
            atom
            for item in case.expected_results
            if item.operation.name == "month_over_month_growth"
            for atom in _result_atoms(item.operation, item.status, item.values)
        )
        actual_atoms = Counter(
            atom
            for item in actual
            if item.operation.name == "month_over_month_growth"
            for atom in _result_atoms(
                item.operation,
                item.result.status,
                item.result.values,
            )
        )
        if expected_atoms != actual_atoms:
            return False
        expected_other = {
            _canonical_operation_key(item.operation): item
            for item in case.expected_results
            if item.operation.name != "month_over_month_growth"
        }
        observed_other = {
            _canonical_operation_key(item.operation): item
            for item in actual
            if item.operation.name != "month_over_month_growth"
        }
        if expected_other.keys() != observed_other.keys():
            return not expected_other and not observed_other
        for operation_key, expected_result in expected_other.items():
            actual_result = observed_other[operation_key].result
            if actual_result.status != expected_result.status:
                return False
            actual_values = actual_result.values
            if len(actual_values) != len(expected_result.values):
                return False
            for actual_value, expected_value in zip(
                actual_values,
                expected_result.values,
            ):
                expected_operation = expected_other[operation_key].operation
                actual_operation = observed_other[operation_key].operation
                if _canonical_value_periods(
                    actual_operation,
                    actual_value.periods,
                ) != _canonical_value_periods(
                    expected_operation,
                    expected_value.periods,
                ):
                    return False
                if actual_value.value != expected_value.value:
                    return False
        return True

    expected = {
        _canonical_operation_key(item.operation): item for item in case.expected_results
    }
    observed = {_canonical_operation_key(item.operation): item for item in actual}
    if expected.keys() != observed.keys():
        return not expected and not observed
    for operation_key, expected_result in expected.items():
        actual_result = observed[operation_key].result
        if actual_result.status != expected_result.status:
            return False
        actual_values = actual_result.values
        if len(actual_values) != len(expected_result.values):
            return False
        for actual_value, expected_value in zip(
            actual_values,
            expected_result.values,
        ):
            expected_operation = expected[operation_key].operation
            actual_operation = observed[operation_key].operation
            if _canonical_value_periods(
                actual_operation,
                actual_value.periods,
            ) != _canonical_value_periods(
                expected_operation,
                expected_value.periods,
            ):
                return False
            if actual_value.value != expected_value.value:
                return False
    return True


def _status_atoms(
    operation: OperationRequest,
    status: str,
) -> tuple[tuple[Any, ...], ...]:
    pairs = _month_over_month_pairs(operation.periods)
    if pairs is None:
        return (
            (
                "invalid_month_over_month_growth",
                _value_periods(operation.periods),
                status,
            ),
        )
    return tuple(("month_over_month_growth", pair, status) for pair in pairs)


def _result_atoms(
    operation: OperationRequest,
    status: str,
    values: tuple[ExpectedValue | CalculationValue, ...],
) -> tuple[tuple[Any, ...], ...]:
    pairs = _month_over_month_pairs(operation.periods)
    if pairs is None or status != "verified":
        return (
            (
                "month_over_month_operation",
                _canonical_operation_key(operation),
                status,
                tuple((_value_periods(value.periods), value.value) for value in values),
            ),
        )
    if Counter(_value_periods(value.periods) for value in values) != Counter(pairs):
        return (("invalid_month_over_month_results", _value_periods(operation.periods)),)
    return tuple(
        (
            "month_over_month_growth",
            _value_periods(value.periods),
            status,
            value.value,
        )
        for value in values
    )


def _month_over_month_pairs(
    periods: tuple[SalesPeriod, ...],
) -> tuple[tuple[tuple[int, int], tuple[int, int]], ...] | None:
    signatures = _value_periods(periods)
    if (
        len(signatures) < 2
        or len(set(signatures)) != len(signatures)
        or signatures != tuple(sorted(signatures))
    ):
        return None
    pairs = []
    for earlier, later in zip(signatures, signatures[1:]):
        if later[0] * 12 + later[1] != earlier[0] * 12 + earlier[1] + 1:
            return None
        pairs.append((earlier, later))
    return tuple(pairs)


def _value_periods(
    periods: tuple[SalesPeriod, ...],
) -> tuple[tuple[int, int], ...]:
    return tuple((period.year, period.month) for period in periods)


def _canonical_value_periods(
    operation: OperationRequest,
    periods: tuple[SalesPeriod, ...],
) -> tuple[tuple[int, int], ...]:
    values = _value_periods(periods)
    if operation.name in {"percentage_growth", "month_over_month_growth"}:
        return values
    return tuple(sorted(values))


def _serialize_plan(plan: SalesPlan | None) -> dict[str, Any] | None:
    if plan is None:
        return None
    return {
        "intent": plan.intent,
        "operations": [
            {
                "name": operation.name,
                "periods": [
                    {"year": period.year, "month": period.month}
                    for period in operation.periods
                ],
            }
            for operation in plan.operations
        ],
    }


def _serialize_operation_result(
    evaluation: OperationEvaluation,
) -> dict[str, Any]:
    return {
        "operation": {
            "name": evaluation.operation.name,
            "periods": [
                {"year": period.year, "month": period.month}
                for period in evaluation.operation.periods
            ],
        },
        "status": evaluation.result.status,
        "values": [
            {
                "periods": [
                    {"year": period.year, "month": period.month}
                    for period in value.periods
                ],
                "value": str(value.value) if value.value is not None else None,
            }
            for value in evaluation.result.values
        ],
    }


def _json_expected(case: EvaluationCase) -> str:
    return json.dumps(
        {
            "intent": case.expected_intent,
            "plan_variants": [
                [
                    {
                        "name": operation.name,
                        "periods": [
                            {"year": p.year, "month": p.month}
                            for p in operation.periods
                        ],
                    }
                    for operation in variant
                ]
                for variant in case.expected_plan_variants
            ],
            "results": [
                {
                    "operation": {
                        "name": item.operation.name,
                        "periods": [
                            {"year": p.year, "month": p.month}
                            for p in item.operation.periods
                        ],
                    },
                    "status": item.status,
                    "values": [
                        {
                            "periods": [
                                {"year": p.year, "month": p.month}
                                for p in metric.periods
                            ],
                            "value": (
                                str(metric.value) if metric.value is not None else None
                            ),
                        }
                        for metric in item.values
                    ],
                }
                for item in case.expected_results
            ],
            "lookup": case.expected_lookup,
            "refusal": case.expected_refusal,
        },
        ensure_ascii=False,
        sort_keys=True,
    )


def summarize(evaluations: tuple[CaseEvaluation, ...]) -> tuple[dict[str, Any], ...]:
    rows = [item.row for item in evaluations]
    groups: list[tuple[str, str, list[dict[str, Any]]]] = [("overall", "all", rows)]
    for category in _CATEGORY_NAMES:
        groups.append(
            (
                "category",
                category,
                [row for row in rows if row["category"] == category],
            )
        )
    for language in ("en", "pt-BR"):
        groups.append(
            (
                "language",
                language,
                [row for row in rows if row["language"] == language],
            )
        )

    summaries = []
    metric_names = (
        "intent_correct",
        "operation_correct",
        "period_correct",
        "plan_valid",
        "execution_correct",
        "operation_outcomes_correct",
        "results_correct",
        "refusal_correct",
        "overall_success",
    )
    for group_type, group_name, group_rows in groups:
        latency_values = sorted(
            float(row["end_to_end_latency_seconds"])
            for row in group_rows
            if row.get("end_to_end_latency_seconds") is not None
        )
        summary: dict[str, Any] = {
            "run_id": evaluations[0].run_id if evaluations else "",
            "run_timestamp": evaluations[0].run_timestamp if evaluations else "",
            "provider": evaluations[0].provider if evaluations else "",
            "model": evaluations[0].model if evaluations else "",
            "experiment_id": (
                evaluations[0].row.get("experiment_id", "") if evaluations else ""
            ),
            "experiment_started_at": (
                evaluations[0].row.get("experiment_started_at", "")
                if evaluations
                else ""
            ),
            "git_commit": evaluations[0].row.get("git_commit", "")
            if evaluations
            else "",
            "git_commit_status": (
                evaluations[0].row.get("git_commit_status", "") if evaluations else ""
            ),
            "dataset_fingerprint": (
                evaluations[0].row.get("dataset_fingerprint", "") if evaluations else ""
            ),
            "fixture_fingerprint": (
                evaluations[0].row.get("fixture_fingerprint", "") if evaluations else ""
            ),
            "generation_settings": (
                evaluations[0].row.get("generation_settings", "") if evaluations else ""
            ),
            "generation_settings_status": (
                evaluations[0].row.get("generation_settings_status", "")
                if evaluations
                else ""
            ),
            "group_type": group_type,
            "group": group_name,
            "case_count": len(group_rows),
            "success_count": sum(bool(row["overall_success"]) for row in group_rows),
            "latency_sample_count": len(latency_values),
            "latency_mean_seconds": (
                statistics.mean(latency_values) if latency_values else None
            ),
            "latency_median_seconds": (
                statistics.median(latency_values) if latency_values else None
            ),
            "latency_p95_seconds": _nearest_rank_p95(latency_values),
            "prompt_tokens_available_count": sum(
                row.get("prompt_tokens") is not None for row in group_rows
            ),
            "completion_tokens_available_count": sum(
                row.get("completion_tokens") is not None for row in group_rows
            ),
            "prompt_tokens_mean": _mean_available(group_rows, "prompt_tokens"),
            "completion_tokens_mean": _mean_available(
                group_rows,
                "completion_tokens",
            ),
            "evidence_complete_denominator": sum(
                row["expected_lookup"] for row in group_rows
            ),
        }
        for metric in metric_names:
            summary[f"{metric}_count"] = sum(bool(row[metric]) for row in group_rows)
            summary[f"{metric}_denominator"] = len(group_rows)
            summary[f"{metric}_rate"] = (
                summary[f"{metric}_count"] / len(group_rows) if group_rows else None
            )
        for failure_name in (
            "INVALID_PLAN",
            "WRONG_INTENT",
            "WRONG_OPERATION",
            "WRONG_PERIOD",
            "WRONG_RESULT",
            "UNEXPECTED_EXECUTION",
            "PROVIDER_ERROR",
        ):
            summary[f"{failure_name.lower()}_count"] = sum(
                failure_name in str(row["failure_classifications"]).split(";")
                for row in group_rows
            )
        summary["evidence_complete_count"] = sum(
            row.get("evidence_complete") is True
            for row in group_rows
            if row["expected_lookup"]
        )
        summary["evidence_complete_rate"] = (
            summary["evidence_complete_count"]
            / summary["evidence_complete_denominator"]
            if summary["evidence_complete_denominator"]
            else None
        )
        summaries.append(summary)
    return tuple(summaries)


_SEMANTIC_FAILURES = frozenset(
    {
        "INVALID_PLAN",
        "WRONG_INTENT",
        "WRONG_OPERATION",
        "WRONG_PERIOD",
        "WRONG_RESULT",
    }
)


def is_provider_error(row: dict[str, Any]) -> bool:
    return "PROVIDER_ERROR" in str(row.get("failure_classifications", "")).split(";")


def is_semantic_failure(row: dict[str, Any]) -> bool:
    failures = set(str(row.get("failure_classifications", "")).split(";"))
    return bool(failures & _SEMANTIC_FAILURES) and not is_provider_error(row)


def annotate_experiment(
    evaluations: tuple[CaseEvaluation, ...],
    experiment_id: str,
    metadata: dict[str, Any],
) -> None:
    for item in evaluations:
        item.row["experiment_id"] = experiment_id
        item.row.update(metadata)


def reproducibility_metadata(provider: LLMProvider) -> dict[str, Any]:
    root = _repository_root()
    settings = getattr(provider, "generation_settings", None)
    safe_setting_names = {
        "temperature",
        "top_p",
        "top_k",
        "seed",
        "num_predict",
        "repeat_penalty",
        "num_ctx",
        "stop",
    }
    safe_settings = (
        {key: value for key, value in settings.items() if key in safe_setting_names}
        if isinstance(settings, dict)
        else {}
    )
    generation_settings = (
        json.dumps(safe_settings, ensure_ascii=False, sort_keys=True, default=str)
        if safe_settings
        else None
    )
    try:
        commit = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True,
            check=False,
            text=True,
        )
    except OSError:
        commit = None
    git_available = commit is not None and commit.returncode == 0
    return {
        "experiment_started_at": datetime.now(timezone.utc).isoformat(),
        "provider": provider.provider_name,
        "model": provider.model,
        "git_commit": commit.stdout.strip() if git_available else None,
        "git_commit_status": "available" if git_available else "unavailable",
        "dataset_fingerprint": _file_fingerprint(root / CASE_FILE),
        "fixture_fingerprint": _file_fingerprint(root / FIXTURE_FILE),
        "generation_settings": generation_settings,
        "generation_settings_status": (
            "available" if generation_settings is not None else "not_exposed"
        ),
    }


def _file_fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def export_reliability_report(
    evaluations: tuple[CaseEvaluation, ...],
    output_dir: Path,
    experiment_id: str,
    expected_case_ids: tuple[str, ...],
    expected_repeats: int,
) -> Path:
    if expected_repeats < 1:
        raise ValueError("Expected repeat count must be at least one.")
    if not evaluations:
        raise ValueError("Cannot write a reliability report without evaluations.")

    rows = [item.row for item in evaluations]
    groups: list[tuple[str, str, list[dict[str, Any]]]] = [("overall", "all", rows)]
    for case_id in expected_case_ids:
        groups.append(
            ("case", case_id, [row for row in rows if row["case_id"] == case_id])
        )

    report_rows = []
    for scope, name, group_rows in groups:
        attempt_count = len(group_rows)
        expected_attempt_count = (
            expected_repeats * len(expected_case_ids)
            if scope == "overall"
            else expected_repeats
        )
        success_count = sum(bool(row["overall_success"]) for row in group_rows)
        provider_errors = sum(is_provider_error(row) for row in group_rows)
        semantic_attempts = sum(
            bool(row["overall_success"]) or is_semantic_failure(row)
            for row in group_rows
        )
        semantic_successes = sum(
            bool(row["overall_success"])
            for row in group_rows
            if bool(row["overall_success"]) or is_semantic_failure(row)
        )
        semantic_failures = sum(is_semantic_failure(row) for row in group_rows)
        run_rates = []
        for run_id in dict.fromkeys(row["run_id"] for row in group_rows):
            run_rows = [row for row in group_rows if row["run_id"] == run_id]
            if run_rows:
                run_rates.append(
                    sum(bool(row["overall_success"]) for row in run_rows)
                    / len(run_rows)
                )
        latency = _numeric_values(group_rows, "end_to_end_latency_seconds")
        prompt_tokens = _numeric_values(group_rows, "prompt_tokens")
        completion_tokens = _numeric_values(group_rows, "completion_tokens")
        missing_count = max(0, expected_attempt_count - attempt_count)
        if scope == "case" and attempt_count < 2:
            classification = "INSUFFICIENT_RUNS"
        elif not attempt_count:
            classification = "MISSING_OBSERVATIONS"
        elif success_count == attempt_count:
            classification = "ALWAYS_PASSED"
        elif success_count == 0:
            classification = "ALWAYS_FAILED"
        else:
            classification = "INCONSISTENT"

        row = {
            "experiment_id": experiment_id,
            "experiment_started_at": group_rows[0].get("experiment_started_at", "")
            if group_rows
            else "",
            "provider": group_rows[0].get("provider", "") if group_rows else "",
            "model": group_rows[0].get("model", "") if group_rows else "",
            "git_commit": group_rows[0].get("git_commit", "") if group_rows else "",
            "dataset_fingerprint": (
                group_rows[0].get("dataset_fingerprint", "") if group_rows else ""
            ),
            "fixture_fingerprint": (
                group_rows[0].get("fixture_fingerprint", "") if group_rows else ""
            ),
            "generation_settings": (
                group_rows[0].get("generation_settings", "") if group_rows else ""
            ),
            "scope": scope,
            "name": name,
            "expected_runs": expected_repeats,
            "expected_attempt_count": expected_attempt_count,
            "observed_runs": len(run_rates),
            "attempt_count": attempt_count,
            "missing_observation_count": missing_count,
            "observation_status": (
                "MISSING_OBSERVATIONS"
                if not attempt_count
                else "PARTIAL"
                if missing_count
                else "COMPLETE"
                if scope in {"case", "overall"}
                else "NOT_APPLICABLE"
            ),
            "reliability_classification": classification,
            "operational_success_count": success_count,
            "operational_pass_rate": (
                success_count / attempt_count if attempt_count else None
            ),
            "provider_error_count": provider_errors,
            "semantic_failure_count": semantic_failures,
            "semantic_attempt_count": semantic_attempts,
            "semantic_success_count": semantic_successes,
            "semantic_only_pass_rate": (
                semantic_successes / semantic_attempts if semantic_attempts else None
            ),
            "run_success_rate_mean": (
                statistics.mean(run_rates) if run_rates else None
            ),
            "run_success_rate_sample_stdev": (
                statistics.stdev(run_rates) if len(run_rates) > 1 else None
            ),
            "latency_sample_count": len(latency),
            "latency_mean_seconds": statistics.mean(latency) if latency else None,
            "latency_median_seconds": (statistics.median(latency) if latency else None),
            "latency_p95_seconds": _nearest_rank_p95(sorted(latency)),
            "prompt_tokens_sample_count": len(prompt_tokens),
            "prompt_tokens_mean": (
                statistics.mean(prompt_tokens) if prompt_tokens else None
            ),
            "prompt_tokens_total": sum(prompt_tokens) if prompt_tokens else None,
            "completion_tokens_sample_count": len(completion_tokens),
            "completion_tokens_mean": (
                statistics.mean(completion_tokens) if completion_tokens else None
            ),
            "completion_tokens_total": (
                sum(completion_tokens) if completion_tokens else None
            ),
            "semantic_reliability_classification": (
                "INSUFFICIENT_RUNS"
                if semantic_attempts < 2
                else "ALWAYS_PASSED"
                if semantic_successes == semantic_attempts
                else "ALWAYS_FAILED"
                if semantic_successes == 0
                else "INCONSISTENT"
            ),
        }
        report_rows.append(row)

    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"sales-agent-reliability-{experiment_id}.csv"
    _write_csv(path, report_rows)
    return path


def _numeric_values(rows: list[dict[str, Any]], name: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get(name)
        if value is None or value == "":
            continue
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"Non-finite value in {name}: {value!r}")
        values.append(number)
    return values


def _nearest_rank_p95(values: list[float]) -> float | None:
    if not values:
        return None
    rank = max(1, math.ceil(0.95 * len(values)))
    return values[rank - 1]


def _mean_available(rows: list[dict[str, Any]], name: str) -> float | None:
    values = [row[name] for row in rows if row.get(name) is not None]
    return statistics.mean(values) if values else None


def export_reports(
    evaluations: tuple[CaseEvaluation, ...],
    output_dir: Path,
) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    run_id = evaluations[0].run_id if evaluations else uuid.uuid4().hex
    detail_path = output_dir / f"sales-agent-cases-{run_id}.csv"
    summary_path = output_dir / f"sales-agent-summary-{run_id}.csv"
    _write_csv(detail_path, [item.row for item in evaluations])
    summary = list(summarize(evaluations))
    _write_csv(summary_path, summary)
    return detail_path, summary_path


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    if not rows:
        raise ValueError("Cannot write an empty evaluation report.")
    with path.open("w", encoding="utf-8-sig", newline="") as output:
        fieldnames = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _repository_root() -> Path:
    return Path(__file__).resolve().parents[3]

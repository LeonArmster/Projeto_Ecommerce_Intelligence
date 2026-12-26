"""Explicitly opt-in live evaluation CLI for the structured sales agent."""

import argparse
import re
import uuid
from pathlib import Path

from dotenv import load_dotenv

from ecommerce_intelligence.ai.evaluation import (
    _CATEGORY_NAMES,
    annotate_experiment,
    evaluate_cases,
    export_reliability_report,
    export_reports,
    fixture_lookup,
    load_cases,
    load_fixtures,
    reproducibility_metadata,
)
from ecommerce_intelligence.ai.llm.factory import get_llm_provider


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate the sales-agent plan using live model inference."
    )
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument("--case-id", help="Run one golden case by ID.")
    selection.add_argument(
        "--category",
        choices=_CATEGORY_NAMES,
        help="Run all golden cases in a category.",
    )
    selection.add_argument(
        "--all",
        action="store_true",
        help="Run the complete golden dataset.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Required confirmation that this command performs live inference.",
    )
    parser.add_argument(
        "--repeat",
        type=_positive_integer,
        default=1,
        metavar="N",
        help="Number of independent evaluation runs (default: 1).",
    )
    parser.add_argument(
        "--experiment-id",
        help="Optional ID shared by all repeated runs; generated when omitted.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("evaluation-results"),
        help="Directory for generated CSV reports (default: evaluation-results).",
    )
    args = parser.parse_args()
    if not args.live:
        parser.error("Live inference is opt-in; pass --live to continue.")

    cases = load_cases()
    if args.case_id:
        selected = tuple(case for case in cases if case.case_id == args.case_id)
        if not selected:
            parser.error(f"Unknown case ID: {args.case_id}")
    elif args.category:
        selected = tuple(case for case in cases if case.category == args.category)
    else:
        selected = cases

    experiment_id = args.experiment_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", experiment_id):
        parser.error(
            "--experiment-id must start with a letter or digit and contain only "
            "letters, digits, dots, underscores, and hyphens."
        )
    load_dotenv()
    provider = get_llm_provider()
    metadata = reproducibility_metadata(provider)
    lookup = fixture_lookup(load_fixtures())
    all_evaluations = []
    all_successful = 0
    for run_number in range(1, args.repeat + 1):
        evaluations = evaluate_cases(selected, provider, lookup)
        annotate_experiment(evaluations, experiment_id, metadata)
        detail_path, summary_path = export_reports(evaluations, args.output_dir)
        successful = sum(item.row["overall_success"] for item in evaluations)
        all_successful += successful
        all_evaluations.extend(evaluations)
        print(
            f"Run {run_number}/{args.repeat}: evaluated {len(evaluations)} "
            f"cases; {successful} passed."
        )
        print(f"Detailed CSV: {detail_path}")
        print(f"Summary CSV: {summary_path}")

    reliability_path = export_reliability_report(
        tuple(all_evaluations),
        args.output_dir,
        experiment_id,
        tuple(case.case_id for case in selected),
        args.repeat,
    )
    print(
        f"Experiment {experiment_id}: {all_successful}/"
        f"{len(all_evaluations)} operational passes across {args.repeat} runs."
    )
    print(f"Reliability CSV: {reliability_path}")
    if all_successful != len(all_evaluations):
        raise SystemExit(1)


def _positive_integer(value: str) -> int:
    try:
        result = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive integer") from error
    if result < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return result


if __name__ == "__main__":
    main()

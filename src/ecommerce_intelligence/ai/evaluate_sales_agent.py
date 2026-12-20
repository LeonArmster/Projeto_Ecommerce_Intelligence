"""Explicitly opt-in live evaluation CLI for the structured sales agent."""

import argparse
from pathlib import Path

from dotenv import load_dotenv

from ecommerce_intelligence.ai.evaluation import (
    _CATEGORY_NAMES,
    evaluate_cases,
    export_reports,
    fixture_lookup,
    load_cases,
    load_fixtures,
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

    load_dotenv()
    provider = get_llm_provider()
    evaluations = evaluate_cases(
        selected,
        provider,
        fixture_lookup(load_fixtures()),
    )
    detail_path, summary_path = export_reports(evaluations, args.output_dir)
    successful = sum(item.row["overall_success"] for item in evaluations)
    print(f"Evaluated {len(evaluations)} cases; {successful} passed.")
    print(f"Detailed CSV: {detail_path}")
    print(f"Summary CSV: {summary_path}")
    if successful != len(evaluations):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

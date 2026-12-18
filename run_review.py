"""Command-line version of the full review.

Examples:
    python run_review.py samples/golden_sample.py --no-llm
    python run_review.py my_program.py --out reports --formats md html pdf json
"""
import argparse
import os
import sys

import database
import llm_client
import orchestrator
from tools import report_builder


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file")
    parser.add_argument("--no-llm", action="store_true", help="tools only, no API calls")
    parser.add_argument("--no-tests", action="store_true", help="skip test generation/execution")
    parser.add_argument("--out", default="reports", help="folder for the report files")
    parser.add_argument("--formats", nargs="+", default=["md", "html"], choices=["md", "html", "pdf", "json"])
    parser.add_argument("--save", action="store_true", help="also store the review in the SQLite history")
    args = parser.parse_args()

    with open(args.file, "rb") as handle:
        raw = handle.read()
    print(f"LLM: {'off (--no-llm)' if args.no_llm else llm_client.describe_llm()}")
    state = orchestrator.review_code(
        raw, filename=os.path.basename(args.file), use_llm=not args.no_llm, run_tests=not args.no_tests,
        progress=lambda name, status: print(f"  {name:<30} {status}") if status != "running" else None)
    report = state["report"]
    if report.get("error"):
        print(f"Review stopped: {report['error']}")
        return 1

    s = report["summary"]
    print(f"\nScore {s['score']}/100 ({s['verdict']}) - errors {s['errors']}, quality {s['quality']}, "
          f"security {s['security']}, tests {s['tests_passed']}/{s['tests_total']}")
    os.makedirs(args.out, exist_ok=True)
    base = os.path.splitext(os.path.basename(args.file))[0] + "_review"
    renderers = {"md": ("md", report_builder.render_markdown, "w"), "html": ("html", report_builder.render_html, "w"),
                 "json": ("json", report_builder.render_json, "w"), "pdf": ("pdf", report_builder.render_pdf, "wb")}
    for fmt in args.formats:
        ext, render, mode = renderers[fmt]
        content = render(report)
        if content is None:
            print(f"  (skipped {fmt}: install fpdf2)")
            continue
        path = os.path.join(args.out, f"{base}.{ext}")
        with open(path, mode, **({"encoding": "utf-8"} if mode == "w" else {})) as handle:
            handle.write(content)
        print(f"  wrote {path}")
    if args.save:
        print(f"  saved to history as #{database.save_review(report)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Run the three analysis agents (Error, Quality, Security) on one file.

Usage:  python run_member2_demo.py samples/golden_sample.py --no-llm
"""
import argparse
import sys

from agents import error_agent, quality_agent, security_agent, submission_agent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file")
    parser.add_argument("--no-llm", action="store_true", help="tools only, no API calls")
    args = parser.parse_args()

    with open(args.file, encoding="utf-8") as handle:
        state = {"code": handle.read(), "filename": args.file, "use_llm": not args.no_llm}
    submission_agent.run(state)

    for key, agent in (("error_findings", error_agent), ("quality_findings", quality_agent),
                       ("security_findings", security_agent)):
        result = agent.run(state)
        state[key] = result
        print(f"\n=== {result['agent']}  [{result['status']}]")
        for warning in result["meta"].get("warnings", []):
            print(f"  (warning) {warning}")
        if result["meta"].get("reason"):
            print(f"  skipped: {result['meta']['reason']}")
        for f in result["findings"]:
            where = f"line {f['line']}" if f["line"] else "-"
            print(f"  {f['id']} {f['severity']:<6} {where:<8} {f['message']}  <{f['source']}>")
            if f["suggestion"]:
                print(f"       fix: {f['suggestion']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

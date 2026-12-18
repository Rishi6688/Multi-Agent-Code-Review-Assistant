"""Report Generation Agent: combines the results of all agents into one final report."""
import llm_client
from agents.base import LLM_SYSTEM, llm_enabled, make_result, safe_agent
from tools.report_builder import build_report, render_html, render_markdown

NAME = "Report Generation Agent"


def _llm_feedback(report, warnings):
    top = [f"{f['id']} line {f['line']}: {f['message']}"
           for f in (report["errors"] + report["security"] + report["quality"])[:8]]
    prompt = (
        "Write short, kind, honest feedback for a student based on this automatic review.\n"
        f"Score: {report['summary']['score']}/100. Tests passed: {report['summary']['tests_passed']}/"
        f"{report['summary']['tests_total']}.\nTop issues:\n" + "\n".join(top) + "\n\n"
        'Return JSON: {"summary": "3 sentences max", "next_steps": ["max 4 short actionable steps"]}. '
        "Mention only the issues listed above."
    )
    try:
        data = llm_client.parse_llm_json(llm_client.call_llm(prompt, system=LLM_SYSTEM, json_mode=True))
        summary = str(data.get("summary", "")).strip()
        steps = [str(s) for s in data.get("next_steps", []) if str(s).strip()][:4]
        if summary:
            report["executive_summary"] = summary
        if steps:
            report["next_steps"] = steps
    except llm_client.LLMUnavailable as exc:
        warnings.append(f"LLM unavailable for the summary: {exc}")
    except (ValueError, AttributeError) as exc:
        warnings.append(f"LLM summary ignored: {exc}")


@safe_agent(NAME)
def run(state):
    warnings = []
    report = build_report(state)
    # The plain-language summary is the only thing the LLM writes here; numbers come from the tools.
    if report["language"] == "python" and not report["summary"]["syntax_error"] \
            and llm_enabled(state, warnings):
        _llm_feedback(report, warnings)
    state["report"] = report
    return make_result(NAME, "completed", [], meta={"warnings": warnings},
                       report=report, markdown=render_markdown(report), html=render_html(report))

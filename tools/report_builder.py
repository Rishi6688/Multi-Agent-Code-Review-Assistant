"""Turns the shared review state into a report dict and renders it as Markdown, HTML, JSON or PDF."""
import datetime
import html
import json
import textwrap

from tools.finding_utils import count_by_severity

LIMITATIONS = [
    "Only Python code is analysed in this version.",
    "Logic bugs are the hardest to find automatically; items marked 'possible' may be false alarms.",
    "AI suggestions can be wrong. Treat the report as guidance, not as a grade.",
    "Automatic tests check robustness and (for AI/docstring tests) expected values; "
    "they do not prove the program is correct.",
]

SECTIONS = (("errors", "Errors and logic problems"), ("quality", "Code quality"),
            ("security", "Security"))


# ------------------------------------------------------------------ report data
def _findings(state, key):
    result = state.get(key)
    return result.get("findings", []) if isinstance(result, dict) else []


def compute_score(errors, quality, security, test_summary):
    """Indicative 0-100 score: heavier penalties for high-severity and failing tests."""
    penalty = 0.0
    for finding in errors + security:
        penalty += {"high": 12, "medium": 6, "low": 2}.get(finding["severity"], 2)
    quality_penalty = sum({"high": 6, "medium": 3, "low": 1}.get(f["severity"], 1) for f in quality)
    penalty += min(quality_penalty, 20)
    if test_summary and test_summary.get("total"):
        penalty += min((test_summary["total"] - test_summary["passed"]) * 6, 30)
    return max(0, min(100, round(100 - penalty)))


def verdict_for(score):
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Good"
    if score >= 55:
        return "Needs improvement"
    return "Needs significant work"


def default_summary(report):
    counts = report["summary"]
    parts = [f"Your {report['language']} program scored {counts['score']}/100 ({counts['verdict']})."]
    if counts["syntax_error"]:
        parts.append("It has a syntax error, so deeper checks were skipped. Fix that first and resubmit.")
    else:
        parts.append(f"We found {counts['errors']} error/logic issue(s), {counts['quality']} quality "
                     f"issue(s) and {counts['security']} security issue(s).")
        if counts.get("tests_total"):
            parts.append(f"{counts['tests_passed']} of {counts['tests_total']} automatic tests passed.")
    return " ".join(parts)


def build_report(state):
    """Collect everything into one JSON-friendly dict."""
    submission = (state.get("submission_result") or {}).get("meta", {})
    errors, quality, security = (_findings(state, "error_findings"), _findings(state, "quality_findings"),
                                 _findings(state, "security_findings"))
    error_meta = (state.get("error_findings") or {}).get("meta", {})
    test_result = state.get("test_results") or {}
    test_summary = (test_result.get("meta") or {}).get("summary")
    improvement = (state.get("improvement_result") or {}).get("improvement") or {}

    score = compute_score(errors, quality, security, test_summary)
    agents = []
    for key in ("submission_result", "error_findings", "quality_findings", "security_findings",
                "improvement_result", "test_results"):
        result = state.get(key)
        if isinstance(result, dict):
            agents.append({"agent": result["agent"], "status": result["status"],
                           "duration_s": result["meta"].get("duration_s"),
                           "warnings": result["meta"].get("warnings", []),
                           "note": result["meta"].get("reason") or result.get("error")})

    report = {
        "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "filename": submission.get("filename", state.get("filename") or "pasted_code"),
        "language": state.get("language", "unknown"),
        "line_count": submission.get("line_count"),
        "code": state.get("code", ""),
        "summary": {
            "score": score, "verdict": verdict_for(score),
            "syntax_error": bool(error_meta.get("syntax_error")),
            "errors": len(errors), "quality": len(quality), "security": len(security),
            "errors_by_severity": count_by_severity(errors),
            "security_by_severity": count_by_severity(security),
            "tests_total": (test_summary or {}).get("total", 0),
            "tests_passed": (test_summary or {}).get("passed", 0),
        },
        "errors": errors, "quality": quality, "security": security,
        "improvement": improvement,
        "tests": test_result.get("tests", []),
        "pytest_file": test_result.get("pytest_file", ""),
        "test_summary": test_summary,
        "improved_test_summary": (test_result.get("meta") or {}).get("improved_summary"),
        "agents": agents, "limitations": LIMITATIONS,
        "executive_summary": "", "next_steps": [],
    }
    if state.get("language") != "python" and state.get("language"):
        report["executive_summary"] = (f"The submission looks like {state['language']}. "
                                       "Only Python can be analysed in this version.")
    else:
        report["executive_summary"] = default_summary(report)
    report["next_steps"] = _default_next_steps(report)
    return report


def _default_next_steps(report):
    steps = []
    if report["summary"]["syntax_error"]:
        steps.append("Fix the syntax error shown in the report, then submit again.")
        return steps
    for finding in (report["errors"] + report["security"])[:3]:
        if finding["suggestion"]:
            where = f"line {finding['line']}: " if finding["line"] else ""
            steps.append(f"{where}{finding['suggestion']}")
    if report["quality"]:
        steps.append("Add docstrings and use descriptive names to make the code easier to read.")
    if not steps:
        steps.append("Great work! Try adding more tests for unusual inputs.")
    return steps


# ------------------------------------------------------------------ Markdown
def _md_cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def _md_table(findings):
    if not findings:
        return "_No issues found._\n"
    rows = ["| ID | Severity | Line | Issue | Suggested fix | Source |", "|---|---|---|---|---|---|"]
    for f in findings:
        rows.append(f"| {f['id']} | {f['severity']} | {f['line'] or '-'} | {_md_cell(f['message'])} | "
                    f"{_md_cell(f['suggestion'])} | {f['source']} |")
    return "\n".join(rows) + "\n"


def render_markdown(report):
    s = report["summary"]
    out = [f"# Code Review Report", "",
           f"**File:** {report['filename']}  |  **Language:** {report['language']}  |  "
           f"**Lines:** {report['line_count']}  |  **Generated:** {report['generated_at']}", "",
           f"## Overall result: {s['score']}/100 - {s['verdict']}", "", report["executive_summary"], ""]
    if report["next_steps"]:
        out += ["### What to do next"] + [f"{i}. {step}" for i, step in enumerate(report["next_steps"], 1)] + [""]
    out += ["## Summary", "", "| Area | Issues |", "|---|---|",
            f"| Errors / logic | {s['errors']} |", f"| Code quality | {s['quality']} |",
            f"| Security | {s['security']} |",
            f"| Tests passed | {s['tests_passed']} / {s['tests_total']} |", ""]
    for key, title in SECTIONS:
        out += [f"## {title}", "", _md_table(report[key])]
    imp = report["improvement"]
    out += ["## Suggested improvements", ""]
    if imp.get("summary"):
        out += [imp["summary"], ""]
    for change in imp.get("changes", []):
        out.append(f"- {change['finding_id'] or 'fix'}: {change['description']}")
    for item in imp.get("manual", []):
        out.append(f"- (manual) {item['finding_id']}: {item['description']}")
    if imp.get("verification"):
        v = imp["verification"]
        out += ["", f"Issue counts before: `{v['before']}`  after: `{v['after']}`"]
    if imp.get("changed"):
        out += ["", "### Improved code", "", "```python", imp["improved_code"].rstrip(), "```"]
    out += ["", "## Test results", ""]
    if report["tests"]:
        out += ["| ID | Test | Source | Original code | Improved code |", "|---|---|---|---|---|"]
        for t in report["tests"]:
            improved = t.get("improved_result", {}).get("status", "-")
            original = t["result"]["status"] + (f": {t['result']['message']}" if t["result"]["message"] else "")
            out.append(f"| {t['id']} | {_md_cell(t['description'])} | {t['source']} | "
                       f"{_md_cell(original)} | {improved} |")
    else:
        out.append("_No tests were run._")
    out += ["", "## Submitted code", "", "```python", report["code"].rstrip(), "```", "",
            "## How this report was made", ""]
    out += [f"- {a['agent']}: {a['status']}" + (f" ({a['note']})" if a["note"] else "") for a in report["agents"]]
    out += ["", "## Limitations", ""] + [f"- {item}" for item in report["limitations"]]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ HTML
CSS = """
body{font-family:Segoe UI,Arial,sans-serif;max-width:960px;margin:24px auto;padding:0 16px;color:#1f2933}
h1{margin-bottom:4px} h2{border-bottom:2px solid #e4e7eb;padding-bottom:4px;margin-top:32px}
table{border-collapse:collapse;width:100%;font-size:14px} th,td{border:1px solid #d9dee3;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#f0f4f8} pre{background:#f6f8fa;padding:12px;overflow:auto;border-radius:6px;font-size:13px}
.score{font-size:34px;font-weight:700} .high{color:#b42318;font-weight:600} .medium{color:#b54708;font-weight:600}
.low{color:#475467} .passed{color:#067647;font-weight:600} .failed,.error,.timeout{color:#b42318;font-weight:600}
.meta{color:#667085;font-size:14px}
"""


def _h(value):
    return html.escape(str(value if value is not None else ""))


def _html_table(findings):
    if not findings:
        return "<p><em>No issues found.</em></p>"
    rows = "".join(
        f"<tr><td>{_h(f['id'])}</td><td class='{_h(f['severity'])}'>{_h(f['severity'])}</td>"
        f"<td>{_h(f['line'] or '-')}</td><td>{_h(f['message'])}</td><td>{_h(f['suggestion'])}</td>"
        f"<td>{_h(f['source'])}</td></tr>" for f in findings)
    return ("<table><tr><th>ID</th><th>Severity</th><th>Line</th><th>Issue</th><th>Suggested fix</th>"
            f"<th>Source</th></tr>{rows}</table>")


def render_html(report):
    s = report["summary"]
    parts = [f"<!doctype html><html><head><meta charset='utf-8'><title>Code Review Report</title>"
             f"<style>{CSS}</style></head><body>",
             "<h1>Code Review Report</h1>",
             f"<p class='meta'>File: {_h(report['filename'])} | Language: {_h(report['language'])} | "
             f"Lines: {_h(report['line_count'])} | Generated: {_h(report['generated_at'])}</p>",
             f"<p class='score'>{s['score']}/100 <span class='meta'>{_h(s['verdict'])}</span></p>",
             f"<p>{_h(report['executive_summary'])}</p>"]
    if report["next_steps"]:
        parts.append("<h3>What to do next</h3><ol>" + "".join(f"<li>{_h(x)}</li>" for x in report["next_steps"]) + "</ol>")
    parts.append("<h2>Summary</h2><table><tr><th>Area</th><th>Issues</th></tr>"
                 f"<tr><td>Errors / logic</td><td>{s['errors']}</td></tr>"
                 f"<tr><td>Code quality</td><td>{s['quality']}</td></tr>"
                 f"<tr><td>Security</td><td>{s['security']}</td></tr>"
                 f"<tr><td>Tests passed</td><td>{s['tests_passed']} / {s['tests_total']}</td></tr></table>")
    for key, title in SECTIONS:
        parts.append(f"<h2>{_h(title)}</h2>{_html_table(report[key])}")
    imp = report["improvement"]
    parts.append("<h2>Suggested improvements</h2>")
    if imp.get("summary"):
        parts.append(f"<p>{_h(imp['summary'])}</p>")
    items = [f"<li>{_h(c['finding_id'] or 'fix')}: {_h(c['description'])}</li>" for c in imp.get("changes", [])]
    items += [f"<li>(manual) {_h(m['finding_id'])}: {_h(m['description'])}</li>" for m in imp.get("manual", [])]
    parts.append(f"<ul>{''.join(items)}</ul>" if items else "<p><em>Nothing to improve.</em></p>")
    if imp.get("changed"):
        parts.append(f"<h3>Improved code</h3><pre>{_h(imp['improved_code'])}</pre>")
    parts.append("<h2>Test results</h2>")
    if report["tests"]:
        rows = ""
        for t in report["tests"]:
            r = t["result"]
            improved = t.get("improved_result", {}).get("status", "-")
            rows += (f"<tr><td>{_h(t['id'])}</td><td>{_h(t['description'])}</td><td>{_h(t['source'])}</td>"
                     f"<td class='{_h(r['status'])}'>{_h(r['status'])}</td><td>{_h(r['message'])}</td>"
                     f"<td class='{_h(improved)}'>{_h(improved)}</td></tr>")
        parts.append("<table><tr><th>ID</th><th>Test</th><th>Source</th><th>Original</th><th>Details</th>"
                     f"<th>Improved code</th></tr>{rows}</table>")
    else:
        parts.append("<p><em>No tests were run.</em></p>")
    parts.append(f"<h2>Submitted code</h2><pre>{_h(report['code'])}</pre>")
    parts.append("<h2>How this report was made</h2><ul>" + "".join(
        f"<li>{_h(a['agent'])}: {_h(a['status'])}{(' (' + _h(a['note']) + ')') if a['note'] else ''}</li>"
        for a in report["agents"]) + "</ul>")
    parts.append("<h2>Limitations</h2><ul>" + "".join(f"<li>{_h(x)}</li>" for x in report["limitations"]) + "</ul>")
    parts.append("</body></html>")
    return "".join(parts)


def render_json(report):
    return json.dumps(report, indent=2, default=str)


# ------------------------------------------------------------------ PDF (optional: needs fpdf2)
def pdf_available():
    try:
        import fpdf  # noqa: F401
        return True
    except ImportError:
        return False


def _latin(text):
    return str(text).encode("latin-1", "replace").decode("latin-1")


def render_pdf(report):
    """Return PDF bytes, or None if fpdf2 is not installed."""
    if not pdf_available():
        return None
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    def write(text, size=10, style="", font="Helvetica", wrap=95, gap=5):
        pdf.set_font(font, style, size)
        for line in str(text).splitlines() or [""]:
            for chunk in textwrap.wrap(_latin(line), wrap, break_long_words=True,
                                       replace_whitespace=False) or [""]:
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(width, gap, chunk, new_x="LMARGIN", new_y="NEXT")

    s = report["summary"]
    write("Code Review Report", 18, "B", gap=9)
    write(f"File: {report['filename']}  Language: {report['language']}  Lines: {report['line_count']}  "
          f"Generated: {report['generated_at']}", 9)
    write(f"Score: {s['score']}/100 - {s['verdict']}", 14, "B", gap=8)
    write(report["executive_summary"], 10, wrap=100)
    write(f"Errors: {s['errors']}   Quality: {s['quality']}   Security: {s['security']}   "
          f"Tests passed: {s['tests_passed']}/{s['tests_total']}", 10, "B")
    if report["next_steps"]:
        write("What to do next", 12, "B", gap=8)
        for i, step in enumerate(report["next_steps"], 1):
            write(f"{i}. {step}", 10, wrap=95)
    for key, title in SECTIONS:
        write(title, 12, "B", gap=8)
        if not report[key]:
            write("No issues found.", 10)
        for f in report[key]:
            write(f"{f['id']} [{f['severity']}] line {f['line'] or '-'}: {f['message']}", 10, "B", wrap=95)
            if f["suggestion"]:
                write(f"   Fix: {f['suggestion']}", 9, wrap=100)
    imp = report["improvement"]
    write("Suggested improvements", 12, "B", gap=8)
    for c in imp.get("changes", []):
        write(f"- {c['finding_id'] or 'fix'}: {c['description']}", 9, wrap=100)
    for m in imp.get("manual", []):
        write(f"- (manual) {m['finding_id']}: {m['description']}", 9, wrap=100)
    if imp.get("changed"):
        write("Improved code", 11, "B", gap=7)
        write(imp["improved_code"], 8, font="Courier", wrap=100, gap=4)
    write("Test results", 12, "B", gap=8)
    for t in report["tests"]:
        r = t["result"]
        extra = f" -> improved: {t['improved_result']['status']}" if t.get("improved_result") else ""
        write(f"{t['id']} {r['status'].upper()}: {t['description']}{extra}", 9, wrap=100)
        if r["message"]:
            write(f"   {r['message']}", 8, wrap=105, gap=4)
    write("Submitted code", 12, "B", gap=8)
    write(report["code"], 8, font="Courier", wrap=100, gap=4)
    write("Limitations", 12, "B", gap=8)
    for item in report["limitations"]:
        write(f"- {item}", 9, wrap=100)
    return bytes(pdf.output())

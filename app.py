"""Streamlit web app: Multi-Agent Code Review Assistant.

Run with:  streamlit run app.py
"""
import html
import threading
from pathlib import Path

import streamlit as st

import config
import database
import llm_client
import orchestrator
from tools import report_builder, sandbox

SAMPLES_DIR = Path(__file__).parent / "samples"
UPLOAD_TYPES = ["py", "txt", "java", "c", "cpp", "js", "ts", "cs", "go", "rb", "php", "rs"]
AGENT_ORDER = ["Code Submission Agent", "Code Error Detection Agent", "Code Quality Agent",
               "Security Analysis Agent", "Code Improvement Agent", "Test Case Generation Agent",
               "Report Generation Agent"]
ICONS = {"waiting": "⏳", "running": "🔄", "completed": "✅", "skipped": "⏭️", "failed": "❌"}

st.set_page_config(page_title="AI Code Review Assistant", page_icon="🧑‍💻", layout="wide")


# ------------------------------------------------------------------ design
CSS = """
<style>
.block-container {padding-top: 1.6rem; max-width: 1200px;}
.hero {background: linear-gradient(120deg, #4F46E5 0%, #7C3AED 55%, #06B6D4 100%);
       border-radius: 16px; padding: 26px 30px; color: #fff; margin-bottom: 18px;}
.hero h1 {margin: 0 0 4px 0; font-size: 2rem; color: #fff;}
.hero p {margin: 0; opacity: .92; font-size: 1.02rem;}
.chips span {display: inline-block; background: rgba(255,255,255,.18); border-radius: 999px;
             padding: 3px 12px; margin: 10px 6px 0 0; font-size: .82rem;}
.score-card {border-radius: 16px; padding: 18px; text-align: center; border: 1px solid rgba(128,128,128,.25);
             background: rgba(128,128,128,.07);}
.score-card .num {font-size: 3rem; font-weight: 800; line-height: 1;}
.score-card .lbl {font-weight: 600; margin-top: 4px;}
.bar {height: 10px; border-radius: 999px; background: rgba(128,128,128,.25); margin-top: 12px; overflow: hidden;}
.bar > div {height: 100%; border-radius: 999px;}
.agents {display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; margin: 8px 0 14px;}
.agent {border: 1px solid rgba(128,128,128,.28); border-radius: 12px; padding: 10px 12px;
        background: rgba(128,128,128,.06); font-size: .88rem;}
.agent b {display: block; margin-bottom: 2px;}
.agent.running {border-color: #4F46E5; box-shadow: 0 0 0 2px rgba(79,70,229,.2);}
.agent.completed {border-color: #16A34A;} .agent.failed {border-color: #DC2626;}
.agent.skipped {opacity: .65;}
.footer {text-align: center; color: #6B7280; font-size: .82rem; margin-top: 40px;
         padding-top: 14px; border-top: 1px solid rgba(128,128,128,.25);}

/* ---- page chrome ---- */
#MainMenu, footer, .stDeployButton, [data-testid="stToolbar"] {visibility: hidden; height: 0;}
[data-testid="stSidebar"] {background: linear-gradient(180deg, #EEF2FF 0%, #F8FAFC 100%);
                           border-right: 1px solid rgba(79,70,229,.15);}
[data-testid="stSidebar"] h1 {font-size: 1.35rem; color: #4338CA;}
/* ---- tabs ---- */
.stTabs [data-baseweb="tab-list"] {gap: 6px; border-bottom: 2px solid rgba(128,128,128,.18);}
.stTabs [data-baseweb="tab"] {font-weight: 600; padding: 8px 16px; border-radius: 10px 10px 0 0;}
.stTabs [aria-selected="true"] {color: #4F46E5; background: rgba(79,70,229,.08);}
/* ---- code editor look for the paste box ---- */
.stTextArea textarea {font-family: "Cascadia Code", Consolas, "Courier New", monospace; font-size: .92rem;
    background: #0F172A; color: #E2E8F0; border-radius: 12px; border: 1px solid #334155; min-height: 280px;}
.stTextArea textarea::placeholder {color: #64748B;}
.stTextArea label p {font-weight: 600;}
/* ---- buttons ---- */
.stButton > button[kind="primary"], button[data-testid="stBaseButton-primary"] {
    background: linear-gradient(120deg, #4F46E5, #7C3AED); border: 0; color: #fff; font-weight: 700;
    padding: 10px 28px; border-radius: 12px; box-shadow: 0 6px 16px rgba(79,70,229,.35);
    transition: transform .12s ease, box-shadow .12s ease;}
.stButton > button[kind="primary"]:hover, button[data-testid="stBaseButton-primary"]:hover {
    transform: translateY(-2px); box-shadow: 0 10px 22px rgba(79,70,229,.45); color: #fff;}
.stButton > button:disabled {opacity: .45; box-shadow: none;}
.stDownloadButton > button {border-radius: 10px; font-weight: 600; border: 1px solid #4F46E5; color: #4F46E5;}
.stDownloadButton > button:hover {background: #4F46E5; color: #fff;}
/* ---- metric cards, tables ---- */
[data-testid="stMetric"] {background: rgba(79,70,229,.06); border: 1px solid rgba(79,70,229,.18);
    border-radius: 14px; padding: 14px 16px;}
[data-testid="stMetricValue"] {font-weight: 800; color: #4338CA;}
[data-testid="stDataFrame"] {border-radius: 12px; overflow: hidden; border: 1px solid rgba(128,128,128,.25);}
[data-testid="stExpander"] {border-radius: 12px;}
/* ---- how-it-works cards ---- */
.steps {display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 14px; margin: 10px 0 6px;}
.step {border: 1px solid rgba(79,70,229,.2); border-radius: 16px; padding: 18px; background: #fff;
       box-shadow: 0 4px 14px rgba(15,23,42,.06);}
.step .n {display: inline-block; width: 30px; height: 30px; line-height: 30px; text-align: center; color: #fff;
          border-radius: 50%; background: linear-gradient(120deg, #4F46E5, #7C3AED); font-weight: 700;}
.step h4 {margin: 10px 0 4px 0;} .step p {margin: 0; color: #6B7280; font-size: .92rem;}
.crew {display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 4px;}
.crew span {background: rgba(79,70,229,.08); color: #4338CA; border-radius: 999px; padding: 5px 14px;
            font-size: .85rem; font-weight: 600;}
</style>
"""

AGENT_DESCRIPTIONS = {
    "Code Submission Agent": "Reads code, detects language",
    "Code Error Detection Agent": "Syntax, logic, runtime risks",
    "Code Quality Agent": "Style, naming, docstrings",
    "Security Analysis Agent": "Unsafe patterns (Bandit)",
    "Code Improvement Agent": "Fixes and improved code",
    "Test Case Generation Agent": "Builds and runs tests",
    "Report Generation Agent": "Score and final report",
}
SEVERITY_LABELS = {"high": "🔴 high", "medium": "🟠 medium", "low": "⚪ low"}
STATUS_LABELS = {"passed": "✅ passed", "failed": "❌ failed", "error": "💥 error", "timeout": "⏱️ timeout"}


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def hero():
    st.markdown(
        "<div class='hero'><h1>🧑‍💻 Multi-Agent Code Review Assistant</h1>"
        "<p>Paste a Python program and a crew of AI agents finds errors, checks style and security, "
        "suggests fixes, runs test cases and writes your report.</p>"
        "<div class='chips'><span>🐞 Error detection</span><span>🎨 Code quality</span>"
        "<span>🔒 Security scan</span><span>🛠️ Auto-fix</span><span>🧪 Sandboxed tests</span>"
        "<span>📄 PDF report</span></div></div>", unsafe_allow_html=True)


def score_color(score):
    return "#16A34A" if score >= 75 else "#F59E0B" if score >= 55 else "#DC2626"


def score_card(summary):
    color = score_color(summary["score"])
    return (f"<div class='score-card'><div class='num' style='color:{color}'>{int(summary['score'])}"
            f"<span style='font-size:1.1rem;opacity:.6'>/100</span></div>"
            f"<div class='lbl'>{html.escape(summary['verdict'])}</div>"
            f"<div class='bar'><div style='width:{int(summary['score'])}%;background:{color}'></div></div></div>")


def agent_panel(statuses):
    cards = "".join(
        f"<div class='agent {statuses[name]}'><b>{ICONS.get(statuses[name], '•')} {html.escape(name)}</b>"
        f"{html.escape(AGENT_DESCRIPTIONS[name])}<br><i>{html.escape(statuses[name])}</i></div>"
        for name in AGENT_ORDER)
    return f"<div class='agents'>{cards}</div>"


def how_it_works():
    """Shown before the first review so the page is not empty."""
    st.markdown(
        "<div class='steps'>"
        "<div class='step'><span class='n'>1</span><h4>Submit your code</h4>"
        "<p>Paste a Python program, upload a file, or try one of the built-in samples.</p></div>"
        "<div class='step'><span class='n'>2</span><h4>Seven agents review it</h4>"
        "<p>Errors, style and security are checked, a fix is proposed and tests are run in a sandbox.</p></div>"
        "<div class='step'><span class='n'>3</span><h4>Get your report</h4>"
        "<p>See a score, line-by-line issues, improved code and test results. Download as PDF.</p></div>"
        "</div>"
        "<div class='crew'>" + "".join(f"<span>{html.escape(n)}</span>" for n in AGENT_ORDER) + "</div>",
        unsafe_allow_html=True)


def footer():
    st.markdown("<div class='footer'>Multi-Agent Code Review Assistant · Tools find facts, AI interprets them, "
                "tests verify the result · AI suggestions are guidance, not a grade</div>", unsafe_allow_html=True)


# ------------------------------------------------------------------ helpers
def sample_files():
    files = {}
    for path in sorted(SAMPLES_DIR.rglob("*.py")):
        files[str(path.relative_to(SAMPLES_DIR))] = path
    return files


def show_table(rows, **_ignored):
    """st.dataframe that fills the page width on both old and new Streamlit versions."""
    try:
        st.dataframe(rows, width="stretch", hide_index=True)
    except Exception:  # older Streamlit versions do not accept width="stretch"
        st.dataframe(rows, use_container_width=True, hide_index=True)


def findings_table(findings):
    if not findings:
        st.success("No issues found in this section.")
        return
    show_table(
        [{"ID": f["id"], "Severity": SEVERITY_LABELS.get(f["severity"], f["severity"]), "Line": f["line"], "Issue": f["message"],
          "Suggested fix": f["suggestion"], "Source": f["source"]} for f in findings],
        hide_index=True)


def render_report(report, key_prefix="live"):
    s = report["summary"]
    tabs = st.tabs(["Overview", "Errors", "Quality", "Security", "Improved code", "Tests", "Download"])

    with tabs[0]:
        left, right = st.columns([1, 3])
        left.markdown(score_card(s), unsafe_allow_html=True)
        right.subheader("Summary")
        right.write(report["executive_summary"])
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Errors / logic", s["errors"])
        c2.metric("Quality issues", s["quality"])
        c3.metric("Security issues", s["security"])
        c4.metric("Tests passed", f"{s['tests_passed']}/{s['tests_total']}")
        if report["next_steps"]:
            st.subheader("What to do next")
            for number, step in enumerate(report["next_steps"], 1):
                st.write(f"{number}. {step}")
        with st.expander("How this review was made (agents)"):
            show_table([{"Agent": a["agent"], "Status": a["status"], "Seconds": a["duration_s"],
                           "Notes": "; ".join(filter(None, [a["note"]] + a["warnings"]))}
                          for a in report["agents"]], hide_index=True)
            st.caption("Limitations: " + " ".join(report["limitations"]))

    with tabs[1]:
        if s["syntax_error"]:
            st.error("Syntax error found. Deeper checks were skipped until it is fixed.")
        findings_table(report["errors"])
    with tabs[2]:
        findings_table(report["quality"])
    with tabs[3]:
        findings_table(report["security"])

    with tabs[4]:
        imp = report["improvement"]
        if not imp:
            st.info("No improvement data for this review.")
        else:
            if imp.get("summary"):
                st.write(imp["summary"])
            st.caption(f"Method: {imp.get('method', '-')}")
            for change in imp.get("changes", []):
                st.write(f"✅ **{change['finding_id'] or 'Fix'}**: {change['description']}")
            for item in imp.get("manual", []):
                st.write(f"🛠️ **{item['finding_id']}** (needs your decision): {item['description']}")
            verification = imp.get("verification")
            if verification:
                st.write("**Issue counts** (before → after)")
                keys = sorted(set(verification["before"]) | set(verification["after"]))
                show_table([{"Check": k.replace("_", " "), "Before": str(verification["before"].get(k, "-")),
                               "After": str(verification["after"].get(k, "-"))} for k in keys],
                             hide_index=True)
            if imp.get("changed"):
                st.subheader("Changes")
                st.code(imp["diff"], language="diff")
                st.subheader("Improved code")
                st.code(imp["improved_code"], language="python")
            else:
                st.info("No automatic changes were made. See the suggestions above.")

    with tabs[5]:
        if not report["tests"]:
            st.info("No tests were run for this review.")
        else:
            summary, improved = report["test_summary"], report.get("improved_test_summary")
            st.write(f"**Original code:** {summary['passed']}/{summary['total']} passed"
                     + (f"   |   **Improved code:** {improved['passed']}/{improved['total']} passed" if improved else ""))
            show_table([{
                "ID": t["id"], "Test": t["description"], "Source": t["source"],
                "Original": STATUS_LABELS.get(t["result"]["status"], t["result"]["status"]), "Details": t["result"]["message"],
                "Improved": STATUS_LABELS.get(t.get("improved_result", {}).get("status", "-"),
                                              t.get("improved_result", {}).get("status", "-"))} for t in report["tests"]],
                hide_index=True)
            if any(t["source"] == "llm" for t in report["tests"]):
                st.caption("Tests marked 'llm' have expected values suggested by AI; check them yourself.")
            st.caption("'auto' tests check the code does not crash on typical and edge inputs. "
                       "Code runs in an isolated sandbox with a time limit.")

    with tabs[6]:
        st.write("Download this review:")
        base = Path(report["filename"]).stem or "code"
        cols = st.columns(5)
        pdf = report_builder.render_pdf(report)
        if pdf:
            cols[0].download_button("PDF report", pdf, f"{base}_review.pdf", "application/pdf",
                                    key=f"{key_prefix}_pdf")
        else:
            cols[0].caption("PDF needs: pip install fpdf2")
        cols[1].download_button("HTML report", report_builder.render_html(report), f"{base}_review.html",
                                "text/html", key=f"{key_prefix}_html")
        cols[2].download_button("Markdown", report_builder.render_markdown(report), f"{base}_review.md",
                                "text/markdown", key=f"{key_prefix}_md")
        cols[3].download_button("JSON", report_builder.render_json(report), f"{base}_review.json",
                                "application/json", key=f"{key_prefix}_json")
        if report.get("pytest_file"):
            cols[4].download_button("pytest file", report["pytest_file"], f"test_{base}.py", "text/x-python",
                                    key=f"{key_prefix}_pytest")
            st.caption("pytest file: save your code as submission.py next to it and run `pytest -v`.")


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("🧑‍💻 Code Review Assistant")
    page = st.radio("Page", ["New review", "History"], label_visibility="collapsed")
    st.divider()
    st.caption("AI model: " + llm_client.describe_llm())
    use_llm = st.checkbox("Use AI model (smarter logic review, fixes and tests)",
                          value=llm_client.llm_available(), disabled=not llm_client.llm_available())
    run_tests = st.checkbox("Generate and run test cases", value=True)
    modes = ["subprocess"] + (["docker"] if sandbox.docker_available() else [])
    sandbox_mode = st.selectbox("Sandbox", modes, index=modes.index(sandbox.effective_mode()) if sandbox.effective_mode() in modes else 0)
    st.caption("Python code is analysed by Pylint, Bandit and built-in checks. Your code runs only "
               "inside the test sandbox, never in the web app itself.")
    if not llm_client.llm_available():
        st.info("No API key found. The app works in tool-only mode. Add GEMINI_API_KEY or "
                "OPENAI_API_KEY to a .env file to enable the AI features.")


# ------------------------------------------------------------------ pages
inject_css()
hero()
if page == "New review":
    st.subheader("Submit code for review")
    box_input = st.container(border=True)
    with box_input:
        paste_tab, upload_tab, sample_tab = st.tabs(["Paste code", "Upload file", "Try a sample"])
        code_input, filename = None, None
        with paste_tab:
            pasted = st.text_area("Paste your program here (press Ctrl+Enter when done)", height=300, key="pasted",
                                  placeholder="def add(a, b):\n    return a + b")
            if pasted.strip():
                code_input, filename = pasted, "pasted_code.py"
        with upload_tab:
            uploaded = st.file_uploader("Upload a source file", type=UPLOAD_TYPES)
            if uploaded is not None:
                code_input, filename = uploaded.getvalue(), uploaded.name
        with sample_tab:
            samples = sample_files()
            choice = st.selectbox("Sample program", ["(none)"] + list(samples))
            if choice != "(none)":
                code_input, filename = samples[choice].read_text(encoding="utf-8"), samples[choice].name
                st.code(code_input, language="python")

    if st.button("🔍 Run review", type="primary", disabled=code_input is None):
        statuses = {name: "waiting" for name in AGENT_ORDER}
        box = st.empty()

        def draw():
            box.markdown(agent_panel(statuses), unsafe_allow_html=True)

        def on_progress(name, status):
            statuses[name] = status
            if threading.current_thread() is threading.main_thread():  # UI calls only from main thread
                draw()

        draw()
        with st.spinner("Agents are reviewing your code..."):
            final_state = orchestrator.review_code(
                code_input, filename=filename, use_llm=use_llm, run_tests=run_tests,
                sandbox_mode=sandbox_mode, progress=on_progress)
        draw()
        report = final_state["report"]
        if report.get("error"):
            st.session_state.pop("report", None)
            st.error(report["error"])
        else:
            try:
                report["history_id"] = database.save_review(report)
            except Exception as exc:  # noqa: BLE001 - history is optional
                st.warning(f"Review could not be saved to history: {exc}")
            st.session_state["report"] = report

    if "report" not in st.session_state:
        how_it_works()
    else:
        st.divider()
        st.subheader("Review result")
        render_report(st.session_state["report"], "live")

else:
    st.header("Review history")
    rows = database.list_reviews()
    if not rows:
        st.info("No reviews saved yet. Run a review first.")
    else:
        show_table([{"ID": r["id"], "Date": r["created_at"], "File": r["filename"], "Score": r["score"],
                       "Errors": r["errors"], "Quality": r["quality"], "Security": r["security"],
                       "Tests": f"{r['tests_passed']}/{r['tests_total']}"} for r in rows])
        selected = st.selectbox("Open review #", [r["id"] for r in rows])
        left, right = st.columns([1, 5])
        if left.button("Delete this review"):
            database.delete_review(selected)
            st.rerun()
        stored = database.get_review(selected)
        if stored:
            render_report(stored, f"hist{selected}")

footer()

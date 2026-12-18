import config
import database
import pytest
from tests.helpers import GOLDEN, GOLDEN_BROKEN
from tools import report_builder
import orchestrator


@pytest.fixture
def golden_report():
    return orchestrator.review_code(GOLDEN, "golden.py", use_llm=False)["report"]


def test_full_offline_pipeline_on_golden(golden_report):
    s = golden_report["summary"]
    assert s["errors"] == 3 and s["security"] >= 1 and s["tests_total"] > 0
    assert 0 <= s["score"] <= 100 and golden_report["improvement"]["changed"]
    assert {a["agent"] for a in golden_report["agents"]} >= {"Code Submission Agent", "Test Case Generation Agent"}


def test_pipeline_on_syntax_error_reports_only_the_syntax_error():
    report = orchestrator.review_code(GOLDEN_BROKEN, "b.py", use_llm=False)["report"]
    assert report["summary"]["syntax_error"] and len(report["errors"]) == 1
    assert report["quality"] == [] and report["tests"] == []
    assert "Fix the syntax error" in report["next_steps"][0]
    assert "def divide(a, b):" in report["improvement"]["improved_code"]  # offered fix


def test_pipeline_non_python_and_invalid_input():
    report = orchestrator.review_code("public class A { public static void main(String[] a){} }", "A.java",
                                      use_llm=False)["report"]
    assert report["language"] == "java" and "Only Python" in report["executive_summary"]
    assert report["errors"] == [] and report["tests"] == []
    assert orchestrator.review_code("   ", "e.py", use_llm=False)["report"]["error"]
    assert orchestrator.review_code(b"\x00\x01", "e.py", use_llm=False)["report"]["error"]


def test_pipeline_can_skip_tests():
    report = orchestrator.review_code(GOLDEN, "g.py", use_llm=False, run_tests=False)["report"]
    assert report["tests"] == [] and report["summary"]["tests_total"] == 0


def test_progress_callback_reports_every_agent():
    seen = {}
    orchestrator.review_code(GOLDEN, "g.py", use_llm=False, progress=lambda n, s: seen.__setitem__(n, s))
    assert len(seen) == 7 and all(v in ("completed", "skipped") for v in seen.values())


def test_reports_render_and_escape_html(golden_report):
    evil = dict(golden_report, code="<script>alert(1)</script>", filename="<b>x</b>.py")
    evil["errors"] = [dict(golden_report["errors"][0], message="<img src=x onerror=alert(1)>")]
    page = report_builder.render_html(evil)
    assert "<script>alert(1)</script>" not in page and "<img src=x" not in page and "&lt;script&gt;" in page
    markdown = report_builder.render_markdown(golden_report)
    assert markdown.startswith("# Code Review Report") and "ERR-001" in markdown
    assert report_builder.render_json(golden_report).startswith("{")


def test_pdf_report_is_valid(golden_report):
    pdf = report_builder.render_pdf(golden_report)
    if pdf is None:
        pytest.skip("fpdf2 not installed")
    assert pdf[:5] == b"%PDF-" and len(pdf) > 1500


def test_pdf_handles_unicode_and_long_lines(golden_report):
    if not report_builder.pdf_available():
        pytest.skip("fpdf2 not installed")
    odd = dict(golden_report, code="x = 'héllo → 世界'\n" + "y" * 400)
    assert report_builder.render_pdf(odd)[:5] == b"%PDF-"


def test_score_is_monotonic():
    from tools.finding_utils import make_finding as mk
    none = report_builder.compute_score([], [], [], None)
    some = report_builder.compute_score([mk("error", "m", "high", 1)], [], [], None)
    more = report_builder.compute_score([mk("error", "m", "high", 1)], [], [], {"total": 4, "passed": 0})
    assert none == 100 > some > more >= 0


def test_database_roundtrip(tmp_path, monkeypatch, golden_report):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "db" / "reviews.db")
    review_id = database.save_review(golden_report)
    rows = database.list_reviews()
    assert rows[0]["id"] == review_id and rows[0]["score"] == golden_report["summary"]["score"]
    assert database.get_review(review_id)["filename"] == "golden.py"
    database.delete_review(review_id)
    assert database.list_reviews() == [] and database.get_review(review_id) is None


def test_full_pipeline_with_scripted_llm(fake_llm):
    improved = ("def calc(numbers):\n    \"\"\"Return the average.\"\"\"\n    if not numbers:\n        return 0\n"
                "    return sum(numbers) / len(numbers)\n")

    def handler(prompt):
        if "Rewrite" in prompt:
            return {"improved_code": improved, "summary": "Handled empty lists.", "changes": []}
        if "Write test cases" in prompt:
            return {"tests": [{"description": "average", "call": "calc([2, 4])", "expected": 3}], "program_tests": []}
        if "short, kind, honest feedback" in prompt:
            return {"summary": "Nice start! Watch empty lists.", "next_steps": ["Guard empty input."]}
        return {"findings": []}

    fake_llm(handler)
    code = "def calc(l):\n    return sum(l) / len(l)\n"
    report = orchestrator.review_code(code, "c.py", use_llm=True)["report"]
    assert report["executive_summary"] == "Nice start! Watch empty lists."
    assert report["improvement"]["method"] == "llm"
    assert report["improved_test_summary"]["passed"] >= report["test_summary"]["passed"]

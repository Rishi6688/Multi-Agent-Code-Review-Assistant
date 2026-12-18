"""Shared helpers for building, cleaning and numbering findings.

Finding format (used by every agent):
    {"id", "category", "severity", "line", "message", "suggestion", "source", "rule"}
category: error | quality | security | test
source:   compile | ast | pylint | bandit | builtin | llm | test
"""
import re

SEVERITIES = ("high", "medium", "low")
SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def make_finding(category, message, severity="medium", line=None, suggestion="",
                 source="", rule=""):
    """Create one finding in the standard format (id is assigned later)."""
    severity = str(severity or "medium").lower()
    if severity not in SEVERITIES:
        severity = "medium"
    try:
        line = int(line) if line is not None else None
    except (TypeError, ValueError):
        line = None
    return {
        "id": None,
        "category": category,
        "severity": severity,
        "line": line,
        "message": str(message or "").strip(),
        "suggestion": str(suggestion or "").strip(),
        "source": source,
        "rule": rule,
    }


def sort_findings(findings):
    """Sort by severity (high first), then line number, then message."""
    return sorted(
        findings,
        key=lambda f: (SEVERITY_RANK.get(f.get("severity"), 1),
                       f.get("line") if f.get("line") is not None else 10 ** 9,
                       f.get("message", "")),
    )


def number_findings(findings, prefix):
    """Assign ids such as ERR-001 in the current order. Returns the same list."""
    for index, finding in enumerate(findings, start=1):
        finding["id"] = f"{prefix}-{index:03d}"
    return findings


def _tokens(text):
    return set(re.findall(r"[a-z]{3,}", (text or "").lower()))


def _overlap(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _is_duplicate(kept, new):
    if (kept.get("rule"), kept.get("line"), kept.get("message")) == \
            (new.get("rule"), new.get("line"), new.get("message")):
        return True
    same_place = (kept.get("line") == new.get("line")
                  or kept.get("line") is None or new.get("line") is None)
    if not same_place:
        return False
    if kept.get("source") == "llm" and new.get("source") == "llm":
        return _overlap(kept["message"], new["message"]) >= 0.7
    if "llm" in (kept.get("source"), new.get("source")):
        return _overlap(kept["message"], new["message"]) >= 0.5
    return False


def dedupe_findings(findings):
    """Remove duplicates. Tool findings are kept in preference to LLM findings."""
    ordered = sorted(findings, key=lambda f: f.get("source") == "llm")  # stable
    kept = []
    for finding in ordered:
        if not any(_is_duplicate(existing, finding) for existing in kept):
            kept.append(finding)
    return kept


def clean_llm_findings(raw_items, category, line_count, rule="llm", limit=8):
    """Validate findings returned by the LLM. Invalid items are dropped."""
    cleaned = []
    if not isinstance(raw_items, list):
        return cleaned
    for item in raw_items[:limit]:
        if not isinstance(item, dict):
            continue
        message = str(item.get("message", "")).strip()
        if len(message) < 5:
            continue
        line = item.get("line")
        try:
            line = int(line)
        except (TypeError, ValueError):
            line = None
        if line is not None and not 1 <= line <= max(line_count, 1):
            line = None
        cleaned.append(make_finding(
            category, message[:300], item.get("severity", "low"), line,
            str(item.get("suggestion", ""))[:300], "llm", rule))
    return cleaned


def count_by_severity(findings):
    counts = {"high": 0, "medium": 0, "low": 0}
    for finding in findings:
        counts[finding.get("severity", "low")] = counts.get(finding.get("severity", "low"), 0) + 1
    return counts

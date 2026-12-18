"""Shared helpers for all agents: standard result format, error wrapper, LLM review helper."""
import functools
import time
import traceback

import llm_client
from tools.finding_utils import clean_llm_findings

LLM_SYSTEM = (
    "You are a careful senior code reviewer helping a student. Only report problems that really "
    "exist in the code shown. Never invent problems. Every finding must have a correct line number. "
    "Do not repeat issues the automatic tools already found. Reply with JSON only."
)


def make_result(agent, status="completed", findings=None, error=None, meta=None, **extra):
    """Standard agent output: {"agent","status","findings","error","meta", ...extras}."""
    result = {"agent": agent, "status": status, "findings": findings or [],
              "error": error, "meta": meta if meta is not None else {}}
    result.update(extra)
    return result


def safe_agent(agent_name):
    """Decorator: time the agent and turn unexpected exceptions into status='failed'."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(state):
            started = time.time()
            try:
                result = func(state)
            except Exception as exc:  # noqa: BLE001 - one agent must never crash the crew
                result = make_result(agent_name, "failed", error=f"{type(exc).__name__}: {exc}",
                                     meta={"traceback": traceback.format_exc(limit=3)})
            result.setdefault("meta", {})["duration_s"] = round(time.time() - started, 2)
            return result
        return wrapper
    return decorator


def numbered(code):
    """Return the code with line numbers (helps the LLM give correct lines)."""
    return "\n".join(f"{i:>3} | {line}" for i, line in enumerate(code.splitlines(), start=1))


def llm_enabled(state, warnings):
    """True if the LLM should be used. Adds a warning if it was requested but is unavailable."""
    if not state.get("use_llm", True):
        return False
    if not llm_client.llm_available():
        warnings.append("LLM not configured; used tools only.")
        return False
    return True


def llm_review(task, category, rule, code, known_findings, warnings):
    """Ask the LLM for extra findings. Returns a list of findings (never raises)."""
    known = "\n".join(f"- line {f['line']}: {f['message']}" for f in known_findings[:30]) or "(none)"
    prompt = (
        f"Task: {task}\n\n"
        f"Code (with line numbers):\n{numbered(code)}\n\n"
        f"Problems already found by automatic tools (do not repeat them):\n{known}\n\n"
        'Return JSON exactly like: {"findings": [{"line": 3, "severity": "low|medium|high", '
        '"message": "what is wrong", "suggestion": "how to fix it"}]}. '
        'Return {"findings": []} if you find nothing new. Maximum 6 findings.'
    )
    try:
        raw = llm_client.call_llm(prompt, system=LLM_SYSTEM, json_mode=True)
        data = llm_client.parse_llm_json(raw)
        items = data.get("findings", []) if isinstance(data, dict) else data
        return clean_llm_findings(items, category, len(code.splitlines()), rule=rule, limit=6)
    except llm_client.LLMUnavailable as exc:
        warnings.append(f"LLM unavailable: {exc}")
    except ValueError as exc:
        warnings.append(f"LLM output ignored: {exc}")
    return []


def has_syntax_error(state):
    """Syntax status from the Error agent if it already ran, else compile directly."""
    previous = state.get("error_findings")
    if isinstance(previous, dict) and "syntax_error" in previous.get("meta", {}):
        return bool(previous["meta"]["syntax_error"])
    from tools.ast_checker import check_syntax
    return bool(check_syntax(state.get("code", "")))

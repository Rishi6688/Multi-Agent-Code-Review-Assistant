"""Orchestrator (the 'crew'): runs the agents in order, passing results through a shared state.

    Submission -> Error --(syntax error?)--> Improvement -> Report
                    |no
                    +-> Quality  } run in parallel -> Improvement -> Tests -> Report
                    +-> Security }

Each agent reads/writes the same `state` dict. `state[<key>]` holds the agent's standard result.
"""
from concurrent.futures import ThreadPoolExecutor

from agents import (error_agent, improvement_agent, quality_agent, report_agent, security_agent,
                    submission_agent, test_agent)


def _step(state, key, agent, progress):
    if progress:
        progress(agent_name(agent), "running")
    result = agent.run(state)
    state[key] = result
    if progress:
        progress(agent_name(agent), result["status"])
    return result


def agent_name(agent):
    return {"submission_agent": "Code Submission Agent", "error_agent": "Code Error Detection Agent",
            "quality_agent": "Code Quality Agent", "security_agent": "Security Analysis Agent",
            "improvement_agent": "Code Improvement Agent", "test_agent": "Test Case Generation Agent",
            "report_agent": "Report Generation Agent"}[agent.__name__.split(".")[-1]]


def review_code(code, filename=None, use_llm=True, run_tests=True, sandbox_mode=None, progress=None):
    """Run the full multi-agent review. Returns the final shared state (state['report'] is the report).

    progress: optional callback progress(agent_name, status) for live UI updates.
    """
    state = {"code": code, "filename": filename, "use_llm": use_llm, "sandbox_mode": sandbox_mode}

    submission = _step(state, "submission_result", submission_agent, progress)
    supported = submission["status"] == "completed" and submission["meta"].get("supported")

    if submission["status"] != "completed":
        state["language"] = state.get("language", "unknown")
        state["report"] = {"error": submission["error"]}  # nothing to report on
        return state

    if supported:
        error = _step(state, "error_findings", error_agent, progress)
        if not error["meta"].get("syntax_error"):
            with ThreadPoolExecutor(max_workers=2) as pool:  # independent, read-only agents
                futures = [pool.submit(_step, state, "quality_findings", quality_agent, progress),
                           pool.submit(_step, state, "security_findings", security_agent, progress)]
                for future in futures:
                    future.result()
        _step(state, "improvement_result", improvement_agent, progress)
        if run_tests:
            _step(state, "test_results", test_agent, progress)

    _step(state, "report_agent_result", report_agent, progress)
    state["report"] = state["report_agent_result"].get("report", state.get("report"))
    return state

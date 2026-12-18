"""Wrappers around Pylint and Bandit. Both are optional: if missing, callers get a warning."""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

import config
from tools.finding_utils import make_finding


def tool_installed(module_name):
    return importlib.util.find_spec(module_name) is not None


def _run_on_temp_file(code, build_command):
    """Write code to a temp file, run a command on it, return (stdout, stderr)."""
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "submission.py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(code)
        result = subprocess.run(
            build_command(path), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=config.TOOL_TIMEOUT, cwd=folder)
        return result.stdout, result.stderr


# ---------------------------------------------------------------- Pylint
PYLINT_SEVERITY = {"fatal": "high", "error": "high", "warning": "medium",
                   "convention": "low", "refactor": "low", "info": "low"}

PYLINT_HINTS = {
    "missing-module-docstring": "Add a short docstring at the top of the file describing what it does.",
    "missing-function-docstring": "Add a docstring under the def line explaining what the function does.",
    "missing-class-docstring": "Add a docstring under the class line explaining its purpose.",
    "invalid-name": "Use snake_case for variables/functions and descriptive names (e.g. `numbers`, not `l`).",
    "unused-variable": "Remove the variable or use it.",
    "unused-import": "Remove the import if it is not needed.",
    "unused-argument": "Remove the parameter or use it inside the function.",
    "undefined-variable": "Define the variable before using it, or fix the spelling.",
    "eval-used": "Avoid eval(); use ast.literal_eval() for data or write explicit parsing code.",
    "line-too-long": "Break the line into shorter lines (about 79-100 characters).",
    "trailing-whitespace": "Delete the spaces at the end of the line.",
    "redefined-outer-name": "Rename the inner variable so it does not hide an outer one.",
    "broad-exception-caught": "Catch the specific exception types you expect.",
    "bare-except": "Catch specific exceptions, e.g. `except ValueError:`.",
    "consider-using-enumerate": "Use `for index, item in enumerate(items):`.",
    "consider-using-f-string": "Use an f-string, e.g. f\"Hello {name}\".",
    "too-many-branches": "Split the function into smaller helper functions.",
    "too-many-statements": "Split the function into smaller helper functions.",
    "no-else-return": "Remove the `else` after a `return`; de-indent the code.",
    "missing-final-newline": "End the file with a newline.",
    "multiple-statements": "Put each statement on its own line.",
}


def run_pylint(code, enable, disable=()):
    """Return (findings, warning). `enable` is a Pylint selector such as 'E,F' or 'C,R,W'."""
    if not tool_installed("pylint"):
        return [], "Pylint is not installed (pip install pylint); skipped."

    def command(path):
        args = [sys.executable, "-m", "pylint", path, "--output-format=json", "--score=n",
                "--persistent=n", "--disable=all", "--enable=" + enable]
        if disable:
            args.append("--disable=" + ",".join(disable))
        return args

    try:
        stdout, stderr = _run_on_temp_file(code, command)
    except subprocess.TimeoutExpired:
        return [], f"Pylint timed out after {config.TOOL_TIMEOUT}s; skipped."
    except OSError as exc:
        return [], f"Pylint could not run: {exc}"
    try:
        messages = json.loads(stdout or "[]")
    except json.JSONDecodeError:
        return [], f"Pylint output could not be read: {(stderr or stdout)[:120]}"

    findings = []
    for item in messages:
        symbol = item.get("symbol", "")
        category = "error" if item.get("type") in ("error", "fatal") else "quality"
        findings.append(make_finding(
            category,
            f"{item.get('message', '').strip()} [{item.get('message-id', '')}]",
            PYLINT_SEVERITY.get(item.get("type"), "low"),
            item.get("line"),
            PYLINT_HINTS.get(symbol, f"See Pylint rule '{symbol}' and fix as described."),
            "pylint", item.get("message-id", symbol)))
    return findings, None


# ---------------------------------------------------------------- Bandit
BANDIT_HINTS = {
    "B101": "Do not rely on assert for checks; raise an exception instead (asserts can be disabled).",
    "B102": "Avoid exec(); redesign so you do not run text as code.",
    "B105": "Do not store passwords in code; read them from environment variables, e.g. os.environ.get('PASSWORD').",
    "B106": "Do not hard-code passwords in function calls; read them from the environment.",
    "B107": "Do not use a hard-coded password as a default argument.",
    "B110": "Do not silently ignore errors; log them or handle them properly.",
    "B113": "Always pass a timeout to network requests, e.g. requests.get(url, timeout=10).",
    "B301": "Never unpickle data from untrusted sources; use JSON instead.",
    "B303": "MD5/SHA1 are weak; use hashlib.sha256 or a password hasher such as bcrypt.",
    "B307": "Never eval() user input; use ast.literal_eval() for literals or parse input explicitly.",
    "B311": "random is not secure; use the secrets module for tokens and passwords.",
    "B324": "MD5/SHA1 are weak; use hashlib.sha256 or a password hasher such as bcrypt.",
    "B404": "Be careful with subprocess; never build commands from user input.",
    "B506": "Use yaml.safe_load() instead of yaml.load().",
    "B602": "Avoid shell=True; pass a list of arguments, e.g. subprocess.run(['ls', folder]).",
    "B603": "Make sure the command arguments never come directly from user input.",
    "B605": "Avoid os.system with user input; use subprocess.run([...]) with a list of arguments.",
    "B607": "Use the full path of the executable and a list of arguments.",
    "B608": "Use parameterised SQL queries (cursor.execute(sql, params)) instead of string formatting.",
}


def run_bandit(code):
    """Return (findings, warning)."""
    if not tool_installed("bandit"):
        return [], "Bandit is not installed (pip install bandit); skipped."

    def command(path):
        return [sys.executable, "-m", "bandit", "-f", "json", "-q", path]

    try:
        stdout, stderr = _run_on_temp_file(code, command)
    except subprocess.TimeoutExpired:
        return [], f"Bandit timed out after {config.TOOL_TIMEOUT}s; skipped."
    except OSError as exc:
        return [], f"Bandit could not run: {exc}"
    try:
        data = json.loads(stdout or "{}")
    except json.JSONDecodeError:
        return [], f"Bandit output could not be read: {(stderr or stdout)[:120]}"

    findings = []
    for item in data.get("results", []):
        test_id = item.get("test_id", "")
        findings.append(make_finding(
            "security",
            f"{item.get('issue_text', '').strip()} [{test_id}] "
            f"(confidence: {str(item.get('issue_confidence', '')).lower()})",
            str(item.get("issue_severity", "LOW")).lower(),
            item.get("line_number"),
            BANDIT_HINTS.get(test_id, "Review this line and use a safer alternative "
                                      "(see bandit.readthedocs.io)."),
            "bandit", test_id))
    return findings, None

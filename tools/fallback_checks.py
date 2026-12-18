"""Small built-in checks used only when Pylint / Bandit are not installed.

They keep the Quality and Security agents useful on a machine without those packages.
"""
import ast
import re

from tools.finding_utils import make_finding


_ALLOWED_SHORT = {"i", "j", "k", "x", "y", "n", "_", "id", "self", "cls"}


def short_name_checks(code):
    """Flag one/two-letter names that tell the reader nothing (e.g. `l`, `t`, `a`, `b`).

    Pylint's default naming rules accept these, so we check them ourselves for students.
    """
    findings, seen = [], set()
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return findings

    def flag(name, line, kind):
        if len(name) <= 2 and name not in _ALLOWED_SHORT and name not in seen:
            seen.add(name)  # report each name once, at its first use
            findings.append(make_finding(
                "quality", f"{kind} name '{name}' is not descriptive.", "low", line,
                "Use a meaningful snake_case name that says what the value is "
                "(e.g. `numbers`, `total`).", "builtin", "short-name"))

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in node.args.posonlyargs + node.args.args + node.args.kwonlyargs:
                flag(arg.arg, node.lineno, "Argument")
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            flag(node.id, node.lineno, "Variable")
    return findings


def basic_quality_checks(code):
    """Docstrings, long lines, trailing spaces (used only when Pylint is missing)."""
    findings = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return findings
    if not ast.get_docstring(tree):
        findings.append(make_finding("quality", "Missing module docstring.", "low", 1,
                                     "Add a short docstring at the top of the file.",
                                     "builtin", "missing-module-docstring"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not ast.get_docstring(node):
                findings.append(make_finding(
                    "quality", f"Missing docstring for '{node.name}'.", "low", node.lineno,
                    "Add a docstring that explains what it does.", "builtin", "missing-docstring"))
    for number, line in enumerate(code.splitlines(), start=1):
        if len(line) > 100:
            findings.append(make_finding("quality", f"Line too long ({len(line)}/100).", "low",
                                         number, "Break the line into shorter lines.", "builtin",
                                         "line-too-long"))
        if line.rstrip() != line:
            findings.append(make_finding("quality", "Trailing whitespace.", "low", number,
                                         "Delete the spaces at the end of the line.", "builtin",
                                         "trailing-whitespace"))
    return findings


_SECRET_NAME = re.compile(r"(passw(or)?d|passwd|pwd|secret|api_?key|token)", re.I)


def basic_security_checks(code):
    """AST patterns for the most common student-level security problems."""
    findings = []
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return findings
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node.func)
            if name in ("eval", "exec"):
                findings.append(make_finding(
                    "security", f"Use of {name}() can run arbitrary code.", "medium", node.lineno,
                    "Never pass user input to eval/exec; use ast.literal_eval() or explicit parsing.",
                    "builtin", f"{name}-used"))
            elif name in ("os.system", "os.popen"):
                findings.append(make_finding(
                    "security", f"{name}() runs a shell command and may allow command injection.",
                    "high", node.lineno, "Use subprocess.run([...]) with a list of arguments.",
                    "builtin", "shell-command"))
            elif name.startswith("subprocess.") and any(
                    kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords):
                findings.append(make_finding(
                    "security", "subprocess call with shell=True may allow command injection.",
                    "high", node.lineno, "Pass a list of arguments and remove shell=True.",
                    "builtin", "shell-true"))
            elif name in ("pickle.load", "pickle.loads", "yaml.load"):
                findings.append(make_finding(
                    "security", f"{name}() on untrusted data can execute code.", "medium",
                    node.lineno, "Use JSON or yaml.safe_load() for untrusted data.",
                    "builtin", "unsafe-deserialization"))
            elif name in ("hashlib.md5", "hashlib.sha1"):
                findings.append(make_finding(
                    "security", f"{name} is a weak hash.", "medium", node.lineno,
                    "Use hashlib.sha256 or a password hasher such as bcrypt.", "builtin", "weak-hash"))
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str) and node.value.value:
            for target in node.targets:
                if isinstance(target, ast.Name) and _SECRET_NAME.search(target.id):
                    findings.append(make_finding(
                        "security", f"Possible hard-coded secret in '{target.id}'.", "low",
                        node.lineno, "Read secrets from environment variables instead.",
                        "builtin", "hardcoded-secret"))
    return findings


def _call_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return f"{func.value.id}.{func.attr}"
    return ""

"""Deterministic syntax and structural checks using Python's ast / compile().  [M2]

No API key or external package needed.
"""
import ast
import warnings

from tools.finding_utils import make_finding


def check_syntax(code):
    """Return a list of syntax findings (empty list means the code parses)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # e.g. SyntaxWarning for `x is 5`
            compile(code, "<submitted>", "exec")
        return []
    except SyntaxError as exc:
        text = (exc.text or "").rstrip()
        message = f"Syntax error: {exc.msg}"
        if text:
            message += f" (near: {text.strip()})"
        return [make_finding(
            category="error",
            message=message,
            severity="high",
            line=exc.lineno,
            suggestion=_syntax_hint(exc.msg),
            source="compile",
            rule="SyntaxError",
        )]
    except (ValueError, MemoryError, RecursionError) as exc:
        return [make_finding("error", f"Code could not be compiled: {exc}",
                             "high", None, "Check for null bytes or extreme nesting.",
                             "compile", "CompileError")]


def _syntax_hint(msg):
    msg = (msg or "").lower()
    if "expected ':'" in msg:
        return "Add a ':' at the end of the statement (def, if, for, while, class)."
    if "was never closed" in msg or "unexpected eof" in msg:
        return "Close the open bracket, parenthesis or quote."
    if "indent" in msg:
        return "Fix the indentation so blocks line up consistently (use 4 spaces)."
    if "invalid syntax" in msg:
        return "Check this line and the one before it for missing symbols or typos."
    return "Fix the syntax at this line and re-run the review."


class _RiskVisitor(ast.NodeVisitor):
    """Collects structural runtime risks that can be spotted without running code."""

    def __init__(self):
        self.findings = []

    def visit_BinOp(self, node):
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            self._check_divisor(node, node.right)
        self.generic_visit(node)

    def _check_divisor(self, node, divisor):
        # Literal zero: certain crash
        if isinstance(divisor, ast.Constant) and divisor.value == 0:
            self.findings.append(make_finding(
                "error", "Division by the constant zero always raises ZeroDivisionError.",
                "high", node.lineno, "Remove the division or use a non-zero divisor.",
                "ast", "div-by-zero-literal"))
        # Anything that is not a non-zero literal: possible crash
        elif not isinstance(divisor, ast.Constant):
            self.findings.append(make_finding(
                "error",
                "Possible ZeroDivisionError: divisor is not checked before use.",
                "medium", node.lineno,
                "Check that the divisor is not zero (for example `if b == 0:`) "
                "before dividing.",
                "ast", "div-by-zero-risk"))

    def visit_ExceptHandler(self, node):
        if node.type is None:
            self.findings.append(make_finding(
                "error", "Bare 'except:' hides all errors, including bugs.",
                "medium", node.lineno,
                "Catch specific exceptions, e.g. `except ValueError:`.",
                "ast", "bare-except"))
        self.generic_visit(node)

    def _check_defaults(self, node):
        for default in node.args.defaults + [d for d in node.args.kw_defaults if d]:
            if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                self.findings.append(make_finding(
                    "error",
                    f"Mutable default argument in '{node.name}' is shared between calls.",
                    "medium", node.lineno,
                    "Use `None` as the default and create the list/dict inside the function.",
                    "ast", "mutable-default"))

    def visit_FunctionDef(self, node):
        self._check_defaults(node)
        self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Compare(self, node):
        for op, right in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(right, ast.Constant) \
                    and isinstance(right.value, (int, str, float)) \
                    and not isinstance(right.value, bool):
                self.findings.append(make_finding(
                    "error", "Comparing with a literal using 'is' is unreliable.",
                    "low", node.lineno, "Use '==' or '!=' for value comparison.",
                    "ast", "is-literal"))
        self.generic_visit(node)

    def visit_For(self, node):
        # range(1, len(x)) often skips the first element (off-by-one candidate)
        it = node.iter
        if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name)
                and it.func.id == "range" and len(it.args) >= 2
                and isinstance(it.args[0], ast.Constant) and it.args[0].value == 1
                and isinstance(it.args[1], ast.Call)
                and isinstance(it.args[1].func, ast.Name)
                and it.args[1].func.id == "len"):
            self.findings.append(make_finding(
                "error",
                "Loop uses range(1, len(...)), which skips the first element. "
                "Possible off-by-one logic error.",
                "medium", node.lineno,
                "Use range(len(...)) or iterate directly over the sequence "
                "unless skipping the first item is intended.",
                "ast", "range-skips-first"))
        self.generic_visit(node)


def find_runtime_risks(code):
    """Return structural runtime/logic risk findings. Assumes code already parses."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    visitor = _RiskVisitor()
    visitor.visit(tree)
    return visitor.findings

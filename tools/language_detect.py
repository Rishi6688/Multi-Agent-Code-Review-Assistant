"""Detect the programming language of a submission (file extension first, then content)."""
import ast
import os
import re

EXTENSIONS = {
    ".py": "python", ".java": "java", ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp",
    ".cxx": "cpp", ".hpp": "cpp", ".js": "javascript", ".ts": "typescript", ".cs": "csharp",
    ".go": "go", ".rb": "ruby", ".php": "php", ".rs": "rust", ".kt": "kotlin",
    ".swift": "swift", ".sql": "sql", ".sh": "bash",
}

# language -> list of (regex, weight)
SIGNATURES = {
    "python": [
        (r"^\s*def \w+\(.*\)\s*(->\s*[^:]+)?:\s*$", 3), (r"^\s*import \w+", 1),
        (r"^\s*from \w[\w.]* import ", 2), (r"\bprint\(", 1), (r"^\s*elif\b", 2),
        (r"^\s*class \w+(\(.*\))?:\s*$", 2), (r"if __name__ == ['\"]__main__['\"]", 3),
        (r"\bself\b", 1), (r"^\s*(for|while|if) .*:\s*$", 1), (r"\bNone\b|\bTrue\b|\bFalse\b", 1),
    ],
    "java": [
        (r"public\s+class\s+\w+", 3), (r"System\.out\.print", 3),
        (r"public\s+static\s+void\s+main", 4), (r"\bString\[\]\s+args", 2),
        (r"\bimport\s+java\.", 3), (r"\bnew\s+\w+\(", 1),
    ],
    "c": [
        (r"#include\s*<std(io|lib)\.h>", 4), (r"\bprintf\s*\(", 2), (r"\bscanf\s*\(", 2),
        (r"\bint\s+main\s*\(", 2), (r"\bmalloc\s*\(", 2),
    ],
    "cpp": [
        (r"#include\s*<iostream>", 4), (r"\bstd::", 3), (r"\bcout\s*<<", 3),
        (r"\bcin\s*>>", 3), (r"using\s+namespace\s+std", 3), (r"\bint\s+main\s*\(", 1),
    ],
    "javascript": [
        (r"\bconsole\.log\(", 3), (r"\bfunction\s+\w+\s*\(", 2), (r"=>", 1),
        (r"\b(const|let)\s+\w+\s*=", 2), (r"\brequire\(", 2), (r"===", 2),
    ],
    "csharp": [
        (r"\busing\s+System", 4), (r"Console\.Write", 3), (r"\bnamespace\s+\w+", 2),
        (r"\bstatic\s+void\s+Main", 3),
    ],
    "go": [(r"^package\s+\w+", 3), (r"\bfunc\s+\w+\(", 3), (r"\bfmt\.Print", 3), (r":=", 1)],
    "php": [(r"<\?php", 5), (r"\$\w+\s*=", 2), (r"\becho\b", 1)],
    "ruby": [(r"^\s*end\s*$", 2), (r"\bputs\b", 2), (r"^\s*def \w+\s*$", 2)],
    "rust": [(r"\bfn\s+\w+\(", 3), (r"\blet\s+mut\b", 3), (r"println!\(", 3)],
}


def detect_language(code, filename=None):
    """Return (language, confidence 0-1, method). Language is 'unknown' if unsure."""
    if filename:
        extension = os.path.splitext(filename)[1].lower()
        if extension in EXTENSIONS:
            return EXTENSIONS[extension], 0.95, "file extension"

    scores = {}
    for language, patterns in SIGNATURES.items():
        score = 0
        for pattern, weight in patterns:
            if re.search(pattern, code, re.MULTILINE):
                score += weight
        if score:
            scores[language] = score

    # Valid Python that has at least one Python-looking feature is Python.
    if code.strip():
        try:
            ast.parse(code)
            if scores.get("python", 0) >= 1 and "{" not in code.replace("{}", ""):
                return "python", min(0.6 + 0.05 * scores["python"], 0.95), "parsed as Python"
        except SyntaxError:
            pass

    if not scores:
        return "unknown", 0.0, "no recognisable patterns"
    best = max(scores, key=scores.get)
    total = sum(scores.values())
    if scores[best] < 2:
        return "unknown", 0.0, "too few clues"
    return best, round(scores[best] / total, 2), "content patterns"

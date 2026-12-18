"""Code Submission Agent: accepts pasted/uploaded code, cleans it and identifies the language."""
import config
from agents.base import make_result, safe_agent
from tools.language_detect import detect_language

SUPPORTED = ("python",)


def _decode(raw):
    if isinstance(raw, str):
        return raw, None
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return raw.decode(encoding), (None if encoding == "utf-8-sig" else f"decoded as {encoding}")
        except (UnicodeDecodeError, UnicodeError):
            continue
    return raw.decode("utf-8", errors="replace"), "some characters could not be decoded"


@safe_agent("Code Submission Agent")
def run(state):
    """Input: state['code'] (str or bytes) and optional state['filename'].
    Output: normalised state['code'] is written back; the result meta holds language details."""
    name = "Code Submission Agent"
    raw = state.get("code")
    if raw is None:
        return make_result(name, "failed", error="No code was submitted.")
    warnings = []
    code, note = _decode(raw)
    if note:
        warnings.append(note)
    code = code.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")

    if "\x00" in code:
        return make_result(name, "failed", error="The file looks binary, not source code.")
    if not code.strip():
        return make_result(name, "failed", error="The submitted code is empty.")
    if len(code.encode("utf-8")) > config.MAX_BYTES:
        return make_result(name, "failed", error=f"File is too large (limit {config.MAX_BYTES // 1000} KB).")
    line_count = len(code.splitlines())
    if line_count > config.MAX_LINES:
        return make_result(name, "failed",
                           error=f"Code has {line_count} lines; the limit is {config.MAX_LINES}.")

    language, confidence, method = detect_language(code, state.get("filename"))
    supported = language in SUPPORTED
    if not supported:
        warnings.append(f"Detected language '{language}'. Only Python is analysed in this version.")

    state["code"] = code
    state["language"] = language
    return make_result(name, "completed", meta={
        "language": language, "confidence": confidence, "detection_method": method,
        "supported": supported, "line_count": line_count, "char_count": len(code),
        "filename": state.get("filename") or "pasted_code", "warnings": warnings})

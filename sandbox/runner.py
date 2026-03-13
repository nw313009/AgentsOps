"""
Sandbox runner — executes CODE_PAYLOAD from environment.

Outputs a JSON result to stdout.  stdout/stderr from the executed code
are captured separately and included in the result JSON.

Intentionally minimal: no imports beyond stdlib.
"""

import io
import json
import os
import sys
import traceback


def main() -> None:
    code = os.environ.get("CODE_PAYLOAD", "")

    if not code.strip():
        print(json.dumps({"ok": True, "output": "", "error": None}))
        return

    captured_stdout = io.StringIO()
    captured_stderr = io.StringIO()
    original_stdout = sys.stdout
    original_stderr = sys.stderr
    sys.stdout = captured_stdout
    sys.stderr = captured_stderr

    try:
        exec(compile(code, "<sandbox>", "exec"), {})  # noqa: S102
        sys.stdout = original_stdout
        sys.stderr = original_stderr
        print(json.dumps({
            "ok": True,
            "output": captured_stdout.getvalue()[:50_000],
            "error": None,
        }))
    except Exception:
        sys.stdout = original_stdout
        sys.stderr = original_stderr
        print(json.dumps({
            "ok": False,
            "output": captured_stdout.getvalue()[:50_000],
            "error": traceback.format_exc()[:50_000],
        }))
        sys.exit(1)


if __name__ == "__main__":
    main()

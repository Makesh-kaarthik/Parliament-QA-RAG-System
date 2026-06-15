"""Helper to emit deterministic progress markers while keeping build_pdf_index logic intact.

This wrapper runs `build_pdf_index.py` but provides a progress stream by parsing
its stdout markers.

It is used by the backend SSE endpoint.

Expected stdout lines from build_pdf_index.py:
  - "  [  1/1234]  Q.<q_no> ..."   (loop progress)

We translate those into:
  PROGRESS: <i> / <total>   (only for numeric parsing)

This wrapper does not change any indexing/retrieval logic.
"""

import argparse
import os
import re
import subprocess
import sys


LOOP_RE = re.compile(r"\[\s*(?P<i>\d+)/(?P<total>\d+)\]", re.MULTILINE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records-json", required=True)
    ap.add_argument("--output-json", required=True)
    ap.add_argument("--max-questions", default="0")
    args = ap.parse_args()

    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    build_script = os.path.join(root_dir, "scripts", "build_pdf_index.py")

    proc = subprocess.Popen(
        [
            sys.executable,
            build_script,
            "--records-json",
            args.records_json,
            "--output-json",
            args.output_json,
            "--max-questions",
            args.max_questions,
        ],
        cwd=root_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        universal_newlines=True,
    )

    assert proc.stdout is not None
    for line in proc.stdout:
        # Emit original stdout as-is (backend will capture for error reporting if needed)
        print(line, end="")

        m = LOOP_RE.search(line)
        if m:
            i = int(m.group("i"))
            total = int(m.group("total"))
            if total > 0:
                # Marker consumed by backend SSE parser
                print(f"PROGRESS: {i} {total}")
                sys.stdout.flush()

    rc = proc.wait()
    sys.exit(rc)


if __name__ == "__main__":
    main()


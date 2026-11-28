import difflib
import re
from typing import Any

CONTEXT_LINES = 3
MAX_DIFF_LINES = 500

HUNK_RE = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def unified_diff(original: str, candidate: str) -> dict[str, Any]:
    raw_lines = list(
        difflib.unified_diff(
            original.splitlines(),
            candidate.splitlines(),
            fromfile="current",
            tofile="candidate",
            n=CONTEXT_LINES,
            lineterm="",
        )
    )
    lines: list[dict[str, Any]] = []
    added = 0
    removed = 0
    old_line = 0
    new_line = 0
    truncated = False

    for raw_line in raw_lines:
        if len(lines) >= MAX_DIFF_LINES:
            truncated = True
            break
        if raw_line.startswith("--- ") or raw_line.startswith("+++ "):
            lines.append({"kind": "header", "text": raw_line, "old_line": None, "new_line": None})
            continue
        match = HUNK_RE.match(raw_line)
        if match:
            old_line = int(match.group(1))
            new_line = int(match.group(3))
            lines.append({"kind": "hunk", "text": raw_line, "old_line": old_line, "new_line": new_line})
            continue
        if raw_line.startswith("\\"):
            lines.append({"kind": "meta", "text": raw_line, "old_line": None, "new_line": None})
            continue
        marker = raw_line[:1]
        text = raw_line[1:]
        if marker == "+":
            lines.append({"kind": "add", "text": text, "old_line": None, "new_line": new_line})
            new_line += 1
            added += 1
        elif marker == "-":
            lines.append({"kind": "remove", "text": text, "old_line": old_line, "new_line": None})
            old_line += 1
            removed += 1
        else:
            lines.append({"kind": "context", "text": text, "old_line": old_line, "new_line": new_line})
            old_line += 1
            new_line += 1

    if truncated:
        lines.append({
            "kind": "meta",
            "text": f"... diff truncated after {MAX_DIFF_LINES} lines",
            "old_line": None,
            "new_line": None,
        })
    return {"lines": lines, "added": added, "removed": removed, "truncated": truncated}

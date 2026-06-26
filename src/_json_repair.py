"""JSON repair utilities for recovering valid JSON from LLM output with formatting issues."""

import json


def _repair_and_parse(raw: str) -> dict:
    """Attempt to recover valid JSON from Claude output with common formatting issues."""
    # Replace smart/curly quotes (U+201C/D left/right double, U+2018/9 single) with ASCII
    cleaned = (
        raw
        .replace("“", '"').replace("”", '"')
        .replace("‘", "'").replace("’", "'")
    )
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Scan char-by-char: fix unescaped control chars and invalid backslash escapes
    VALID_ESCAPES = set(r'"\\/bfnrtu')
    out = []
    in_string = False
    i = 0
    while i < len(cleaned):
        ch = cleaned[i]
        if not in_string:
            out.append(ch)
            if ch == '"':
                in_string = True
            i += 1
            continue
        # Inside a string
        if ch == '"':
            out.append(ch)
            in_string = False
            i += 1
            continue
        if ch == "\\":
            # Check the next character
            nxt = cleaned[i + 1] if i + 1 < len(cleaned) else ""
            if nxt in VALID_ESCAPES:
                out.append(ch)
                out.append(nxt)
                i += 2
            else:
                # Invalid escape: double the backslash so it becomes a literal backslash
                out.append("\\\\")
                i += 1
            continue
        if ch == "\n":
            out.append("\\n")
            i += 1
            continue
        if ch == "\r":
            out.append("\\r")
            i += 1
            continue
        if ch == "\t":
            out.append("\\t")
            i += 1
            continue
        out.append(ch)
        i += 1

    return json.loads("".join(out))

"""Split CSS declarations without treating quoted text as style rules."""
import re


def declarations(text):
    """Keep semicolons in strings and functions (including data URLs) in their value."""
    if not any(ch in text for ch in ("(", "'", '"', "\\", "/*")):
        return text.split(";")
    parts = []
    start = depth = 0
    quote = None
    for token in re.finditer(r"""\\.|/\*|\*/|['"();]""", text, re.S):
        mark = token[0]
        if quote:
            if mark==quote:
                quote = None
        elif mark in ("'", '"', "/*"):
            quote = "*/" if mark=="/*" else mark
        elif mark=="(":
            depth += 1
        elif mark==")" and depth:
            depth -= 1
        elif mark==";" and depth==0:
            parts.append(text[start:token.start()])
            start = token.end()
    parts.append(text[start:])
    return parts

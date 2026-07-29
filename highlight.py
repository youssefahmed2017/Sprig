from dataclasses import dataclass

KEYWORD_CONTROL = {"if", "elif", "else", "while", "for", "in", "return", "pass"}
KEYWORD_DECL = {"var", "const", "func"}
KEYWORD_OPWORD = {
    "GREATER_THAN", "LESS_THAN", "GREATER_OR_EQUAL_THAN", "LESS_OR_EQUAL_THAN",
    "EQUAL", "NOT_EQUAL", "IS", "NOT", "ISNT",
}
BOOL_WORDS = {"True", "False"}

TWO_CHAR_OPS = {"+=", "-=", "*=", "!=", ">=", "<="}
OPERATOR_CHARS = set("+-*/%=<>!")
PUNCT_CHARS = set("(){}[],:.")


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    category: str
    text: str

    def to_dict(self):
        return {"start": self.start, "end": self.end, "category": self.category, "text": self.text}


def highlight(source):
    """Classify `source` into (start, end, category) spans.

    This performs no rendering — it only says *what* each span is
    (keyword, string, comment, ...). A renderer (ANSI in a terminal,
    an editor's own GPU text layer, a PyCharm/VSCode grammar mapping
    categories to theme colors, ...) decides how each category looks.
    """
    spans = []
    i = 0
    n = len(source)

    while i < n:
        ch = source[i]

        if ch in " \t\r\n":
            i += 1
            continue

        if ch == "#":
            start = i
            while i < n and source[i] != "\n":
                i += 1
            spans.append(Span(start, i, "comment", source[start:i]))
            continue

        if ch in "\"'":
            start = i
            i = _skip_string(source, i)
            spans.append(Span(start, i, "string", source[start:i]))
            continue

        if ch.isdigit():
            start = i
            while i < n and source[i].isdigit():
                i += 1
            spans.append(Span(start, i, "number", source[start:i]))
            continue

        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (source[i].isalnum() or source[i] == "_"):
                i += 1
            word = source[start:i]

            if word == "vars" and i < n and source[i] in "\"'":
                new_spans, i = _scan_vars_string(source, start)
                spans.extend(new_spans)
                continue

            if word in KEYWORD_DECL:
                spans.append(Span(start, i, "keyword.declaration", word))
                i = _tag_declared_type(source, i, spans)
                continue

            if word in KEYWORD_CONTROL:
                spans.append(Span(start, i, "keyword.control", word))
                continue

            if word in KEYWORD_OPWORD:
                spans.append(Span(start, i, "keyword.operator", word))
                continue

            if word in BOOL_WORDS:
                spans.append(Span(start, i, "boolean", word))
                continue

            if _next_is_call(source, i):
                spans.append(Span(start, i, "function", word))
            else:
                spans.append(Span(start, i, "variable", word))
            continue

        two = source[i:i + 2]
        if two in TWO_CHAR_OPS:
            spans.append(Span(i, i + 2, "operator", two))
            i += 2
            continue

        if ch in OPERATOR_CHARS:
            spans.append(Span(i, i + 1, "operator", ch))
            i += 1
            continue

        if ch in PUNCT_CHARS:
            spans.append(Span(i, i + 1, "punctuation", ch))
            i += 1
            continue

        i += 1  # unrecognized char — best-effort highlighter, never fails

    return spans


def highlight_json(source):
    """Same as highlight(), as plain dicts — easy to hand to an editor plugin over JSON-RPC/LSP."""
    return [span.to_dict() for span in highlight(source)]


def _skip_string(source, i):
    quote = source[i]
    i += 1
    n = len(source)
    while i < n and source[i] != quote and source[i] != "\n":
        i += 1
    if i < n and source[i] == quote:
        i += 1
    return i


def _scan_vars_string(source, start):
    """Split a vars"..." literal into alternating literal-text spans and
    {expr} interpolation spans, matching CustomParser's own tokenizer:
    no nesting, a {...} span runs to the next '}' (or end of string)."""
    n = len(source)
    i = start + len("vars")
    quote = source[i]
    i += 1

    spans = []
    text_start = start

    while i < n and source[i] != quote:
        if source[i] == "{":
            if i > text_start:
                spans.append(Span(text_start, i, "string.interpolated", source[text_start:i]))
            brace_start = i
            i += 1
            while i < n and source[i] != "}" and source[i] != quote:
                i += 1
            if i < n and source[i] == "}":
                i += 1
            spans.append(Span(brace_start, i, "string.interpolation", source[brace_start:i]))
            text_start = i
            continue
        i += 1

    if i < n and source[i] == quote:
        i += 1

    if i > text_start:
        spans.append(Span(text_start, i, "string.interpolated", source[text_start:i]))

    return spans, i


def _tag_declared_type(source, i, spans):
    n = len(source)
    j = i
    while j < n and source[j] in " \t":
        j += 1
    if j >= n or source[j] != ":":
        return i

    spans.append(Span(j, j + 1, "punctuation", ":"))
    j += 1
    while j < n and source[j] in " \t":
        j += 1

    start = j
    while j < n and (source[j].isalnum() or source[j] == "_"):
        j += 1
    if j > start:
        spans.append(Span(start, j, "type", source[start:j]))
    return j


def _next_is_call(source, i):
    n = len(source)
    j = i
    while j < n and source[j] in " \t":
        j += 1
    return j < n and source[j] == "("


# ------------------------------------------------------------------
# Example renderer. NOT part of the highlighter's contract — it just
# demonstrates that a renderer only needs `category -> color`. A real
# consumer (VSCode TextMate grammar, PyCharm annotator, a GPU-rendered
# editor) would map the same categories to its own theme instead.
# ------------------------------------------------------------------

ANSI_COLORS = {
    "comment": "\033[90m",
    "string": "\033[32m",
    "string.interpolated": "\033[32m",
    "string.interpolation": "\033[38;5;208m",
    "number": "\033[36m",
    "boolean": "\033[35m",
    "keyword.control": "\033[35m",
    "keyword.declaration": "\033[35m",
    "keyword.operator": "\033[35m",
    "type": "\033[33m",
    "function": "\033[34m",
    "variable": "\033[97m",
    "operator": "\033[91m",
    "punctuation": "\033[90m",
}
ANSI_RESET = "\033[0m"


def to_ansi(source):
    spans = highlight(source)
    out = []
    pos = 0
    for span in spans:
        out.append(source[pos:span.start])
        color = ANSI_COLORS.get(span.category, "")
        out.append(f"{color}{span.text}{ANSI_RESET}" if color else span.text)
        pos = span.end
    out.append(source[pos:])
    return "".join(out)


if __name__ == "__main__":
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    path = sys.argv[1] if len(sys.argv) > 1 else "myapp.sprg"
    with open(path, encoding="utf-8") as f:
        source = f.read()
    print(to_ansi(source))

# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Single iterative lexical scanner, balanced delimiter reader, and lossless pre-cleaner."""

from __future__ import annotations

import collections
import re
from dataclasses import dataclass

UNICODE_SANITIZE_MAP: dict[str, str] = {
    # CJK full-width punctuation from Mathpix
    "\uff0e": ".",
    "\uff0c": ",",
    "\uff1a": ":",
    "\uff1b": ";",
    "\uff1f": "?",
    "\uff01": "!",
    "\uff08": "(",
    "\uff09": ")",
    "\uff07": "'",
    "\uff0d": "-",
    "\u3008": r"$\langle$",
    "\u3009": r"$\rangle$",
    "\u300a": r"$\langle\!\langle$",
    "\u300b": r"$\rangle\!\rangle$",
    "\u00ab": r"$\langle\!\langle$",
    "\u00bb": r"$\rangle\!\rangle$",
    "\u27e8": r"$\langle$",
    "\u27e9": r"$\rangle$",
    # Common math/OCR Unicode
    "\u00b1": r"$\pm$",
    "\u00d7": r"$\times$",
    "\u00f7": r"$\div$",
    "\u2192": r"$\rightarrow$",
    "\u27f6": r"$\longrightarrow$",
    "\u27f9": r"$\Longrightarrow$",
    "\u21d2": r"$\Rightarrow$",
    "\u21d4": r"$\Leftrightarrow$",
    "\u2264": r"$\le$",
    "\u2265": r"$\ge$",
    "\u2260": r"$\neq$",
    "\u2208": r"$\in$",
    "\u2209": r"$\notin$",
    "\u2282": r"$\subset$",
    "\u2286": r"$\subseteq$",
    "\u222a": r"$\cup$",
    "\u2229": r"$\cap$",
    "\u221e": r"$\infty$",
    "\u2200": r"$\forall$",
    "\u2203": r"$\exists$",
    "\u25a1": r"$\square$",
    "\u25a0": r"$\blacksquare$",
    "\u2026": r"\ldots{}",
    "\u00a0": " ",
    "\u2013": "--",
    "\u2014": "---",
    "\u2018": "`",
    "\u2019": "'",
    "\u201c": "``",
    "\u201d": "''",
    # Accented Latin letters for pdfLaTeX safety
    "\u00e9": r"\'e",
    "\u00e8": r"\`e",
    "\u00ea": r"\^e",
    "\u00eb": r"\"e",
    "\u00e1": r"\'a",
    "\u00e0": r"\`a",
    "\u00e2": r"\^a",
    "\u00e4": r"\"a",
    "\u00e5": r"\aa{}",
    "\u00f3": r"\'o",
    "\u00f2": r"\`o",
    "\u00f4": r"\^o",
    "\u00f6": r"\"o",
    "\u0151": r"\H{o}",
    "\u00fc": r"\"u",
    "\u00dc": r"\"U",
    "\u00e7": r"\c{c}",
    "\u00c9": r"\'E",
    "\u00ef": r"\"{\i}",
    # Greek letters occasionally emitted raw by Mathpix OCR
    "\u03b1": r"$\alpha$",
    "\u03b2": r"$\beta$",
    "\u03b3": r"$\gamma$",
    "\u03b4": r"$\delta$",
    "\u03b5": r"$\varepsilon$",
    "\u03b6": r"$\zeta$",
    "\u03b7": r"$\eta$",
    "\u03b8": r"$\theta$",
    "\u03bb": r"$\lambda$",
    "\u03bc": r"$\mu$",
    "\u03bd": r"$\nu$",
    "\u03be": r"$\xi$",
    "\u03c0": r"$\pi$",
    "\u03c1": r"$\rho$",
    "\u03c3": r"$\sigma$",
    "\u03c4": r"$\tau$",
    "\u03c6": r"$\varphi$",
    "\u03c7": r"$\chi$",
    "\u03c8": r"$\psi$",
    "\u03c9": r"$\omega$",
    "\u0393": r"$\Gamma$",
    "\u0394": r"$\Delta$",
    "\u03a3": r"$\Sigma$",
    "\u03a6": r"$\Phi$",
    "\u03a8": r"$\Psi$",
    "\u03a9": r"$\Omega$",
}

COMPOUND_HYPHEN_PREFIXES = {
    "well", "non", "self", "semi", "co", "pre", "post", "sub", "anti", "multi",
    "quasi", "pseudo", "counter", "inter", "intra", "cross", "half", "two",
    "one", "zero", "piece", "path", "arc", "real", "complex", "finite",
    "infinite", "locally", "simply", "open", "closed", "left", "right",
    "upper", "lower", "first", "second", "third", "n",
}

_TEX_VERBATIM_ENVS = ("verbatim", "verbatim*", "lstlisting", "minted", "Verbatim")
_TEX_MATH_ENVS = (
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "eqnarray", "eqnarray*", "flalign", "flalign*",
    "alignat", "alignat*",
)
_TEXT_MODE_MATH_MACROS = (r"\text", r"\intertext", r"\shortintertext", r"\mbox", r"\hbox")

_VERB_CMD_RE = re.compile(r"\\verb\*?([^\sA-Za-z])")
_BEGIN_ENV_RE = re.compile(r"\\begin\{([^}]+)\}")

# Shared unsafe TeX primitive detector (used by emitters.py and quality.py)
UNSAFE_TEX_RE = re.compile(
    r"\\(?:immediate\s*)?\\?write\s*(?:0*18(?![0-9])|['\"][0-9A-Fa-f]+|\\[A-Za-z@]+)|"
    r"\\(?:openin|openout|read|readline|ShellEscape|directlua|latelua|luaexec|@@input)\b|"
    r'\\(?:@@)?(?:input|include)(?![A-Za-z@])(?:\s*\{\s*(?:[/\\]|[^}]*\.\.|[^}]*:)[^}]*\}|\s*"(?:[/\\]|[^"]*\.\.|[^"]*:)[^"]*"|\s+(?:[/\\]|[^\s%{}]*\.\.|[^\s%{}]*:)[^\s%{}]*)|'
    r"\\usepackage(?:\[[^\]]*\])?\s*\{[^}]*(?:\.\.|[:\\/])[^}]*\}",
    re.IGNORECASE,
)

TYPST_INCLUDE_IMPORT_RE = re.compile(r'(?:^|[^A-Za-z0-9_])(?:include|import)\s*"([^"]+)"')
TYPST_RESOURCE_CALL_RE = re.compile(
    r"(?:^|[^A-Za-z0-9_])(image|read|csv|json|xml|yaml|toml|cbor|bytes|bibliography)\s*\("
)


def extract_typst_resource_arg_strings(args_text: str) -> list[str]:
    """Extract positional string paths and `path:`/`style:` string kwargs from Typst call args."""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    i = 0
    n = len(args_text)
    while i < n:
        ch = args_text[i]
        if ch == '"':
            j = i + 1
            while j < n:
                if args_text[j] == "\\":
                    j += 2
                    continue
                if args_text[j] == '"':
                    j += 1
                    break
                j += 1
            cur.append(args_text[i:j])
            i = j
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth > 0:
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)

    def _unescape_q(lit: str) -> str:
        inner = lit[1:-1] if len(lit) >= 2 and lit[0] == '"' and lit[-1] == '"' else lit
        return inner.replace('\\"', '"').replace("\\\\", "\\")

    out: list[str] = []
    for part in parts:
        m_pos = re.match(r'^"((?:\\.|[^"\\])*)"$', part)
        if m_pos:
            out.append(_unescape_q(m_pos.group(0)))
            continue
        m_kw = re.match(r'^(?:path|style)\s*:\s*("((?:\\.|[^"\\])*)")$', part)
        if m_kw:
            out.append(_unescape_q(m_kw.group(1)))
    return out


@dataclass(frozen=True)
class Span:
    kind: str
    start: int
    end: int
    text: str


def find_matching_delim(text: str, open_idx: int, open_ch: str = "[", close_ch: str = "]") -> int:
    """Iteratively find index of matching closing delimiter accounting for backslash escapes."""
    if open_idx < 0 or open_idx >= len(text) or text[open_idx] != open_ch:
        return -1
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def read_balanced(text: str, pos: int, open_ch: str = "{", close_ch: str = "}") -> tuple[str, int]:
    """Read `{...}` / `[...]` content starting at `pos`; returns `(inner, next_pos)` or `("", -1)`."""
    end_idx = find_matching_delim(text, pos, open_ch, close_ch)
    if end_idx == -1:
        return "", -1
    return text[pos + 1 : end_idx], end_idx + 1


def _find_env_end(text: str, start: int, env_name: str, *, skip_comments: bool = False) -> int:
    end_tag = f"\\end{{{env_name}}}"
    if not skip_comments:
        end_pat = re.compile(re.escape(end_tag))
        m = end_pat.search(text, start)
        return m.end() if m else len(text)
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "%":
            i = _scan_tex_comment_end(text, i)
            continue
        if ch == "\\":
            if text.startswith(end_tag, i):
                return i + len(end_tag)
            i += 2 if i + 1 < n else 1
            continue
        i += 1
    return n


def _scan_tex_comment_end(text: str, start: int) -> int:
    nl = text.find("\n", start)
    return nl if nl != -1 else len(text)


def scan_tex_spans(text: str) -> list[Span]:
    """Iteratively partition TeX source into contiguous `PROSE`, `COMMENT`, `VERBATIM`, `MATH_INLINE`, `MATH_DISPLAY` spans."""
    spans: list[Span] = []
    n = len(text)
    i = 0
    prose_start = 0

    def _flush_prose(upto: int) -> None:
        nonlocal prose_start
        if upto > prose_start:
            spans.append(Span("PROSE", prose_start, upto, text[prose_start:upto]))

    while i < n:
        ch = text[i]
        if ch == "%":
            _flush_prose(i)
            end = _scan_tex_comment_end(text, i)
            spans.append(Span("COMMENT", i, end, text[i:end]))
            i = end
            prose_start = i
            continue

        if ch == "\\":
            # \verb|...|
            if text.startswith("\\verb", i):
                mv = _VERB_CMD_RE.match(text, i)
                if mv:
                    delim = mv.group(1)
                    close_pos = text.find(delim, mv.end())
                    end = (close_pos + 1) if close_pos != -1 else n
                    _flush_prose(i)
                    spans.append(Span("VERBATIM", i, end, text[i:end]))
                    i = end
                    prose_start = i
                    continue

            # \begin{verbatim / align* / equation* / ...}
            if text.startswith("\\begin{", i):
                mb = _BEGIN_ENV_RE.match(text, i)
                if mb:
                    env = mb.group(1).strip()
                    if env in _TEX_VERBATIM_ENVS:
                        end = _find_env_end(text, mb.end(), env)
                        _flush_prose(i)
                        spans.append(Span("VERBATIM", i, end, text[i:end]))
                        i = end
                        prose_start = i
                        continue
                    if env in _TEX_MATH_ENVS:
                        end = _find_env_end(text, mb.end(), env, skip_comments=True)
                        _flush_prose(i)
                        # Split comments inside display math envs safely while keeping math active
                        _emit_math_with_comments(text, i, end, "MATH_DISPLAY", spans)
                        i = end
                        prose_start = i
                        continue

            # \[ ... \]
            if i + 1 < n and text[i + 1] == "[":
                _flush_prose(i)
                j = i + 2
                while j < n:
                    if text[j] == "\\":
                        if j + 1 < n and text[j + 1] == "]":
                            j += 2
                            break
                        j += 2
                        continue
                    if text[j] == "%":
                        j = _scan_tex_comment_end(text, j)
                        continue
                    j += 1
                _emit_math_with_comments(text, i, j, "MATH_DISPLAY", spans)
                i = j
                prose_start = i
                continue

            # \( ... \)
            if i + 1 < n and text[i + 1] == "(":
                _flush_prose(i)
                j = i + 2
                while j < n:
                    if text[j] == "\\":
                        if j + 1 < n and text[j + 1] == ")":
                            j += 2
                            break
                        j += 2
                        continue
                    if text[j] == "%":
                        j = _scan_tex_comment_end(text, j)
                        continue
                    j += 1
                _emit_math_with_comments(text, i, j, "MATH_INLINE", spans)
                i = j
                prose_start = i
                continue

            # Other backslash escape (\$, \%, \\, \alpha, etc.)
            i += 2 if i + 1 < n else 1
            continue

        if ch == "$":
            _flush_prose(i)
            if i + 1 < n and text[i + 1] == "$":
                # $$ ... $$ display math
                j = i + 2
                while j < n:
                    if text[j] == "\\":
                        j += 2
                        continue
                    if text[j] == "%":
                        j = _scan_tex_comment_end(text, j)
                        continue
                    if text[j] == "$" and j + 1 < n and text[j + 1] == "$":
                        j += 2
                        break
                    j += 1
                _emit_math_with_comments(text, i, j, "MATH_DISPLAY", spans)
                i = j
                prose_start = i
                continue
            else:
                # $ ... $ inline math (allowing \text{...} with nested delimiters)
                j = i + 1
                while j < n:
                    if text[j] == "\\":
                        matched_text_macro = False
                        for tm in _TEXT_MODE_MATH_MACROS:
                            if text.startswith(tm, j) and (j + len(tm) < n and text[j + len(tm)] in ("{", " ")):
                                brace_pos = j + len(tm)
                                while brace_pos < n and text[brace_pos] == " ":
                                    brace_pos += 1
                                if brace_pos < n and text[brace_pos] == "{":
                                    end_b = find_matching_delim(text, brace_pos, "{", "}")
                                    if end_b != -1:
                                        j = end_b + 1
                                        matched_text_macro = True
                                        break
                        if not matched_text_macro:
                            j += 2
                        continue
                    if text[j] == "%":
                        j = _scan_tex_comment_end(text, j)
                        continue
                    if text[j] == "$":
                        j += 1
                        break
                    if text[j] == "\n" and j + 1 < n and text[j + 1] == "\n":
                        # Blank line terminates unclosed inline $ safely
                        break
                    j += 1
                _emit_math_with_comments(text, i, j, "MATH_INLINE", spans)
                i = j
                prose_start = i
                continue

        i += 1

    _flush_prose(n)
    return spans


def _emit_math_with_comments(text: str, start: int, end: int, math_kind: str, out: list[Span]) -> None:
    """Split embedded `%` comments cleanly out of math blocks while keeping exact slices."""
    seg_start = start
    i = start
    while i < end:
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "%":
            if i > seg_start:
                out.append(Span(math_kind, seg_start, i, text[seg_start:i]))
            cend = min(end, _scan_tex_comment_end(text, i))
            out.append(Span("COMMENT", i, cend, text[i:cend]))
            i = cend
            seg_start = i
            continue
        i += 1
    if end > seg_start:
        out.append(Span(math_kind, seg_start, end, text[seg_start:end]))


def scan_typst_spans(text: str) -> list[Span]:
    """Iteratively partition Typst source into `MARKUP`, `LINE_COMMENT`, `BLOCK_COMMENT`, `RAW_BLOCK`, `MATH`, `STRING`.

    Notice: `"..."` is treated as `STRING` ONLY inside code mode (`#(...)`, `#{...}`) and math mode (`$...$`),
    never in markup prose so smart quotes like `5"` never swallow trailing content.
    """
    spans: list[Span] = []
    n = len(text)
    i = 0
    markup_start = 0
    # Track nesting inside code expressions (#(...), #{...}) vs markup ([...])
    ctx_stack: list[tuple[str, str]] = []  # e.g. ("code", ")") or ("markup", "]")

    def _in_code() -> bool:
        return bool(ctx_stack and ctx_stack[-1][0] in ("code", "code_stmt"))

    def _flush_markup(upto: int) -> None:
        nonlocal markup_start
        if upto > markup_start:
            spans.append(Span("MARKUP", markup_start, upto, text[markup_start:upto]))

    while i < n:
        ch = text[i]

        # Backtick raw blocks (`...`, ```...```) apply in all non-string/non-comment modes
        if ch == "`":
            tick_len = 0
            k = i
            while k < n and text[k] == "`":
                tick_len += 1
                k += 1
            if tick_len == 2:
                # Empty raw literal `` in Typst
                _flush_markup(i)
                spans.append(Span("RAW_BLOCK", i, i + 2, text[i : i + 2]))
                i += 2
                markup_start = i
                continue
            close_pat = "`" * tick_len
            close_idx = text.find(close_pat, k)
            end = (close_idx + tick_len) if close_idx != -1 else n
            while end < n and text[end] == "`":
                end += 1
            _flush_markup(i)
            spans.append(Span("RAW_BLOCK", i, end, text[i:end]))
            i = end
            markup_start = i
            continue

        # Escapes in markup
        if ch == "\\" and not _in_code():
            i += 2 if i + 1 < n else 1
            continue

        # Line comment // (exclude protocol URLs like http:// or https://)
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            prev_ch = text[i - 1] if i > 0 else ""
            if prev_ch != ":":
                _flush_markup(i)
                nl = text.find("\n", i)
                end = nl if nl != -1 else n
                spans.append(Span("LINE_COMMENT", i, end, text[i:end]))
                i = end
                markup_start = i
                continue

        # Nested block comments /* ... */
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            _flush_markup(i)
            depth = 1
            j = i + 2
            while j < n and depth > 0:
                if text[j] == "/" and j + 1 < n and text[j + 1] == "*":
                    depth += 1
                    j += 2
                elif text[j] == "*" and j + 1 < n and text[j + 1] == "/":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            spans.append(Span("BLOCK_COMMENT", i, j, text[i:j]))
            i = j
            markup_start = i
            continue

        # String literal ONLY inside code mode (or math loop below)
        if ch == '"' and _in_code():
            _flush_markup(i)
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                j += 1
            spans.append(Span("STRING", i, j, text[i:j]))
            i = j
            markup_start = i
            continue

        # Math $ ... $ (accounting for embedded strings "..." and escapes)
        if ch == "$":
            _flush_markup(i)
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    while j < n:
                        if text[j] == "\\":
                            j += 2
                            continue
                        if text[j] == '"':
                            j += 1
                            break
                        j += 1
                    continue
                if text[j] == "$":
                    j += 1
                    break
                j += 1
            spans.append(Span("MATH", i, j, text[i:j]))
            i = j
            markup_start = i
            continue

        # Enter code contexts from markup (#let/#set/#show/#if/#for/#func(...)/#{...}) or Track code parens
        if ch == "#":
            # Read identifier after # (allow dotted paths like #math.equation(...))
            j = i + 1
            while j < n:
                cj = text[j]
                if cj.isalnum() or cj in ("_", "-"):
                    j += 1
                elif cj == "." and j + 1 < n and (text[j + 1].isalpha() or text[j + 1] == "_"):
                    j += 1
                else:
                    break
            kw = text[i + 1 : j]
            # Top-level statements (#let, #set, #show, #import, #include) run code until EOL or code delimiters
            if j < n and text[j] in ("(", "{"):
                ctx_stack.append(("code", ")" if text[j] == "(" else "}"))
                i = j + 1
                continue
            if kw in ("let", "set", "show", "import", "include"):
                # Enter statement-scoped code frame terminated by `\n` or `;` ONLY at statement depth
                ctx_stack.append(("code_stmt", "\n"))
                i = j
                continue
            i = j if j > i + 1 else i + 1
            continue

        if ctx_stack and ctx_stack[-1][0] == "code_stmt" and ch in ("\n", ";"):
            ctx_stack.pop()
            i += 1
            continue

        if _in_code():
            if ch == "(":
                ctx_stack.append(("code", ")"))
            elif ch == "{":
                ctx_stack.append(("code", "}"))
            elif ch == "[":
                ctx_stack.append(("markup", "]"))
            elif ctx_stack[-1][0] == "code" and ch == ctx_stack[-1][1]:
                ctx_stack.pop()
        elif ctx_stack and ctx_stack[-1][0] == "markup":
            if ch == "[":
                ctx_stack.append(("markup", "]"))
            elif ch == "]":
                ctx_stack.pop()

        i += 1

    _flush_markup(n)
    return spans


def read_typst_balanced(
    text: str,
    pos: int,
    open_ch: str = "(",
    close_ch: str = ")",
) -> tuple[str, int]:
    """Read matched Typst delimiters at `pos`, ignoring MATH/STRING/RAW_BLOCK/COMMENT spans."""
    if pos < 0 or pos >= len(text) or text[pos] != open_ch:
        return "", -1
    # Prefix `#_` when opening `(`/`{` so `scan_typst_spans` enters code mode and lexes strings properly.
    prefix = "#_" if open_ch in ("(", "{") else ""
    offset = len(prefix)
    depth = 0
    for sp in scan_typst_spans(prefix + text[pos:]):
        if sp.kind != "MARKUP":
            continue
        s_t = sp.text
        k = 0
        while k < len(s_t):
            abs_rel = sp.start + k - offset
            if abs_rel < 0:
                k += 1
                continue
            ch = s_t[k]
            if ch == "\\":
                k += 2
                continue
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    end_idx = pos + abs_rel
                    return text[pos + 1 : end_idx], end_idx + 1
            k += 1
    return "", -1


def strip_tex_comments(text: str) -> str:
    """Return TeX source with all `%` comments replaced by empty strings via `scan_tex_spans`."""
    if "%" not in text:
        return text
    if "\n" not in text and "verbatim" not in text and "\\verb" not in text:
        i = 0
        n = len(text)
        while i < n:
            if text[i] == "\\":
                i += 2
                continue
            if text[i] == "%":
                return text[:i]
            i += 1
        return text
    return "".join(sp.text for sp in scan_tex_spans(text) if sp.kind != "COMMENT")


def preclean_latex(text: str, *, unicode_ok: bool = False) -> tuple[str, dict[str, int]]:
    """Apply conservative lossless pre-cleaning strictly per TeX lexical context (`COMMENT`/`VERBATIM` untouched)."""
    counts: collections.Counter[str] = collections.Counter()
    out_parts: list[str] = []

    for sp in scan_tex_spans(text):
        seg = sp.text
        if sp.kind in ("COMMENT", "VERBATIM"):
            out_parts.append(seg)
            continue

        in_math = sp.kind in ("MATH_INLINE", "MATH_DISPLAY")

        if in_math:
            seg, c_lr = repair_flat_left_right_calls(seg)
            counts["flat_left_right_fixed"] += c_lr

        # 1. Unicode sanitization (math mode never double-wraps in $...$; prose skipped if unicode_ok)
        if in_math or not unicode_ok:
            for uni, repl in UNICODE_SANITIZE_MAP.items():
                if uni in seg:
                    n = seg.count(uni)
                    if in_math:
                        eff = repl[1:-1] if (repl.startswith("$") and repl.endswith("$")) else repl
                    else:
                        eff = repl
                    seg = seg.replace(uni, eff)
                    counts["unicode_replaced"] += n

        if sp.kind == "PROSE":
            # 2. Repair ONLY empty/unclosed Mathpix equation tags (never touches (\textit{see} ...))
            for pat, repl in (
                (r"\(\s*\\textit\{\s*\}\s*\)|\(\s*\\textit\{\s*\)", "(*)"),
                (r"\(\s*\\textbf\{\s*\}\s*\)|\(\s*\\textbf\{\s*\)", "(**)"),
                (r"\(\s*\}\s*\}\s*\)", "(***)"),
            ):
                seg, c = re.subn(pat, repl, seg)
                counts["markdown_tags_fixed"] += c

            # 3. Compound-preserving OCR soft-hyphen healer
            def _heal_hyphen(m: re.Match[str]) -> str:
                left = m.group(1)
                right = m.group(2)
                if left.lower() in COMPOUND_HYPHEN_PREFIXES:
                    return m.group(0)
                counts["soft_hyphens_healed"] += 1
                return f"{left}{right}"

            seg = re.sub(r"\b([A-Za-z]{2,})-\s*\n(?:\s*\n)?([a-z]{2,})\b", _heal_hyphen, seg)
            seg = re.sub(
                r"\b([A-Za-z]{2,})-\s*\n\s*\\end\{itemize\}\s*\n\s*\\begin\{itemize\}\s*\n\s*\\item\[\]\s*([a-z]{2,})",
                _heal_hyphen,
                seg,
            )

            # 4. Strip stray \\[0pt] line breaks in prose (not inside tabular/align display spans)
            seg, c_pt = re.subn(r"\\\\\[0pt\][ \t]*$", "", seg, flags=re.MULTILINE)
            counts["stray_0pt_stripped"] += c_pt

        out_parts.append(seg)

    return "".join(out_parts), dict(counts)


# ===========================================================================
# Collapsed Inline List Detector & Dense "If and Only If" Box Heuristic
# ===========================================================================
_ROMAN_LIST_ORDER = ("i", "ii", "iii", "iv", "v", "vi", "vii", "viii")
_INLINE_REF_WORDS_RE = re.compile(
    r"(?:^|\W)(?:by|from|see|in|of|and|or|using|equations?|conditions?|parts?|steps?|items?|axioms?)\s+$",
    re.IGNORECASE,
)
_INLINE_MARKER_CORE_RE = re.compile(
    r"^(?:\(\s*([A-Z]{1,2})\s*_?\s*(\d+)\s*\)|"
    r"([A-Z]{1,2})\s*_?\s*(\d+)\s*([.)])|"
    r"\(\s*(\d+)\s*\)|"
    r"\(\s*(viii|vii|vi|iv|iii|ii|v|i)\s*\)|"
    r"\(\s*([a-z])\s*\))$"
)
_INLINE_MARKER_TEX_START_RE = re.compile(
    r"\\textbf\{\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\}|"
    r"\\textit\{\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\}|"
    r"\\emph\{\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\}|"
    r"(\([A-Z]{1,2}\d+\)|[A-Z]{1,2}\d+[.)]|\(\d+\)|\((?:viii|vii|vi|iv|iii|ii|v|i)\)|\([a-z]\))"
)
_INLINE_MARKER_MD_START_RE = re.compile(
    r"\*\*\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\*\*|"
    r"(?<!\*)\*\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\*|"
    r"#strong\[\s*((?:[A-Z]{1,2}\s*\d+[.)]?|\([A-Z]{1,2}\d+\)|\(\d+\)|\([a-z]+\)))\s*\]|"
    r"(\([A-Z]{1,2}\d+\)|[A-Z]{1,2}\d+[.)]|\(\d+\)|\((?:viii|vii|vi|iv|iii|ii|v|i)\)|\([a-z]\))"
)
_NON_LIST_ALPHA_WORD_RE = re.compile(r"^[A-Z]{2,}$")


def _classify_marker_core(core: str) -> tuple[str, str, int, str] | None:
    """Classify an atomic list marker -> `(family, prefix, index_1based, canonical_label)`."""
    s = re.sub(r"[\s{}]+", " ", core.strip())
    m = _INLINE_MARKER_CORE_RE.match(s)
    if not m:
        return None
    if m.group(1) and m.group(2):
        pref, num = m.group(1), int(m.group(2))
        if num >= 1:
            return ("alpha_num", pref, num, f"{pref}{num}.")
    if m.group(3) and m.group(4):
        pref, num = m.group(3), int(m.group(4))
        if num >= 1:
            return ("alpha_num", pref, num, f"{pref}{num}.")
    if m.group(6):
        num = int(m.group(6))
        if num >= 1:
            return ("paren_num", "", num, f"({num})")
    if m.group(7):
        rom = m.group(7)
        if rom in _ROMAN_LIST_ORDER:
            return ("paren_roman", "", _ROMAN_LIST_ORDER.index(rom) + 1, f"({rom})")
    if m.group(8):
        ch = m.group(8)
        return ("paren_alpha", "", ord(ch) - ord("a") + 1, f"({ch})")
    return None


def _scan_markup_math_spans(text: str) -> list[Span]:
    """Partition Markdown/HTML text into `PROSE`, `MATH_INLINE`, `MATH_DISPLAY`, `RAW_BLOCK` spans."""
    spans: list[Span] = []
    n = len(text)
    i = 0
    prose_start = 0

    def _flush(upto: int) -> None:
        if upto > prose_start:
            spans.append(Span("PROSE", prose_start, upto, text[prose_start:upto]))

    while i < n:
        ch = text[i]
        if ch == "`":
            _flush(i)
            j = i + 1
            while j < n and text[j] == "`":
                j += 1
            fence = text[i:j]
            close = text.find(fence, j)
            end = (close + len(fence)) if close != -1 else n
            spans.append(Span("RAW_BLOCK", i, end, text[i:end]))
            i = end
            prose_start = i
            continue
        if ch == "\\" and (i + 1 < n and text[i + 1] in ("[", "(")):
            _flush(i)
            close_tok = r"\]" if text[i + 1] == "[" else r"\)"
            kind = "MATH_DISPLAY" if text[i + 1] == "[" else "MATH_INLINE"
            close = text.find(close_tok, i + 2)
            end = (close + 2) if close != -1 else n
            spans.append(Span(kind, i, end, text[i:end]))
            i = end
            prose_start = i
            continue
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "$":
            _flush(i)
            if i + 1 < n and text[i + 1] == "$":
                j = i + 2
                while j < n:
                    if text[j] == "\\":
                        j += 2
                        continue
                    if text[j] == "$" and j + 1 < n and text[j + 1] == "$":
                        j += 2
                        break
                    j += 1
                spans.append(Span("MATH_DISPLAY", i, j, text[i:j]))
                i = j
                prose_start = i
                continue
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "$":
                    j += 1
                    break
                if text[j] == "\n" and j + 1 < n and text[j + 1] == "\n":
                    break
                j += 1
            spans.append(Span("MATH_INLINE", i, j, text[i:j]))
            i = j
            prose_start = i
            continue
        i += 1

    _flush(n)
    return spans


def _at_list_marker_boundary(text: str, pos: int, *, require_no_ref_word: bool) -> bool:
    before = text[:pos]
    stripped = before.rstrip(" \t\r")
    if not stripped:
        ok_bound = True
    elif stripped.endswith("\n"):
        ok_bound = True
    elif stripped.endswith((".", ":", ";", "?", "!", r"\]", r"\end{equation}", r"\end{equation*}", r"\end{align}", r"\end{align*}")):
        ok_bound = True
    else:
        ok_bound = False
    if not ok_bound:
        return False
    if require_no_ref_word and _INLINE_REF_WORDS_RE.search(before[-35:]):
        return False
    return True


def _balanced_tex_segment(segment: str) -> bool:
    depth = 0
    i = 0
    n = len(segment)
    while i < n:
        ch = segment[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    if depth != 0:
        return False
    begins = collections.Counter(re.findall(r"\\begin\{([^}]+)\}", segment))
    ends = collections.Counter(re.findall(r"\\end\{([^}]+)\}", segment))
    return begins == ends


def detect_inline_list_segments(
    text: str,
    fmt: str = "latex",
) -> tuple[str, str, list[tuple[str, str]]] | None:
    """Detect collapsed inline sequential lists (`N1.`–`N5.`, `(1)`–`(k)`, `(a)`–`(k)`, `(i)`–`(k)`)."""
    if not text or not text.strip():
        return None
    f = fmt.lower()
    if f in ("latex", "tex"):
        spans = scan_tex_spans(text)
        prose_kinds = {"PROSE"}
        math_inline_kind = "MATH_INLINE"
        marker_pat = _INLINE_MARKER_TEX_START_RE
    elif f in ("typst", "typ"):
        spans = scan_typst_spans(text)
        prose_kinds = {"MARKUP"}
        math_inline_kind = "MATH"
        marker_pat = _INLINE_MARKER_MD_START_RE
    else:
        spans = _scan_markup_math_spans(text)
        prose_kinds = {"PROSE"}
        math_inline_kind = "MATH_INLINE"
        marker_pat = _INLINE_MARKER_MD_START_RE

    # Skip if an explicit list environment already lives in non-comment spans
    if f in ("latex", "tex") and re.search(
        r"\\begin\{(?:itemize|enumerate|description|numlist|romanlist|subexlist)\}",
        "".join(sp.text for sp in spans if sp.kind not in ("COMMENT", "VERBATIM")),
    ):
        return None

    # Candidate tuple: (start, end, family, prefix, index_1based, canonical_label)
    cands: list[tuple[int, int, str, str, int, str]] = []
    n_sp = len(spans)
    for idx_sp, sp in enumerate(spans):
        if sp.kind == math_inline_kind:
            inner = sp.text
            if inner.startswith(r"\(") and inner.endswith(r"\)"):
                inner = inner[2:-2]
            elif inner.startswith("$") and inner.endswith("$") and len(inner) >= 2:
                inner = inner[1:-1]
            else:
                continue
            inner_clean = inner.replace("_", "").strip()
            end_pos = sp.end
            # Check trailing `.` or `)` immediately outside closing `$` in adjacent prose
            if idx_sp + 1 < n_sp and spans[idx_sp + 1].kind in prose_kinds:
                nxt_txt = spans[idx_sp + 1].text
                if nxt_txt.startswith((".", ")")) and not inner_clean.endswith((".", ")")):
                    inner_clean = inner_clean + nxt_txt[0]
                    end_pos += 1
            cls = _classify_marker_core(inner_clean)
            if cls is not None and end_pos < len(text) and text[end_pos : end_pos + 1].isspace():
                cands.append((sp.start, end_pos, cls[0], cls[1], cls[2], cls[3]))
        elif sp.kind in prose_kinds:
            for m in marker_pat.finditer(sp.text):
                raw_core = next((g for g in m.groups() if g is not None), "")
                g_start = sp.start + m.start()
                g_end = sp.start + m.end()
                if g_end < len(text) and text[g_end] in (".", ")") and not raw_core.rstrip().endswith((".", ")")):
                    raw_core = raw_core + text[g_end]
                    g_end += 1
                cls = _classify_marker_core(raw_core)
                if cls is None:
                    continue
                if g_end < len(text) and not (text[g_end].isspace() or text[g_end] in ("$", "\\")):
                    continue
                cands.append((g_start, g_end, cls[0], cls[1], cls[2], cls[3]))

    if len(cands) < 2:
        return None

    # Find first valid contiguous run starting at index 1 (k >= 2, strict +1 step)
    best_run: list[tuple[int, int, str, str, int, str]] | None = None
    for i, c0 in enumerate(cands):
        if c0[4] != 1:
            continue
        if not _at_list_marker_boundary(text, c0[0], require_no_ref_word=True):
            continue
        run = [c0]
        cur_idx = 1
        fam, pref = c0[2], c0[3]
        for cj in cands[i + 1 :]:
            if cj[0] < run[-1][1]:
                continue
            # Require contiguous family/prefix and +1 step; stop if an intervening index-2+ fails boundary
            if cj[2] == fam and cj[3] == pref and cj[4] == cur_idx + 1:
                if _at_list_marker_boundary(text, cj[0], require_no_ref_word=True):
                    run.append(cj)
                    cur_idx += 1
        if len(run) >= 2:
            best_run = run
            break

    if best_run is None:
        return None

    lead_in = text[: best_run[0][0]].strip()
    items: list[tuple[str, str]] = []
    for k, (ms, me, _, _, _, lbl) in enumerate(best_run):
        body_end = best_run[k + 1][0] if k + 1 < len(best_run) else len(text)
        body = text[me:body_end].strip()
        tokens = re.findall(r"[A-Za-z0-9]+|\\[A-Za-z]+", body)
        if len(tokens) < 3:
            return None
        if f in ("latex", "tex") and not _balanced_tex_segment(body):
            return None
        items.append((lbl, body))

    if f in ("latex", "tex") and lead_in and not _balanced_tex_segment(lead_in):
        return None

    fam_to_kind = {
        "alpha_num": "description",
        "paren_num": "parennum",
        "paren_alpha": "enumerate",
        "paren_roman": "romanlist",
    }
    return lead_in, fam_to_kind[best_run[0][2]], items


_IFF_ELIGIBLE_KINDS = {"theorem", "proposition", "lemma", "corollary", "fact", "property"}
_IFF_TRIGGER_RE = re.compile(r"\bif\s+and\s+only\s+if\b|\biff\b|\\iff\b|\\Longleftrightarrow\b|<==>|<=>", re.IGNORECASE)
_IFF_QUANT_RE = re.compile(r"\b(?:for\s+each|for\s+every|for\s+all|there\s+exists|there\s+is|such\s+that|whenever)\b", re.IGNORECASE)


def detect_dense_iff_box(
    kind: str,
    text: str,
    fmt: str = "latex",
    *,
    include_candidates: bool = False,
) -> dict[str, str] | None:
    """Flag dense `if and only if` theorems/propositions/lemmas lacking explicit `(1) <=> (2)` breakdown."""
    if kind.lower() not in _IFF_ELIGIBLE_KINDS or not text.strip():
        return None
    f = fmt.lower()
    if f in ("latex", "tex"):
        spans = scan_tex_spans(text)
        clean = "".join(sp.text for sp in spans if sp.kind not in ("COMMENT", "VERBATIM"))
        has_display = any(sp.kind == "MATH_DISPLAY" for sp in spans)
        if re.search(r"\\begin\{(?:enumerate|numlist|romanlist|itemize|description)\}", clean):
            return None
    elif f in ("typst", "typ"):
        spans = scan_typst_spans(text)
        clean = "".join(sp.text for sp in spans if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK"))
        has_display = any(
            sp.kind == "MATH" and len(sp.text) > 2 and (sp.text[1] in (" ", "\n") or sp.text[-2] in (" ", "\n") or "\n" in sp.text)
            for sp in spans
        )
        if re.search(r"#(?:enum|list)\(|^\s*(?:\+|-|/)\s+", clean, re.MULTILINE):
            return None
    else:
        spans = _scan_markup_math_spans(text)
        clean = "".join(sp.text for sp in spans if sp.kind != "RAW_BLOCK")
        has_display = any(sp.kind == "MATH_DISPLAY" for sp in spans)

    if re.search(r"following\s+(?:statements\s+|conditions\s+)?are\s+equivalent", clean, re.IGNORECASE):
        return None
    if "(1)" in clean and "(2)" in clean and re.search(r"\\iff|\\Leftrightarrow|<==>|<=>", clean):
        return None

    m_iff = _IFF_TRIGGER_RE.search(clean)
    if not m_iff:
        return None

    iff_matches = list(_IFF_TRIGGER_RE.finditer(clean))
    has_equiv_phrase = bool(re.search(r"\b(?:or\s+equivalently|equivalently\s*,)", clean, re.IGNORECASE))
    words = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean))
    before_iff = clean[: m_iff.start()]
    has_setup_sentence = bool(re.search(r"[.)]\s+[A-Za-z$\\]", before_iff))
    has_quant = bool(_IFF_QUANT_RE.search(clean))

    reason = ""
    tier = "high"
    if has_display:
        reason = "contains display equation(s) alongside an equivalence claim"
    elif has_equiv_phrase or len(iff_matches) >= 2:
        reason = "contains multiple or restated equivalence clauses (`or equivalently`)"
    elif len(words) >= 18 and (has_setup_sentence or has_quant):
        reason = "dense quantified/multi-sentence `if and only if` theorem"
    elif include_candidates:
        tier = "candidate"
        reason = "short `if and only if` statement box (inspect whether `(1) <=> (2)` adds clarity or skip)"
    else:
        return None

    return {
        "tier": tier,
        "reason": reason,
        "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
    }


# ===========================================================================
# Readability & OCR Quality Detectors (Proof Structure, Knuth Rule, Definiendum)
# ===========================================================================
_OCR_SPACE_CALL_IN_MATH_RE = re.compile(r"(?<![\\A-Za-z])([A-Za-z])\\([ ,:;])\s*\(")
_TALL_MATH_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|cfrac|sum|int|iint|iiint|oint|prod|coprod|"
    r"bigcup|bigcap|bigoplus|bigotimes|bigsqcup|bigvee|bigwedge|"
    r"binom|dbinom|tbinom|sqrt|begin|displaystyle|left|right|"
    r"big|Big|bigg|Bigg|overset|underset|stackrel|overbrace|underbrace)\b|\\\\"
)
_FLAT_LR_CALL_OPEN_RE = re.compile(r"(?<![\\A-Za-z])([A-Za-z])\s*\\left\(")
_LEFT_OR_RIGHT_RE = re.compile(r"\\(?:left|right)")
_PLAIN_AXIOM_REF_RE = re.compile(r"\b([A-Z]{1,2})(\d+)\b")
_MATH_AXIOM_REF_RE = re.compile(r"^([A-Z]{1,2})\s*_?\s*(\d+)$")
_HAS_REL_OR_CALL_RE = re.compile(
    r"(?:\\(?:in|notin|ni|subset|subseteq|supset|supseteq|le|leq|ge|geq|neq|ne|approx|equiv|sim|to|rightarrow|leftarrow|leftrightarrow|implies|iff|cap|cup|setminus|subsetneq)\b"
    r"|\^\{?-1\}?|\^\(-1\)|[=<>]|(?<![A-Za-z\\])[A-Za-z]\s*\(|\b(?:in|subset|supset|union|inter)\b)"
)
_QUANT_LEAD_RE = re.compile(r"(?:for\s+all|for\s+every|for\s+each|for\s+any|for\s+some|whenever)\s*$", re.IGNORECASE)
_INDEX_RIGHT_RE = re.compile(r"^\s*(?:\d+|\\dots|\\ldots|\\cdots|\.\.\.|[ijknm])\s*$")
_DEFINIENDUM_CUE_RE = re.compile(
    r"\b(?:is\s+called|are\s+called|is\s+said\s+to\s+be|are\s+said\s+to\s+be|"
    r"we\s+define|is\s+defined\s+(?:as|to\s+be)|is\s+termed)\b",
    re.IGNORECASE,
)
_SPLITTABLE_DEF_CONN_RE = re.compile(
    r"\b(if\s+and\s+only\s+if|iff|provided\s+that|provided|whenever|(?<!even\s)(?<!as\s)(?<!only\s)if)\b",
    re.IGNORECASE,
)
_PROSE_DEFINIENDUM_CUE_RE = re.compile(
    r"\b(?:is\s+said\s+to\s+be|are\s+said\s+to\s+be|"
    r"is\s+called\s+(?:a|an|the)|are\s+called|"
    r"is\s+defined\s+(?:as|to\s+be)|"
    r"we\s+call\s+\S+(?:\s+\S+){0,5}\s+(?:a|an|the))\b",
    re.IGNORECASE,
)
_PROOF_TRANSITION_PAT = re.compile(
    r"\b(?:To\s+prove\s+(?:[A-Z]{1,2}\d+|\(\d+\))|"
    r"(?:[A-Z]{1,2}\d+|\(\d+\))\s+is\s+(?:trivial|immediate|clear|obvious|true)|"
    r"thus\s+(?:[A-Z]{1,2}\d+|\(\d+\))|"
    r"Conversely|For\s+the\s+converse|To\s+prove\s+the\s+converse|For\s+the\s+reverse|"
    r"In\s+the\s+reverse\s+direction|For\s+the\s+other\s+direction|"
    r"On\s+the\s+other\s+hand|Now\s+suppose\s+conversely|"
    r"Case\s+\d+|Base\s+cases?|Inductive?\s+step|Sufficiency|Necessity)\b",
    re.IGNORECASE,
)
_REVERSE_TRANSITION_RE = re.compile(
    r"\b(?:Conversely|For\s+the\s+converse|To\s+prove\s+the\s+converse|"
    r"For\s+the\s+reverse|In\s+the\s+reverse\s+direction|For\s+the\s+other\s+direction|"
    r"On\s+the\s+other\s+hand|Now\s+suppose\s+conversely)\b",
    re.IGNORECASE,
)
_EXTRA_IFF_DIR_RE = re.compile(
    r"\b(?:Now\s+suppose|Now\s+assume|Now\s+let|For\s+the\s+second|Second\s*,|Next\s*,)\b",
    re.IGNORECASE,
)


def _iter_flat_left_right_calls(seg: str) -> list[dict[str, Any]]:
    """Find non-tall `d\\left(a, a_n\\right)` OCR wrappers whose interior has no tall math operators."""
    hits: list[dict[str, Any]] = []
    pos = 0
    n = len(seg)
    while pos < n:
        m = _FLAT_LR_CALL_OPEN_RE.search(seg, pos)
        if not m:
            break
        inner_start = m.end()
        m_delim = _LEFT_OR_RIGHT_RE.search(seg, inner_start)
        if not m_delim or not seg.startswith(r"\right)", m_delim.start()):
            pos = inner_start
            continue
        inner = seg[inner_start : m_delim.start()]
        end_pos = m_delim.start() + len(r"\right)")
        if len(inner) <= 60 and not _TALL_MATH_RE.search(inner):
            hits.append({
                "start": m.start(),
                "end": end_pos,
                "letter": m.group(1),
                "inner": inner.strip(),
                "raw": seg[m.start() : end_pos],
            })
        pos = end_pos
    return hits


def repair_flat_left_right_calls(seg: str) -> tuple[str, int]:
    """Deterministically replace non-tall `d\\left(x\\right)` wrappers in math spans with `d(x)`."""
    hits = _iter_flat_left_right_calls(seg)
    if not hits:
        return seg, 0
    parts: list[str] = []
    cur = 0
    for h in hits:
        parts.append(seg[cur : h["start"]])
        parts.append(f"{h['letter']}({h['inner']})")
        cur = h["end"]
    parts.append(seg[cur:])
    return "".join(parts), len(hits)


def _strip_inline_math_delims(tok: str) -> tuple[str, str] | None:
    if tok.startswith(r"\(") and tok.endswith(r"\)") and len(tok) >= 4:
        return tok[2:-2].strip(), r"\("
    if tok.startswith("$") and tok.endswith("$") and len(tok) >= 2:
        return tok[1:-1].strip(), "$"
    return None


def detect_ocr_split_math_calls(text: str) -> list[dict[str, Any]]:
    """Detect OCR split function calls like `$B$ $(a; \\delta_1)$`, `B\\ (a; ...)`, or flat `d\\left(a, a_n\\right)`."""
    if not text:
        return []
    spans = scan_tex_spans(text)
    out: list[dict[str, Any]] = []
    n_sp = len(spans)
    for idx_sp, sp in enumerate(spans):
        if sp.kind in ("COMMENT", "VERBATIM"):
            continue
        if sp.kind in ("MATH_INLINE", "MATH_DISPLAY"):
            for m in _OCR_SPACE_CALL_IN_MATH_RE.finditer(sp.text):
                out.append({
                    "kind": "tex_space_before_paren",
                    "start": sp.start + m.start(),
                    "end": sp.start + m.end(),
                    "letter": m.group(1),
                    "line": text[: sp.start + m.start()].count("\n") + 1,
                    "snippet": sp.text[max(0, m.start() - 4) : min(len(sp.text), m.end() + 20)],
                })
            for h in _iter_flat_left_right_calls(sp.text):
                out.append({
                    "kind": "flat_left_right_call",
                    "start": sp.start + h["start"],
                    "end": sp.start + h["end"],
                    "letter": h["letter"],
                    "inner": h["inner"],
                    "line": text[: sp.start + h["start"]].count("\n") + 1,
                    "snippet": h["raw"][:120],
                })
        if idx_sp + 2 < n_sp and sp.kind == "MATH_INLINE" and spans[idx_sp + 1].kind == "PROSE" and spans[idx_sp + 2].kind == "MATH_INLINE":
            gap = spans[idx_sp + 1].text
            if gap and all(c in (" ", "\t") for c in gap):
                left = _strip_inline_math_delims(sp.text)
                right = _strip_inline_math_delims(spans[idx_sp + 2].text)
                if left and right:
                    l_in, l_del = left
                    r_in, r_del = right
                    if (
                        re.fullmatch(r"[A-Za-z]", l_in)
                        and r_in.startswith("(")
                        and r_in.endswith(")")
                        and not re.search(r"(?:[=<>]|\\(?:in|notin|subset|subseteq|supset|supseteq|le|ge)\b)", r_in)
                    ):
                        out.append({
                            "kind": "adjacent_math_call",
                            "start": sp.start,
                            "end": spans[idx_sp + 2].end,
                            "letter": l_in,
                            "args": r_in,
                            "delim": l_del,
                            "line": text[: sp.start].count("\n") + 1,
                            "snippet": text[sp.start : spans[idx_sp + 2].end],
                        })
    return out


def detect_mixed_axiom_refs(text: str) -> dict[str, list[dict[str, Any]]]:
    """Find axiom-label prefixes (`N1`, `N2`) mixing `$N1$` / `$N_1$` math and plain `N2` forms."""
    if not text:
        return {}
    spans = scan_tex_spans(text)
    by_prefix: dict[str, list[dict[str, Any]]] = {}
    forms_seen: dict[str, set[str]] = {}

    for sp in spans:
        if sp.kind == "PROSE":
            # Skip label/ref/box-option keys so `num=N1` / `lem:N1` never skew detection
            masked = re.sub(
                r"\\(?:label|ref|eqref|cref|Cref|pageref|hyperref|url|href|includegraphics)\*?\{[^}]*\}",
                lambda m: " " * len(m.group(0)),
                sp.text,
            )
            masked = re.sub(r"\[[^\]]*(?:num|label|tab|name|head)\s*=[^\]]*\]", lambda m: " " * len(m.group(0)), masked)
            for m in _PLAIN_AXIOM_REF_RE.finditer(masked):
                pref, num = m.group(1), m.group(2)
                after_pos = sp.start + m.end()
                if after_pos < len(text) and text[after_pos].isalpha():
                    continue
                by_prefix.setdefault(pref, []).append({
                    "form": "plain",
                    "prefix": pref,
                    "num": num,
                    "normalized": f"{pref}{num}",
                    "start": sp.start + m.start(),
                    "end": sp.start + m.end(),
                    "raw": m.group(0),
                    "line": text[: sp.start + m.start()].count("\n") + 1,
                })
                forms_seen.setdefault(pref, set()).add("plain")
        elif sp.kind == "MATH_INLINE":
            unw = _strip_inline_math_delims(sp.text)
            if not unw:
                continue
            m = _MATH_AXIOM_REF_RE.match(unw[0])
            if m:
                pref, num = m.group(1), m.group(2)
                by_prefix.setdefault(pref, []).append({
                    "form": "math",
                    "prefix": pref,
                    "num": num,
                    "normalized": f"{pref}{num}",
                    "start": sp.start,
                    "end": sp.end,
                    "raw": sp.text,
                    "line": text[: sp.start].count("\n") + 1,
                })
                forms_seen.setdefault(pref, set()).add("math")

    return {
        pref: items
        for pref, items in by_prefix.items()
        if forms_seen.get(pref) == {"plain", "math"}
    }


def _split_math_top_commas(expr: str) -> list[str]:
    """Split math expression on top-level commas, respecting `()`, `[]`, `{}`, `\\{\\}`, and `\\langle..\\rangle`."""
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    i = 0
    n = len(expr)
    while i < n:
        if expr[i] == "\\":
            if expr.startswith(r"\{", i) or expr.startswith(r"\langle", i) or expr.startswith(r"\lceil", i) or expr.startswith(r"\lfloor", i) or expr.startswith(r"\left", i):
                depth += 1
            elif depth > 0 and (expr.startswith(r"\}", i) or expr.startswith(r"\rangle", i) or expr.startswith(r"\rceil", i) or expr.startswith(r"\rfloor", i) or expr.startswith(r"\right", i)):
                depth -= 1
            m_cmd = re.match(r"\\[A-Za-z@]+|\\.", expr[i:])
            tok = m_cmd.group(0) if m_cmd else expr[i : i + 2]
            cur.append(tok)
            i += len(tok)
            continue
        ch = expr[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}" and depth > 0:
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
            i += 1
            continue
        cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def detect_adjacent_formulas(text: str, fmt: str = "latex") -> list[dict[str, Any]]:
    """Detect Knuth Rule #1 comma-colliding formulas (`$a \\in X, X$`, `of $a$, $a \\in N$`)."""
    if not text:
        return []
    f = fmt.lower()
    if f in ("latex", "tex"):
        spans = scan_tex_spans(text)
        prose_kinds = {"PROSE"}
        math_kind = "MATH_INLINE"
    elif f in ("typst", "typ"):
        spans = scan_typst_spans(text)
        prose_kinds = {"MARKUP"}
        math_kind = "MATH"
    else:
        spans = _scan_markup_math_spans(text)
        prose_kinds = {"PROSE"}
        math_kind = "MATH_INLINE"

    out: list[dict[str, Any]] = []
    n_sp = len(spans)

    def _edge_id(s_expr: str, *, end: bool) -> str | None:
        m_ids = re.findall(r"([A-Za-z])(?:\([^)]*\)|\^\{?-1\}?)?", s_expr)
        return m_ids[-1] if (m_ids and end) else (m_ids[0] if m_ids else None)

    for idx_sp, sp in enumerate(spans):
        if sp.kind == math_kind:
            unw = _strip_inline_math_delims(sp.text)
            if not unw:
                continue
            inner = unw[0]
            if "," in inner:
                parts = [p.strip() for p in _split_math_top_commas(inner)]
                for left_p, right_p in zip(parts, parts[1:]):
                    if left_p and right_p and not _INDEX_RIGHT_RE.match(right_p):
                        same_head = (
                            re.fullmatch(r"[A-Za-z](?:\([^)]*\))?", left_p) is not None
                            and left_p.split("(")[0] == _edge_id(right_p, end=False)
                        )
                        if _HAS_REL_OR_CALL_RE.search(left_p) or (same_head and _HAS_REL_OR_CALL_RE.search(right_p)):
                            out.append({
                                "kind": "comma_in_math",
                                "line": text[: sp.start].count("\n") + 1,
                                "snippet": sp.text[:140],
                            })
                            break

        if (
            idx_sp + 2 < n_sp
            and sp.kind == math_kind
            and spans[idx_sp + 1].kind in prose_kinds
            and spans[idx_sp + 2].kind == math_kind
        ):
            gap = spans[idx_sp + 1].text
            if not re.fullmatch(r"[ \t]*,[ \t]*", gap):
                continue
            unw_l = _strip_inline_math_delims(sp.text)
            unw_r = _strip_inline_math_delims(spans[idx_sp + 2].text)
            if not unw_l or not unw_r:
                continue
            l_in, r_in = unw_l[0], unw_r[0]
            l_has = bool(_HAS_REL_OR_CALL_RE.search(l_in))
            r_has = bool(_HAS_REL_OR_CALL_RE.search(r_in))
            if not (l_has or r_has):
                continue
            prev_prose = spans[idx_sp - 1].text if (idx_sp > 0 and spans[idx_sp - 1].kind in prose_kinds) else ""
            l_end = _edge_id(l_in, end=True)
            r_start = _edge_id(r_in, end=False)
            repeats_sym = bool(l_end and r_start and l_end == r_start)
            if _QUANT_LEAD_RE.search(prev_prose[-32:]) and not repeats_sym:
                continue
            out.append({
                "kind": "comma_between_math",
                "line": text[: sp.start].count("\n") + 1,
                "snippet": text[sp.start : spans[idx_sp + 2].end][:140],
            })

    return out


def _mask_preserving_offsets(text: str, fmt: str) -> str:
    """Mask non-prose spans with exact character/newline offsets (`M` for math, spaces for comments/verbatim)."""
    f = fmt.lower()
    if f in ("latex", "tex"):
        spans = scan_tex_spans(text)
        prose_kinds = {"PROSE"}
        math_kinds = {"MATH_INLINE", "MATH_DISPLAY"}
    elif f in ("typst", "typ"):
        spans = scan_typst_spans(text)
        prose_kinds = {"MARKUP"}
        math_kinds = {"MATH"}
    else:
        spans = _scan_markup_math_spans(text)
        prose_kinds = {"PROSE"}
        math_kinds = {"MATH_INLINE", "MATH_DISPLAY"}

    out: list[str] = []
    for sp in spans:
        if sp.kind in prose_kinds:
            out.append(sp.text)
        elif sp.kind in math_kinds:
            placed_m = False
            chars: list[str] = []
            for c in sp.text:
                if c == "\n":
                    chars.append("\n")
                elif not placed_m:
                    chars.append("M")
                    placed_m = True
                else:
                    chars.append(" ")
            out.append("".join(chars))
        else:
            out.append("".join("\n" if c == "\n" else " " for c in sp.text))
    return "".join(out)


def detect_splittable_definition_condition(kind: str, text: str, fmt: str = "latex") -> dict[str, str] | None:
    """Flag formal `definition` boxes with a long `definiendum + if/iff + condition` split candidate."""
    if kind.lower() != "definition" or not text.strip():
        return None
    f = fmt.lower()
    if f in ("latex", "tex"):
        clean = "".join(sp.text for sp in scan_tex_spans(text) if sp.kind not in ("COMMENT", "VERBATIM"))
        if re.search(r"\\cummingsconnective\b|\\begin\{(?:itemize|enumerate|description|numlist|romanlist)\}", clean):
            return None
    elif f in ("typst", "typ"):
        clean = "".join(sp.text for sp in scan_typst_spans(text) if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK"))
        if re.search(r"#(?:cummings_connective|enum|list)\b|^\s*(?:\+|-|/)\s+", clean, re.MULTILINE):
            return None
    else:
        clean = "".join(sp.text for sp in _scan_markup_math_spans(text) if sp.kind != "RAW_BLOCK")

    masked = _mask_preserving_offsets(text, fmt)
    total_words = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", masked))
    if len(total_words) < 16:
        return None
    m_cue = _DEFINIENDUM_CUE_RE.search(masked)
    if not m_cue:
        return None
    m_conn = _SPLITTABLE_DEF_CONN_RE.search(masked, m_cue.end())
    if not m_conn:
        return None

    words_before = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", masked[: m_conn.start()]))
    words_after = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", masked[m_conn.end() :]))
    if len(words_before) < 5 or len(words_after) < 5:
        return None

    conn = re.sub(r"\s+", " ", m_conn.group(1)).strip()
    return {
        "connective": conn,
        "reason": f"definition contains a splittable `{conn}` clause separating definiendum and condition",
        "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
    }


def detect_inline_prose_definiendum(text: str, fmt: str = "latex") -> list[dict[str, Any]]:
    """Detect unhighlighted formal definitions embedded inside running prose paragraphs."""
    if not text.strip():
        return []
    f = fmt.lower()
    masked = _mask_preserving_offsets(text, fmt)
    hits: list[dict[str, Any]] = []
    pos = 0
    for m_end in re.finditer(r"(?<=[.!?])\s+(?=[A-Z0-9M\\])", masked):
        s_start, s_end = pos, m_end.start()
        pos = m_end.end()
        if s_end <= s_start:
            continue
        _check_prose_def_sentence(text, masked, s_start, s_end, f, hits)
    if pos < len(masked):
        _check_prose_def_sentence(text, masked, pos, len(masked), f, hits)
    return hits


def _check_prose_def_sentence(
    orig: str,
    masked: str,
    s_start: int,
    s_end: int,
    fmt: str,
    out: list[dict[str, Any]],
) -> None:
    sent_m = masked[s_start:s_end]
    if len(sent_m.strip()) < 15:
        return
    m_cue = _PROSE_DEFINIENDUM_CUE_RE.search(sent_m)
    if not m_cue:
        return
    sent_o = orig[s_start:s_end]
    if fmt in ("latex", "tex"):
        if re.search(r"\\(?:emph|textbf|textit)\s*\{", sent_m):
            return
    elif fmt in ("typst", "typ"):
        if re.search(r"#(?:emph|strong)\[|\*[^*\n]+\*|_[^_\n]+_", sent_m):
            return
    else:
        if re.search(r"\*\*[^*]+\*\*|\*[^*\n]+\*|<(?:em|strong|b|i)\b", sent_m, re.IGNORECASE):
            return
    out.append({
        "line": orig[: s_start + m_cue.start()].count("\n") + 1,
        "reason": "running prose defines/names a mathematical term without emphasis",
        "snippet": re.sub(r"\s+", " ", sent_o).strip()[:200],
    })


def detect_unhighlighted_definiendum(kind: str, text: str, fmt: str = "latex") -> dict[str, str] | None:
    """Flag `definition` boxes containing naming cues (`is called`, `we define`) without emphasis."""
    if kind.lower() != "definition" or not text.strip():
        return None
    f = fmt.lower()
    masked = _mask_preserving_offsets(text, fmt)
    if f in ("latex", "tex"):
        clean = "".join(sp.text for sp in scan_tex_spans(text) if sp.kind not in ("COMMENT", "VERBATIM"))
        has_hl = bool(re.search(r"\\(?:emph|textit|textbf)\s*\{", masked))
    elif f in ("typst", "typ"):
        clean = "".join(sp.text for sp in scan_typst_spans(text) if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK"))
        has_hl = bool(re.search(r"#(?:emph|strong)\[|\*[^*\n]+\*|_[^_\n]+_", masked))
    else:
        clean = "".join(sp.text for sp in _scan_markup_math_spans(text) if sp.kind != "RAW_BLOCK")
        has_hl = bool(re.search(r"\*\*[^*]+\*\*|\*[^*\n]+\*", masked))

    if has_hl or not _DEFINIENDUM_CUE_RE.search(clean):
        return None
    return {
        "reason": "definition names a concept without bold/italic emphasis on the defined term",
        "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
    }


def detect_unstructured_multipart_proof(
    text: str,
    fmt: str = "latex",
    *,
    prev_box_has_iff: bool = False,
) -> dict[str, str] | None:
    """Flag monolithic single-block proofs mixing multiple sub-claims or converse/forward directions."""
    if not text.strip():
        return None
    f = fmt.lower()
    if f in ("latex", "tex"):
        clean = "".join(sp.text for sp in scan_tex_spans(text) if sp.kind not in ("COMMENT", "VERBATIM"))
        if re.search(
            r"\\(?:proofstep|proofcase|basecases?|indhyp|indstep|proofconclusion)\b|"
            r"\\begin\{(?:description|enumerate|itemize|numlist|romanlist)\}",
            clean,
        ):
            return None
    elif f in ("typst", "typ"):
        clean = "".join(sp.text for sp in scan_typst_spans(text) if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK"))
        if re.search(r"#(?:proof_step|enum|list)\(|#underline\[|^\s*(?:\+|-|/)\s+", clean, re.MULTILINE):
            return None
    else:
        clean = "".join(sp.text for sp in _scan_markup_math_spans(text) if sp.kind != "RAW_BLOCK")

    words = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean))
    if len(words) < 28:
        return None

    m_rev = _REVERSE_TRANSITION_RE.search(clean)
    if m_rev:
        w_before = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean[: m_rev.start()]))
        w_after = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean[m_rev.end() :]))
        if len(w_before) >= 6 and len(w_after) >= 6:
            return {
                "reason": "monolithic two-direction proof with converse transition (`Conversely` / reverse direction) lacks step signposting",
                "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
            }

    if prev_box_has_iff:
        m_dir = _EXTRA_IFF_DIR_RE.search(clean)
        if m_dir:
            w_before = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean[: m_dir.start()]))
            w_after = re.findall(r"[A-Za-z0-9]+", re.sub(r"\\[A-Za-z@]+", " ", clean[m_dir.end() :]))
            if len(w_before) >= 6 and len(w_after) >= 6:
                return {
                    "reason": "monolithic proof following an equivalence theorem lacks directional step signposting",
                    "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
                }

    if len(words) < 35:
        return None

    hits = list(_PROOF_TRANSITION_PAT.finditer(clean))
    if len(hits) >= 2:
        return {
            "reason": "monolithic multi-part proof mixes multiple sub-claims or directions into one prose block",
            "snippet": re.sub(r"\s+", " ", clean).strip()[:200],
        }
    return None

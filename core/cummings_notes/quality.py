# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Deterministic linting, TeX log parsing, PyMuPDF PDF auditing, OCR polish, & index helpers."""

from __future__ import annotations

import bisect
import collections
import hashlib
import json
import pathlib
import re
import shutil
import statistics
from typing import Any

from . import io_safe, ir, lexers

# ===========================================================================
# Constants & Allowlists
# ===========================================================================
BOX_ENVS = set(ir.BOX_KINDS) | {"inlineexample"}
PROOF_ENVS = {
    "proof", "cummingsproof", "cummingsproof*", "fakeproof",
    "solution", "proofidea", "proofsketch", "scratchwork", "proofoutline",
}
STD_TEX_ENVS = {
    "document", "titlepage", "figure", "figure*", "cummingsfig",
    "table", "table*", "cummingstable", "tabular", "tabular*", "tabularx", "longtable", "supertabular", "tabbing", "array",
    "itemize", "enumerate", "description", "list", "subexlist", "numlist", "romanlist",
    "quote", "quotation", "center", "flushleft", "flushright",
    "small", "footnotesize", "scriptsize", "normalsize", "large", "Large",
    "multicols", "minipage", "parbox", "tikzpicture", "tikzcd", "scope",
    "equation", "equation*", "align", "align*", "aligned", "gather", "gather*", "gathered",
    "multline", "multline*", "eqnarray", "eqnarray*", "flalign", "flalign*", "split", "subequations",
    "math", "displaymath",
    "cases", "dcases", "pmatrix", "bmatrix", "vmatrix", "Vmatrix", "Bmatrix", "matrix", "smallmatrix",
    "verbatim", "lstlisting", "minted", "Verbatim", "tcolorbox", "NoHyper",
    "exercises", "exercises*", "protips", "interjection", "thebibliography", "theindex",
}

SEMANTIC_CATALOG_CODES = {
    "dense_iff_statement",
    "iff_candidate",
    "unstructured_multipart_proof",
    "splittable_definition_condition",
    "unhighlighted_definiendum",
    "unhighlighted_prose_definiendum",
    "collapsed_inline_list",
}

_BOOKMARK_MOJIBAKE_RE = re.compile(
    r"(?:\u00e2\u0080|\u00c3[\x80-\xbf]|\u00c2[\x80-\xbf]|\ufffd|\u00ef\u00bf\u00bd|\\textparen|\\9040|\\80\\)"
)

ALLOWED_SLASH_WORDS = {
    "and/or", "or/and", "if/when", "yes/no", "true/false", "pass/fail",
    "book/article", "tex/typst", "latex/typst", "read/write", "input/output",
    "he/she", "him/her", "his/her", "s/he", "n/a", "w/o", "c/o", "w/r/t",
    "left/right", "open/closed", "row/column", "rows/columns", "sin/cos",
    "even/odd", "min/max", "sup/inf", "alpha/beta", "playful/grayscale",
    "letter/a4", "ascii/utf-8", "utf-8/ascii", "client/server",
}

ALLOWED_SINGLE_MATHRM = {"d", "e", "i", "T", "O", "U", "D", "E", "N", "Z", "Q", "R", "C"}
PRESERVED_LATEX_UNICODE = {"\u2013", "\u2014", "\u2018", "\u2019", "\u201c", "\u201d", "\u2026", "\u00a0"}

_BENIGN_TEX_WARNINGS = (
    "Package epstopdf Warning: Shell escape feature is not enabled.",
    "LaTeX Font Warning: Font shape `T1/lmr/",
    "Package hyperref Warning: Token not allowed in a PDF string",
)


def _issue(code: str, msg: str, file: str, line: int, snippet: str = "") -> dict[str, Any]:
    return {
        "code": code,
        "message": msg,
        "file": file,
        "line": line,
        "snippet": re.sub(r"\s+", " ", snippet).strip()[:200],
    }


_CUMMINGS_TITLE_TO_KIND = {
    "theorem": "theorem",
    "proposition": "proposition",
    "lemma": "lemma",
    "corollary": "corollary",
    "definition": "definition",
    "conjecture": "conjecture",
    "example": "example",
    "examples": "example",
    "remark": "remark",
    "fact": "fact",
    "axiom": "axiom",
    "warning": "warning",
    "note": "notebox",
}


def _discover_local_sty_files(workspace: pathlib.Path) -> list[pathlib.Path]:
    ws = workspace.resolve()
    stock = {"cummings-theme-base.sty", "cummings-layout.sty", "cummings-boxes.sty", "cummings-style.sty"}
    out: list[pathlib.Path] = []
    for p in sorted(ws.glob("*.sty")):
        if p.name not in stock:
            out.append(p)
    return out


def _collect_defined_tex_env_info(files: list[pathlib.Path]) -> dict[str, Any]:
    defs: set[str] = set()
    box_kind_map: dict[str, str] = {}
    proof_envs: set[str] = set()
    skip_envs: set[str] = set()
    for fp in files:
        if not fp.is_file():
            continue
        clean = lexers.strip_tex_comments(io_safe.read_text_safe(fp))
        for pat in (
            r"\\(?:re)?newenvironment\*?\{([^}]+)\}",
            r"\\(?:New|Renew|Provide)DocumentEnvironment\{([^}]+)\}",
            r"\\newtheorem\*?\{([^}]+)\}",
            r"\\declaretheorem(?:\[[^\]]*\])?\{([^}]+)\}",
            r"\\newcummingstheorem(?:\[[^\]]*\])?\{([^}]+)\}",
            r"\\newcummingsunnumbox(?:\[[^\]]*\])?\{([^}]+)\}",
            r"\\newtcolorbox\*?(?:\[[^\]]*\])?\{([^}]+)\}",
            r"\\newlist\{([^}]+)\}",
        ):
            for m in re.finditer(pat, clean):
                ename = m.group(1).strip()
                defs.add(ename)
                if pat.startswith(r"\\newlist") and ("exercise" in ename.lower() or "bibliograph" in ename.lower()):
                    skip_envs.add(ename)
        # Classify custom adapter environments wrapping cummings/floatingtab or cummingsProofHeadFont
        for m_def in re.finditer(
            r"\\(?:(?:re)?newenvironment\*?|NewDocumentEnvironment|RenewDocumentEnvironment|ProvideDocumentEnvironment)\{([^}]+)\}",
            clean,
        ):
            ename = m_def.group(1).strip()
            cur_p = m_def.end()
            # Skip optional [nargs][default] or nested xparse {O{Theorem}} argspec before begin-body
            while cur_p < len(clean):
                while cur_p < len(clean) and clean[cur_p] in (" ", "\t", "\r", "\n"):
                    cur_p += 1
                if cur_p < len(clean) and clean[cur_p] == "[":
                    _, nxt = lexers.read_balanced(clean, cur_p, "[", "]")
                    if nxt == -1:
                        break
                    cur_p = nxt
                    continue
                if cur_p < len(clean) and clean[cur_p] == "{":
                    body, nxt = lexers.read_balanced(clean, cur_p, "{", "}")
                    if nxt == -1:
                        break
                    # Check whether this brace group is an xparse argspec (e.g. `{O{Theorem}}`, `{m}`, `{o}`)
                    cur_p = nxt
                    if re.fullmatch(r"\s*(?:[mMoOdDrRsStT+!]|\s|[OED]\{.*\}|[rR]\{.*\}|[dD]\{.*\})+\s*", body, re.DOTALL) and not any(
                        tok in body for tok in ("\\begin", "\\cummings", "\\par", "\\needspace", "tcolorbox")
                    ):
                        continue
                    if "cummings/floatingtab" in body or "cummingsbox" in body:
                        tm = re.search(r"title\s*=\s*\{([A-Za-z]+)\.?\}", body)
                        if tm:
                            kind = _CUMMINGS_TITLE_TO_KIND.get(tm.group(1).lower())
                            if kind:
                                box_kind_map[ename] = kind
                        elif ename.lower().endswith("theorem"):
                            box_kind_map[ename] = "theorem"
                        elif ename.lower().endswith("lemma"):
                            box_kind_map[ename] = "lemma"
                        elif ename.lower().endswith("prop"):
                            box_kind_map[ename] = "proposition"
                        elif ename.lower().endswith("cor"):
                            box_kind_map[ename] = "corollary"
                        elif ename.lower().endswith("def"):
                            box_kind_map[ename] = "definition"
                    elif r"\cummingsProofHeadFont" in body or "cummingsproof" in body or ename.lower().endswith(("proof", "proofraw", "longproof")):
                        proof_envs.add(ename)
                    break
                break
    return {
        "defined_envs": defs,
        "box_kind_map": box_kind_map,
        "proof_envs": proof_envs,
        "skip_envs": skip_envs,
    }


def _collect_defined_tex_envs(files: list[pathlib.Path]) -> set[str]:
    return _collect_defined_tex_env_info(files)["defined_envs"]


def _discover_tex_project_files(
    workspace: pathlib.Path,
    explicit_files: list[pathlib.Path] | None = None,
) -> tuple[list[pathlib.Path], list[dict[str, Any]]]:
    """Trace main.tex include graph cleanly using contained resolution; detect escapes."""
    ws = workspace.resolve()
    errors: list[dict[str, Any]] = []
    if explicit_files:
        return [f.resolve() for f in explicit_files], errors

    entry = ws / "main.tex"
    if not entry.is_file():
        texs = sorted(ws.rglob("*.tex"))
        return texs, errors

    visited: set[pathlib.Path] = set()
    ordered: list[pathlib.Path] = []

    def _walk(fp: pathlib.Path) -> None:
        rp = fp.resolve()
        if rp in visited or not rp.is_file():
            return
        visited.add(rp)
        ordered.append(rp)
        rel = rp.relative_to(ws).as_posix()
        txt = io_safe.read_text_safe(rp)
        for lno, ln in enumerate(txt.splitlines(), 1):
            code = lexers.strip_tex_comments(ln)
            for m in re.finditer(
                r'\\(?:@@)?(?:input|include)(?![A-Za-z@])\s*(?:\{\s*([^}]+?)\s*\}|"([^"]+)"|([^\s%{}]+))',
                code,
            ):
                target = (m.group(1) or m.group(2) or m.group(3) or "").strip().strip('"')
                if not target:
                    continue
                is_at_input = m.group(0).lstrip().startswith(r"\@@input")
                try:
                    cand = io_safe.resolve_contained_path(rp.parent, target, input_root=ws)
                    if not cand.is_file() and cand.suffix == "":
                        cand2 = cand.with_suffix(".tex")
                        io_safe.resolve_contained_path(ws, cand2.relative_to(ws), input_root=ws)
                        cand = cand2
                    if not cand.is_file():
                        cand_root = io_safe.resolve_contained_path(ws, target, input_root=ws)
                        if not cand_root.is_file() and cand_root.suffix == "":
                            cand_root2 = cand_root.with_suffix(".tex")
                            io_safe.resolve_contained_path(ws, cand_root2.relative_to(ws), input_root=ws)
                            cand_root = cand_root2
                        cand = cand_root
                except ValueError as err:
                    errors.append(_issue("unsafe_tex_io_primitive", f"Path escape in \\input/\\include: {err}", rel, lno, target))
                    continue
                if is_at_input:
                    continue
                if cand.is_file():
                    _walk(cand)
                else:
                    errors.append(_issue("missing_input_or_image", f"Included TeX file not found: {target}", rel, lno, target))

    _walk(entry)
    return ordered, errors


def _make_line_lookup(text: str):
    nl_offsets = [0]
    pos = text.find("\n")
    while pos != -1:
        nl_offsets.append(pos + 1)
        pos = text.find("\n", pos + 1)

    def _line_of(offset: int) -> int:
        return bisect.bisect_right(nl_offsets, max(0, offset))

    return _line_of


def _make_span_checker(ranges: list[tuple[int, int]]):
    starts = [r[0] for r in ranges]

    def _in_range(pos: int) -> bool:
        idx = bisect.bisect_right(starts, pos) - 1
        return idx >= 0 and pos < ranges[idx][1]

    return _in_range


_LEADING_META_LN_RE = re.compile(r"^\s*(?:\\(?:label|index)\{[^}]*\}\s*)+$|^\s*%")


def _strip_leading_box_blanks(body: str) -> tuple[str, bool]:
    """Strip blank lines before first real content inside a box/proof, preserving leading labels/index/comments."""
    if not body or "\n" not in body:
        return body, False
    lines = body.splitlines(keepends=True)
    if not lines:
        return body, False
    head_s = lines[0].strip()
    if head_s and not _LEADING_META_LN_RE.match(head_s):
        return body, False

    kept: list[str] = [lines[0]]
    changed = False
    idx = 1
    while idx < len(lines):
        cur = lines[idx]
        cur_s = cur.strip()
        if not cur_s:
            changed = True
            idx += 1
            continue
        if _LEADING_META_LN_RE.match(cur_s):
            kept.append(cur)
            idx += 1
            continue
        break
    if not changed:
        return body, False
    return "".join(kept) + "".join(lines[idx:]), True


def _extract_graphics_paths(main_tex: pathlib.Path, ws: pathlib.Path) -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    if not main_tex.is_file():
        return out
    clean = lexers.strip_tex_comments(io_safe.read_text_safe(main_tex))
    m = re.search(r"\\graphicspath\s*\{", clean)
    if m:
        raw, _ = lexers.read_balanced(clean, m.end() - 1, "{", "}")
        for mg in re.finditer(r"\{([^}]+)\}", raw):
            try:
                out.append(io_safe.resolve_contained_path(ws, mg.group(1).strip(), input_root=ws))
            except ValueError:
                pass
    return out


# ===========================================================================
# LaTeX Workspace Linter (20+ rules built on lexers.scan_tex_spans)
# ===========================================================================
def lint_tex_file(
    path: pathlib.Path,
    workspace: pathlib.Path,
    *,
    defined_envs: set[str],
    graphics_paths: list[pathlib.Path],
    unicode_ok: bool = False,
    text_override: str | None = None,
    box_kind_map: dict[str, str] | None = None,
    extra_proof_envs: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ws = workspace.resolve()
    try:
        rel = path.resolve().relative_to(ws).as_posix()
    except ValueError:
        rel = path.name
    raw = text_override if text_override is not None else io_safe.read_text_safe(path)
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    spans = lexers.scan_tex_spans(raw)
    non_comment_parts = [sp.text for sp in spans if sp.kind != "COMMENT"]
    prose_spans = [sp for sp in spans if sp.kind == "PROSE"]
    display_spans = [sp for sp in spans if sp.kind == "MATH_DISPLAY"]

    # Map char offsets -> 1-based line numbers
    nl_offsets = [0]
    for m_nl in re.finditer(r"\n", raw):
        nl_offsets.append(m_nl.end())

    def _line_of(pos: int) -> int:
        # binary search
        lo, hi = 0, len(nl_offsets) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if nl_offsets[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    # 1. Span-level structural & OCR checks
    in_bib_block = False
    for sp in spans:
        if sp.kind == "COMMENT":
            continue
        sl = _line_of(sp.start)
        txt = sp.text

        # Blocking: unsafe TeX I/O primitives (skip verbatim docs)
        if sp.kind != "VERBATIM" and lexers.UNSAFE_TEX_RE.search(txt):
            errors.append(_issue("unsafe_tex_io_primitive", "Blocked unsafe TeX file/shell primitive detected.", rel, sl, txt[:120]))

        # Blocking: unclosed math delimiters
        if sp.kind == "MATH_INLINE":
            if (txt.startswith(r"\(") and not (len(txt) >= 4 and txt.endswith(r"\)"))) or (
                txt.startswith("$") and not (len(txt) >= 2 and txt.endswith("$"))
            ):
                errors.append(_issue("unbalanced_env_or_delim", f"Unclosed inline math delimiter `{txt[:6]}`.", rel, sl, txt[:80]))
        elif sp.kind == "MATH_DISPLAY":
            if (
                (txt.startswith(r"\[") and not (len(txt) >= 4 and txt.endswith(r"\]")))
                or (txt.startswith("$$") and not (len(txt) >= 4 and txt.endswith("$$")))
            ):
                errors.append(_issue("unbalanced_env_or_delim", f"Unclosed display math delimiter `{txt[:6]}`.", rel, sl, txt[:80]))

        # Blocking: literal escaped \begin / \end
        if sp.kind == "PROSE" and re.search(r"(?:\\\\|\\textbackslash\{\}?)\s*(?:begin|end)\b", txt):
            errors.append(_issue("escaped_latex_env", "Literal escaped `begin`/`end` command in prose.", rel, sl, txt[:120]))

        # Blocking: raw $$ display math
        if sp.kind == "MATH_DISPLAY" and txt.startswith("$$"):
            errors.append(_issue("raw_double_dollar", "Raw `$$...$$` display math detected; use `\\[...\\]` or `align*`.", rel, sl, txt[:120]))

        # Blocking: nested math env inside \[...\] or $$...$$
        if sp.kind == "MATH_DISPLAY" and (txt.startswith(r"\[") or txt.startswith("$$")):
            inner = txt[2:-2] if len(txt) >= 4 else txt
            if re.search(r"\\begin\{(?:equation\*?|align\*?|gather\*?|multline\*?)\}", inner):
                errors.append(_issue("nested_math_env_in_display", "Nested math environment inside `\\[...\\]` / `$$...$$`.", rel, sl, txt[:120]))

        if sp.kind == "PROSE":
            # Raw ASCII control chars or literal TAB outside comments/verbatim
            for m_ctrl in re.finditer(r"[\x00-\x08\x0b\x0c\x0e-\x1f\t]", txt):
                l_cur = _line_of(sp.start + m_ctrl.start())
                errors.append(_issue("raw_control_or_tab_in_prose", "Raw control character or literal TAB in TeX prose.", rel, l_cur, txt[max(0, m_ctrl.start()-15):m_ctrl.end()+15]))

            # Non-ASCII check for pdfLaTeX
            if not unicode_ok:
                for m_u in re.finditer(r"[^\x00-\x7f]", txt):
                    ch = m_u.group(0)
                    if ch in PRESERVED_LATEX_UNICODE:
                        continue
                    if ch in lexers.UNICODE_SANITIZE_MAP or ord(ch) > 0x024F:
                        l_u = _line_of(sp.start + m_u.start())
                        errors.append(_issue("non_ascii_unicode_pdflatex", f"Non-ASCII math/CJK/symbol U+{ord(ch):04X} requires sanitization for pdfLaTeX.", rel, l_u, txt[max(0, m_u.start()-15):m_u.end()+15]))
                        break

            # Stray Mathpix \footnotetext{\begin{itemize}...}
            if re.search(r"\\footnotetext(?:\[[^\]]*\])?\s*\{\s*\\begin\{itemize\}", txt):
                errors.append(_issue("stray_footnotetext_itemize", "Unconverted Mathpix `\\footnotetext{\\begin{itemize}...}` block.", rel, sl, txt[:120]))

            # Invalid proof title key=value (e.g. \begin{cummingsproof}[label=...])
            for m_pk in re.finditer(r"\\begin\{(?:cummingsproof\*?|fakeproof|solution|proofidea|proofsketch|scratchwork)\}\s*\[\s*(?:label|title|num|head)\s*=", txt):
                errors.append(_issue("invalid_proof_title_kv", "Proof environments take positional title `[...]`, not key=value `label=`/`title=`.", rel, _line_of(sp.start + m_pk.start()), m_pk.group(0)))

            # Stray \maxwidth or \textwidth inside box envs is caught contextually; also flag literal \maxwidth anywhere
            if re.search(r"\\maxwidth\b", txt):
                errors.append(_issue("maxwidth_textwidth_in_box", "Undefined Pandoc/Mathpix macro `\\maxwidth` detected.", rel, sl, txt[:120]))

            # Slash-in-word warning (excluding URLs, \href, file paths, bibliography/series-catalog proper-noun pairs, ALLOWED_SLASH_WORDS)
            clean_urls = re.sub(r"\\(?:href|url|includegraphics|input|include)\{[^}]*\}", " ", txt)
            clean_urls = re.sub(r"https?://\S+", " ", clean_urls)
            for ln_sl in clean_urls.splitlines():
                if r"\begin{thebibliography}" in ln_sl:
                    in_bib_block = True
                if in_bib_block:
                    if r"\end{thebibliography}" in ln_sl:
                        in_bib_block = False
                    continue
                is_bib_row = bool(re.search(r"\\bibitem\b|\\hangindent=|\\item\[\\textbf\{|\\textsc\{", ln_sl))
                for m_sl in re.finditer(r"\b([A-Za-z]{2,}(?:/[A-Za-z]{2,})+)\b", ln_sl):
                    tok = m_sl.group(1)
                    parts = tok.split("/")
                    if tok.lower() in ALLOWED_SLASH_WORDS or tok.lower().startswith(("cummings/", "chapters/", "frontmatter/", "backmatter/", "images/")):
                        continue
                    # Allow multi-city imprints (e.g. Berlin/Heidelberg/New York) and Title/Title entries inside bibliography/series catalog rows
                    if len(parts) >= 3 and all(p[0].isupper() for p in parts):
                        continue
                    if is_bib_row and all(p[0].isupper() for p in parts):
                        continue
                    if len(parts) == 2 and tok.lower() not in ALLOWED_SLASH_WORDS:
                        # Compute line number safely
                        ln_idx = clean_urls.find(ln_sl)
                        l_cur = _line_of(sp.start + max(0, ln_idx) + m_sl.start())
                        warnings.append(_issue("slash_in_word", f"Possible merged slash word `{tok}` in prose.", rel, l_cur, tok))

            # Cyrillic / Mathpix corner characters in prose
            if re.search(r"[\u0400-\u04FF\u231C-\u231F]", txt):
                warnings.append(_issue("ocr_cyrillic_or_llcorner", "Suspicious Cyrillic or OCR corner glyph in prose.", rel, sl, txt[:120]))

        # Non-comment environment / image checks
        if sp.kind != "VERBATIM":
            for m_img in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", txt):
                ref_img = m_img.group(1).strip()
                l_img = _line_of(sp.start + m_img.start())
                try:
                    found_img = False
                    for base in [path.parent, ws, ws / "images", *graphics_paths]:
                        cand = io_safe.resolve_contained_path(base, ref_img, input_root=ws)
                        opts = [cand] if cand.suffix else [cand] + [cand.with_suffix(e) for e in (".pdf", ".png", ".jpg", ".jpeg", ".eps")]
                        for c_img in opts:
                            if c_img != cand:
                                io_safe.resolve_contained_path(ws, c_img.resolve().relative_to(ws.resolve()), input_root=ws)
                            if c_img.is_file():
                                found_img = True
                                break
                        if found_img:
                            break
                    if not found_img:
                        errors.append(_issue("missing_input_or_image", f"Referenced image not found: {ref_img}", rel, l_img, m_img.group(0)))
                except ValueError as err:
                    errors.append(_issue("unsafe_tex_io_primitive", f"Image path escape blocked: {err}", rel, l_img, ref_img))

    # 2. Balanced \begin / \end and brace `{}` checks across non-comment, non-verbatim text
    env_stack: list[tuple[str, int]] = []
    brace_depth = 0
    for sp in spans:
        if sp.kind in ("COMMENT", "VERBATIM"):
            continue
        for m_be in re.finditer(r"\\(begin|end)\{([^}]+)\}", sp.text):
            kind_be, ename = m_be.group(1), m_be.group(2).strip()
            l_be = _line_of(sp.start + m_be.start())
            if kind_be == "begin":
                if ename not in STD_TEX_ENVS and ename not in BOX_ENVS and ename not in PROOF_ENVS and ename not in defined_envs:
                    errors.append(_issue("undefined_box_env", f"Undefined LaTeX environment `\\begin{{{ename}}}`.", rel, l_be, m_be.group(0)))
                env_stack.append((ename, l_be))
            else:
                if not env_stack or env_stack[-1][0] != ename:
                    exp = env_stack[-1][0] if env_stack else "<none>"
                    errors.append(_issue("unbalanced_env_or_delim", f"Mismatched `\\end{{{ename}}}` (expected `{exp}`).", rel, l_be, m_be.group(0)))
                    if env_stack and any(e[0] == ename for e in env_stack):
                        while env_stack and env_stack[-1][0] != ename:
                            env_stack.pop()
                        if env_stack:
                            env_stack.pop()
                else:
                    env_stack.pop()

        # Brace check ignoring escaped \{ \}
        s_t = sp.text
        k = 0
        while k < len(s_t):
            if s_t[k] == "\\":
                k += 2
                continue
            if s_t[k] == "{":
                brace_depth += 1
            elif s_t[k] == "}":
                brace_depth -= 1
                if brace_depth < 0:
                    errors.append(_issue("unbalanced_env_or_delim", "Extra closing brace `}`.", rel, _line_of(sp.start + k), s_t[max(0, k-15):k+15]))
                    brace_depth = 0
            k += 1

    for unclosed, u_line in env_stack:
        errors.append(_issue("unbalanced_env_or_delim", f"Unclosed environment `\\begin{{{unclosed}}}`.", rel, u_line, unclosed))
    if brace_depth > 0:
        errors.append(_issue("unbalanced_env_or_delim", f"Unclosed `{brace_depth}` brace(s) `{{` in `{rel}`.", rel, len(raw.splitlines()), ""))

    # 3. Structural Cummings box, proof QED, macro-tikzcd, and upright \mathrm checks
    clean_no_comments = "".join(
        sp.text if sp.kind != "COMMENT" else "\n" * sp.text.count("\n") for sp in spans
    )
    # Check OCR corrupted tags on math-masked, comment/verbatim-stripped text (so `(\textit{where $x>0$})` never false-positives)
    math_masked = "".join(
        sp.text if sp.kind == "PROSE" else ("MATH" + "\n" * sp.text.count("\n") if sp.kind in ("MATH_INLINE", "MATH_DISPLAY") else "\n" * sp.text.count("\n"))
        for sp in spans
    )
    for m_tag in re.finditer(r"\(\s*(?:\\textit\{\s*\}|\\textbf\{\s*\}|\}\}\s*\)|\\(?:textit|textbf)\{\s*(?:\)|$))", math_masked):
        errors.append(_issue("ocr_corrupted_tag", "Corrupted Mathpix OCR tag found (e.g. `(\\textit{)` or `(}})`).", rel, math_masked[: m_tag.start()].count("\n") + 1, m_tag.group(0)))

    # Odd count of straight double quotes inside full paragraphs (on math_masked so quotes wrapping `$...$` don't split across spans)
    para_offset = 0
    for m_para in re.finditer(r"(?:^|\r?\n\s*\r?\n)", math_masked):
        if m_para.start() > para_offset:
            para_chunk = math_masked[para_offset : m_para.start()]
            if re.sub(r'\\"', "", para_chunk).count('"') % 2 == 1:
                warnings.append(_issue("odd_straight_quotes_in_para", "Odd number of straight `\"` quotes in paragraph (check typographic quotes).", rel, math_masked[:para_offset].count("\n") + 1, para_chunk.strip()[:120]))
        para_offset = m_para.end()
    if para_offset < len(math_masked):
        para_chunk = math_masked[para_offset:]
        if re.sub(r'\\"', "", para_chunk).count('"') % 2 == 1:
            warnings.append(_issue("odd_straight_quotes_in_para", "Odd number of straight `\"` quotes in paragraph (check typographic quotes).", rel, math_masked[:para_offset].count("\n") + 1, para_chunk.strip()[:120]))

    _bmap = dict(box_kind_map or {})
    _all_box_envs = BOX_ENVS | set(_bmap.keys())
    _all_proof_envs = PROOF_ENVS | set(extra_proof_envs or set())
    lines = clean_no_comments.splitlines()
    for lno_1, ln in enumerate(lines, 1):
        # Trailing standalone \square inside cummingsproof vs $\square u = 0$
        if re.search(r"\\end\{(?:cummingsproof|solution)\}", ln):
            prev = lines[lno_1 - 2] if lno_1 >= 2 else ""
            if re.search(r"(?:^|\s)(?:\$\s*\\(?:square|blacksquare|qed)\s*\$|\\(?:square|blacksquare|qed)\b|Q\.E\.D\.?)\s*$", prev):
                errors.append(_issue("duplicate_qed_in_proof", "Redundant trailing QED before `\\end{cummingsproof}` (package adds automatic QED).", rel, lno_1 - 1, prev.strip()))

        # \begin{tikzcd} inside macro args missing ampersand replacement
        if re.search(r"\\(?:cummingsmarginnote|newcommand|renewcommand|Declare|proofstep|cummings\w*)\b[^%\n]*\\begin\{tikzcd\}", ln):
            if "ampersand replacement" not in ln:
                errors.append(_issue("tikzcd_in_macro_missing_ampersand", "`tikzcd` inside macro requires `ampersand replacement=\\&`.", rel, lno_1, ln.strip()))

        # Warnings matching v1.0 lint_book.py heuristics
        if re.search(r"^\s*\\section\*?\{\s*(?:Theorem|Definition|Proposition|Lemma|Corollary|Example)\b", ln):
            warnings.append(_issue("unboxed_section_theorem", "Unboxed section theorem heading found; convert to semantic Cummings box.", rel, lno_1, ln.strip()))
        if re.search(r"\\left\([^)\\\n]{180,}\\right\)", ln):
            warnings.append(_issue("long_leftright_blocks_allowbreak", "Very long `\\left(...\\right)` spans prevent line wrapping under `\\allowdisplaybreaks`.", rel, lno_1, ln.strip()[:120]))
        if re.search(r"\\begin\{(?:" + "|".join(sorted(BOX_ENVS)) + r")\}", ln):
            pass

    # Check \textwidth inside boxes or figures in boxes
    in_box_stack: list[tuple[str, int]] = []
    for lno_1, ln in enumerate(lines, 1):
        m_b = re.search(r"\\begin\{([a-zA-Z*]+)\}", ln)
        m_e = re.search(r"\\end\{([a-zA-Z*]+)\}", ln)
        if m_b and m_b.group(1) in _all_box_envs:
            in_box_stack.append((m_b.group(1), lno_1))
        if in_box_stack:
            if re.search(r"\\includegraphics\[[^\]]*\\textwidth", ln):
                errors.append(_issue("maxwidth_textwidth_in_box", "Use `\\linewidth` instead of `\\textwidth` for graphics inside Cummings boxes.", rel, lno_1, ln.strip()))
            if re.search(r"\\begin\{figure\*?\}", ln):
                warnings.append(_issue("box_split_by_figure", "Floating `figure` environment inside box can split or trap boxes; use `cummingsfig` outside box.", rel, lno_1, ln.strip()))
        if m_e and m_e.group(1) in _all_box_envs and in_box_stack:
            before_end = ln[: m_e.start()].strip()
            if m_b and m_b.group(1) == m_e.group(1):
                # Strip `\begin{env}[...]` prefix on single-line boxes before checking trailing text
                before_end = re.sub(r"^.*?\\begin\{[^}]+\}(?:\[[^\]]*\])?", "", before_end).strip()
            check_ln = before_end if before_end else next((lines[k].strip() for k in range(lno_1 - 2, max(-1, lno_1 - 6), -1) if lines[k].strip()), "")
            check_punct_meta = re.sub(
                r"(?:\s*\\(?:index|label|textsuperscript)\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\})+\s*$",
                "",
                check_ln,
            ).strip()
            check_punct = re.sub(r"(?:\$|})+\s*$", "", check_punct_meta).strip()
            if check_punct_meta and not re.search(r"(?:\\\]|\\end\{[^}]+\}|\\\\)\s*$", check_punct_meta) and not re.search(r"[.?!:)\]]\s*$", check_punct):
                warnings.append(_issue("box_premature_close", "Box ends without terminal punctuation (check premature close).", rel, lno_1 if before_end else lno_1 - 1, check_ln[-120:]))
            if lno_1 < len(lines) and lines[lno_1].strip() and re.match(r"^[a-z]", lines[lno_1].strip()):
                warnings.append(_issue("box_lowercase_continuation", "Line immediately after `\\end{box}` starts with lowercase letter (possible premature box close).", rel, lno_1 + 1, lines[lno_1].strip()))
            in_box_stack.pop()
        if re.search(r"\\begin\{(?:cummingsfig|figure\*?)\}", ln) and not in_box_stack:
            prev_p = re.sub(r"(?:\s*\\(?:index|label)\{[^}]*\})+\s*$", "", lines[lno_1 - 2].strip() if lno_1 >= 2 else "").strip()
            if prev_p and not prev_p.startswith("\\") and not re.search(r"[.?!:)\]]\s*$", prev_p):
                warnings.append(_issue("mid_sentence_figure", "Figure starts immediately after mid-sentence prose line without terminal punctuation.", rel, lno_1, prev_p[-100:]))

    has_float_fig = bool(re.search(r"\\begin\{figure\*?\}", clean_no_comments))
    has_cummings_fig = bool(re.search(r"\\begin\{cummingsfig\}", clean_no_comments))
    if has_float_fig and has_cummings_fig:
        warnings.append(_issue("mixed_float_and_cummingsfig", "Mixed floating `figure` and non-floating `cummingsfig` in same file.", rel, 1, ""))

    # Check math \mathrm{x} single-letter upright leaks in math spans
    for sp in spans:
        if sp.kind in ("MATH_INLINE", "MATH_DISPLAY"):
            for m_rm in re.finditer(r"\\mathrm\{([A-Za-z])\}", sp.text):
                if m_rm.group(1) not in ALLOWED_SINGLE_MATHRM:
                    warnings.append(_issue("upright_box_mathrm_leak", f"Single-letter `\\mathrm{{{m_rm.group(1)}}}` in math; check OCR upright artifact.", rel, _line_of(sp.start + m_rm.start()), m_rm.group(0)))

    # Midword hyphen split in prose (word- \n word not on safe compound whitelist)
    for sp in prose_spans:
        for m_hy in re.finditer(r"\b([A-Za-z]{3,})-\r?\n\s*([a-z]{3,})\b", sp.text):
            pref = m_hy.group(1).lower()
            if pref not in lexers.COMPOUND_HYPHEN_PREFIXES:
                warnings.append(_issue("midword_hyphen_split", f"Possible OCR soft-hyphen split: `{m_hy.group(1)}-{m_hy.group(2)}`.", rel, _line_of(sp.start + m_hy.start()), m_hy.group(0).replace("\n", " ")))

    # Box typography & collapsed-list warnings inside top-level BOX_ENVS
    _box_pat = re.compile(r"\\begin\{(" + "|".join(sorted(_all_box_envs, key=len, reverse=True)) + r")\}")
    _math_close_ln_re = re.compile(r"(?:\\\]|\$\$|\\end\{(?:equation\*?|align\*?|gather\*?|multline\*?)\})\s*$")
    for mb in _box_pat.finditer(clean_no_comments):
        benv = mb.group(1)
        pos_after = mb.end()
        while pos_after < len(clean_no_comments) and clean_no_comments[pos_after] in (" ", "\t"):
            pos_after += 1
        if pos_after < len(clean_no_comments) and clean_no_comments[pos_after] == "[":
            opt_end = lexers.find_matching_delim(clean_no_comments, pos_after, "[", "]")
            if opt_end != -1:
                pos_after = opt_end + 1
        end_tag = f"\\end{{{benv}}}"
        end_box = clean_no_comments.find(end_tag, pos_after)
        if end_box == -1:
            continue
        body_slice = clean_no_comments[pos_after:end_box]
        _, has_open_blank = _strip_leading_box_blanks(body_slice)
        if has_open_blank:
            warnings.append(_issue(
                "blank_line_after_box_open",
                f"Blank line immediately after `\\begin{{{benv}}}` adds spurious paragraph spacing.",
                rel, _line_of(mb.start()), clean_no_comments[mb.start() : min(len(clean_no_comments), pos_after + 40)],
            ))
        b_lines = body_slice.splitlines()
        for bi, bln in enumerate(b_lines):
            if _math_close_ln_re.search(bln):
                if bi + 1 < len(b_lines) and not b_lines[bi + 1].strip():
                    k = bi + 1
                    while k < len(b_lines) and not b_lines[k].strip():
                        k += 1
                    if k < len(b_lines) and re.match(r"^(?:[a-z]|[,;])", b_lines[k].lstrip()):
                        warnings.append(_issue(
                            "blank_line_before_continuation",
                            "Blank line after display equation before lowercase continuation causes unintended paragraph indent.",
                            rel, _line_of(pos_after) + k, b_lines[k].strip()[:120],
                        ))
        if not re.search(r"\\begin\{(?:itemize|enumerate|description|numlist|romanlist|subexlist)\}", body_slice):
            il_hit = lexers.detect_inline_list_segments(body_slice, fmt="latex")
            if il_hit is not None:
                warnings.append(_issue(
                    "collapsed_inline_list",
                    f"Collapsed inline list `{il_hit[2][0][0]} ... {il_hit[2][-1][0]}` inside `{benv}`; lift to structured list.",
                    rel, _line_of(mb.start()), re.sub(r"\s+", " ", body_slice).strip()[:120],
                ))

    # Orphan-proof spacing, OCR split math calls, and mixed axiom marker style
    _prf_pat = re.compile(r"\\begin\{(" + "|".join(sorted(_all_proof_envs, key=len, reverse=True)) + r")\}")
    for mp in _prf_pat.finditer(clean_no_comments):
        penv = mp.group(1)
        p_after = mp.end()
        while p_after < len(clean_no_comments) and clean_no_comments[p_after] in (" ", "\t"):
            p_after += 1
        if p_after < len(clean_no_comments) and clean_no_comments[p_after] == "[":
            p_opt_end = lexers.find_matching_delim(clean_no_comments, p_after, "[", "]")
            if p_opt_end != -1:
                p_after = p_opt_end + 1
        end_prf = clean_no_comments.find(f"\\end{{{penv}}}", p_after)
        prf_slice = clean_no_comments[p_after:end_prf] if end_prf != -1 else clean_no_comments[p_after : min(len(clean_no_comments), p_after + 240)]
        _, has_prf_open_blank = _strip_leading_box_blanks(prf_slice)
        if has_prf_open_blank:
            warnings.append(_issue(
                "blank_line_after_proof_open",
                f"Blank line immediately after `\\begin{{{penv}}}` risks orphan proof headings or unintended indents.",
                rel, _line_of(mp.start()), clean_no_comments[mp.start() : min(len(clean_no_comments), p_after + 40)],
            ))

    for sp_call in lexers.detect_ocr_split_math_calls(clean_no_comments):
        warnings.append(_issue(
            "ocr_split_math_call",
            "OCR split math function call (`$B$ $(a; \\delta)$` or `B\\ (a; ...)`) causes awkward horizontal spacing.",
            rel, sp_call["line"], sp_call["snippet"],
        ))

    mixed_ax = lexers.detect_mixed_axiom_refs(clean_no_comments)
    for pref, hits in sorted(mixed_ax.items()):
        math_hits = [h for h in hits if h["form"] == "math"]
        first_m = math_hits[0] if math_hits else hits[0]
        warnings.append(_issue(
            "inconsistent_axiom_marker_style",
            f"Mixed plain (`{pref}2`) and math-wrapped (`{first_m['raw']}`) axiom markers detected.",
            rel, first_m["line"], first_m["raw"],
        ))

    return errors, warnings


def lint_typst_workspace(workspace: pathlib.Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Typst linter built on `lexers.scan_typst_spans()` with recursive `#include` containment."""
    ws = workspace.resolve()
    entry = ws / "main.typ"
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    if not entry.is_file():
        typ_files = sorted(p for p in ws.rglob("*.typ") if "cummings-style" not in p.name)
        if not typ_files:
            return [_issue("missing_input_or_image", "No `main.typ` or `.typ` files found in workspace.", ".", 1)], []
        entry = typ_files[0]

    visited: set[pathlib.Path] = set()
    to_check: list[pathlib.Path] = []

    def _walk(fp: pathlib.Path) -> None:
        rp = fp.resolve()
        if rp in visited or not rp.is_file():
            return
        visited.add(rp)
        to_check.append(rp)
        rel = rp.relative_to(ws).as_posix()
        raw = io_safe.read_text_safe(rp)
        for lno, ln in enumerate(raw.splitlines(), 1):
            st = ln.strip()
            m_inc = re.match(r'^#include\s*"([^"]+)"', st)
            if m_inc:
                target = m_inc.group(1)
                try:
                    cand = io_safe.resolve_contained_path(rp.parent, target, input_root=ws)
                except ValueError as err:
                    errors.append(_issue("unsafe_tex_io_primitive", f"Typst #include path escape: {err}", rel, lno, target))
                    continue
                if cand.is_file():
                    _walk(cand)
                else:
                    errors.append(_issue("missing_input_or_image", f"Included Typst file missing: {target}", rel, lno, target))

    _walk(entry)

    for fp in to_check:
        rel = fp.resolve().relative_to(ws.resolve()).as_posix()
        raw = io_safe.read_text_safe(fp)
        spans = lexers.scan_typst_spans(raw)
        non_comment = [sp for sp in spans if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK")]

        # Check ALL Typst resource/include/import paths on contiguous comment/raw-masked text
        # (so `#image(` MARKUP and `"path"` STRING spans remain adjacent!)
        masked_typ = "".join(
            sp_t.text if sp_t.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK")
            else "\n" * sp_t.text.count("\n")
            for sp_t in spans
        )
        for m_imp in lexers.TYPST_INCLUDE_IMPORT_RE.finditer(masked_typ):
            t_ref = m_imp.group(1)
            if t_ref.startswith("@"):
                continue
            lno = masked_typ[: m_imp.start()].count("\n") + 1
            try:
                cand = io_safe.resolve_contained_path(fp.parent, t_ref, input_root=ws)
            except ValueError as err:
                errors.append(_issue("unsafe_tex_io_primitive", f"Typst include/import path escape: {err}", rel, lno, t_ref))
                continue
            if not cand.is_file():
                errors.append(_issue("missing_input_or_image", f"Typst include/import target missing: {t_ref}", rel, lno, t_ref))
        for m_fn in lexers.TYPST_RESOURCE_CALL_RE.finditer(masked_typ):
            fn_kind = m_fn.group(1)
            args_s, end_a = lexers.read_typst_balanced(masked_typ, m_fn.end() - 1, "(", ")")
            if end_a == -1:
                continue
            lno = masked_typ[: m_fn.start()].count("\n") + 1
            for res_ref in lexers.extract_typst_resource_arg_strings(args_s):
                if res_ref.startswith("@"):
                    continue
                try:
                    cand = io_safe.resolve_contained_path(fp.parent, res_ref, input_root=ws)
                    if not cand.is_file():
                        cand = io_safe.resolve_contained_path(ws, res_ref, input_root=ws)
                except ValueError as err:
                    errors.append(_issue("unsafe_tex_io_primitive", f"Typst {fn_kind}() path escape: {err}", rel, lno, res_ref))
                    continue
                if not cand.is_file():
                    errors.append(_issue("missing_input_or_image", f"Typst {fn_kind}() target missing: {res_ref}", rel, lno, res_ref))

        for lno, ln in enumerate(raw.splitlines(), 1):
            if "#cummings_raw_math_" in ln:
                warnings.append(_issue("untranslatable_math", "Math placeholder `#cummings_raw_math_...` requires manual Typst conversion.", rel, lno, ln.strip()))

        # Detect collapsed inline sequential lists inside Typst box bodies
        for m_tb in re.finditer(r"#(" + "|".join(sorted(ir.BOX_KINDS)) + r")\b", masked_typ):
            pos_t = m_tb.end()
            while pos_t < len(masked_typ) and masked_typ[pos_t] in (" ", "\t"):
                pos_t += 1
            if pos_t < len(masked_typ) and masked_typ[pos_t] == "(":
                _, pos_next = lexers.read_typst_balanced(masked_typ, pos_t, "(", ")")
                if pos_next == -1:
                    continue
                pos_t = pos_next
                while pos_t < len(masked_typ) and masked_typ[pos_t] in (" ", "\t", "\n"):
                    pos_t += 1
            if pos_t < len(masked_typ) and masked_typ[pos_t] == "[":
                box_body_t, pos_bt_end = lexers.read_typst_balanced(masked_typ, pos_t, "[", "]")
                if pos_bt_end != -1 and not re.search(r"#(?:enum|list)\(|^\s*(?:\+|-|/)\s+", box_body_t, re.MULTILINE):
                    il_typ = lexers.detect_inline_list_segments(box_body_t, fmt="typst")
                    if il_typ is not None:
                        warnings.append(_issue(
                            "collapsed_inline_list",
                            f"Collapsed inline list `{il_typ[2][0][0]} ... {il_typ[2][-1][0]}` inside `#{m_tb.group(1)}`; lift to structured list.",
                            rel, masked_typ[: m_tb.start()].count("\n") + 1, re.sub(r"\s+", " ", box_body_t).strip()[:120],
                        ))

        # Verify balanced (), [], {} on MARKUP spans ONLY (ignores STRING, MATH, COMMENTS, RAW_BLOCK; allows $[0, 1)$ & 5"!)
        stack: list[tuple[str, int]] = []
        pairs = {"(": ")", "[": "]", "{": "}"}
        rev_pairs = {v: k for k, v in pairs.items()}
        line_map_offsets = [0] + [m.end() for m in re.finditer(r"\n", raw)]

        def _lno(pos: int) -> int:
            lo, hi = 0, len(line_map_offsets) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if line_map_offsets[mid] <= pos:
                    lo = mid
                else:
                    hi = mid - 1
            return lo + 1

        for sp in non_comment:
            if sp.kind != "MARKUP":
                continue
            s_t = sp.text
            i = 0
            while i < len(s_t):
                ch = s_t[i]
                if ch == "\\":
                    i += 2
                    continue
                if ch in pairs:
                    stack.append((ch, _lno(sp.start + i)))
                elif ch in rev_pairs:
                    if not stack or stack[-1][0] != rev_pairs[ch]:
                        errors.append(_issue("unbalanced_env_or_delim", f"Unmatched Typst delimiter `{ch}`.", rel, _lno(sp.start + i), ch))
                    else:
                        stack.pop()
                i += 1
        for ch, lno in stack:
            errors.append(_issue("unbalanced_env_or_delim", f"Unclosed Typst delimiter `{ch}`.", rel, lno, ch))

    return errors, warnings


# ===========================================================================
# TeX Log Parser & PyMuPDF Audit
# ===========================================================================
def parse_tex_log(log_path: pathlib.Path) -> dict[str, Any]:
    """Parse TeX `.log`, rejecting UTF-16LE BOMs and unwrapping TeX 79-char line wraps."""
    if not log_path.is_file():
        return {
            "status": "SKIPPED",
            "fatal_utf16le_log": False,
            "errors": [], "warnings": [], "missing_characters": [],
            "overfull_vbox": [], "overfull_hbox": [],
        }

    raw_bytes = log_path.read_bytes()
    if raw_bytes.startswith((b"\xff\xfe", b"\xfe\xff")) or (len(raw_bytes) > 16 and raw_bytes[1:16:2].count(0) >= 4):
        return {
            "status": "FIX_REQUIRED",
            "fatal_utf16le_log": True,
            "errors": [{"code": "utf16le_log", "message": "Log file is UTF-16LE encoded (corrupted PS redirection)."}],
            "warnings": [], "missing_characters": [],
            "overfull_vbox": [], "overfull_hbox": [],
        }

    raw_text = raw_bytes.decode("utf-8", errors="replace").replace("\r\n", "\n")
    # Unwrap exact 79-char TeX log line wraps cleanly (handles 3+ consecutive wrapped lines)
    raw_lines = raw_text.splitlines()
    unwrapped: list[str] = []
    prev_raw_len = 0
    for ln in raw_lines:
        if unwrapped and prev_raw_len == 79 and not ln.startswith(("!", "(", ")", "[", "]", "Package ", "LaTeX ", "Class ", "Overfull ", "Underfull ", "Missing ", "pdfTeX ", "File:")):
            unwrapped[-1] = unwrapped[-1] + ln
        else:
            unwrapped.append(ln)
        prev_raw_len = len(ln)

    errors: list[str] = []
    warnings: list[str] = []
    missing_chars: list[str] = []
    over_vbox: list[str] = []
    over_hbox: list[str] = []

    for ln in unwrapped:
        st = ln.strip()
        if not st:
            continue
        if any(st.startswith(b) for b in _BENIGN_TEX_WARNINGS):
            continue
        if st.startswith("! ") or re.match(r"^.+:\d+:\s+(?:LaTeX|Undefined|Emergency|Runaway|Missing|Extra|Package\s+\S+\s+Error)", st):
            errors.append(st[:240])
        elif st.startswith("Missing character:"):
            missing_chars.append(st[:240])
        elif st.startswith("Overfull \\vbox"):
            over_vbox.append(st[:240])
        elif st.startswith("Overfull \\hbox"):
            m_pt = re.search(r"\(([0-9.]+)pt too wide\)", st)
            pt = float(m_pt.group(1)) if m_pt else 0.0
            if pt > 10.0:
                errors.append(st[:240])
            elif pt >= 2.0:
                over_hbox.append(st[:240])
        elif st.startswith("Underfull \\hbox") and "badness 10000" in st:
            warnings.append("SEVERE_UNDERFULL_HBOX: " + st[:220])
        elif any(st.startswith(p) for p in ("LaTeX Warning:", "Class book Warning:", "Class article Warning:", "pdfTeX warning", "Package cummings")) or re.match(r"^Package\s+\S+\s+Warning:", st):
            warnings.append(st[:240])

    has_blocker = bool(errors or missing_chars or over_vbox)
    return {
        "status": "FIX_REQUIRED" if has_blocker else "OK",
        "fatal_utf16le_log": False,
        "errors": errors[:50],
        "warnings": warnings[:50],
        "missing_characters": missing_chars[:50],
        "overfull_vbox": over_vbox[:50],
        "overfull_hbox": over_hbox[:50],
    }


def _norm_bookmark_title(s: str) -> str:
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    return re.sub(r"\s+", " ", s).strip()


def audit_pdf(pdf_path: pathlib.Path) -> dict[str, Any]:
    """Context-managed PyMuPDF audit verifying fonts, links, bookmarks, and header-rule gap."""
    if not pdf_path.is_file():
        return {
            "status": "FIX_REQUIRED",
            "page_count": 0,
            "type3_fonts": [], "broken_links": [], "bookmark_mismatches": [],
            "header_rule_gap_pt": None,
        }
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
    except ImportError:
        return {
            "status": "SKIPPED_NO_PYMUPDF",
            "page_count": 0,
            "type3_fonts": [], "broken_links": [], "bookmark_mismatches": [],
            "header_rule_gap_pt": None,
        }

    type3_fonts: list[str] = []
    broken_links: list[str] = []
    bm_mismatches: list[str] = []
    bm_mojibake: list[str] = []
    odd_blank_pages: list[int] = []
    gaps: list[float] = []
    has_xmp = False
    xmp_length = 0
    page_labels: list[dict[str, Any]] = []

    with fitz.open(pdf_path) as doc:
        page_count = doc.page_count
        xmp_raw = doc.get_xml_metadata() or ""
        has_xmp = bool(xmp_raw.strip())
        xmp_length = len(xmp_raw)
        try:
            page_labels = list(doc.get_page_labels() or [])
        except Exception:
            page_labels = []
        seen_t3: set[str] = set()
        for pno in range(page_count):
            page = doc[pno]
            if (pno + 1) % 2 == 1 and pno < page_count - 1 and not page.get_text("text").strip() and not page.get_images() and not page.get_drawings():
                odd_blank_pages.append(pno + 1)
            for f in page.get_fonts(full=True):
                ftype = str(f[2]) if len(f) > 2 else ""
                fname = str(f[3]) if len(f) > 3 else str(f[0])
                if "Type3" in ftype and fname not in seen_t3:
                    seen_t3.add(fname)
                    type3_fonts.append(f"p.{pno + 1}:{fname}")

            for lk in page.get_links():
                kind = lk.get("kind")
                if kind == fitz.LINK_GOTO:
                    tgt_p = lk.get("page", -1)
                    if tgt_p is None or tgt_p < 0 or tgt_p >= page_count:
                        broken_links.append(f"p.{pno + 1}:invalid_goto={tgt_p}")

            # Header rule baseline gap measurement (horizontal rules in header band y0 in [40, 115])
            words = page.get_text("words")
            if words:
                for d in page.get_drawings():
                    rect = d.get("rect")
                    if rect is None:
                        continue
                    if 40.0 <= rect.y0 <= 115.0 and abs(rect.y1 - rect.y0) <= 1.2 and (rect.x1 - rect.x0) >= 180.0:
                        above = [w[3] for w in words if w[1] >= 15.0 and w[3] <= rect.y0 + 1.5 and (rect.y0 - w[3]) <= 18.0]
                        if above:
                            baseline_y = max(above) - 2.0  # approx baseline above descender
                            gap = round(rect.y0 - baseline_y, 3)
                            if 1.0 <= gap <= 15.0:
                                gaps.append(gap)

        # Bookmark target page text sanity (apostrophe-normalized) + mojibake detection
        for lvl, title, p1, dest in doc.get_toc(simple=False):
            if _BOOKMARK_MOJIBAKE_RE.search(title or ""):
                bm_mojibake.append(f"p.{p1}:{title}")
            if p1 is None or p1 < 1 or p1 > page_count:
                bm_mismatches.append(f"oob:{title}->p.{p1}")
                continue
            pg_txt = _norm_bookmark_title(doc[p1 - 1].get_text("text"))
            clean_t = _norm_bookmark_title(re.sub(r"^(?:Chapter\s+\d+\s*|Appendix:?\s*|\d+(?:\.\d+)*\s*)", "", title))
            toks = [w for w in re.findall(r"[A-Za-z0-9']{3,}", clean_t) if w.lower() not in ("the", "and", "for")]
            if toks and pg_txt and not any(t.lower() in pg_txt.lower() for t in toks[:3]):
                # Fallback check allowing full title match
                if clean_t.lower() not in pg_txt.lower():
                    bm_mismatches.append(f"p.{p1}:{title}")

    median_gap = round(statistics.median(gaps), 3) if gaps else None
    gap_bad = (median_gap is not None) and not (4.26 - 0.75 <= median_gap <= 4.26 + 0.75)
    has_blocker = bool(type3_fonts or broken_links or bm_mismatches or bm_mojibake or gap_bad)
    return {
        "status": "FIX_REQUIRED" if has_blocker else "OK",
        "page_count": page_count,
        "type3_fonts": type3_fonts[:30],
        "broken_links": broken_links[:30],
        "bookmark_mismatches": bm_mismatches[:30],
        "bookmark_mojibake": bm_mojibake[:30],
        "odd_blank_pages": odd_blank_pages[:30],
        "header_rule_gap_pt": median_gap,
        "has_xmp": has_xmp,
        "xmp_length": xmp_length,
        "page_labels": page_labels,
    }


def lint_workspace(
    workspace: pathlib.Path,
    *,
    files: list[pathlib.Path] | None = None,
    log_path: pathlib.Path | None = None,
    pdf_path: pathlib.Path | None = None,
    unicode_ok: bool = False,
    strict_warnings: bool = True,
    require_pdf_audit: bool = False,
    text_overrides: dict[pathlib.Path, str] | None = None,
) -> dict[str, Any]:
    """Run unified lint (LaTeX or Typst), optional TeX log scan, and optional PDF audit."""
    ws = workspace.resolve()
    if not ws.is_dir():
        raise FileNotFoundError(f"Workspace directory not found: {workspace}")
    has_tex = (ws / "main.tex").is_file() or bool(files and any(f.suffix == ".tex" for f in files))
    has_typ = (ws / "main.typ").is_file() or bool(files and any(f.suffix == ".typ" for f in files))

    if has_typ and not has_tex:
        target = "typst"
        errors, warnings = lint_typst_workspace(ws)
    else:
        target = "tex"
        tex_files, walk_errs = _discover_tex_project_files(ws, explicit_files=files)
        if not tex_files and not walk_errs:
            raise FileNotFoundError(f"No `.tex` or `.typ` source files found in workspace: {workspace}")
        errors = list(walk_errs)
        warnings = []
        style_files = _discover_local_sty_files(ws) + tex_files
        env_info = _collect_defined_tex_env_info(style_files)
        defined_envs = env_info["defined_envs"]
        graphics_paths = _extract_graphics_paths(ws / "main.tex", ws)
        for tf in tex_files:
            ov = text_overrides.get(tf.resolve()) if text_overrides else None
            e, w = lint_tex_file(
                tf, ws,
                defined_envs=defined_envs,
                graphics_paths=graphics_paths,
                unicode_ok=unicode_ok,
                text_override=ov,
                box_kind_map=env_info["box_kind_map"],
                extra_proof_envs=env_info["proof_envs"],
            )
            errors.extend(e)
            warnings.extend(w)

    eff_log = log_path or ((ws / "main.log") if (ws / "main.log").is_file() else None)
    log_res = parse_tex_log(eff_log) if (target == "tex" and eff_log) else {
        "status": "SKIPPED", "fatal_utf16le_log": False,
        "errors": [], "warnings": [], "missing_characters": [], "overfull_vbox": [], "overfull_hbox": [],
    }
    if log_res.get("fatal_utf16le_log"):
        errors.append(_issue("utf16le_log", "UTF-16LE TeX log rejected.", eff_log.name if eff_log else "main.log", 1))
    for le in log_res.get("errors", []):
        errors.append(_issue("tex_error", le, "main.log", 1, le))
    for mc in log_res.get("missing_characters", []):
        errors.append(_issue("missing_character", mc, "main.log", 1, mc))
    for ov in log_res.get("overfull_vbox", []):
        errors.append(_issue("overfull_vbox", ov, "main.log", 1, ov))
    for lw in log_res.get("warnings", []):
        if str(lw).startswith("SEVERE_UNDERFULL_HBOX: "):
            warnings.append(_issue("severe_underfull_hbox", lw[len("SEVERE_UNDERFULL_HBOX: "):], "main.log", 1, lw))
        else:
            warnings.append(_issue("tex_warning", lw, "main.log", 1, lw))
    for oh in log_res.get("overfull_hbox", []):
        warnings.append(_issue("overfull_hbox_minor", oh, "main.log", 1, oh))

    eff_pdf = pdf_path or ((ws / "main.pdf") if (ws / "main.pdf").is_file() else None)
    pdf_res = audit_pdf(eff_pdf) if eff_pdf else {
        "status": "SKIPPED", "page_count": 0, "type3_fonts": [], "broken_links": [],
        "bookmark_mismatches": [], "odd_blank_pages": [], "header_rule_gap_pt": None,
    }
    for obp in pdf_res.get("odd_blank_pages", []):
        warnings.append(_issue("odd_blank_pages", f"Unexpected blank odd page p.{obp}.", "main.pdf", 1))
    if require_pdf_audit and pdf_res["status"] == "SKIPPED_NO_PYMUPDF":
        errors.append(_issue("missing_pymupdf", "PyMuPDF (`fitz`) required by --require-pdf-audit.", "main.pdf", 1))
    if pdf_res.get("type3_fonts"):
        errors.append(_issue("type3_font", f"Bitmap Type 3 font embedded: {pdf_res['type3_fonts'][0]}", "main.pdf", 1))
    if pdf_res.get("broken_links"):
        errors.append(_issue("broken_link", f"Broken internal PDF link: {pdf_res['broken_links'][0]}", "main.pdf", 1))
    if pdf_res.get("bookmark_mismatches"):
        errors.append(_issue("bookmark_mismatch", f"Bookmark mismatch: {pdf_res['bookmark_mismatches'][0]}", "main.pdf", 1))
    if pdf_res.get("bookmark_mojibake"):
        errors.append(_issue("bookmark_mojibake", f"Bookmark mojibake: {pdf_res['bookmark_mojibake'][0]}", "main.pdf", 1))
    gap = pdf_res.get("header_rule_gap_pt")
    if gap is not None and not (4.26 - 0.75 <= gap <= 4.26 + 0.75):
        errors.append(_issue("header_rule_gap_out_of_range", f"Median header gap {gap}pt outside 4.26±0.75pt.", "main.pdf", 1))

    has_blocker = bool(errors) or (strict_warnings and bool(warnings))
    return {
        "target": target,
        "lint": {
            "status": "FIX_REQUIRED" if has_blocker else "OK",
            "error_count": len(errors),
            "warning_count": len(warnings),
            "errors": errors,
            "warnings": warnings,
        },
        "tex_log": log_res,
        "pdf_audit": pdf_res,
    }


# ===========================================================================
# Polish Pipeline (Existing Cummings LaTeX Workspace)
# ===========================================================================
def _strip_single_letter_mathrm_math(expr: str) -> tuple[str, int]:
    """Replace spurious single-letter `\\mathrm{v}` without fusing prior `\\cmd` tokens."""
    count = 0

    def _repl(m: re.Match[str]) -> str:
        nonlocal count
        letter = m.group(1)
        if letter in ALLOWED_SINGLE_MATHRM:
            return m.group(0)
        count += 1
        start = m.start()
        before = expr[:start]
        # Avoid `\langle\mathrm{v}` -> `\langlev` token fusion!
        if re.search(r"\\[A-Za-z@]+$", before):
            return " " + letter
        return letter

    out = re.sub(r"\\mathrm\{([A-Za-z])\}", _repl, expr)
    return out, count


def polish_tex_text(
    text: str,
    *,
    upgrade_styles: bool = False,
    tighten_stretch: bool = False,
    file_rel: str = "main.tex",
    box_kind_map: dict[str, str] | None = None,
    extra_proof_envs: set[str] | None = None,
) -> tuple[str, dict[str, int], list[ir.ReviewItem]]:
    """Run span-isolated deterministic OCR repairs on existing Cummings LaTeX source."""
    stats: collections.Counter[str] = collections.Counter()
    reviews: list[ir.ReviewItem] = []

    # Step 1: Span-aware Unicode & soft-hyphen cleanup
    cleaned, pre_stats = lexers.preclean_latex(text, unicode_ok=False)
    for k, v in pre_stats.items():
        stats[k] += v

    # Step 2: Process MATH vs PROSE spans cleanly without touching VERBATIM or COMMENT
    spans = lexers.scan_tex_spans(cleaned)
    rebuilt: list[str] = []
    for sp in spans:
        chunk = sp.text
        if sp.kind in ("MATH_INLINE", "MATH_DISPLAY"):
            new_m, cnt = _strip_single_letter_mathrm_math(chunk)
            stats["mathrm_stripped"] += cnt
            rebuilt.append(new_m)
        elif sp.kind == "PROSE":
            # Fix OCR empty/broken paren tags without touching (\textit{see} ...)
            chunk_n = re.sub(r"\(\s*\\textit\{\s*\}\s*\)?", "(*)", chunk)
            chunk_n = re.sub(r"\(\s*\\textbf\{\s*\}\s*\)?", "(**)", chunk_n)
            chunk_n = re.sub(r"\(\s*\}\}\s*\)", "(***)", chunk_n)
            if chunk_n != chunk:
                stats["ocr_tags_repaired"] += 1
            if upgrade_styles:
                chunk_n2 = re.sub(
                    r"(\\(?:caption|cummingsfigcaption)(?:\[[^\]]*\])?\{)(?:Figure|Fig\.?)\s+[0-9A-Za-z.\-]+:\s*",
                    r"\1",
                    chunk_n,
                )
                if chunk_n2 != chunk_n:
                    stats["fig_prefixes_stripped"] += 1
                    chunk_n = chunk_n2
            if tighten_stretch and r"\emergencystretch" in chunk_n:
                chunk_n = re.sub(r"(\\setlength\{\\emergencystretch\}\{)[^}]+(\})", r"\g<1>1.5em\2", chunk_n)
                chunk_n = re.sub(r"(\\emergencystretch\s*=\s*)[^\s%]+", r"\g<1>1.5em", chunk_n)
            rebuilt.append(chunk_n)
        else:
            rebuilt.append(chunk)

    joined = "".join(rebuilt)

    # Step 3: Strip trailing duplicate standalone \square before \end{cummingsproof} / \end{solution}
    lines = joined.splitlines()
    for idx in range(1, len(lines)):
        if re.search(r"\\end\{(?:cummingsproof|solution)\}", lines[idx]):
            prev = lines[idx - 1]
            new_prev = re.sub(r"\s*(?:\$\s*\\(?:square|blacksquare|qed)\s*\$|\\(?:square|blacksquare|qed)\b|Q\.E\.D\.?)\s*$", "", prev)
            if new_prev != prev:
                lines[idx - 1] = new_prev
                stats["duplicate_qed_removed"] += 1
    out = "\n".join(lines) + ("\n" if joined.endswith("\n") else "")

    # Step 4: Box-level spacing/continuation repairs, inline-list lifting, and dense-iff review hints
    spans_post = lexers.scan_tex_spans(out)
    _in_prose_offset = _make_span_checker([(sp.start, sp.end) for sp in spans_post if sp.kind == "PROSE"])
    _line_of_4 = _make_line_lookup(out)

    _bmap = dict(box_kind_map or {})
    _all_box_envs = BOX_ENVS | set(_bmap.keys())
    _all_proof_envs = PROOF_ENVS | set(extra_proof_envs or set())
    _box_pat = re.compile(r"\\begin\{(" + "|".join(sorted(_all_box_envs, key=len, reverse=True)) + r")\}")
    _math_cont_re = re.compile(
        r"(\\\]|\$\$|\\end\{(?:equation\*?|align\*?|gather\*?|multline\*?)\})([ \t]*\n(?:[ \t]*\n)+)([ \t]*(?:[a-z]|[,;]))"
    )
    edits_rev: list[tuple[int, int, str]] = []
    for mb in _box_pat.finditer(out):
        if not _in_prose_offset(mb.start()):
            continue
        benv = mb.group(1)
        pos_after = mb.end()
        while pos_after < len(out) and out[pos_after] in (" ", "\t"):
            pos_after += 1
        if pos_after < len(out) and out[pos_after] == "[":
            opt_end = lexers.find_matching_delim(out, pos_after, "[", "]")
            if opt_end != -1:
                pos_after = opt_end + 1
        end_tag = f"\\end{{{benv}}}"
        end_pos = out.find(end_tag, pos_after)
        if end_pos == -1 or not _in_prose_offset(end_pos):
            continue
        body_orig = out[pos_after:end_pos]
        body_new = body_orig

        # Strip blank lines immediately after \begin{box}[...] (preserving leading \label/\index/%)
        body_open_fixed, did_open_strip = _strip_leading_box_blanks(body_new)
        if did_open_strip:
            stats["blank_box_open_stripped"] += 1
            body_new = body_open_fixed

        # Strip blank lines between display math close and lowercase/comma continuation
        body_cont_fixed, c_cnt = _math_cont_re.subn(r"\1\n\3", body_new)
        if c_cnt > 0:
            stats["continuation_blanks_stripped"] += c_cnt
            body_new = body_cont_fixed

        # Lift collapsed inline sequential list if no list/display-math/table inside body
        has_list_or_display = bool(re.search(
            r"\\begin\{(?:itemize|enumerate|description|numlist|romanlist|subexlist|equation\*?|align\*?|gather\*?|multline\*?|tabular|tabularx|cummingstable)\}|\\\[|\$\$",
            body_new,
        ))
        if not has_list_or_display:
            lifted = lexers.detect_inline_list_segments(body_new, fmt="latex")
            if lifted is not None:
                lead_in, lkind, litems = lifted
                list_env = "description" if lkind == "description" else ("romanlist" if lkind == "romanlist" else "enumerate")
                list_opt = r"[label={(\arabic*)}]" if lkind == "parennum" else ""
                built_lns: list[str] = []
                if lead_in:
                    built_lns.append(lead_in)
                built_lns.append(f"\\begin{{{list_env}}}{list_opt}")
                for lbl, ibody in litems:
                    if list_env == "description":
                        built_lns.append(f"  \\item[{lbl}] {ibody}")
                    else:
                        built_lns.append(f"  \\item {ibody}")
                built_lns.append(f"\\end{{{list_env}}}")
                body_new = "\n" + "\n".join(built_lns) + "\n"
                stats["inline_lists_lifted"] += 1

        b_kind = _bmap.get(benv, benv)
        iff_hit = lexers.detect_dense_iff_box(b_kind, body_new, fmt="latex")
        if iff_hit is not None:
            box_lno = _line_of_4(mb.start())
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="dense_iff_statement",
                severity="info",
                message=(
                    f"{b_kind.title()} box {iff_hit['reason']}; structure equivalent conditions cleanly as "
                    "numbered statements (1) and (2) with (1) <=> (2)."
                ),
                action=(
                    "Hoist shared hypotheses and bound variables above \\begin{enumerate}[label={(\\arabic*)}], "
                    "state (1) and (2) explicitly with $(1) \\iff (2)$, and pair with "
                    "\\proofstep{$(1) \\Rightarrow (2)$.} and \\proofstep{$(2) \\Rightarrow (1)$.} in the proof."
                ),
                file=file_rel,
                line=box_lno,
                snippet=iff_hit["snippet"],
            ))

        if body_new != body_orig:
            edits_rev.append((pos_after, end_pos, body_new))

    if edits_rev:
        parts_out: list[str] = []
        cursor = 0
        for s_idx, e_idx, repl_s in edits_rev:
            if s_idx < cursor:
                continue
            parts_out.append(out[cursor:s_idx])
            parts_out.append(repl_s)
            cursor = e_idx
        parts_out.append(out[cursor:])
        out = "".join(parts_out)

    # Step 5: Strip blank lines after proof opening, merge OCR split math calls, normalize mixed axiom refs,
    # and surface pedagogical readability items (unhighlighted_definiendum, unstructured_multipart_proof, adjacent_formulas).
    def _apply_offset_edits(src: str, Ed: list[tuple[int, int, str]]) -> str:
        if not Ed:
            return src
        Ed_sorted = sorted(Ed, key=lambda x: x[0])
        buf: list[str] = []
        cur = 0
        for s_i, e_i, rep in Ed_sorted:
            if s_i < cur:
                continue
            buf.append(src[cur:s_i])
            buf.append(rep)
            cur = e_i
        buf.append(src[cur:])
        return "".join(buf)

    # 5a. Blank lines after \begin{proof_env}[...] (preserving leading \label/\index/%)
    spans_5a = lexers.scan_tex_spans(out)
    _in_prose_5a = _make_span_checker([(sp.start, sp.end) for sp in spans_5a if sp.kind == "PROSE"])
    _prf_pat = re.compile(r"\\begin\{(" + "|".join(sorted(_all_proof_envs, key=len, reverse=True)) + r")\}")
    prf_open_edits: list[tuple[int, int, str]] = []
    for mp in _prf_pat.finditer(out):
        if not _in_prose_5a(mp.start()):
            continue
        p_after = mp.end()
        while p_after < len(out) and out[p_after] in (" ", "\t"):
            p_after += 1
        if p_after < len(out) and out[p_after] == "[":
            p_opt_end = lexers.find_matching_delim(out, p_after, "[", "]")
            if p_opt_end != -1:
                p_after = p_opt_end + 1
        p_end = out.find(f"\\end{{{mp.group(1)}}}", p_after)
        if p_end == -1:
            continue
        p_body_orig = out[p_after:p_end]
        p_body_fixed, did_prf_open = _strip_leading_box_blanks(p_body_orig)
        if did_prf_open:
            prf_open_edits.append((p_after, p_end, p_body_fixed))
            stats["blank_proof_open_stripped"] += 1
    out = _apply_offset_edits(out, prf_open_edits)

    # 5b. Merge OCR split math calls `$B$ $(a; \delta_1)$`, `B\ (a;`, and flat `d\left(a, a_n\right)`
    call_edits: list[tuple[int, int, str]] = []
    for sp_c in lexers.detect_ocr_split_math_calls(out):
        if sp_c["kind"] == "adjacent_math_call":
            delim = sp_c.get("delim", "$")
            end_tok = r"\)" if delim == r"\(" else "$"
            repl = f"{delim}{sp_c['letter']}{sp_c['args']}{end_tok}"
            call_edits.append((sp_c["start"], sp_c["end"], repl))
            stats["ocr_split_math_merged"] += 1
        elif sp_c["kind"] == "tex_space_before_paren":
            call_edits.append((sp_c["start"], sp_c["end"], f"{sp_c['letter']}("))
            stats["ocr_split_math_merged"] += 1
        elif sp_c["kind"] == "flat_left_right_call":
            call_edits.append((sp_c["start"], sp_c["end"], f"{sp_c['letter']}({sp_c['inner']})"))
            stats["ocr_split_math_merged"] += 1
    out = _apply_offset_edits(out, call_edits)

    # 5c. Normalize mixed math-wrapped axiom markers ($N1$, $N_1$ -> N1) when prefix mixes math + plain
    ax_edits: list[tuple[int, int, str]] = []
    for _, items in lexers.detect_mixed_axiom_refs(out).items():
        for h in items:
            if h["form"] == "math":
                ax_edits.append((h["start"], h["end"], h["normalized"]))
                stats["axiom_refs_normalized"] += 1
    out = _apply_offset_edits(out, ax_edits)

    # 5d. Pedagogical readability review items (definition boxes, proof envs, running prose, and Knuth adjacent formulas)
    spans_5d = lexers.scan_tex_spans(out)
    _in_prose_5d = _make_span_checker([(sp.start, sp.end) for sp in spans_5d if sp.kind == "PROSE"])
    _line_of_5d = _make_line_lookup(out)

    box_iff_ranges: list[tuple[int, int, bool]] = []
    for mb in _box_pat.finditer(out):
        if not _in_prose_5d(mb.start()):
            continue
        benv = mb.group(1)
        p_a = mb.end()
        while p_a < len(out) and out[p_a] in (" ", "\t"):
            p_a += 1
        if p_a < len(out) and out[p_a] == "[":
            p_oe = lexers.find_matching_delim(out, p_a, "[", "]")
            if p_oe != -1:
                p_a = p_oe + 1
        e_p = out.find(f"\\end{{{benv}}}", p_a)
        if e_p == -1 or not _in_prose_5d(e_p):
            continue
        b_slice = out[p_a:e_p]
        b_lno = _line_of_5d(mb.start())
        b_kind = _bmap.get(benv, benv)
        has_iff_kw = b_kind.lower() in lexers._IFF_ELIGIBLE_KINDS and bool(lexers._IFF_TRIGGER_RE.search(b_slice))
        box_iff_ranges.append((mb.start(), e_p + len(f"\\end{{{benv}}}"), has_iff_kw))
        sdef_hit = lexers.detect_splittable_definition_condition(b_kind, b_slice, fmt="latex")
        if sdef_hit is not None:
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="splittable_definition_condition",
                severity="info",
                message=f"Definition box {sdef_hit['reason']}.",
                action="Evaluate splitting definiendum and condition with \\cummingsconnective{if}.",
                file=file_rel,
                line=b_lno,
                snippet=sdef_hit["snippet"],
            ))
        def_hit = lexers.detect_unhighlighted_definiendum(b_kind, b_slice, fmt="latex")
        if def_hit is not None:
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="unhighlighted_definiendum",
                severity="info",
                message=f"Definition box {def_hit['reason']}.",
                action="Highlight the defined term cleanly with \\emph{...} or \\textbf{...}.",
                file=file_rel,
                line=b_lno,
                snippet=def_hit["snippet"],
            ))
        for adj in lexers.detect_adjacent_formulas(b_slice, fmt="latex"):
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="adjacent_formulas",
                severity="info",
                message="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                action="Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                file=file_rel,
                line=b_lno + max(0, adj["line"] - 1),
                snippet=adj["snippet"],
            ))

    box_ptr = 0
    for mp in _prf_pat.finditer(out):
        if not _in_prose_5d(mp.start()):
            continue
        penv = mp.group(1)
        p_a = mp.end()
        while p_a < len(out) and out[p_a] in (" ", "\t"):
            p_a += 1
        if p_a < len(out) and out[p_a] == "[":
            p_oe = lexers.find_matching_delim(out, p_a, "[", "]")
            if p_oe != -1:
                p_a = p_oe + 1
        e_p = out.find(f"\\end{{{penv}}}", p_a)
        if e_p == -1 or not _in_prose_5d(e_p):
            continue
        p_slice = out[p_a:e_p]
        p_lno = _line_of_5d(mp.start())
        while box_ptr < len(box_iff_ranges) and box_iff_ranges[box_ptr][1] <= mp.start():
            box_ptr += 1
        prev_has_iff = False
        if box_ptr > 0:
            _, prev_be, prev_b_iff = box_iff_ranges[box_ptr - 1]
            if prev_b_iff:
                between = out[prev_be : mp.start()]
                if len(re.findall(r"[A-Za-z]+", re.sub(r"\\[A-Za-z@]+", " ", between))) <= 8:
                    prev_has_iff = True
        prf_hit = lexers.detect_unstructured_multipart_proof(p_slice, fmt="latex", prev_box_has_iff=prev_has_iff)
        if prf_hit is not None:
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="unstructured_multipart_proof",
                severity="info",
                message=f"Proof {prf_hit['reason']}.",
                action="Signpost each part linearly using \\begin{description} (\\item[N1.] ...) or \\proofstep{$(1) \\Rightarrow (2)$.} / \\proofstep{Case 1.} preserving author wording.",
                file=file_rel,
                line=p_lno,
                snippet=prf_hit["snippet"],
            ))
        for adj in lexers.detect_adjacent_formulas(p_slice, fmt="latex"):
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="adjacent_formulas",
                severity="info",
                message="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                action="Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                file=file_rel,
                line=p_lno + max(0, adj["line"] - 1),
                snippet=adj["snippet"],
            ))

    for p_start, p_txt in _iter_tex_running_prose_paragraphs(out):
        p_lno = _line_of_5d(p_start)
        for pdef in lexers.detect_inline_prose_definiendum(p_txt, fmt="latex"):
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="unhighlighted_prose_definiendum",
                severity="info",
                message=f"Paragraph {pdef['reason']}.",
                action="Highlight the defined concept cleanly with \\emph{...} or \\textbf{...}.",
                file=file_rel,
                line=p_lno + max(0, pdef["line"] - 1),
                snippet=pdef["snippet"],
            ))
        for adj in lexers.detect_adjacent_formulas(p_txt, fmt="latex"):
            reviews.append(ir.ReviewItem(
                category="pedagogical_structure",
                code="adjacent_formulas",
                severity="info",
                message="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                action="Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                file=file_rel,
                line=p_lno + max(0, adj["line"] - 1),
                snippet=adj["snippet"],
            ))

    return out, dict(stats), reviews


def polish_workspace(
    workspace: pathlib.Path,
    *,
    apply: bool = False,
    upgrade_styles: bool = False,
    tighten_stretch: bool = False,
    unicode_ok: bool = False,
    report_path: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Audit & optionally repair existing Cummings LaTeX workspace (fails closed on Typst)."""
    ws = workspace.resolve()
    if (ws / "main.typ").is_file() and not (ws / "main.tex").is_file():
        raise ValueError("`polish` applies strictly to Cummings LaTeX workspaces (Typst workspace rejected).")
    if not ws.is_dir():
        raise FileNotFoundError(f"Workspace not found: {workspace}")

    tex_files, walk_errs = _discover_tex_project_files(ws)
    if not tex_files:
        tex_files = sorted(ws.rglob("*.tex"))
    env_info = _collect_defined_tex_env_info(_discover_local_sty_files(ws) + tex_files)

    src_texts: list[str] = []
    new_texts: list[str] = []
    rewrites: list[tuple[pathlib.Path, str]] = []
    total_stats: collections.Counter[str] = collections.Counter()
    reviews: list[ir.ReviewItem] = []

    for e in walk_errs:
        reviews.append(ir.ReviewItem(
            category="lint_error", code=e["code"], message=e["message"],
            action="Resolve missing or unsafe include path.", file=e["file"], line=e["line"], snippet=e["snippet"],
        ))

    for tf in tex_files:
        orig = io_safe.read_text_safe(tf)
        src_texts.append(orig)
        polished, st, r_items = polish_tex_text(
            orig,
            upgrade_styles=upgrade_styles,
            tighten_stretch=tighten_stretch,
            file_rel=tf.resolve().relative_to(ws.resolve()).as_posix(),
            box_kind_map=env_info["box_kind_map"],
            extra_proof_envs=env_info["proof_envs"],
        )
        new_texts.append(polished)
        reviews.extend(r_items)
        for k, v in st.items():
            total_stats[k] += v
        if polished != orig:
            rewrites.append((tf, polished))

    # Strict >= 98% prose retention guard before touching disk
    ret = ir.compute_word_retention(
        src_texts, new_texts, source_fmt="latex", target_fmt="latex",
        fail_threshold=0.98, warn_threshold=0.99,
    )
    aborted_by_guard = False
    did_apply = False
    if ret["status"] == "FIX_REQUIRED":
        aborted_by_guard = apply
        reviews.append(ir.ReviewItem(
            category="word_retention_drop", code="polish_retention_guard",
            message=f"Polish aborted: prose retention {ret['ratio']:.1%} < 98% threshold.",
            action="Inspect OCR cleanup regexes for accidental prose deletion.", file="main.tex", line=1,
        ))
    elif apply:
        did_apply = True
        for tf, txt in rewrites:
            io_safe.atomic_write_text(tf, txt)
        if upgrade_styles:
            styles_dir = io_safe.find_assets_dir() / "styles"
            for fname in ("cummings-theme-base.sty", "cummings-layout.sty", "cummings-boxes.sty", "cummings-style.sty", "cummings.ist"):
                src = styles_dir / fname
                if src.is_file():
                    shutil.copy2(src, ws / fname)

    # Lint target post-transform using in-memory overrides on dry-run so disk stays untouched
    overrides = {p.resolve(): txt for p, txt in rewrites} if (not did_apply and not aborted_by_guard and rewrites) else None
    lint_res = lint_workspace(ws, unicode_ok=unicode_ok, strict_warnings=False, text_overrides=overrides)

    for err in lint_res["lint"]["errors"]:
        reviews.append(ir.ReviewItem(
            category="lint_error", code=err["code"], message=err["message"],
            action="Fix blocking TeX error manually.", file=err["file"], line=err["line"], snippet=err["snippet"],
        ))
    for wrn in lint_res["lint"]["warnings"]:
        reviews.append(ir.ReviewItem(
            category="lint_warning", code=wrn["code"], message=wrn["message"],
            action="Review TeX warning.", file=wrn["file"], line=wrn["line"], snippet=wrn["snippet"],
        ))

    queue = ir.build_review_queue(reviews, mode="polish", word_retention=ret)

    # Zero disk writes in default --dry-run mode or when retention guard aborts!
    if did_apply:
        db_dir = ws / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        io_safe.atomic_write_json(db_dir / "review_queue.json", queue)
        cat_res = scan_pedagogical_catalog(ws, write_db=True)
    else:
        cat_res = None
    if report_path:
        io_safe.atomic_write_json(report_path, {"stats": dict(total_stats), "files_changed": [p.resolve().relative_to(ws.resolve()).as_posix() for p, _ in rewrites], "review_queue": queue})

    res_pol: dict[str, Any] = {
        "applied": did_apply,
        "aborted_by_retention_guard": aborted_by_guard,
        "files_modified": [p.resolve().relative_to(ws.resolve()).as_posix() for p, _ in rewrites],
        "stats": dict(total_stats),
        "review_queue": queue,
    }
    if cat_res is not None:
        res_pol["pedagogical_catalog_summary"] = cat_res["summary"]
    return res_pol


# ===========================================================================
# Subject Index Remapper & Named Results Builder (Ported cleanly from v1.0)
# ===========================================================================
def detect_main_start_page(pdf_path: pathlib.Path, fallback: int = 1) -> int:
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
    except ImportError:
        return fallback
    if not pdf_path.is_file():
        return fallback
    with fitz.open(pdf_path) as doc:
        for _, title, page_1, _ in doc.get_toc(simple=False):
            if re.match(r"^(?:Chapter\s+1\b|1\b)", title.strip(), re.IGNORECASE):
                return int(page_1)
        # Fallback: first Arabic '1' page label
        for idx in range(doc.page_count):
            if str(doc[idx].get_label()).strip() == "1":
                return idx + 1
    return fallback


def remap_subject_index_text(
    index_tex: str,
    pdf_path: pathlib.Path,
    *,
    main_start_page: int | None = None,
) -> tuple[str, dict[str, Any]]:
    """Remap raw PDF/hyperlink page numbers inside static `theindex` entries cleanly."""
    start_p = main_start_page if main_start_page is not None else detect_main_start_page(pdf_path, fallback=1)
    offset = start_p - 1

    resolved_targets = None
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        if pdf_path.is_file():
            with fitz.open(pdf_path) as doc:
                resolved_targets = set(doc.resolve_names().keys()) if hasattr(doc, "resolve_names") else None
    except Exception:
        resolved_targets = None

    remapped_count = 0
    invalid_targets = 0
    page_nums_seen: list[int] = []
    backward_jumps = 0

    def _remap_hl_pair(dest: str, disp: str) -> str:
        nonlocal remapped_count, invalid_targets
        if resolved_targets is not None and dest not in resolved_targets:
            invalid_targets += 1
        m_p = re.search(r"(\d+)$", dest)
        if m_p:
            new_n = max(1, int(m_p.group(1)) - offset)
            remapped_count += 1
            page_nums_seen.append(new_n)
            new_dest = re.sub(r"(\d+)$", str(new_n), dest)
            new_disp = re.sub(r"\d+", str(new_n), disp, count=1) if re.search(r"\d+", disp) else str(new_n)
            return f"\\hyperlink{{{new_dest}}}{{{new_disp}}}"
        m_d = re.search(r"\d+", disp)
        if m_d:
            new_n = max(1, int(m_d.group(0)) - offset)
            remapped_count += 1
            page_nums_seen.append(new_n)
            new_disp = re.sub(r"\d+", str(new_n), disp, count=1)
            return f"\\hyperlink{{{dest}}}{{{new_disp}}}"
        return f"\\hyperlink{{{dest}}}{{{disp}}}"

    out_lines: list[str] = []
    for ln in index_tex.splitlines():
        page_nums_seen.clear()
        pos = 0
        rebuilt: list[str] = []
        while pos < len(ln):
            hl_idx = ln.find(r"\hyperlink", pos)
            if hl_idx == -1:
                rebuilt.append(ln[pos:])
                break
            rebuilt.append(ln[pos:hl_idx])
            cur = hl_idx + len(r"\hyperlink")
            while cur < len(ln) and ln[cur].isspace():
                cur += 1
            if cur < len(ln) and ln[cur] == "{":
                dest, cur2 = lexers.read_balanced(ln, cur, "{", "}")
                while cur2 != -1 and cur2 < len(ln) and ln[cur2].isspace():
                    cur2 += 1
                if cur2 != -1 and cur2 < len(ln) and ln[cur2] == "{":
                    disp, cur3 = lexers.read_balanced(ln, cur2, "{", "}")
                    if cur3 != -1:
                        rebuilt.append(_remap_hl_pair(dest, disp))
                        pos = cur3
                        continue
            rebuilt.append(r"\hyperlink")
            pos = hl_idx + len(r"\hyperlink")
        new_ln = "".join(rebuilt)
        if len(page_nums_seen) > 1:
            for a, b in zip(page_nums_seen, page_nums_seen[1:]):
                if b < a:
                    backward_jumps += 1
        out_lines.append(new_ln)

    if backward_jumps > 0:
        raise ValueError(f"Index monotonicity violated ({backward_jumps} backward jumps).")
    out = "\n".join(out_lines) + ("\n" if index_tex.endswith("\n") else "")
    return out, {
        "main_start_page": start_p,
        "offset_applied": offset,
        "remapped_links": remapped_count,
        "invalid_targets": invalid_targets,
        "backward_jumps": backward_jumps,
    }


def inject_named_labels_in_text(
    text: str,
    *,
    apply_labels: bool = True,
    extra_box_envs: set[str] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """Scan named Cummings boxes using `read_balanced` and optionally inject missing `\\label{...}`."""
    cand_envs = (BOX_ENVS | set(extra_box_envs or set())) - {"remark", "notebox"}
    box_pat = re.compile(r"\\begin\{(" + "|".join(sorted(cand_envs, key=len, reverse=True)) + r")\}")
    out_parts: list[str] = []
    found: list[dict[str, str]] = []
    pos = 0
    seen_slugs: set[str] = set()

    for m in box_pat.finditer(text):
        env = m.group(1)
        cur = m.end()
        opt = ""
        if cur < len(text) and text[cur] == "[":
            opt, cur = lexers.read_balanced(text, cur, "[", "]")
            if cur == -1:
                continue
        end_tag = f"\\end{{{env}}}"
        end_pos = text.find(end_tag, cur)
        if end_pos == -1:
            continue
        body = text[cur:end_pos]
        # Extract name/head
        name_m = re.search(r"(?:name|title|head)\s*=\s*\{([^}]+)\}", opt)
        title = name_m.group(1) if name_m else (opt.strip() if "=" not in opt else "")
        if not title:
            continue
        lbl_m = re.search(r"label\s*=\s*\{?([^},\]\s]+)\}?", opt) or re.search(r"\\label\{([^}]+)\}", body)
        if lbl_m:
            lbl = lbl_m.group(1)
        else:
            base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "result"
            lbl = f"{env[:3]}:{base}"
            cnt = 2
            while lbl in seen_slugs:
                lbl = f"{env[:3]}:{base}-{cnt}"
                cnt += 1
        seen_slugs.add(lbl)
        found.append({"env": env, "title": title, "label": lbl})
        if apply_labels and not lbl_m:
            out_parts.append(text[pos:cur])
            out_parts.append(f"\n\\label{{{lbl}}}" + body)
            pos = end_pos

    out_parts.append(text[pos:])
    return ("".join(out_parts) if apply_labels else text), found


def build_named_index(workspace: pathlib.Path, *, apply: bool = False) -> dict[str, Any]:
    ws = workspace.resolve()
    tex_files, _ = _discover_tex_project_files(ws)
    env_info = _collect_defined_tex_env_info(_discover_local_sty_files(ws) + tex_files)
    extra_boxes = {e for e, k in env_info["box_kind_map"].items() if k not in ("remark", "notebox")}
    all_entries: list[dict[str, str]] = []
    modified = 0
    for tf in tex_files:
        orig = io_safe.read_text_safe(tf)
        updated, entries = inject_named_labels_in_text(orig, apply_labels=apply, extra_box_envs=extra_boxes)
        all_entries.extend(entries)
        if apply and updated != orig:
            io_safe.atomic_write_text(tf, updated)
            modified += 1
    if apply and all_entries:
        fm_dir = ws / "frontmatter"
        fm_dir.mkdir(parents=True, exist_ok=True)
        rows = ["\\cummingsunnumchap{Named Results}", "\\begin{cummingstable}", "\\begin{tabular}{lll}", "\\toprule", "\\textbf{Type} & \\textbf{Name} & \\textbf{Ref.} \\\\", "\\midrule"]
        for e in all_entries:
            rows.append(f"{e['env'].title()} & {io_safe.escape_latex_text(e['title'])} & \\ref{{{e['label']}}} \\\\")
        rows.extend(["\\bottomrule", "\\end{tabular}", "\\end{cummingstable}"])
        io_safe.atomic_write_text(fm_dir / "named_results.tex", "\n".join(rows) + "\n")
    return {"entries_found": len(all_entries), "files_modified": modified, "entries": all_entries}


def verify_audit(workspace: pathlib.Path, *, require_pdf_audit: bool = False) -> dict[str, Any]:
    """Verify `db/audit.json` authenticity, status, PDF SHA-256, and workspace input hashes."""
    ws = workspace.resolve()
    audit_p = ws / "db" / "audit.json"
    if not audit_p.is_file():
        return {"status": "BUILD_FAILED", "reason": "missing_audit_json", "details": []}

    try:
        data = json.loads(io_safe.read_text_safe(audit_p))
    except Exception as err:
        return {"status": "BUILD_FAILED", "reason": f"corrupt_audit_json: {err}", "details": []}

    details: list[str] = []
    if data.get("schema_version") != "2.0":
        details.append(f"invalid schema_version: {data.get('schema_version')}")
    if data.get("status") != "OK":
        details.append(f"audit status is `{data.get('status')}`, not `OK`")

    pdf_rel = str(data.get("pdf", "main.pdf"))
    try:
        pdf_p = io_safe.resolve_contained_path(ws, pdf_rel, input_root=ws)
    except ValueError as err:
        return {"status": "FIX_REQUIRED", "reason": f"unsafe_pdf_path: {err}", "details": [str(err)], "pdf": pdf_rel, "pdf_sha256": data.get("pdf_sha256")}
    if not pdf_p.is_file():
        details.append(f"missing compiled PDF: {pdf_rel}")
    else:
        actual_sha = io_safe.sha256_file(pdf_p)
        if actual_sha != data.get("pdf_sha256"):
            details.append("pdf_sha256 mismatch (PDF modified after compile)")

    expected_hashes = data.get("input_hashes", {})
    actual_hashes = io_safe.sha256_workspace_inputs(ws, exclude_files=(pdf_rel,))
    if expected_hashes != actual_hashes:
        changed = sorted(set(expected_hashes.keys()) ^ set(actual_hashes.keys()))
        for k in sorted(set(expected_hashes.keys()) & set(actual_hashes.keys())):
            if expected_hashes[k] != actual_hashes[k]:
                changed.append(k)
        details.append(f"input_hashes drifted on: {', '.join(changed[:10])}")

    if require_pdf_audit:
        pa_status = data.get("pdf_audit", {}).get("status")
        if pa_status != "OK":
            details.append(f"pdf_audit status is `{pa_status}` (required `OK`)")

    vr_p = ws / "db" / "visual_review.json"
    if vr_p.is_file():
        try:
            vr_data = json.loads(io_safe.read_text_safe(vr_p))
            if vr_data.get("schema_version") != "2.0" or vr_data.get("verdict") != "PASS":
                details.append(f"visual_review.json verdict is `{vr_data.get('verdict')}` (required `PASS`)")
        except Exception as err:
            details.append(f"corrupt visual_review.json: {err}")

    return {
        "status": "OK" if not details else "FIX_REQUIRED",
        "reason": "verified" if not details else "; ".join(details),
        "details": details,
        "pdf": pdf_rel,
        "pdf_sha256": data.get("pdf_sha256"),
    }


# ===========================================================================
# Exhaustive 3-Round Pedagogical Catalog (`scan -> merge-proposals -> verify`)
# ===========================================================================
_CATALOG_SKIP_ENVS = {
    "exercises", "exercises*", "thebibliography", "theindex",
    "cummingsfig", "figure", "figure*", "cummingstable", "table", "table*",
    "verbatim", "verbatim*", "lstlisting", "minted", "Verbatim", "titlepage",
}
_CATALOG_STRUCT_LINE_RE = re.compile(
    r"^[ \t]*\\(?:documentclass|usepackage|title|author|date|maketitle|frontmatter|mainmatter|backmatter|"
    r"appendix|tableofcontents|cummings\w+|chapter|section|subsection|subsubsection|paragraph|"
    r"input|include|label|index|bibliographystyle|bibliography|printbibliography|printindex|"
    r"begin\{(?:document|center|flushleft|flushright)\}|end\{(?:document|center|flushleft|flushright)\})[^\n]*$",
    re.MULTILINE,
)
_TYPST_STRUCT_LINE_RE = re.compile(
    r"^[ \t]*(?:#(?:import|show|set|heading|outline|bibliography|cummings_(?:book|title_page|frontmatter|mainmatter|backmatter|results_outline|unnumchap|banner|minibanner|fig|table|exercises))\b|=+\s|<[A-Za-z0-9_.:-]+>\s*$)[^\n]*$",
    re.MULTILINE,
)
_CATALOG_PATTERNS: dict[str, tuple[str, str]] = {
    "collapsed_inline_list": ("high", "lift_to_hanging_list"),
    "dense_iff_statement": ("high", "hoist_quantifiers_and_1_iff_2"),
    "iff_candidate": ("normal", "evaluate_1_iff_2_split"),
    "splittable_definition_condition": ("normal", "cummings_connective_split"),
    "unstructured_multipart_proof": ("high", "shallow_proofstep_or_description"),
    "unhighlighted_definiendum": ("normal", "emphasize_definiendum"),
    "unhighlighted_prose_definiendum": ("normal", "emphasize_definiendum"),
    "adjacent_formulas": ("normal", "knuth_rule_1_bridge"),
    "ocr_split_math_call": ("high", "merge_math_call"),
    "inconsistent_axiom_marker_style": ("high", "unify_upright_axiom_refs"),
    "blank_line_after_box_open": ("high", "strip_opening_blank_line"),
    "blank_line_after_proof_open": ("high", "strip_opening_blank_line"),
    "blank_line_before_continuation": ("high", "strip_continuation_blank_line"),
}


def _mask_tex_comments_preserving_lines(text: str) -> str:
    """Replace COMMENT and VERBATIM spans with spaces while preserving exact newline offsets."""
    parts: list[str] = []
    for sp in lexers.scan_tex_spans(text):
        if sp.kind in ("COMMENT", "VERBATIM"):
            parts.append("".join("\n" if c == "\n" else " " for c in sp.text))
        else:
            parts.append(sp.text)
    return "".join(parts)


def _find_tex_matching_env_end(masked: str, env: str, pos_after_begin: int, end_limit: int | None = None) -> int:
    """Find closing `\\end{env}` start offset accounting for same-name nesting."""
    pat = re.compile(r"\\(begin|end)\{" + re.escape(env) + r"\}")
    depth = 1
    lim = len(masked) if end_limit is None else end_limit
    for m in pat.finditer(masked, pos_after_begin, lim):
        if m.group(1) == "begin":
            depth += 1
        else:
            depth -= 1
            if depth == 0:
                return m.start()
    return -1


def _extract_tex_box_label(benv: str, opt: str) -> str:
    disp = benv.title()
    if not opt:
        return disp
    m_head = re.search(r"head\s*=\s*\{([^}]+)\}", opt)
    if m_head:
        return m_head.group(1).strip()
    m_num = re.search(r"num\s*=\s*(?:\{([^}]+)\}|([^,\]]+))", opt)
    if m_num:
        val = (m_num.group(1) or m_num.group(2) or "").strip()
        if val:
            return f"{disp} {val}"
    m_name = re.search(r"name\s*=\s*\{([^}]+)\}", opt)
    if m_name:
        return f"{disp} ({m_name.group(1).strip()})"
    if "=" not in opt:
        return f"{disp} ({opt.strip()})"
    return disp


def _iter_tex_running_prose_paragraphs(text: str) -> list[tuple[int, str]]:
    """Yield `(char_offset, paragraph_text)` for running prose outside boxes, proofs, preamble, bib, index, and exercises."""
    masked = _mask_tex_comments_preserving_lines(text)
    start_pos = 0
    end_limit = len(text)
    m_doc = re.search(r"\\begin\{document\}", masked)
    if m_doc:
        start_pos = m_doc.end()
    m_end = re.search(r"\\end\{document\}", masked)
    if m_end and m_end.start() >= start_pos:
        end_limit = m_end.start()

    skip_envs = BOX_ENVS | PROOF_ENVS | _CATALOG_SKIP_ENVS
    env_pat = re.compile(r"\\begin\{(" + "|".join(sorted(skip_envs, key=len, reverse=True)) + r")\}")

    excluded_ranges: list[tuple[int, int]] = []
    cur = start_pos
    while cur < end_limit:
        mb = env_pat.search(masked, cur, end_limit)
        if not mb:
            break
        env_n = mb.group(1)
        end_tag_start = _find_tex_matching_env_end(masked, env_n, mb.end(), end_limit)
        if end_tag_start == -1:
            break
        env_full_end = end_tag_start + len(f"\\end{{{env_n}}}")
        excluded_ranges.append((mb.start(), env_full_end))
        cur = env_full_end

    gaps: list[tuple[int, int]] = []
    g_cur = start_pos
    for rs, re_end in excluded_ranges:
        if rs > g_cur:
            gaps.append((g_cur, rs))
        g_cur = max(g_cur, re_end)
    if g_cur < end_limit:
        gaps.append((g_cur, end_limit))

    paragraphs: list[tuple[int, str]] = []
    for gs, ge in gaps:
        gap_m = _CATALOG_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked[gs:ge])
        p_pos = 0
        for m_sep in re.finditer(r"(?:\r?\n[ \t]*\r?\n)+", gap_m):
            c_start, c_end = gs + p_pos, gs + m_sep.start()
            p_pos = m_sep.end()
            _maybe_collect_tex_prose_chunk(text, masked, c_start, c_end, paragraphs)
        if p_pos < len(gap_m):
            _maybe_collect_tex_prose_chunk(text, masked, gs + p_pos, ge, paragraphs)
    return paragraphs


def _maybe_collect_tex_prose_chunk(
    orig: str,
    masked: str,
    c_start: int,
    c_end: int,
    out: list[tuple[int, str]],
) -> None:
    sub_m = _CATALOG_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked[c_start:c_end])
    if not sub_m.strip():
        return
    # Trim blank/masked prefix so offset points cleanly to first real prose line
    m_lead = re.match(r"^[ \t\r\n]*", sub_m)
    trim = m_lead.end() if m_lead else 0
    real_start = c_start + trim
    if real_start >= c_end:
        return
    out.append((real_start, orig[real_start:c_end]))


def _discover_typst_project_files(ws: pathlib.Path) -> list[pathlib.Path]:
    entry = ws / "main.typ"
    if not entry.is_file():
        return sorted(p for p in ws.rglob("*.typ") if "cummings-style" not in p.name)
    visited: set[pathlib.Path] = set()
    ordered: list[pathlib.Path] = []

    def _walk(fp: pathlib.Path) -> None:
        rp = fp.resolve()
        if rp in visited or not rp.is_file():
            return
        visited.add(rp)
        if rp.name != "cummings-style.typ":
            ordered.append(rp)
        raw = io_safe.read_text_safe(rp)
        for ln in raw.splitlines():
            m_inc = re.match(r'^#include\s*"([^"]+)"', ln.strip())
            if m_inc:
                try:
                    cand = io_safe.resolve_contained_path(rp.parent, m_inc.group(1), input_root=ws)
                except ValueError:
                    continue
                if cand.is_file():
                    _walk(cand)

    _walk(entry)
    return ordered


def _make_catalog_slug(rel_path: str, seen_slugs: set[str]) -> str:
    base = re.sub(r"[^A-Za-z0-9]+", "_", rel_path).strip("_") or "file"
    slug = base
    n = 2
    while slug in seen_slugs:
        slug = f"{base}_{n}"
        n += 1
    seen_slugs.add(slug)
    return slug


def scan_pedagogical_catalog(
    workspace: pathlib.Path,
    *,
    write_db: bool = True,
    semantic_only: bool = False,
) -> dict[str, Any]:
    """Exhaustively catalog ALL pedagogical, proof-pagination, formula-spacing, and OCR readability sites."""
    ws = workspace.resolve()
    if not ws.is_dir():
        raise FileNotFoundError(f"Workspace not found: {workspace}")

    has_tex = (ws / "main.tex").is_file() or bool(list(ws.glob("*.tex")))
    has_typ = (ws / "main.typ").is_file()
    target = "typst" if (has_typ and not has_tex) else "tex"

    raw_items: list[dict[str, Any]] = []
    dup_counter: collections.Counter[str] = collections.Counter()

    def _add_item(
        *,
        rel: str,
        line: int,
        end_line: int,
        env: str,
        code: str,
        reason: str,
        snippet: str,
        context_before: str = "",
    ) -> None:
        if semantic_only and code not in SEMANTIC_CATALOG_CODES:
            return
        prio, pat = _CATALOG_PATTERNS.get(code, ("normal", "manual_review"))
        clean_snip = re.sub(r"\s+", " ", snippet).strip()[:280]
        norm_key = clean_snip[:120]
        base_fp = f"{rel}|{env}|{code}|{norm_key}"
        occ = dup_counter[base_fp]
        dup_counter[base_fp] = occ + 1
        fp_src = base_fp if occ == 0 else f"{base_fp}#{occ}"
        fp = hashlib.sha256(fp_src.encode("utf-8")).hexdigest()[:12]
        raw_items.append({
            "id": "",
            "file": rel,
            "line": int(max(1, line)),
            "end_line": int(max(line, end_line)),
            "env": env,
            "code": code,
            "priority": prio,
            "suggested_pattern": pat,
            "context_before": context_before[:140],
            "reason": reason[:320],
            "snippet": clean_snip,
            "fingerprint": fp,
            "status": "pending",
        })

    if target == "tex":
        tex_files, _ = _discover_tex_project_files(ws)
        env_info = _collect_defined_tex_env_info(_discover_local_sty_files(ws) + tex_files)
        box_kind_map: dict[str, str] = env_info["box_kind_map"]
        all_box_envs = BOX_ENVS | set(box_kind_map.keys())
        all_proof_envs = PROOF_ENVS | env_info["proof_envs"]
        all_skip_envs = _CATALOG_SKIP_ENVS | env_info["skip_envs"]
        all_top_envs = all_box_envs | all_proof_envs | all_skip_envs
        top_env_pat = re.compile(r"\\begin\{(" + "|".join(sorted(all_top_envs, key=len, reverse=True)) + r")\}")
        math_close_ln_re = re.compile(r"(?:\\\]|\$\$|\\end\{(?:equation\*?|align\*?|gather\*?|multline\*?)\})\s*$")

        for tf in tex_files:
            rel = tf.resolve().relative_to(ws.resolve()).as_posix()
            raw = io_safe.read_text_safe(tf)
            _line_of = _make_line_lookup(raw)
            masked = _mask_tex_comments_preserving_lines(raw)

            start_pos = 0
            end_limit = len(raw)
            m_doc = re.search(r"\\begin\{document\}", masked)
            if m_doc:
                start_pos = m_doc.end()
            m_end = re.search(r"\\end\{document\}", masked)
            if m_end and m_end.start() >= start_pos:
                end_limit = m_end.start()

            cursor = start_pos
            last_box_label = ""
            prev_box_has_iff = False

            def _scan_prose_gap(gs: int, ge: int) -> None:
                nonlocal prev_box_has_iff
                if ge <= gs:
                    return
                gap_orig = raw[gs:ge]
                gap_m = _CATALOG_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked[gs:ge])
                gap_words = re.findall(r"[A-Za-z]+", re.sub(r"\\[A-Za-z@]+", " ", gap_m))
                if len(gap_words) >= 8:
                    prev_box_has_iff = False

                p_pos = 0
                chunks: list[tuple[int, int]] = []
                for m_sep in re.finditer(r"(?:\r?\n[ \t]*\r?\n)+", gap_m):
                    chunks.append((gs + p_pos, gs + m_sep.start()))
                    p_pos = m_sep.end()
                if p_pos < len(gap_m):
                    chunks.append((gs + p_pos, ge))

                for cs, ce in chunks:
                    sub_m = _CATALOG_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked[cs:ce])
                    if not sub_m.strip():
                        continue
                    m_lead = re.match(r"^[ \t\r\n]*", sub_m)
                    r_start = cs + (m_lead.end() if m_lead else 0)
                    if r_start >= ce:
                        continue
                    # Mask structural lines cleanly while preserving offsets
                    chunk_text = _CATALOG_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), raw[r_start:ce])
                    base_line = _line_of(r_start)
                    end_line = _line_of(ce)
                    for pdef in lexers.detect_inline_prose_definiendum(chunk_text, fmt="latex"):
                        _add_item(
                            rel=rel,
                            line=base_line + pdef["line"] - 1,
                            end_line=end_line,
                            env="prose",
                            code="unhighlighted_prose_definiendum",
                            reason=pdef["reason"],
                            snippet=pdef["snippet"],
                        )
                    for adj in lexers.detect_adjacent_formulas(chunk_text, fmt="latex"):
                        _add_item(
                            rel=rel,
                            line=base_line + adj["line"] - 1,
                            end_line=end_line,
                            env="prose",
                            code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"],
                        )
                    for sc in lexers.detect_ocr_split_math_calls(chunk_text):
                        _add_item(
                            rel=rel,
                            line=base_line + sc["line"] - 1,
                            end_line=base_line + sc["line"] - 1,
                            env="prose",
                            code="ocr_split_math_call",
                            reason="OCR split or flat \\left(...) math function call adds spurious horizontal space.",
                            snippet=sc["snippet"],
                        )

            while cursor < end_limit:
                mb = top_env_pat.search(masked, cursor, end_limit)
                if not mb:
                    _scan_prose_gap(cursor, end_limit)
                    break
                env_n = mb.group(1)
                _scan_prose_gap(cursor, mb.start())
                end_tag_start = _find_tex_matching_env_end(masked, env_n, mb.end(), end_limit)
                if end_tag_start == -1:
                    break
                env_full_end = end_tag_start + len(f"\\end{{{env_n}}}")

                pos_after = mb.end()
                while pos_after < end_tag_start and raw[pos_after] in (" ", "\t"):
                    pos_after += 1
                opt_str = ""
                if pos_after < end_tag_start and raw[pos_after] == "[":
                    opt_val, next_pos = lexers.read_balanced(raw, pos_after, "[", "]")
                    if next_pos != -1 and next_pos <= end_tag_start:
                        opt_str = opt_val
                        pos_after = next_pos

                body_raw = raw[pos_after:end_tag_start]
                body_masked = masked[pos_after:end_tag_start]
                box_start_line = _line_of(mb.start())
                box_end_line = _line_of(env_full_end)
                body_start_line = _line_of(pos_after)

                if env_n in all_box_envs:
                    env_kind = box_kind_map.get(env_n, env_n)
                    last_box_label = _extract_tex_box_label(env_kind, opt_str)
                    prev_box_has_iff = (
                        env_kind.lower() in lexers._IFF_ELIGIBLE_KINDS
                        and bool(lexers._IFF_TRIGGER_RE.search(body_masked))
                    )
                    _, has_open_bl = _strip_leading_box_blanks(body_raw)
                    if has_open_bl:
                        _add_item(
                            rel=rel, line=box_start_line, end_line=min(box_end_line, box_start_line + 3),
                            env=env_n, code="blank_line_after_box_open",
                            reason=f"Blank line after \\begin{{{env_n}}} before first content.",
                            snippet=body_raw[:160],
                        )
                    b_lines = body_masked.splitlines()
                    for bi, bln in enumerate(b_lines):
                        if math_close_ln_re.search(bln) and bi + 1 < len(b_lines) and not b_lines[bi + 1].strip():
                            k = bi + 1
                            while k < len(b_lines) and not b_lines[k].strip():
                                k += 1
                            if k < len(b_lines) and re.match(r"^(?:[a-z]|[,;])", b_lines[k].lstrip()):
                                _add_item(
                                    rel=rel, line=body_start_line + k, end_line=body_start_line + k,
                                    env=env_n, code="blank_line_before_continuation",
                                    reason="Blank line after display math before lowercase/comma continuation causes unintended indent.",
                                    snippet=b_lines[k].strip()[:160],
                                )
                    if not re.search(r"\\begin\{(?:itemize|enumerate|description|numlist|romanlist|subexlist)\}", body_masked):
                        il_hit = lexers.detect_inline_list_segments(body_raw, fmt="latex")
                        if il_hit is not None:
                            _add_item(
                                rel=rel, line=box_start_line, end_line=box_end_line,
                                env=env_n, code="collapsed_inline_list",
                                reason=f"Collapsed inline list `{il_hit[2][0][0]} ... {il_hit[2][-1][0]}` inside `{env_n}`.",
                                snippet=body_raw,
                            )
                    iff_hit = lexers.detect_dense_iff_box(env_kind, body_raw, fmt="latex", include_candidates=True)
                    if iff_hit is not None:
                        iff_code = "dense_iff_statement" if iff_hit.get("tier") == "high" else "iff_candidate"
                        _add_item(
                            rel=rel, line=box_start_line, end_line=box_end_line,
                            env=env_n, code=iff_code,
                            reason=iff_hit["reason"],
                            snippet=iff_hit["snippet"],
                            context_before=last_box_label,
                        )
                    sdef_hit = lexers.detect_splittable_definition_condition(env_kind, body_raw, fmt="latex")
                    if sdef_hit is not None:
                        _add_item(
                            rel=rel, line=box_start_line, end_line=box_end_line,
                            env=env_n, code="splittable_definition_condition",
                            reason=sdef_hit["reason"],
                            snippet=sdef_hit["snippet"],
                            context_before=last_box_label,
                        )
                    def_hit = lexers.detect_unhighlighted_definiendum(env_kind, body_raw, fmt="latex")
                    if def_hit is not None:
                        _add_item(
                            rel=rel, line=box_start_line, end_line=box_end_line,
                            env=env_n, code="unhighlighted_definiendum",
                            reason=def_hit["reason"],
                            snippet=def_hit["snippet"],
                            context_before=last_box_label,
                        )
                    for adj in lexers.detect_adjacent_formulas(body_raw, fmt="latex"):
                        _add_item(
                            rel=rel, line=body_start_line + adj["line"] - 1, end_line=box_end_line,
                            env=env_n, code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"],
                            context_before=last_box_label,
                        )
                    for sc in lexers.detect_ocr_split_math_calls(body_raw):
                        _add_item(
                            rel=rel, line=body_start_line + sc["line"] - 1, end_line=body_start_line + sc["line"] - 1,
                            env=env_n, code="ocr_split_math_call",
                            reason="OCR split or flat \\left(...) math function call adds spurious horizontal space.",
                            snippet=sc["snippet"],
                        )
                    for pref, m_items in sorted(lexers.detect_mixed_axiom_refs(body_raw).items()):
                        math_h = next((x for x in m_items if x["form"] == "math"), m_items[0])
                        _add_item(
                            rel=rel, line=body_start_line + math_h["line"] - 1, end_line=box_end_line,
                            env=env_n, code="inconsistent_axiom_marker_style",
                            reason=f"Mixed plain (`{pref}2`) and math-wrapped (`{math_h['raw']}`) axiom labels.",
                            snippet=math_h["raw"],
                        )
                elif env_n in all_proof_envs:
                    ctx_str = f"{last_box_label} [has_iff={'true' if prev_box_has_iff else 'false'}]" if last_box_label else ""
                    _, has_prf_bl = _strip_leading_box_blanks(body_raw)
                    if has_prf_bl:
                        _add_item(
                            rel=rel, line=box_start_line, end_line=min(box_end_line, box_start_line + 3),
                            env=env_n, code="blank_line_after_proof_open",
                            reason=f"Blank line after \\begin{{{env_n}}} risks orphan Proof headings or unintended indents.",
                            snippet=body_raw[:160],
                            context_before=ctx_str,
                        )
                    prf_hit = lexers.detect_unstructured_multipart_proof(body_raw, fmt="latex", prev_box_has_iff=prev_box_has_iff)
                    if prf_hit is not None:
                        _add_item(
                            rel=rel, line=box_start_line, end_line=box_end_line,
                            env=env_n, code="unstructured_multipart_proof",
                            reason=prf_hit["reason"],
                            snippet=prf_hit["snippet"],
                            context_before=ctx_str,
                        )
                    for adj in lexers.detect_adjacent_formulas(body_raw, fmt="latex"):
                        _add_item(
                            rel=rel, line=body_start_line + adj["line"] - 1, end_line=box_end_line,
                            env=env_n, code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"],
                            context_before=ctx_str,
                        )
                    for sc in lexers.detect_ocr_split_math_calls(body_raw):
                        _add_item(
                            rel=rel, line=body_start_line + sc["line"] - 1, end_line=body_start_line + sc["line"] - 1,
                            env=env_n, code="ocr_split_math_call",
                            reason="OCR split or flat \\left(...) math function call adds spurious horizontal space.",
                            snippet=sc["snippet"],
                            context_before=ctx_str,
                        )
                    for pref, m_items in sorted(lexers.detect_mixed_axiom_refs(body_raw).items()):
                        math_h = next((x for x in m_items if x["form"] == "math"), m_items[0])
                        _add_item(
                            rel=rel, line=body_start_line + math_h["line"] - 1, end_line=box_end_line,
                            env=env_n, code="inconsistent_axiom_marker_style",
                            reason=f"Mixed plain (`{pref}2`) and math-wrapped (`{math_h['raw']}`) axiom labels.",
                            snippet=math_h["raw"],
                            context_before=ctx_str,
                        )
                    prev_box_has_iff = False
                else:
                    prev_box_has_iff = False

                cursor = env_full_end
    else:
        # Typst pedagogical scanner (boxes, proofs, and running prose)
        typ_box_names = set(ir.BOX_KINDS)
        typ_proof_names = {
            "cummings_proof", "fake_proof", "proof_idea", "proof_sketch",
            "scratch_work", "solution", "proof_outline",
        }
        typ_skip_names = {"exercises", "cummings_fig", "cummings_table", "bibliography"}
        all_typ = typ_box_names | typ_proof_names | typ_skip_names
        typ_env_pat = re.compile(r"(?:^|(?<=[\s\n]))#(" + "|".join(sorted(all_typ, key=len, reverse=True)) + r")\b")

        for tf in _discover_typst_project_files(ws):
            rel = tf.resolve().relative_to(ws.resolve()).as_posix()
            raw = io_safe.read_text_safe(tf)
            _line_of_t = _make_line_lookup(raw)
            spans = lexers.scan_typst_spans(raw)
            masked_t = "".join(
                sp.text if sp.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK")
                else "".join("\n" if c == "\n" else " " for c in sp.text)
                for sp in spans
            )
            cursor = 0
            last_box_label = ""
            prev_box_has_iff = False

            def _scan_typ_prose(gs: int, ge: int) -> None:
                nonlocal prev_box_has_iff
                if ge <= gs:
                    return
                gap_m = _TYPST_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked_t[gs:ge])
                gap_words = re.findall(r"[A-Za-z]+", gap_m)
                if len(gap_words) >= 8:
                    prev_box_has_iff = False
                p_pos = 0
                chunks: list[tuple[int, int]] = []
                for m_sep in re.finditer(r"(?:\r?\n[ \t]*\r?\n)+", gap_m):
                    chunks.append((gs + p_pos, gs + m_sep.start()))
                    p_pos = m_sep.end()
                if p_pos < len(gap_m):
                    chunks.append((gs + p_pos, ge))
                for cs, ce in chunks:
                    sub_m = _TYPST_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), masked_t[cs:ce])
                    if not sub_m.strip():
                        continue
                    m_lead = re.match(r"^[ \t\r\n]*", sub_m)
                    r_start = cs + (m_lead.end() if m_lead else 0)
                    if r_start >= ce:
                        continue
                    chunk_text = _TYPST_STRUCT_LINE_RE.sub(lambda m: " " * len(m.group(0)), raw[r_start:ce])
                    base_line = _line_of_t(r_start)
                    end_line = _line_of_t(ce)
                    for pdef in lexers.detect_inline_prose_definiendum(chunk_text, fmt="typst"):
                        _add_item(
                            rel=rel, line=base_line + pdef["line"] - 1, end_line=end_line,
                            env="prose", code="unhighlighted_prose_definiendum",
                            reason=pdef["reason"], snippet=pdef["snippet"],
                        )
                    for adj in lexers.detect_adjacent_formulas(chunk_text, fmt="typst"):
                        _add_item(
                            rel=rel, line=base_line + adj["line"] - 1, end_line=end_line,
                            env="prose", code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"],
                        )

            while cursor < len(masked_t):
                mt = typ_env_pat.search(masked_t, cursor)
                if not mt:
                    _scan_typ_prose(cursor, len(masked_t))
                    break
                ename = mt.group(1)
                _scan_typ_prose(cursor, mt.start())
                pos_t = mt.end()
                opt_kw = ""
                while pos_t < len(masked_t) and masked_t[pos_t] in (" ", "\t"):
                    pos_t += 1
                if pos_t < len(masked_t) and masked_t[pos_t] == "(":
                    opt_kw, pos_next = lexers.read_typst_balanced(masked_t, pos_t, "(", ")")
                    if pos_next == -1:
                        cursor = pos_t + 1
                        continue
                    pos_t = pos_next
                    while pos_t < len(masked_t) and masked_t[pos_t] in (" ", "\t", "\n"):
                        pos_t += 1
                if pos_t >= len(masked_t) or masked_t[pos_t] != "[":
                    cursor = pos_t + 1
                    continue
                body_raw, pos_end = lexers.read_typst_balanced(masked_t, pos_t, "[", "]")
                if pos_end == -1:
                    cursor = pos_t + 1
                    continue

                b_start_line = _line_of_t(mt.start())
                b_end_line = _line_of_t(pos_end)
                body_start_line = _line_of_t(pos_t + 1)

                if ename in typ_box_names:
                    m_num_t = re.search(r'num\s*:\s*"([^"]+)"', opt_kw)
                    last_box_label = f"{ename.title()} {m_num_t.group(1)}" if m_num_t else ename.title()
                    prev_box_has_iff = (
                        ename in lexers._IFF_ELIGIBLE_KINDS
                        and bool(lexers._IFF_TRIGGER_RE.search(body_raw))
                    )
                    if not re.search(r"#(?:enum|list)\(|^\s*(?:\+|-|/)\s+", body_raw, re.MULTILINE):
                        il_t = lexers.detect_inline_list_segments(body_raw, fmt="typst")
                        if il_t is not None:
                            _add_item(
                                rel=rel, line=b_start_line, end_line=b_end_line,
                                env=ename, code="collapsed_inline_list",
                                reason=f"Collapsed inline list `{il_t[2][0][0]} ... {il_t[2][-1][0]}` inside `#{ename}`.",
                                snippet=body_raw,
                            )
                    iff_t = lexers.detect_dense_iff_box(ename, body_raw, fmt="typst", include_candidates=True)
                    if iff_t is not None:
                        _add_item(
                            rel=rel, line=b_start_line, end_line=b_end_line,
                            env=ename, code="dense_iff_statement" if iff_t.get("tier") == "high" else "iff_candidate",
                            reason=iff_t["reason"], snippet=iff_t["snippet"], context_before=last_box_label,
                        )
                    sdef_t = lexers.detect_splittable_definition_condition(ename, body_raw, fmt="typst")
                    if sdef_t is not None:
                        _add_item(
                            rel=rel, line=b_start_line, end_line=b_end_line,
                            env=ename, code="splittable_definition_condition",
                            reason=sdef_t["reason"], snippet=sdef_t["snippet"], context_before=last_box_label,
                        )
                    def_t = lexers.detect_unhighlighted_definiendum(ename, body_raw, fmt="typst")
                    if def_t is not None:
                        _add_item(
                            rel=rel, line=b_start_line, end_line=b_end_line,
                            env=ename, code="unhighlighted_definiendum",
                            reason=def_t["reason"], snippet=def_t["snippet"], context_before=last_box_label,
                        )
                    for adj in lexers.detect_adjacent_formulas(body_raw, fmt="typst"):
                        _add_item(
                            rel=rel, line=body_start_line + adj["line"] - 1, end_line=b_end_line,
                            env=ename, code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"], context_before=last_box_label,
                        )
                elif ename in typ_proof_names:
                    ctx_t = f"{last_box_label} [has_iff={'true' if prev_box_has_iff else 'false'}]" if last_box_label else ""
                    prf_t = lexers.detect_unstructured_multipart_proof(body_raw, fmt="typst", prev_box_has_iff=prev_box_has_iff)
                    if prf_t is not None:
                        _add_item(
                            rel=rel, line=b_start_line, end_line=b_end_line,
                            env=ename, code="unstructured_multipart_proof",
                            reason=prf_t["reason"], snippet=prf_t["snippet"], context_before=ctx_t,
                        )
                    for adj in lexers.detect_adjacent_formulas(body_raw, fmt="typst"):
                        _add_item(
                            rel=rel, line=body_start_line + adj["line"] - 1, end_line=b_end_line,
                            env=ename, code="adjacent_formulas",
                            reason="Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                            snippet=adj["snippet"], context_before=ctx_t,
                        )
                    prev_box_has_iff = False
                else:
                    prev_box_has_iff = False
                cursor = pos_end

    # Deterministic sort + P0001..PNNNN numbering
    raw_items.sort(key=lambda it: (it["file"], it["line"], it["end_line"], it["code"], it["fingerprint"]))
    seen_slugs: set[str] = set()
    file_slugs: dict[str, str] = {}
    by_file: dict[str, list[dict[str, Any]]] = {}
    by_code: collections.Counter[str] = collections.Counter()
    high_cnt = 0

    for idx, it in enumerate(raw_items, 1):
        it["id"] = f"P{idx:04d}"
        by_code[it["code"]] += 1
        if it["priority"] == "high":
            high_cnt += 1
        rel = it["file"]
        if rel not in file_slugs:
            file_slugs[rel] = _make_catalog_slug(rel, seen_slugs)
        by_file.setdefault(rel, []).append(it)

    file_rows: list[dict[str, Any]] = []
    for rel, grp in by_file.items():
        c_map: collections.Counter[str] = collections.Counter(x["code"] for x in grp)
        file_rows.append({
            "file": rel,
            "slug": file_slugs[rel],
            "count": len(grp),
            "high_count": sum(1 for x in grp if x["priority"] == "high"),
            "codes": dict(sorted(c_map.items())),
        })

    summary: dict[str, Any] = {
        "schema_version": "2.0",
        "target": target,
        "semantic_only": bool(semantic_only),
        "total_items": len(raw_items),
        "high_priority_count": high_cnt,
        "by_code": dict(sorted(by_code.items())),
        "files": file_rows,
    }
    # Bound catalog_summary.json <= 8 KB for thin Coordinator turns on 100+ chapter books
    if len((json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8")) > 8 * 1024:
        summary["files"] = [
            {"file": fr["file"], "slug": fr["slug"], "count": fr["count"], "high_count": fr["high_count"]}
            for fr in file_rows
        ]

    catalog_doc = {
        "schema_version": "2.0",
        "target": target,
        "semantic_only": bool(semantic_only),
        "total_items": len(raw_items),
        "high_priority_count": high_cnt,
        "by_code": dict(sorted(by_code.items())),
        "files": file_rows,
        "by_file": by_file,
        "items": raw_items,
    }

    if write_db:
        db_dir = ws / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        io_safe.atomic_write_json(db_dir / "pedagogical_catalog.json", catalog_doc)
        io_safe.atomic_write_json(db_dir / "catalog_summary.json", summary)

    return {
        "schema_version": "2.0",
        "workspace": ws.as_posix(),
        "catalog": catalog_doc,
        "summary": summary,
    }


def _extract_proposal_records(raw_obj: Any) -> list[dict[str, Any]]:
    if isinstance(raw_obj, list):
        return [x for x in raw_obj if isinstance(x, dict)]
    if isinstance(raw_obj, dict):
        for key in ("proposals", "items"):
            val = raw_obj.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def merge_pedagogical_proposals(workspace: pathlib.Path) -> dict[str, Any]:
    """Merge & validate Round-2 Inspector proposal shards (`db/proposals/*.json`) against `db/pedagogical_catalog.json`."""
    ws = workspace.resolve()
    cat_p = ws / "db" / "pedagogical_catalog.json"
    if not cat_p.is_file():
        raise FileNotFoundError(f"Missing `db/pedagogical_catalog.json` in workspace (run `catalog` first): {workspace}")

    cat_data = json.loads(io_safe.read_text_safe(cat_p))
    cat_items = cat_data.get("items", [])
    by_id: dict[str, dict[str, Any]] = {str(it["id"]): it for it in cat_items if isinstance(it, dict) and "id" in it}

    prop_dir = ws / "db" / "proposals"
    shard_files = sorted(prop_dir.glob("*.json")) if prop_dir.is_dir() else []
    merged_p = ws / "db" / "pedagogical_proposals.json"

    sources: list[tuple[str, list[dict[str, Any]]]] = []
    if shard_files:
        for sf in shard_files:
            sources.append((sf.resolve().relative_to(ws.resolve()).as_posix(), _extract_proposal_records(json.loads(io_safe.read_text_safe(sf)))))
    elif merged_p.is_file():
        sources.append(("db/pedagogical_proposals.json", _extract_proposal_records(json.loads(io_safe.read_text_safe(merged_p)))))

    valid_by_id: dict[str, dict[str, Any]] = {}
    invalid_entries: list[dict[str, Any]] = []

    for src_name, recs in sources:
        for rec in recs:
            pid = str(rec.get("id", "")).strip()
            dec = str(rec.get("decision", "")).strip().lower()
            rat = str(rec.get("rationale", "")).strip()
            if not pid or pid not in by_id:
                invalid_entries.append({"source": src_name, "id": pid, "error": "unknown_or_missing_catalog_id"})
                continue
            if dec not in ("apply", "skip"):
                invalid_entries.append({"source": src_name, "id": pid, "error": f"invalid_decision:{dec or 'empty'}"})
                continue
            if not rat:
                invalid_entries.append({"source": src_name, "id": pid, "error": "empty_rationale"})
                continue
            if pid in valid_by_id:
                prev = valid_by_id[pid]
                if prev["decision"] != dec or prev["rationale"] != rat:
                    invalid_entries.append({"source": src_name, "id": pid, "error": "conflicting_duplicate_id"})
                continue
            cat_ref = by_id[pid]
            entry: dict[str, Any] = {
                "id": pid,
                "file": cat_ref["file"],
                "line": cat_ref["line"],
                "env": cat_ref["env"],
                "code": cat_ref["code"],
                "fingerprint": cat_ref["fingerprint"],
                "decision": dec,
                "rationale": rat[:400],
            }
            if rec.get("suggested_edit"):
                entry["suggested_edit"] = str(rec["suggested_edit"])[:500]
            valid_by_id[pid] = entry

    ordered_proposals = [valid_by_id[it["id"]] for it in cat_items if it.get("id") in valid_by_id]
    unreviewed_ids = [str(it["id"]) for it in cat_items if it.get("id") not in valid_by_id]
    apply_cnt = sum(1 for p in ordered_proposals if p["decision"] == "apply")
    skip_cnt = sum(1 for p in ordered_proposals if p["decision"] == "skip")

    status = "OK" if (not unreviewed_ids and not invalid_entries) else "FIX_REQUIRED"
    out_doc = {
        "schema_version": "2.0",
        "status": status,
        "total_catalog_items": len(by_id),
        "reviewed_count": len(ordered_proposals),
        "apply_count": apply_cnt,
        "skip_count": skip_cnt,
        "unreviewed_count": len(unreviewed_ids),
        "unreviewed_ids": unreviewed_ids,
        "invalid_count": len(invalid_entries),
        "invalid_entries": invalid_entries,
        "shard_files": [sf.resolve().relative_to(ws.resolve()).as_posix() for sf in shard_files],
        "proposals": ordered_proposals,
    }
    db_dir = ws / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    io_safe.atomic_write_json(merged_p, out_doc)
    return out_doc


def verify_pedagogical_catalog(workspace: pathlib.Path, *, semantic_only: bool = False) -> dict[str, Any]:
    """Verify every `P####` has a valid decision AND every `apply` item is resolved on fresh re-scan."""
    ws = workspace.resolve()
    cat_p = ws / "db" / "pedagogical_catalog.json"
    if not cat_p.is_file():
        scan_pedagogical_catalog(ws, write_db=True, semantic_only=semantic_only)

    cat_data = json.loads(io_safe.read_text_safe(cat_p))
    sem_only = bool(cat_data.get("semantic_only", semantic_only))
    merge_res = merge_pedagogical_proposals(ws)
    fresh = scan_pedagogical_catalog(ws, write_db=False, semantic_only=sem_only)
    active_by_fp: dict[str, dict[str, Any]] = {it["fingerprint"]: it for it in fresh["catalog"]["items"]}

    unresolved_apply: list[dict[str, Any]] = []
    for prop in merge_res["proposals"]:
        if prop["decision"] != "apply":
            continue
        fp = prop["fingerprint"]
        if fp in active_by_fp:
            cur = active_by_fp[fp]
            unresolved_apply.append({
                "id": prop["id"],
                "file": cur["file"],
                "line": cur["line"],
                "code": cur["code"],
                "fingerprint": fp,
                "snippet": cur["snippet"],
            })

    ok = (
        merge_res["unreviewed_count"] == 0
        and merge_res["invalid_count"] == 0
        and len(unresolved_apply) == 0
    )
    ver_doc = {
        "schema_version": "2.0",
        "status": "OK" if ok else "FIX_REQUIRED",
        "total_catalog_items": merge_res["total_catalog_items"],
        "apply_count": merge_res["apply_count"],
        "skip_count": merge_res["skip_count"],
        "unreviewed_count": merge_res["unreviewed_count"],
        "unreviewed_ids": merge_res["unreviewed_ids"],
        "invalid_count": merge_res["invalid_count"],
        "invalid_entries": merge_res["invalid_entries"],
        "unresolved_apply_count": len(unresolved_apply),
        "unresolved_apply_items": unresolved_apply,
        "remaining_active_count": len(fresh["catalog"]["items"]),
    }
    io_safe.atomic_write_json(ws / "db" / "catalog_verification.json", ver_doc)
    return ver_doc

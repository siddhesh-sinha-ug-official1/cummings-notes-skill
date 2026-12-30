# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Pure-stdlib multi-file LaTeX parser producing canonical Block-Level IR."""

from __future__ import annotations

import pathlib
import re
from typing import Any

from . import io_safe, ir, lexers

_CORE_MANAGED_PACKAGES = {
    "fontenc", "inputenc", "geometry", "fancyhdr", "titlesec", "tocloft",
    "tcolorbox", "xcolor", "amsmath", "amssymb", "amsfonts", "mathtools",
    "hyperref", "bookmark", "xecjk", "polyglossia", "fontspec", "unicode-math",
    "enumitem", "adjustbox", "microtype", "lmodern", "graphics", "graphicx",
    "booktabs", "multicol", "kvoptions", "etoolbox", "marvosym", "wasysym",
    "csquotes", "array", "tabularx", "ragged2e", "xparse", "xstring", "caption",
    "makeidx", "biblatex", "cummings-style", "cummings-theme-base",
    "cummings-layout", "cummings-boxes", "cummings-adapter",
}
_POST_HYPERREF_ALLOWLIST = {"cleveref", "autonum", "hypcap", "glossaries", "glossaries-extra"}

_BOX_HEAD_LABELS = {
    "definition": "definition", "defn": "definition", "def": "definition",
    "fact": "fact",
    "notation": "notation",
    "axiom": "axiom",
    "property": "property",
    "proposition": "proposition", "prop": "proposition",
    "theorem": "theorem", "thm": "theorem",
    "lemma": "lemma", "lem": "lemma",
    "corollary": "corollary", "cor": "corollary",
    "principle": "principle",
    "conjecture": "conjecture", "conj": "conjecture",
    "fakeproposition": "fakeproposition", "fake proposition": "fakeproposition",
    "example": "example", "ex": "example", "examplelong": "examplelong",
    "remark": "remark", "rem": "remark",
    "notebox": "notebox", "note": "notebox",
}

_PROSE_VERB_FOLLOW_RE = re.compile(
    r"^(?:states?|shows?|implies|proves?|gives?|asserts?|yields?|tells|is|are|was|were|can|could|will|would|may|might|does|do|has|have|had|fails|holds|generalizes|extends)\b",
    re.IGNORECASE,
)

_IMAGE_EXT_CANDIDATES = (".pdf", ".png", ".jpg", ".jpeg", ".eps")


def _extract_cmd_arg(text: str, cmd_pat: str) -> str | None:
    m = re.search(cmd_pat + r"\s*(?:\[[^\]]*\])?\s*\{", text)
    if not m:
        return None
    brace_pos = m.end() - 1
    inner, end_pos = lexers.read_balanced(text, brace_pos, "{", "}")
    return inner.strip() if end_pos != -1 else None


def _select_root_tex(input_root: pathlib.Path, tex_files: list[pathlib.Path]) -> pathlib.Path:
    """Pick project entry .tex using documentclass/begin{document} and include-graph degree."""
    if len(tex_files) == 1:
        return tex_files[0]

    def _score(p: pathlib.Path) -> tuple[int, int, int, str]:
        txt = io_safe.read_text_safe(p)
        clean = lexers.strip_tex_comments(txt)
        has_doc = 1 if (r"\documentclass" in clean or r"\begin{document}" in clean) else 0
        edges = len(re.findall(r"\\(?:input|include)\{[^}]+\}", clean))
        is_main_name = 1 if p.name.lower() in ("main.tex", "book.tex", "paper.tex", "notes.tex") else 0
        return (has_doc, edges, is_main_name, p.as_posix())

    return max(tex_files, key=_score)


def _resolve_tex_source(base_dir: pathlib.Path, rel_target: str, input_root: pathlib.Path) -> pathlib.Path | None:
    cand = io_safe.resolve_contained_path(base_dir, rel_target, input_root=input_root)
    if cand.is_file():
        return cand
    if cand.suffix == "":
        with_tex = cand.with_suffix(".tex")
        io_safe.resolve_contained_path(input_root, with_tex.resolve().relative_to(input_root.resolve()), input_root=input_root)
        if with_tex.is_file():
            return with_tex
    cand_root = io_safe.resolve_contained_path(input_root, rel_target, input_root=input_root)
    if cand_root.is_file():
        return cand_root
    if cand_root.suffix == "":
        with_tex = cand_root.with_suffix(".tex")
        io_safe.resolve_contained_path(input_root, with_tex.resolve().relative_to(input_root.resolve()), input_root=input_root)
        if with_tex.is_file():
            return with_tex
    return None


def _expand_tex_graph(
    root_tex: pathlib.Path,
    input_root: pathlib.Path,
    *,
    unicode_ok: bool,
    preclean: bool,
) -> tuple[list[tuple[str, int, str]], list[str]]:
    """Expand recursive \\input/\\include cleanly preserving `(source_file, orig_line, text)` provenance."""
    visited: set[pathlib.Path] = set()
    all_lines: list[tuple[str, int, str]] = []
    source_files: list[str] = []

    def _walk(fpath: pathlib.Path) -> None:
        rp = fpath.resolve()
        if rp in visited or not rp.is_file():
            return
        visited.add(rp)
        rel_name = rp.relative_to(input_root.resolve()).as_posix()
        source_files.append(rel_name)
        raw = io_safe.read_text_safe(rp)
        if preclean:
            raw, _ = lexers.preclean_latex(raw, unicode_ok=unicode_ok)

        raw_lines = raw.splitlines()
        for lno, ln in enumerate(raw_lines, 1):
            code = lexers.strip_tex_comments(ln).strip()
            # Fail-closed containment check on ALL inline/standalone \input, \include, \@@input, \includegraphics
            for m_bad in re.finditer(
                r'\\(?:@@)?(?:input|include)(?![A-Za-z@])\s*(?:\{\s*([^}]+?)\s*\}|"([^"]+)"|([^\s%{}]+))',
                code,
            ):
                t_ref = (m_bad.group(1) or m_bad.group(2) or m_bad.group(3) or "").strip().strip('"')
                if t_ref:
                    io_safe.resolve_contained_path(rp.parent, t_ref, input_root=input_root)
            for m_gr in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\s*\{\s*([^}]+?)\s*\}", code):
                g_ref = m_gr.group(1).strip()
                if g_ref and not g_ref.startswith("#"):
                    io_safe.resolve_contained_path(rp.parent, g_ref, input_root=input_root)
            m_inc = re.match(r'^\\(?:input|include)(?:\{([^}]+)\}|\s*"([^"]+)")\s*$', code)
            if m_inc:
                target_rel = (m_inc.group(1) or m_inc.group(2) or "").strip()
                resolved = _resolve_tex_source(rp.parent, target_rel, input_root)
                if resolved is not None:
                    _walk(resolved)
                    continue
            all_lines.append((rel_name, lno, ln))

    _walk(root_tex)
    return all_lines, source_files


def _find_contained_image(
    ref: str,
    *,
    source_file_dir: pathlib.Path,
    input_root: pathlib.Path,
    graphics_paths: list[str],
    image_map: dict[str, pathlib.Path],
) -> str | None:
    clean_ref = ref.strip()
    search_bases = [source_file_dir, input_root, input_root / "images"]
    for gp in graphics_paths:
        gp_clean = gp.strip().strip("{}")
        if gp_clean:
            try:
                gp_dir = io_safe.resolve_contained_path(input_root, gp_clean, input_root=input_root)
                search_bases.append(gp_dir)
            except ValueError:
                raise

    root_res = input_root.resolve()
    for base in search_bases:
        cand = io_safe.resolve_contained_path(base, clean_ref, input_root=input_root)
        candidates = [cand] if cand.suffix else [cand] + [cand.with_suffix(ext) for ext in _IMAGE_EXT_CANDIDATES]
        for c in candidates:
            if c != cand:
                io_safe.resolve_contained_path(input_root, c.resolve().relative_to(root_res), input_root=input_root)
            if c.is_file():
                rel = c.resolve().relative_to(root_res)
                # Disambiguate colliding basenames deterministically (<parent>_<name>)
                key = c.name
                if key in image_map and image_map[key].resolve() != c.resolve():
                    parent_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", rel.parent.as_posix()).strip("_") or "sub"
                    key = f"{parent_slug}_{c.name}"
                image_map[key] = c.resolve()
                return f"images/{key}"
    return None


def parse_latex_inlines(text: str, footnotes: dict[str, str] | None = None) -> list[ir.Inline]:
    """Convert LaTeX inline text + math into IR Inline nodes (for cross-format emission)."""
    out: list[ir.Inline] = []
    i = 0
    n = len(text)
    buf: list[str] = []

    def _flush() -> None:
        if buf:
            out.append(ir.Text("".join(buf)))
            buf.clear()

    while i < n:
        ch = text[i]
        if ch == "$" and not (i > 0 and text[i - 1] == "\\"):
            j = i + 1
            while j < n:
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "$":
                    break
                j += 1
            if j < n and text[j] == "$":
                _flush()
                out.append(ir.MathInline(body=text[i + 1 : j].strip(), dialect="latex"))
                i = j + 1
                continue

        if text.startswith(r"\(", i):
            close = text.find(r"\)", i + 2)
            if close != -1:
                _flush()
                out.append(ir.MathInline(body=text[i + 2 : close].strip(), dialect="latex"))
                i = close + 2
                continue

        if ch == "\\":
            m_step_bare = re.match(r"\\(basecases?|indhyp|indstep|proofconclusion)\b", text[i:])
            if m_step_bare:
                _flush()
                if out and not isinstance(out[-1], ir.LineBreak):
                    out.append(ir.LineBreak())
                lbl_map = {
                    "basecase": "Base Case.",
                    "basecases": "Base Cases.",
                    "indhyp": "Inductive Hypothesis.",
                    "indstep": "Induction Step.",
                    "proofconclusion": "Conclusion.",
                }
                out.append(ir.Underline([ir.Text(lbl_map[m_step_bare.group(1)])]))
                i += len(m_step_bare.group(0))
                continue
            # \emph{...} / \textit{...} / \proofstep{...}
            m = re.match(r"\\(emph|textit|textbf|texttt|underline|proofstep|proofcase|href|url|ref|eqref|cref|Cref|pageref|cite|footnote|cummingssecfootnote|footnotemark|textsuperscript|index)\b", text[i:])
            if m:
                cmd = m.group(1)
                pos = i + len(m.group(0))
                opt = None
                while pos < n and text[pos].isspace():
                    pos += 1
                if pos < n and text[pos] == "[":
                    opt, pos_opt = lexers.read_balanced(text, pos, "[", "]")
                    if pos_opt == -1:
                        buf.append(text[i])
                        i += 1
                        continue
                    pos = pos_opt
                    while pos < n and text[pos].isspace():
                        pos += 1
                if cmd == "footnotemark" and (pos >= n or text[pos] != "{"):
                    key = (opt or "").strip()
                    if footnotes and key in footnotes:
                        _flush()
                        out.append(ir.Footnote(children=parse_latex_inlines(footnotes[key], footnotes), marker=key))
                    i = pos
                    continue
                if pos < n and text[pos] == "{":
                    arg1, pos2 = lexers.read_balanced(text, pos, "{", "}")
                    if pos2 != -1:
                        if cmd == "index":
                            _flush()
                            i = pos2
                            continue
                        if cmd in ("emph", "textit"):
                            _flush()
                            out.append(ir.Emph(parse_latex_inlines(arg1, footnotes)))
                            i = pos2
                            continue
                        if cmd == "textbf":
                            _flush()
                            out.append(ir.Strong(parse_latex_inlines(arg1, footnotes)))
                            i = pos2
                            continue
                        if cmd == "texttt":
                            _flush()
                            out.append(ir.Code(arg1))
                            i = pos2
                            continue
                        if cmd == "underline":
                            _flush()
                            out.append(ir.Underline(parse_latex_inlines(arg1, footnotes)))
                            i = pos2
                            continue
                        if cmd in ("proofstep", "proofcase"):
                            _flush()
                            if out and not isinstance(out[-1], ir.LineBreak):
                                out.append(ir.LineBreak())
                            out.append(ir.Underline(parse_latex_inlines(arg1, footnotes)))
                            i = pos2
                            continue
                        if cmd == "url":
                            _flush()
                            out.append(ir.Link(label=arg1, url=arg1))
                            i = pos2
                            continue
                        if cmd == "href":
                            while pos2 < n and text[pos2].isspace():
                                pos2 += 1
                            if pos2 < n and text[pos2] == "{":
                                lbl, pos3 = lexers.read_balanced(text, pos2, "{", "}")
                                if pos3 != -1:
                                    _flush()
                                    out.append(ir.Link(label=lbl, url=arg1))
                                    i = pos3
                                    continue
                        if cmd in ("ref", "eqref", "cref", "Cref", "pageref"):
                            _flush()
                            out.append(ir.Ref(target=arg1.strip()))
                            i = pos2
                            continue
                        if cmd == "cite":
                            _flush()
                            keys = [k.strip() for k in arg1.split(",") if k.strip()]
                            out.append(ir.Cite(keys=keys, note=opt or ""))
                            i = pos2
                            continue
                        if cmd in ("footnote", "cummingssecfootnote"):
                            _flush()
                            out.append(ir.Footnote(children=parse_latex_inlines(arg1, footnotes), marker=opt))
                            i = pos2
                            continue
                        if cmd == "textsuperscript":
                            key = arg1.strip()
                            if footnotes and key in footnotes:
                                _flush()
                                out.append(ir.Footnote(children=parse_latex_inlines(footnotes[key], footnotes), marker=key))
                                i = pos2
                                continue
                            # Preserve non-footnote superscript content (e.g. 1st, nth)
                            _flush()
                            out.extend(parse_latex_inlines(arg1, footnotes))
                            i = pos2
                            continue
                        if cmd == "footnotemark":
                            key = (opt or arg1).strip()
                            if footnotes and key in footnotes:
                                _flush()
                                out.append(ir.Footnote(children=parse_latex_inlines(footnotes[key], footnotes), marker=key))
                                i = pos2
                                continue
            if i + 1 < n and text[i + 1] in ("$", "%", "&", "#", "_", "{", "}", "~"):
                buf.append(text[i + 1])
                i += 2
                continue
            if i + 1 < n and text[i + 1] == "\\":
                _flush()
                out.append(ir.LineBreak())
                i += 2
                continue
        if ch == "~":
            buf.append(" ")
            i += 1
            continue
        buf.append(ch)
        i += 1

    _flush()
    return out


def _strip_trailing_qed_latex(body: str) -> str:
    """Remove redundant trailing standalone QED while keeping genuine in-math `\\square u = 0`."""
    lines = body.splitlines()
    out: list[str] = []
    for idx, ln in enumerate(lines):
        # Only strip trailing QED tokens near the very end of proof lines or standalone markers
        ln_new = ln
        if idx >= len(lines) - 2:
            ln_new = re.sub(r"\s*\$\s*\\(?:square|blacksquare|qed)\s*\$\s*$", "", ln_new)
            ln_new = re.sub(r"\s*\\(?:square|blacksquare|qed)\s*$", "", ln_new)
            ln_new = re.sub(r"\s*\bQ\.E\.D\.?\s*$", "", ln_new)
            ln_new = re.sub(r"\s*\\tag\{Q\.E\.D\.?\}\s*$", "", ln_new)
        out.append(ln_new)
    return "\n".join(out).strip()


def _parse_latex_box_opts(opt_str: str) -> tuple[str | None, str | None, str | None, str | None, bool | None]:
    """Parse Cummings / standard theorem optional argument `[...]` safely."""
    s = opt_str.strip()
    if not s:
        return None, None, None, None, None
    keys = {"num", "name", "title", "label", "tab", "head", "breakable"}
    # Check if top-level kv option
    parts: list[str] = []
    cur: list[str] = []
    d = 0
    for ch in s:
        if ch == "{":
            d += 1
        elif ch == "}" and d > 0:
            d -= 1
        elif ch == "," and d == 0:
            parts.append("".join(cur).strip())
            cur = []
            continue
        cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())

    is_kv = any("=" in p and p.split("=", 1)[0].strip() in keys for p in parts)
    if not is_kv:
        return None, s, None, None, None

    num = name = head = label = None
    breakable: bool | None = None
    for p in parts:
        if "=" not in p:
            if p == "breakable":
                breakable = True
            continue
        k, v = p.split("=", 1)
        k = k.strip()
        v = v.strip()
        if v.startswith("{") and v.endswith("}"):
            v = v[1:-1]
        if k == "num":
            num = v
        elif k in ("name", "title"):
            name = v
        elif k == "head":
            head = v
        elif k == "label":
            label = v
        elif k == "breakable":
            breakable = v.lower() == "true"
    return num, name, head, label, breakable


def _extract_macro_defs(clean_text: str) -> list[str]:
    """Harvest complete (including multi-line) macro/operator definitions using balanced braces."""
    macros: list[str] = []
    pat = re.compile(r"(?:^|\n)\s*(\\(?:DeclareMathOperator|newcommand|providecommand)\*?\s*)", re.MULTILINE)
    n = len(clean_text)
    pos = 0
    while True:
        m = pat.search(clean_text, pos)
        if not m:
            break
        start = m.start(1)
        cur = m.end(1)
        # Read command name `{ \cmd }` or `\cmd`
        while cur < n and clean_text[cur].isspace():
            cur += 1
        if cur < n and clean_text[cur] == "{":
            _, cur = lexers.read_balanced(clean_text, cur, "{", "}")
        elif cur < n and clean_text[cur] == "\\":
            cm = re.match(r"\\[A-Za-z@]+", clean_text[cur:])
            cur += len(cm.group(0)) if cm else 1
        else:
            pos = m.end()
            continue
        if cur == -1:
            pos = m.end()
            continue
        # Optional arg-count / default brackets `[4][0]`
        while cur < n:
            while cur < n and clean_text[cur].isspace():
                cur += 1
            if cur < n and clean_text[cur] == "[":
                _, cur2 = lexers.read_balanced(clean_text, cur, "[", "]")
                if cur2 == -1:
                    break
                cur = cur2
            else:
                break
        while cur < n and clean_text[cur].isspace():
            cur += 1
        if cur < n and clean_text[cur] == "{":
            _, end_pos = lexers.read_balanced(clean_text, cur, "{", "}")
            if end_pos != -1:
                stmt = clean_text[start:end_pos].strip()
                if "cummings" not in stmt and stmt not in macros:
                    macros.append(stmt)
                pos = end_pos
                continue
        pos = m.end()
    return macros


def _parse_table_env(body: str, src_file: str, src_line: int) -> ir.Table:
    """Parse tabular/cummingstable/table inner LaTeX cleanly."""
    cap = _extract_cmd_arg(body, r"\\caption") or _extract_cmd_arg(body, r"\\cummingsfigcaption")
    lbl = _extract_cmd_arg(body, r"\\label")
    m_tab = re.search(r"\\begin\{(?:tabular|tabularx)\}(?:\{[^}]*\})?\s*\{", body)
    headers: list[str] = []
    rows: list[list[str]] = []
    alignments: list[str] = []
    if m_tab:
        pos = m_tab.end() - 1
        spec_str, pos_after = lexers.read_balanced(body, pos, "{", "}")
        if pos_after != -1:
            # Map column spec tokens (ignoring @{}, |, p{...})
            idx = 0
            while idx < len(spec_str):
                ch = spec_str[idx]
                if ch in ("l", "c", "r", "X"):
                    alignments.append("l" if ch == "X" else ch)
                    idx += 1
                elif ch == "{" :
                    _, nxt = lexers.read_balanced(spec_str, idx, "{", "}")
                    idx = nxt if nxt != -1 else idx + 1
                else:
                    idx += 1
            end_tab = body.find(r"\end{tabular", pos_after)
            inner = body[pos_after:end_tab] if end_tab != -1 else body[pos_after:]
            raw_rows = [r.strip() for r in re.split(r"\\\\", inner) if r.strip()]
            for rr in raw_rows:
                clean_r = re.sub(r"\\(?:toprule|midrule|bottomrule|hline|cline\{[^}]*\})", "", rr).strip()
                if not clean_r:
                    continue
                cells = [c.strip() for c in re.split(r"(?<!\\)&", clean_r)]
                if not headers:
                    headers = cells
                else:
                    rows.append(cells)
    return ir.Table(
        headers=headers,
        rows=rows,
        alignments=alignments,
        caption=cap,
        label=lbl,
        raw_fallback=body.strip(),
        raw_dialect="latex",
        source_file=src_file,
        source_line=src_line,
    )


def _extract_enum_label_style(opt_s: str, env_name: str) -> str | None:
    if env_name != "enumerate" or not opt_s:
        return None
    m_ls = re.search(r"(?:^|,)\s*label\s*=\s*(?:\{([^}]*)\}|([^,\]]+))", opt_s)
    if m_ls:
        return (m_ls.group(1) or m_ls.group(2) or "").strip() or None
    return None


def _split_inner_latex_blocks(
    body: str,
    sf: str,
    sl: int,
    footnotes: dict[str, str],
) -> list[ir.Block]:
    """Parse nested `\\[...\\]`, align, lists, and paragraphs inside Box/Proof/Exercise bodies."""
    blocks: list[ir.Block] = []
    lines = body.splitlines()
    n = len(lines)
    i = 0
    para: list[str] = []

    def _flush() -> None:
        if not para:
            return
        txt = "\n".join(para).strip()
        para.clear()
        if not txt:
            return
        blocks.append(ir.Paragraph(
            inlines=parse_latex_inlines(txt, footnotes),
            native_fmt="latex", native_source=txt,
            source_file=sf, source_line=sl,
        ))

    while i < n:
        ln = lines[i]
        c = lexers.strip_tex_comments(ln).strip()
        if c.startswith(r"\cummingsconnective"):
            conn_arg = _extract_cmd_arg(c, r"\\cummingsconnective")
            if conn_arg is not None:
                _flush()
                blocks.append(ir.Connective(text=conn_arg, source_file=sf, source_line=sl))
                i += 1
                continue
        if c.startswith(r"\[") or c.startswith("$$"):
            _flush()
            close_tok = r"\]" if c.startswith(r"\[") else "$$"
            m_lns = [ln]
            if close_tok not in c[2:]:
                i += 1
                while i < n:
                    m_lns.append(lines[i])
                    if close_tok in lines[i]:
                        i += 1
                        break
                    i += 1
            else:
                i += 1
            raw_m = "\n".join(m_lns).strip()
            inner = raw_m[2:-2].strip() if raw_m.endswith(close_tok) else raw_m[2:].strip()
            lbl = _extract_cmd_arg(inner, r"\\label")
            blocks.append(ir.MathDisplay(body=inner, dialect="latex", env="displaymath", label=lbl, source_file=sf, source_line=sl))
            continue

        m_nested = re.match(r"^\\begin\{(itemize|enumerate|description|subexlist|numlist|romanlist|equation\*?|align\*?|gather\*?|multline\*?|tabular|tabularx|cummingstable)\}(.*)$", c)
        if m_nested:
            _flush()
            n_env = m_nested.group(1)
            first_rest = m_nested.group(2).strip()
            n_lns = [first_rest] if first_rest else []
            nest = 1
            if re.search(rf"\\end\{{{re.escape(n_env)}\}}", first_rest):
                nest = 0
                i += 1
            else:
                i += 1
                while i < n and nest > 0:
                    cur = lines[i]
                    cur_c = lexers.strip_tex_comments(cur)
                    nest += len(re.findall(rf"\\begin\{{{re.escape(n_env)}\}}", cur_c))
                    nest -= len(re.findall(rf"\\end\{{{re.escape(n_env)}\}}", cur_c))
                    if nest <= 0:
                        cleaned = re.sub(rf"\\end\{{{re.escape(n_env)}\}}.*$", "", cur).rstrip()
                        if cleaned:
                            n_lns.append(cleaned)
                        i += 1
                        break
                    n_lns.append(cur)
                    i += 1
            n_body = "\n".join(n_lns).strip()
            if nest == 0 and n_lns and n_lns[-1].endswith(f"\\end{{{n_env}}}"):
                n_body = n_body[: -len(f"\\end{{{n_env}}}")].strip()
            if n_env in ("equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*"):
                lbl = _extract_cmd_arg(n_body, r"\\label")
                blocks.append(ir.MathDisplay(body=n_body, dialect="latex", env=n_env, label=lbl, source_file=sf, source_line=sl))
            elif n_env in ("tabular", "tabularx", "cummingstable"):
                blocks.append(_parse_table_env(f"\\begin{{{n_env}}}\n{n_body}\n\\end{{{n_env}}}", sf, sl))
            else:
                n_opt = ""
                if n_env in ("itemize", "enumerate", "description", "subexlist", "numlist", "romanlist") and n_body.startswith("["):
                    n_opt, n_opt_end = lexers.read_balanced(n_body, 0, "[", "]")
                    if n_opt_end != -1:
                        n_body = n_body[n_opt_end:].lstrip()
                l_items: list[ir.ListItem] = []
                for m_it in re.finditer(r"\\item(?:\[([^\]]*)\])?\s*(.*?)(?=\\item(?:\[|\s)|\Z)", n_body, re.DOTALL):
                    it_txt = m_it.group(2).strip()
                    l_items.append(ir.ListItem(
                        marker=m_it.group(1),
                        blocks=[ir.Paragraph(inlines=parse_latex_inlines(it_txt, footnotes), native_fmt="latex", native_source=it_txt, source_file=sf, source_line=sl)],
                    ))
                blocks.append(ir.ListBlock(
                    kind=n_env,
                    items=l_items,
                    label_style=_extract_enum_label_style(n_opt, n_env),
                    source_file=sf,
                    source_line=sl,
                ))
            continue

        if not c:
            _flush()
            i += 1
            continue
        para.append(ln)
        i += 1
    _flush()
    return blocks or [ir.Paragraph(inlines=[], native_fmt="latex", native_source="", source_file=sf, source_line=sl)]


def _lift_inline_lists_in_blocks(
    blocks: list[ir.Block],
    sf: str,
    sl: int,
    footnotes: dict[str, str],
) -> list[ir.Block]:
    """Group consecutive native-LaTeX paragraphs inside a Box and lift sequential inline lists."""
    out: list[ir.Block] = []
    para_run: list[ir.Paragraph] = []

    def _flush_run() -> None:
        if not para_run:
            return
        sources = [(p.native_source or "").strip() for p in para_run]
        if any(p.native_fmt not in (None, "latex") or not s for p, s in zip(para_run, sources)):
            out.extend(para_run)
            para_run.clear()
            return
        joined = "\n\n".join(sources)
        lifted = lexers.detect_inline_list_segments(joined, fmt="latex")
        if lifted is None:
            out.extend(para_run)
            para_run.clear()
            return
        lead_in, lkind, litems = lifted
        if lead_in:
            out.extend(_split_inner_latex_blocks(lead_in, sf, sl, footnotes))
        ir_kind = "enumerate" if lkind == "parennum" else lkind
        lbl_style = r"(\arabic*)" if lkind == "parennum" else None
        list_items: list[ir.ListItem] = []
        for marker_lbl, item_body in litems:
            list_items.append(ir.ListItem(
                marker=marker_lbl if ir_kind == "description" else None,
                blocks=_split_inner_latex_blocks(item_body, sf, sl, footnotes),
            ))
        out.append(ir.ListBlock(kind=ir_kind, items=list_items, label_style=lbl_style, source_file=sf, source_line=sl))
        para_run.clear()

    for blk in blocks:
        if isinstance(blk, ir.Paragraph):
            para_run.append(blk)
        else:
            _flush_run()
            out.append(blk)
    _flush_run()
    return out


def parse_latex_project(
    input_path: pathlib.Path,
    *,
    input_root: pathlib.Path | None = None,
    unicode_ok: bool = False,
    preclean: bool = True,
    auto_number: bool = False,
) -> ir.Document:
    """Parse a `.tex` file or directory into a canonical Cummings `Document` IR."""
    resolved_in = input_path.resolve()
    if not resolved_in.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    root_dir = (input_root or (resolved_in if resolved_in.is_dir() else resolved_in.parent)).resolve()

    if resolved_in.is_dir():
        tex_files = sorted(resolved_in.rglob("*.tex"))
        if not tex_files:
            raise ValueError(f"No .tex files found in directory: {resolved_in}")
        entry_tex = _select_root_tex(root_dir, tex_files)
    else:
        if not resolved_in.is_file():
            raise FileNotFoundError(f"Input file not found: {input_path}")
        entry_tex = resolved_in

    lines_with_prov, source_files = _expand_tex_graph(
        entry_tex, root_dir, unicode_ok=unicode_ok, preclean=preclean
    )
    full_text = "\n".join(ln for _, _, ln in lines_with_prov)

    # Harvest preamble metadata, aliases, bibliography, graphicspath on comment-stripped TeX
    meta = ir.DocMetadata()
    clean_lines_with_prov = [(sf, sl, lexers.strip_tex_comments(ln)) for sf, sl, ln in lines_with_prov]
    full_clean = "\n".join(x[2] for x in clean_lines_with_prov)
    m_doc = re.search(r"\\begin\{document\}", full_clean)
    preamble = full_clean[: m_doc.start()] if m_doc else ""
    body_lines = lines_with_prov
    if m_doc:
        for idx, (_, _, cln) in enumerate(clean_lines_with_prov):
            pos_bd = cln.find(r"\begin{document}")
            if pos_bd != -1:
                raw_sf, raw_sl, _ = lines_with_prov[idx]
                after = cln[pos_bd + len(r"\begin{document}") :].strip()
                body_lines = ([(raw_sf, raw_sl, after)] if after else []) + lines_with_prov[idx + 1 :]
                break

    m_cls = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", preamble)
    if m_cls and m_cls.group(1).strip() in ("article", "amsart", "scrartcl"):
        meta.docclass = "article"

    for pat, attr in (
        (r"\\cummingsbooktitle", "title"),
        (r"\\title", "title"),
        (r"\\cummingsheadtitle", "headtitle"),
        (r"\\cummingssubtitle", "subtitle"),
        (r"\\cummingsauthor", "author"),
        (r"\\author", "author"),
        (r"\\cummingsaffiliation", "affiliation"),
    ):
        val = _extract_cmd_arg(preamble, pat)
        if val:
            setattr(meta, attr, val)

    # Collect .bib files
    for b in sorted(root_dir.rglob("*.bib")):
        meta.bib_files.append(b.resolve().relative_to(root_dir.resolve()).as_posix())
    if re.search(r"\\(?:usepackage(?:\[[^\]]*\])?\{biblatex\}|addbibresource\b|printbibliography\b)", preamble + full_clean):
        meta.bib_mode = "biblatex"

    # Collect \graphicspath dirs
    graphics_paths: list[str] = []
    mgp = re.search(r"\\graphicspath\s*\{", preamble)
    if mgp:
        gp_raw, gp_end = lexers.read_balanced(preamble, mgp.end() - 1, "{", "}")
        if gp_end != -1:
            for m_one in re.finditer(r"\{([^}]+)\}", gp_raw):
                graphics_paths.append(m_one.group(1).strip())

    # Harvest \newtheorem / \declaretheorem aliases
    env_aliases: dict[str, str] = dict(_BOX_HEAD_LABELS)
    for m_thm in re.finditer(r"\\newtheorem\*?\{([^}]+)\}(?:\[[^\]]*\])?\{([^}]+)\}", preamble):
        env_key = m_thm.group(1).strip()
        disp = m_thm.group(2).strip().lower()
        for k, canon in _BOX_HEAD_LABELS.items():
            if k in disp:
                env_aliases[env_key] = canon
                break
        else:
            env_aliases[env_key] = "theorem"
    for m_dt in re.finditer(r"\\declaretheorem(?:\[[^\]]*\])?\{([^}]+)\}", preamble):
        env_key = m_dt.group(1).strip()
        env_aliases.setdefault(env_key, _BOX_HEAD_LABELS.get(env_key.lower(), "theorem"))

    # Harvest safe \usepackage lines and custom macros
    for m_pkg in re.finditer(r"\\usepackage(\[[^\]]*\])?\{([^}]+)\}", preamble):
        opts = m_pkg.group(1) or ""
        pkgs = [p.strip() for p in m_pkg.group(2).split(",") if p.strip()]
        for p in pkgs:
            if not re.fullmatch(r"[A-Za-z0-9._-]+", p) or ".." in p:
                raise ValueError(f"Unsafe \\usepackage name blocked: {p}")
            if p.lower() in _CORE_MANAGED_PACKAGES:
                continue
            stmt = f"\\usepackage{opts}{{{p}}}"
            if p.lower() in _POST_HYPERREF_ALLOWLIST:
                meta.extra_preamble_post.append(stmt)
            else:
                meta.extra_preamble_pre.append(stmt)

    for stmt in _extract_macro_defs(lexers.strip_tex_comments(preamble)):
        if stmt not in meta.custom_macros:
            meta.custom_macros.append(stmt)

    # Also harvest math operators / helper macros from local workspace .sty files (e.g. cummings-adapter.sty)
    for m_sty in re.finditer(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}", preamble):
        for pkg in (x.strip() for x in m_sty.group(1).split(",") if x.strip()):
            if pkg.lower() in {"cummings-style", "cummings-theme-base", "cummings-layout", "cummings-boxes"}:
                continue
            try:
                sty_p = io_safe.resolve_contained_path(root_dir, f"{pkg}.sty", input_root=root_dir)
            except ValueError:
                continue
            if sty_p.is_file():
                sty_clean = lexers.strip_tex_comments(io_safe.read_text_safe(sty_p))
                for s_st in _extract_macro_defs(sty_clean):
                    if s_st not in meta.custom_macros:
                        meta.custom_macros.append(s_st)

    # Parse body into SectionUnits + Blocks
    image_map: dict[str, pathlib.Path] = {}
    review_items: list[ir.ReviewItem] = []
    sections: list[ir.SectionUnit] = []
    cur_sec = ir.SectionUnit(
        id="ch01" if meta.docclass == "book" else "sec01",
        kind="chapter",
        number="1" if auto_number else None,
        title=meta.title,
        rel_slug="ch01",
    )
    chap_counter = 0
    front_mode = False
    back_mode = False
    end_doc_seen = False

    # Reassemble section chunks with line tracking (ignore commented \end{document})
    raw_body_lines: list[tuple[str, int, str]] = []
    for sf, sl, ln in body_lines:
        cln_ed = lexers.strip_tex_comments(ln)
        pos_ed = cln_ed.find(r"\end{document}")
        if pos_ed != -1:
            before = cln_ed[:pos_ed].strip()
            if before:
                raw_body_lines.append((sf, sl, before))
            end_doc_seen = True
            break
        raw_body_lines.append((sf, sl, ln))

    def _finish_section() -> None:
        if cur_sec.blocks or cur_sec.footnotes:
            sections.append(cur_sec)

    # Pre-scan chapter/front/back boundaries
    idx = 0
    n_lines = len(raw_body_lines)
    in_toc = False

    def _flush_para(buf: list[tuple[str, int, str]], footnotes: dict[str, str]) -> ir.Block | None:
        if not buf:
            return None
        sf0, sl0, _ = buf[0]
        joined = "\n".join(x[2] for x in buf).strip()
        buf.clear()
        if not joined:
            return None

        # Detect unboxed section/theorem lead-ins (Theorem 1.2 (Name). Body...) with prose-verb guard
        m_thm_para = re.match(
            r"^(?:\\textbf\{)?(Definition|Theorem|Proposition|Lemma|Corollary|Conjecture|Example|Fact|Axiom|Property|Principle|Remark|Notation)(?:\})?\s+(?:([0-9]+(?:\.[0-9]+)*|[A-Za-z]+)\s*)?(?:\(([^)]+)\)\s*)?\.\s+(.+)\Z",
            joined,
            re.DOTALL,
        )
        if m_thm_para:
            kind_raw, num_s, opt_name, rest = m_thm_para.groups()
            canon = _BOX_HEAD_LABELS.get(kind_raw.lower(), "theorem")
            first_rest = rest.lstrip()
            if not _PROSE_VERB_FOLLOW_RE.match(first_rest):
                raw_inner = [ir.Paragraph(
                    inlines=parse_latex_inlines(first_rest, footnotes),
                    native_fmt="latex",
                    native_source=first_rest,
                    source_file=sf0,
                    source_line=sl0,
                )]
                return ir.Box(
                    kind=canon,
                    number=num_s.strip() if num_s else None,
                    name=opt_name.strip() if opt_name else None,
                    blocks=_lift_inline_lists_in_blocks(raw_inner, sf0, sl0, footnotes),
                    source_file=sf0,
                    source_line=sl0,
                )

        # Detect unboxed Proof. lead-in (require explicit period or formatting wrapper)
        m_prf = re.match(
            r"^(?:(?:\\(?:textbf|emph)\{(?:\\textit\{)?(Proof(?:\s+of\s+[^.}]+)?|Fake Proof|Proof Idea|Proof Sketch|Solution)\.?\}(?:\})*)"
            r"|(?:\\textit\{(Proof(?:\s+of\s+[^.}]+)?|Fake Proof|Proof Idea|Proof Sketch|Solution)\.?\})"
            r"|(Proof(?:\s+of\s+[^.]+)?|Fake Proof|Proof Idea|Proof Sketch|Solution)\.)\s+(.+)\Z",
            joined,
            re.DOTALL,
        )
        if m_prf:
            lbl_raw = m_prf.group(1) or m_prf.group(2) or m_prf.group(3)
            # Reject greedy unformatted prose like "Proof of Theorem 1 is given below."
            reject_prf = False
            if m_prf.group(3) is not None and lbl_raw.lower().startswith("proof of "):
                tail_lbl = lbl_raw[9:].strip()
                if len(lbl_raw) > 60 or re.search(
                    r"\b(?:is|are|was|were|can|will|shall|may|gives|follows|requires|uses|shows|depends)\b",
                    tail_lbl,
                    re.IGNORECASE,
                ):
                    reject_prf = True
            if not reject_prf:
                rest = m_prf.group(4)
                cleaned_rest = _strip_trailing_qed_latex(rest)
                variant = "fake" if "Fake" in lbl_raw else ("idea" if "Idea" in lbl_raw else ("sketch" if "Sketch" in lbl_raw else ("solution" if "Solution" in lbl_raw else "proof")))
                return ir.Proof(
                    variant=variant,
                    label_text=lbl_raw.rstrip(".") + ".",
                    blocks=[ir.Paragraph(
                        inlines=parse_latex_inlines(cleaned_rest, footnotes),
                        native_fmt="latex",
                        native_source=cleaned_rest,
                        source_file=sf0,
                        source_line=sl0,
                    )],
                    source_file=sf0,
                    source_line=sl0,
                )

        return ir.Paragraph(
            inlines=parse_latex_inlines(joined, footnotes),
            native_fmt="latex",
            native_source=joined,
            source_file=sf0,
            source_line=sl0,
        )

    para_buf: list[tuple[str, int, str]] = []

    def _emit_para() -> None:
        blk = _flush_para(para_buf, cur_sec.footnotes)
        if blk is not None:
            cur_sec.blocks.append(blk)

    while idx < n_lines:
        sf, sl, ln = raw_body_lines[idx]
        code = lexers.strip_tex_comments(ln).strip()

        if code in (r"\tableofcontents", r"\listoffigures", r"\listoftables", r"\maketitle", r"\cummingsmaketitlepage", r"\cleardoublepage", r"\newpage"):
            idx += 1
            continue
        if code.startswith(r"\cummingsconnective"):
            _emit_para()
            conn_arg = _extract_cmd_arg(code, r"\\cummingsconnective")
            if conn_arg is not None:
                cur_sec.blocks.append(ir.Connective(text=conn_arg, source_file=sf, source_line=sl))
            idx += 1
            continue
        if code == r"\frontmatter":
            _emit_para()
            front_mode = True
            back_mode = False
            idx += 1
            continue
        if code == r"\mainmatter":
            _emit_para()
            front_mode = False
            back_mode = False
            idx += 1
            continue
        if code == r"\backmatter":
            _emit_para()
            front_mode = False
            back_mode = True
            idx += 1
            continue
        if code == r"\appendix":
            _emit_para()
            front_mode = False
            back_mode = False
            idx += 1
            continue

        # Skip static Contents section from Mathpix
        if re.match(r"^\\(?:section|chapter)\*?\{\s*Contents\s*\}", code, re.IGNORECASE):
            _emit_para()
            in_toc = True
            idx += 1
            continue
        if in_toc:
            if re.match(r"^\\(?:section|chapter)\*?\{", code):
                in_toc = False
            else:
                idx += 1
                continue

        # Unnumbered frontmatter/backmatter chapter (\cummingsunnumchap)
        m_unnum = re.match(r"^\\cummingsunnumchap(?:\[([^\]]*)\])?\{", code)
        if m_unnum:
            _emit_para()
            _finish_section()
            chap_counter += 1
            short_t = m_unnum.group(1)
            title_t = _extract_cmd_arg(code, r"\\cummingsunnumchap") or "Front Matter"
            kind_u: Any = "back" if (back_mode or re.search(r"\b(?:Bibliography|References|Index)\b", title_t, re.IGNORECASE)) else "front"
            cur_sec = ir.SectionUnit(
                id=f"{kind_u}_{chap_counter:02d}",
                kind=kind_u,
                number=None,
                title=title_t,
                short_title=short_t,
                rel_slug=f"{kind_u}_{chap_counter:02d}",
            )
            idx += 1
            continue

        # Chapter / Top-level Heading
        m_chap = re.match(r"^\\chapter(\*?)(?:\[([^\]]*)\])?\{", code)
        m_ocr_chap = re.match(r"^\\section\*\{\s*(?:Chapter\s+(\d+)\s*[:.]?\s*)?(.*)\}\s*$", code, re.IGNORECASE) if "Chapter " in code else None
        if m_chap or m_ocr_chap:
            _emit_para()
            _finish_section()
            chap_counter += 1
            if m_chap:
                starred = bool(m_chap.group(1))
                short_t = m_chap.group(2)
                title_t = _extract_cmd_arg(code, r"\\chapter\*?") or ""
            else:
                assert m_ocr_chap is not None
                starred = False
                short_t = None
                title_t = m_ocr_chap.group(2).strip() or f"Chapter {chap_counter}"
            kind: Any = "front" if front_mode else ("back" if back_mode else "chapter")
            if re.search(r"\b(?:Bibliography|References|Index)\b", title_t, re.IGNORECASE):
                kind = "back"
            cur_sec = ir.SectionUnit(
                id=f"ch{chap_counter:02d}" if kind == "chapter" else f"{kind}_{chap_counter:02d}",
                kind=kind,
                number=None if starred else str(chap_counter),
                title=title_t,
                short_title=short_t,
                rel_slug=f"ch{chap_counter:02d}" if kind == "chapter" else f"{kind}_{chap_counter:02d}",
            )
            idx += 1
            continue

        # Unboxed Mathpix \section*{Theorem 1.2.} or \section*{Proof.} or \section*{Exercises}
        m_sec_star = re.match(
            r"^\\section\*\{\s*(Definition|Theorem|Proposition|Lemma|Corollary|Conjecture|Example|Remark|Fact|Axiom|Principle|Notation|Property)\b([^}]*)\}\s*$",
            code,
        )
        if m_sec_star:
            _emit_para()
            kind_tok = _BOX_HEAD_LABELS.get(m_sec_star.group(1).lower(), "theorem")
            tail = m_sec_star.group(2).strip().rstrip(".")
            num_s = tail if re.match(r"^[0-9.]+$", tail) else None
            # Consume following paragraph(s) until next command/section/heading/box/proof
            idx += 1
            box_body_lines: list[tuple[str, int, str]] = []
            while idx < n_lines:
                _, _, nxt_ln = raw_body_lines[idx]
                nxt_c = lexers.strip_tex_comments(nxt_ln).strip()
                if not nxt_c and box_body_lines:
                    # Wait to see if next line continues or starts new heading
                    peek = raw_body_lines[idx + 1][2].strip() if idx + 1 < n_lines else ""
                    if peek.startswith("\\section") or peek.startswith("\\begin") or peek.startswith("Proof"):
                        break
                if re.match(r"^\\(?:chapter|section|subsection|begin\{|end\{document\}|footnotetext)|^Proof\.", nxt_c):
                    break
                box_body_lines.append(raw_body_lines[idx])
                idx += 1
            body_txt = "\n".join(x[2] for x in box_body_lines).strip()
            cur_sec.blocks.append(ir.Box(
                kind=kind_tok,
                number=num_s,
                blocks=[ir.Paragraph(
                    inlines=parse_latex_inlines(body_txt, cur_sec.footnotes),
                    native_fmt="latex",
                    native_source=body_txt,
                    source_file=sf,
                    source_line=sl,
                )],
                source_file=sf,
                source_line=sl,
            ))
            continue

        # Standard \section / \subsection / \subsubsection
        m_sec = re.match(r"^\\(section|subsection|subsubsection)(\*?)(?:\[([^\]]*)\])?\{", code)
        if m_sec:
            _emit_para()
            lvl = {"section": 2, "subsection": 3, "subsubsection": 4}[m_sec.group(1)]
            starred = bool(m_sec.group(2))
            short_t = m_sec.group(3)
            title_t = _extract_cmd_arg(code, rf"\\{m_sec.group(1)}\*?") or ""
            cur_sec.blocks.append(ir.Heading(
                level=lvl, title=title_t, short_title=short_t,
                starred=starred, source_file=sf, source_line=sl,
            ))
            idx += 1
            continue

        nxt_c = raw_body_lines[idx + 1][2] if idx + 1 < n_lines else ""
        if code.startswith((r"\begin{tabular", r"{\small", r"{\footnotesize")) and (r"\begin{tabular" in code or r"\begin{tabular" in nxt_c):
            # Capture full table block up to matching \end{tabular} / \end{tabularx}
            _emit_para()
            tab_lines = [ln]
            t_env = "tabularx" if (r"\begin{tabularx}" in code or r"\begin{tabularx}" in nxt_c) else "tabular"
            if f"\\end{{{t_env}}}" in code:
                idx += 1
            else:
                idx += 1
                while idx < n_lines:
                    cur_t = raw_body_lines[idx][2]
                    if re.match(r"^\\(?:chapter|frontmatter|mainmatter|backmatter)\b", cur_t.strip()):
                        break
                    tab_lines.append(cur_t)
                    if f"\\end{{{t_env}}}" in cur_t:
                        idx += 1
                        break
                    idx += 1
            # Consume trailing `\par` and closing `}` if table started inside `{\small` / `{\footnotesize`
            if code.lstrip().startswith("{"):
                while idx < n_lines and raw_body_lines[idx][2].strip() in ("", r"\par"):
                    idx += 1
                if idx < n_lines and raw_body_lines[idx][2].strip() == "}":
                    idx += 1
            raw_t = "\n".join(tab_lines)
            raw_t = re.sub(r"^\{?\\(?:small|footnotesize|normalsize)\s*", "", raw_t).rstrip("}").strip()
            cur_sec.blocks.append(_parse_table_env(raw_t, sf, sl))
            continue

        # Scoped \footnotetext{\begin{itemize} ...} or \footnotetext[mark]{...}
        if code.startswith(r"\footnotetext"):
            _emit_para()
            chunk_lines: list[str] = []
            depth = 0
            seen_brace = False
            while idx < n_lines:
                c_line = raw_body_lines[idx][2]
                chunk_lines.append(c_line)
                for ch in lexers.strip_tex_comments(c_line):
                    if ch == "{":
                        depth += 1
                        seen_brace = True
                    elif ch == "}":
                        depth -= 1
                idx += 1
                if seen_brace and depth <= 0:
                    break
            block_fn = "\n".join(chunk_lines)
            for m_it in re.finditer(r"\\item(?:\[([^\]]*)\])?\s*(.+?)(?=\\item|\s*\\end\{itemize\}|\Z)", block_fn, re.DOTALL):
                marker = (m_it.group(1) or "*").strip().strip("$")
                cur_sec.footnotes[marker] = re.sub(r"\s+", " ", m_it.group(2)).strip()
            if not cur_sec.footnotes or r"\item" not in block_fn:
                fn_body = _extract_cmd_arg(block_fn, r"\\footnotetext")
                if fn_body:
                    cur_sec.footnotes[str(len(cur_sec.footnotes) + 1)] = fn_body
            continue

        # \cummingssecfootnote{...} as standalone line
        if code.startswith(r"\cummingssecfootnote"):
            _emit_para()
            fn_txt = _extract_cmd_arg(code, r"\\cummingssecfootnote")
            if fn_txt:
                cur_sec.blocks.append(ir.Paragraph(
                    inlines=[ir.Footnote(children=parse_latex_inlines(fn_txt, cur_sec.footnotes))],
                    native_fmt="latex", native_source=code,
                    source_file=sf, source_line=sl,
                ))
            idx += 1
            continue

        # Display math blocks \[...\] or $$...$$
        if code.startswith(r"\[") or code.startswith("$$"):
            _emit_para()
            delim_close = r"\]" if code.startswith(r"\[") else "$$"
            m_lines: list[str] = [ln]
            if delim_close not in code[2:]:
                idx += 1
                while idx < n_lines:
                    m_lines.append(raw_body_lines[idx][2])
                    if delim_close in raw_body_lines[idx][2]:
                        idx += 1
                        break
                    idx += 1
            else:
                idx += 1
            raw_m = "\n".join(m_lines).strip()
            inner_m = raw_m[2:-2].strip() if raw_m.endswith(delim_close) else raw_m[2:].strip()
            lbl = _extract_cmd_arg(inner_m, r"\\label")
            cur_sec.blocks.append(ir.MathDisplay(
                body=inner_m, dialect="latex", env="displaymath", label=lbl,
                source_file=sf, source_line=sl,
            ))
            continue

        # Standalone \includegraphics[...] line -> Figure
        if re.match(r"^\\includegraphics(?:\[[^\]]*\])?\{", code):
            _emit_para()
            m_img = re.match(r"^\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", code)
            if m_img:
                mapped = _find_contained_image(
                    m_img.group(1), source_file_dir=root_dir / pathlib.Path(sf).parent,
                    input_root=root_dir, graphics_paths=graphics_paths, image_map=image_map,
                )
                if mapped:
                    cur_sec.blocks.append(ir.Figure(images=[mapped], source_file=sf, source_line=sl))
                else:
                    review_items.append(ir.ReviewItem(
                        category="lint_error", code="missing_image",
                        message=f"Referenced image not found: {m_img.group(1)}",
                        action="Copy missing image into images/ or fix path.",
                        file=sf, line=sl, snippet=code[:120],
                    ))
            idx += 1
            continue

        # \begin{env}...\end{env} blocks
        m_env = re.match(r"^\\begin\{([^}]+)\}(.*)$", code)
        if m_env:
            _emit_para()
            env = m_env.group(1).strip()
            rest_first = m_env.group(2).strip()
            env_lines = [rest_first] if rest_first else []
            nest = 1
            if re.search(rf"\\end\{{{re.escape(env)}\}}", rest_first):
                nest = 0
                idx += 1
            else:
                idx += 1
                while idx < n_lines and nest > 0:
                    cur_ln = raw_body_lines[idx][2]
                    cur_c = lexers.strip_tex_comments(cur_ln)
                    nest += len(re.findall(rf"\\begin\{{{re.escape(env)}\}}", cur_c))
                    nest -= len(re.findall(rf"\\end\{{{re.escape(env)}\}}", cur_c))
                    if nest <= 0:
                        # Strip final \end{env}
                        cleaned_end = re.sub(rf"\\end\{{{re.escape(env)}\}}.*$", "", cur_ln).rstrip()
                        if cleaned_end:
                            env_lines.append(cleaned_end)
                        idx += 1
                        break
                    env_lines.append(cur_ln)
                    idx += 1

            env_body = "\n".join(env_lines).strip()
            # Clean trailing \end{env} if inline close
            if nest == 0 and env_lines and env_lines[-1].endswith(f"\\end{{{env}}}"):
                env_body = env_body[: -len(f"\\end{{{env}}}")].strip()

            # Leading optional [...]
            opt_arg = ""
            if env_body.startswith("["):
                opt_arg, after_pos = lexers.read_balanced(env_body, 0, "[", "]")
                if after_pos != -1:
                    env_body = env_body[after_pos:].lstrip()

            if env in env_aliases:
                canon_kind = env_aliases[env]
                num, name, head, lbl, brk = _parse_latex_box_opts(opt_arg)
                if lbl is None:
                    # Search for \label ONLY at top level of box body (never steal from nested math/fig/table)
                    outer_only = re.sub(
                        r"\\begin\{(equation\*?|align\*?|gather\*?|multline\*?|figure\*?|cummingsfig|table\*?|cummingstable)\}.*?\\end\{\1\}",
                        " ",
                        env_body,
                        flags=re.DOTALL,
                    )
                    lbl = _extract_cmd_arg(outer_only, r"\\label")
                    if lbl:
                        env_body = re.sub(r"\\label\{" + re.escape(lbl) + r"\}\s*", "", env_body, count=1)
                if auto_number and num is None and canon_kind not in ir.UNNUMBERED_BOX_KINDS:
                    num = None
                cur_sec.blocks.append(ir.Box(
                    kind=canon_kind, number=num, name=name, head=head, label=lbl, breakable=brk,
                    blocks=_lift_inline_lists_in_blocks(_split_inner_latex_blocks(env_body, sf, sl, cur_sec.footnotes), sf, sl, cur_sec.footnotes),
                    source_file=sf, source_line=sl,
                ))
            elif env in ("proof", "cummingsproof", "cummingsproof*", "fakeproof", "solution", "proofidea", "proofsketch", "scratchwork", "proofoutline"):
                v_map = {
                    "proof": "proof", "cummingsproof": "proof", "cummingsproof*": "proof",
                    "fakeproof": "fake", "solution": "solution", "proofidea": "idea",
                    "proofsketch": "sketch", "scratchwork": "scratch", "proofoutline": "outline",
                }
                clean_p = _strip_trailing_qed_latex(env_body)
                cur_sec.blocks.append(ir.Proof(
                    variant=v_map[env],
                    label_text=opt_arg or None,
                    starred=(env == "cummingsproof*"),
                    blocks=_split_inner_latex_blocks(clean_p, sf, sl, cur_sec.footnotes),
                    source_file=sf, source_line=sl,
                ))
            elif env in ("equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*"):
                lbl = _extract_cmd_arg(env_body, r"\\label")
                cur_sec.blocks.append(ir.MathDisplay(
                    body=env_body, dialect="latex", env=env, label=lbl,
                    source_file=sf, source_line=sl,
                ))
            elif env in ("figure", "figure*", "cummingsfig"):
                imgs: list[str] = []
                for mg in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", env_body):
                    mp = _find_contained_image(
                        mg.group(1), source_file_dir=root_dir / pathlib.Path(sf).parent,
                        input_root=root_dir, graphics_paths=graphics_paths, image_map=image_map,
                    )
                    if mp:
                        imgs.append(mp)
                cap = _extract_cmd_arg(env_body, r"\\caption") or _extract_cmd_arg(env_body, r"\\cummingsfigcaption") or ""
                lbl = _extract_cmd_arg(env_body, r"\\label")
                native_body = env_body if (not imgs and re.search(r"\\begin\{(?:tikzpicture|tikzcd)\}", env_body)) else None
                if imgs or native_body or cap:
                    cur_sec.blocks.append(ir.Figure(
                        images=imgs, caption=cap, label=lbl, native_latex_body=native_body,
                        source_file=sf, source_line=sl,
                    ))
            elif env in ("table", "table*", "cummingstable", "tabular", "tabularx"):
                full_t = f"\\begin{{{env}}}\n{env_body}\n\\end{{{env}}}"
                cur_sec.blocks.append(_parse_table_env(full_t, sf, sl))
            elif env in ("itemize", "enumerate", "description", "subexlist", "numlist", "romanlist"):
                items: list[ir.ListItem] = []
                for m_it in re.finditer(r"\\item(?:\[([^\]]*)\])?\s*(.*?)(?=\\item(?:\[|\s)|\Z)", env_body, re.DOTALL):
                    it_txt = m_it.group(2).strip()
                    items.append(ir.ListItem(
                        marker=m_it.group(1),
                        blocks=[ir.Paragraph(
                            inlines=parse_latex_inlines(it_txt, cur_sec.footnotes),
                            native_fmt="latex", native_source=it_txt,
                            source_file=sf, source_line=sl,
                        )],
                    ))
                cur_sec.blocks.append(ir.ListBlock(
                    kind=env,
                    items=items,
                    label_style=_extract_enum_label_style(opt_arg, env),
                    source_file=sf,
                    source_line=sl,
                ))
            elif env in ("verbatim", "lstlisting", "minted", "Verbatim"):
                cur_sec.blocks.append(ir.CodeBlock(language=opt_arg or "", code=env_body, source_file=sf, source_line=sl))
            elif env in ("exercises", "exercises*"):
                is_inline = env == "exercises*" or env_body.startswith("*")
                if env_body.startswith("*"):
                    env_body = env_body[1:].lstrip()
                    if env_body.startswith("["):
                        _, after_sup = lexers.read_balanced(env_body, 0, "[", "]")
                        if after_sup != -1:
                            env_body = env_body[after_sup:].lstrip()
                ex_items: list[ir.ExerciseItem] = []
                # Split by \exercise or \item
                ex_chunks = re.split(r"\\exercise(\*?)(?:\[([^\]]*)\])?", env_body)
                if len(ex_chunks) > 1:
                    k = 1
                    while k + 2 < len(ex_chunks):
                        st = bool(ex_chunks[k])
                        enum_s = ex_chunks[k + 1]
                        ebody = ex_chunks[k + 2].strip()
                        ex_items.append(ir.ExerciseItem(
                            number=enum_s, starred=st,
                            blocks=_split_inner_latex_blocks(ebody, sf, sl, cur_sec.footnotes),
                        ))
                        k += 3
                else:
                    ex_body_inner = env_body.strip()
                    m_wrap_list = re.match(
                        r"^\\begin\{(enumerate|itemize)\}(?:\[[^\]]*\])?(.*)\\end\{\1\}\s*\Z",
                        ex_body_inner,
                        re.DOTALL,
                    )
                    if m_wrap_list:
                        ex_body_inner = m_wrap_list.group(2)
                    for m_it in re.finditer(r"\\item(?:\[([^\]]*)\])?\s*(.*?)(?=\\item(?:\[|\s)|\Z)", ex_body_inner, re.DOTALL):
                        ebody = m_it.group(2).strip()
                        if ebody:
                            ex_items.append(ir.ExerciseItem(
                                number=m_it.group(1), starred=False,
                                blocks=_split_inner_latex_blocks(ebody, sf, sl, cur_sec.footnotes),
                            ))
                cur_sec.blocks.append(ir.ExerciseBlock(inline=is_inline, items=ex_items, source_file=sf, source_line=sl))
            elif env == "thebibliography":
                bib_entries: list[tuple[str, str]] = []
                for m_bi in re.finditer(r"\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}\s*(.*?)(?=\\bibitem|\Z)", env_body, re.DOTALL):
                    bib_entries.append((m_bi.group(1).strip(), re.sub(r"\s+", " ", m_bi.group(2)).strip()))
                cur_sec.blocks.append(ir.BibSection(entries=bib_entries, source_file=sf, source_line=sl))
            elif env == "theindex":
                idx_entries = [l.strip() for l in env_body.splitlines() if l.strip()]
                cur_sec.blocks.append(ir.IndexSection(entries=idx_entries, source_file=sf, source_line=sl))
            else:
                # Preserve unrecognized custom environments verbatim inside RawPassThrough
                full_raw = f"\\begin{{{env}}}" + (f"[{opt_arg}]" if opt_arg else "") + f"\n{env_body}\n\\end{{{env}}}"
                cur_sec.blocks.append(ir.RawPassThrough(fmt="latex", content=full_raw, reason=f"unrecognized_env:{env}", source_file=sf, source_line=sl))
                if env not in ("center", "quote", "quotation", "multicols"):
                    review_items.append(ir.ReviewItem(
                        category="raw_passthrough", code=f"unrecognized_env:{env}",
                        message=f"Unrecognized LaTeX environment `\\begin{{{env}}}` kept verbatim.",
                        action=f"Verify `\\begin{{{env}}}` macro exists in `cummings-adapter.sty` or convert manually for Typst.",
                        file=sf, line=sl, snippet=full_raw[:200],
                    ))
            continue

        # Bibliography commands
        if code.startswith((r"\bibliography{", r"\printbibliography")):
            _emit_para()
            b_arg = _extract_cmd_arg(code, r"\\bibliography")
            if b_arg:
                for b in b_arg.split(","):
                    bn = b.strip()
                    if not bn.endswith(".bib"):
                        bn += ".bib"
                    if bn not in meta.bib_files:
                        meta.bib_files.append(bn)
            cur_sec.blocks.append(ir.BibSection(bib_files=list(meta.bib_files), source_file=sf, source_line=sl))
            idx += 1
            continue

        if code == r"\printindex":
            _emit_para()
            cur_sec.blocks.append(ir.IndexSection(entries=[], is_static_ocr=False, source_file=sf, source_line=sl))
            idx += 1
            continue

        # Paragraph boundary on blank line
        if not ln.strip():
            _emit_para()
            idx += 1
            continue

        para_buf.append((sf, sl, ln))
        idx += 1

    _emit_para()
    _finish_section()
    if not sections:
        sections.append(ir.SectionUnit(id="ch01", kind="chapter", title=meta.title, rel_slug="ch01"))

    return ir.Document(
        metadata=meta,
        sections=sections,
        images=image_map,
        source_format="latex",
        source_files=source_files,
        review_items=review_items,
    )

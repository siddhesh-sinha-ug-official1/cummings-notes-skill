# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Target emitters: canonical IR -> LaTeX v5.2 & Typst v5.2 + db/*.json."""

from __future__ import annotations

import pathlib
import re
import shutil
from typing import Any

from . import io_safe, ir, lexers, math_bridge, parse_latex

_UNSAFE_TEX_LINE_RE = lexers.UNSAFE_TEX_RE

_UNICODE_PROSE_TO_TEX: dict[str, str] = {
    "∀": r"$\forall$",
    "∃": r"$\exists$",
    "∈": r"$\in$",
    "∉": r"$\notin$",
    "⊆": r"$\subseteq$",
    "⊂": r"$\subset$",
    "∪": r"$\cup$",
    "∩": r"$\cap$",
    "∅": r"$\emptyset$",
    "∞": r"$\infty$",
    "ℝ": r"$\mathbb{R}$",
    "ℤ": r"$\mathbb{Z}$",
    "ℕ": r"$\mathbb{N}$",
    "ℚ": r"$\mathbb{Q}$",
    "ℂ": r"$\mathbb{C}$",
    "≤": r"$\le$",
    "≥": r"$\ge$",
    "≠": r"$\ne$",
    "≈": r"$\approx$",
    "≡": r"$\equiv$",
    "→": r"$\to$",
    "↦": r"$\mapsto$",
    "⇒": r"$\Rightarrow$",
    "⇔": r"$\Leftrightarrow$",
    "±": r"$\pm$",
    "×": r"$\times$",
    "·": r"$\cdot$",
    "°": r"$^\circ$",
    "α": r"$\alpha$",
    "β": r"$\beta$",
    "γ": r"$\gamma$",
    "δ": r"$\delta$",
    "ε": r"$\varepsilon$",
    "θ": r"$\theta$",
    "λ": r"$\lambda$",
    "μ": r"$\mu$",
    "π": r"$\pi$",
    "σ": r"$\sigma$",
    "φ": r"$\varphi$",
    "ω": r"$\omega$",
    "Δ": r"$\Delta$",
    "Σ": r"$\Sigma$",
    "Π": r"$\Pi$",
    "Ω": r"$\Omega$",
    "²": r"$^2$",
    "³": r"$^3$",
    "□": r"$\square$",
}

_UNICODE_TYPO_MAP: dict[str, str] = {
    "\u2014": "---",
    "\u2013": "--",
    "\u201c": "``",
    "\u201d": "''",
    "\u2018": "`",
    "\u2019": "'",
    "\u00a0": "~",
    "\u2026": r"\ldots{}",
}

_PROOF_ENV_TEX = {
    "proof": "cummingsproof",
    "fake": "fakeproof",
    "idea": "proofidea",
    "sketch": "proofsketch",
    "scratch": "scratchwork",
    "solution": "solution",
    "outline": "proofoutline",
}

_PROOF_FN_TYPST = {
    "proof": "cummings_proof",
    "fake": "fake_proof",
    "idea": "proof_idea",
    "sketch": "proof_sketch",
    "scratch": "scratch_work",
    "solution": "solution",
    "outline": "proof_outline",
}


def _strip_manual_fig_prefix(cap: str) -> str:
    return re.sub(r"^(?:Figure|Fig\.?)\s+[0-9A-Za-z.\-]+:\s*", "", cap.strip())


def _safe_tex_fragment(raw: str) -> str:
    """Neutralize dangerous TeX file I/O primitives inside user fragments without breaking braces."""
    return _UNSAFE_TEX_LINE_RE.sub(r"\\relax ", raw)


def _prose_str_to_latex(text: str) -> str:
    """Escape plain Unicode prose (including Unicode math symbols) safely for pdfLaTeX."""
    out: list[str] = []
    for ch in text:
        if ch in _UNICODE_TYPO_MAP:
            out.append(_UNICODE_TYPO_MAP[ch])
        elif ch in _UNICODE_PROSE_TO_TEX:
            out.append(_UNICODE_PROSE_TO_TEX[ch])
        else:
            out.append(io_safe.escape_latex_text(ch))
    return "".join(out)


def _render_latex_text_preserving_inline_math(text: str, *, allow_raw_latex: bool) -> str:
    """Render titles/headings/captions without escaping `$...$` segments."""
    cleaned = _safe_tex_fragment(text.strip())
    if allow_raw_latex:
        return cleaned
    parts = re.split(r"(\$[^$\n]+\$)", cleaned)
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        if p.startswith("$") and p.endswith("$") and len(p) >= 2:
            out.append(p)
        else:
            out.append(_prose_str_to_latex(p))
    return "".join(out)


def _patch_footnotemarks_latex(src: str, footnotes: dict[str, str]) -> str:
    if not footnotes:
        return src

    def _repl_fnm(m: re.Match[str]) -> str:
        key = (m.group(1) or m.group(2) or "").strip()
        if key and key in footnotes:
            return f"\\footnote{{{footnotes[key]}}}"
        return m.group(0)

    src = re.sub(r"\\footnotemark(?:\[([^\]]*)\])?(?:\{([^}]*)\})?", _repl_fnm, src)

    def _repl_sup(m: re.Match[str]) -> str:
        key = m.group(1).strip()
        if key in footnotes:
            return f"\\footnote{{{footnotes[key]}}}"
        return m.group(0)

    return re.sub(r"\\textsuperscript\{([^}]+)\}", _repl_sup, src)


def _render_latex_inlines(
    inlines: list[ir.Inline],
    review_items: list[ir.ReviewItem],
    sf: str,
    sl: int,
) -> str:
    out: list[str] = []
    for node in inlines:
        if isinstance(node, ir.Text):
            out.append(_prose_str_to_latex(node.value))
        elif isinstance(node, ir.Emph):
            out.append(f"\\emph{{{_render_latex_inlines(node.children, review_items, sf, sl)}}}")
        elif isinstance(node, ir.Strong):
            out.append(f"\\textbf{{{_render_latex_inlines(node.children, review_items, sf, sl)}}}")
        elif isinstance(node, ir.Underline):
            out.append(f"\\underline{{{_render_latex_inlines(node.children, review_items, sf, sl)}}}")
        elif isinstance(node, ir.Code):
            out.append(f"\\texttt{{{io_safe.escape_latex_text(node.value)}}}")
        elif isinstance(node, ir.MathInline):
            if node.dialect == "typst":
                conv, ok, reason = math_bridge.translate_math(node.body, "typst", "latex", display=False)
                if ok:
                    out.append(f"${_safe_tex_fragment(conv)}$")
                else:
                    review_items.append(ir.ReviewItem(
                        category="untranslatable_math",
                        code=f"math_t2l_inline:{reason or 'unsupported'}",
                        message=f"Could not mechanically translate Typst inline math to LaTeX ({reason}).",
                        action="Replace inline #cummingsrawmathinline placeholder with native LaTeX math.",
                        file=sf, line=sl, snippet=node.body[:120],
                    ))
                    out.append(f"\\cummingsrawmathinline{{{io_safe.escape_latex_text(reason or 'unsupported')}}}{{{io_safe.escape_latex_text(node.body)}}}")
            else:
                out.append(f"${_safe_tex_fragment(node.body)}$")
        elif isinstance(node, ir.Link):
            safe_u = io_safe.escape_latex_text(node.url)
            safe_l = _prose_str_to_latex(node.label)
            out.append(f"\\href{{{safe_u}}}{{{safe_l}}}" if node.url else safe_l)
        elif isinstance(node, ir.Ref):
            out.append(f"\\ref{{{node.target}}}")
        elif isinstance(node, ir.Cite):
            note = f"[{_prose_str_to_latex(node.note)}]" if node.note else ""
            out.append(f"\\cite{note}{{{', '.join(node.keys)}}}")
        elif isinstance(node, ir.Footnote):
            out.append(f"\\footnote{{{_render_latex_inlines(node.children, review_items, sf, sl)}}}")
        elif isinstance(node, ir.ImageInline):
            out.append(f"\\includegraphics[height=1.2em,keepaspectratio]{{{node.src}}}")
        elif isinstance(node, ir.LineBreak):
            out.append("\\\\\n")
        elif isinstance(node, ir.RawInline):
            if node.fmt == "latex":
                out.append(_safe_tex_fragment(node.content))
            else:
                out.append(f"\\cummingsrawmathinline{{raw_{node.fmt}}}{{{io_safe.escape_latex_text(node.content)}}}")
    return "".join(out)


def _format_latex_box_opts(box: ir.Box, allow_raw_latex: bool) -> str:
    opts: list[str] = []
    use_kv = any(v is not None for v in (box.number, box.head, box.label, box.breakable))
    if not use_kv and box.name is not None:
        raw_n = _render_latex_text_preserving_inline_math(box.name, allow_raw_latex=allow_raw_latex)
        if not any(ch in raw_n for ch in (",", "=", "[", "]")) and raw_n != "breakable":
            return f"[{raw_n}]"
        use_kv = True

    if box.number is not None:
        opts.append(f"num={{{_safe_tex_fragment(box.number)}}}")
    if box.head is not None:
        opts.append(f"head={{{_render_latex_text_preserving_inline_math(box.head, allow_raw_latex=allow_raw_latex)}}}")
    if box.name is not None:
        opts.append(f"name={{{_render_latex_text_preserving_inline_math(box.name, allow_raw_latex=allow_raw_latex)}}}")
    if box.label:
        safe_lbl = box.label.strip()
        if any(ch in safe_lbl for ch in (",", "=", "[", "]")):
            opts.append(f"label={{{safe_lbl}}}")
        else:
            opts.append(f"label={safe_lbl}")
    if box.breakable is True:
        opts.append("breakable=true")
    elif box.breakable is False:
        opts.append("breakable=false")
    return "[" + ", ".join(opts) + "]" if opts else ""


_CONTINUATION_LEAD_RE = re.compile(r"^(?:[a-z]|[,;]|(?:or|and|where|with|for|such\s+that)\b)")


def _para_starts_continuation(blk: ir.Paragraph) -> bool:
    if blk.native_source:
        head = blk.native_source.lstrip()
    else:
        parts: list[str] = []
        for n in blk.inlines:
            val = getattr(n, "value", None)
            if isinstance(val, str) and val:
                parts.append(val)
                break
            ch = getattr(n, "children", None)
            if ch:
                for c in ch:
                    cv = getattr(c, "value", None)
                    if isinstance(cv, str) and cv:
                        parts.append(cv)
                        break
                if parts:
                    break
        head = "".join(parts).lstrip()
    return bool(_CONTINUATION_LEAD_RE.match(head))


def _needs_blank_between_latex_blocks(prev_blk: ir.Block, next_blk: ir.Block) -> bool:
    if isinstance(prev_blk, ir.Connective) or isinstance(next_blk, ir.Connective):
        return False
    if isinstance(prev_blk, ir.Paragraph) and isinstance(next_blk, (ir.MathDisplay, ir.ListBlock)):
        return False
    if isinstance(prev_blk, ir.MathDisplay) and isinstance(next_blk, ir.Paragraph):
        if prev_blk.body.rstrip().endswith((",", ";")) or _para_starts_continuation(next_blk):
            return False
    return True


def _pedagogical_review_item(
    code: str,
    message: str,
    action: str,
    snippet: str,
    *,
    emitted_file: str,
    line: int,
) -> ir.ReviewItem:
    return ir.ReviewItem(
        category="pedagogical_structure",
        code=code,
        severity="info",
        message=message,
        action=action,
        file=emitted_file,
        line=line,
        snippet=snippet,
    )


def _dense_iff_review_item(kind: str, hit: dict[str, str], *, emitted_file: str, line: int) -> ir.ReviewItem:
    return _pedagogical_review_item(
        "dense_iff_statement",
        f"{kind.title()} box {hit['reason']}; structure equivalent conditions cleanly as numbered statements (1) and (2) with (1) <=> (2).",
        "Hoist shared hypotheses and bound variables above a numbered list (\\begin{enumerate}[label={(\\arabic*)}] or #enum(numbering: \"(1)\")), state (1) and (2) explicitly with $(1) \\iff (2)$, and pair with \\proofstep{$(1) \\Rightarrow (2)$.} / \\proofstep{$(2) \\Rightarrow (1)$.} in the proof.",
        hit["snippet"],
        emitted_file=emitted_file,
        line=line,
    )


def _collect_pedagogical_reviews_for_block(
    blk: ir.Block,
    rendered_lines: list[str],
    *,
    fmt: str,
    emitted_file: str,
    line: int,
    prev_box_has_iff: bool = False,
    out: list[ir.ReviewItem],
) -> None:
    inner_txt = "\n".join(rendered_lines[1:-1]) if len(rendered_lines) >= 2 else "\n".join(rendered_lines)
    if isinstance(blk, ir.Box):
        iff_hit = lexers.detect_dense_iff_box(blk.kind, inner_txt, fmt=fmt)
        if iff_hit:
            out.append(_dense_iff_review_item(blk.kind, iff_hit, emitted_file=emitted_file, line=line))
        sdef_hit = lexers.detect_splittable_definition_condition(blk.kind, inner_txt, fmt=fmt)
        if sdef_hit:
            out.append(_pedagogical_review_item(
                "splittable_definition_condition",
                f"Definition box {sdef_hit['reason']}.",
                "Evaluate formatting with \\cummingsconnective{if} (#cummings_connective[if] in Typst) separating definiendum and condition.",
                sdef_hit["snippet"],
                emitted_file=emitted_file,
                line=line,
            ))
        def_hit = lexers.detect_unhighlighted_definiendum(blk.kind, inner_txt, fmt=fmt)
        if def_hit:
            out.append(_pedagogical_review_item(
                "unhighlighted_definiendum",
                f"Definition box {def_hit['reason']}.",
                "Highlight the defined term cleanly with \\emph{...} or \\textbf{...} (#emph[...] / #strong[...] in Typst).",
                def_hit["snippet"],
                emitted_file=emitted_file,
                line=line,
            ))
        for adj in lexers.detect_adjacent_formulas(inner_txt, fmt=fmt):
            out.append(_pedagogical_review_item(
                "adjacent_formulas",
                "Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                "Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                adj["snippet"],
                emitted_file=emitted_file,
                line=line,
            ))
    elif isinstance(blk, ir.Proof):
        prf_hit = lexers.detect_unstructured_multipart_proof(inner_txt, fmt=fmt, prev_box_has_iff=prev_box_has_iff)
        if prf_hit:
            out.append(_pedagogical_review_item(
                "unstructured_multipart_proof",
                f"Proof {prf_hit['reason']}.",
                "Signpost each part linearly using \\begin{description} (\\item[N1.] ...) or \\proofstep{$(1) \\Rightarrow (2)$.} / \\proofstep{Case 1.} preserving author wording.",
                prf_hit["snippet"],
                emitted_file=emitted_file,
                line=line,
            ))
        for adj in lexers.detect_adjacent_formulas(inner_txt, fmt=fmt):
            out.append(_pedagogical_review_item(
                "adjacent_formulas",
                "Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                "Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                adj["snippet"],
                emitted_file=emitted_file,
                line=line,
            ))
    elif isinstance(blk, ir.Paragraph):
        para_txt = "\n".join(rendered_lines)
        for pdef in lexers.detect_inline_prose_definiendum(para_txt, fmt=fmt):
            out.append(_pedagogical_review_item(
                "unhighlighted_prose_definiendum",
                f"Paragraph {pdef['reason']}.",
                "Highlight the defined concept cleanly with \\emph{...} or \\textbf{...} (#emph[...] / #strong[...] in Typst).",
                pdef["snippet"],
                emitted_file=emitted_file,
                line=line + max(0, pdef["line"] - 1),
            ))
        for adj in lexers.detect_adjacent_formulas(para_txt, fmt=fmt):
            out.append(_pedagogical_review_item(
                "adjacent_formulas",
                "Knuth Rule #1: adjacent formulas separated only by comma without bridging word.",
                "Insert a short bridging word (`then`, `where`, `we have`) or explicit \\quad between formulas.",
                adj["snippet"],
                emitted_file=emitted_file,
                line=line + max(0, adj["line"] - 1),
            ))


def _render_latex_block(
    blk: ir.Block,
    *,
    doc: ir.Document,
    footnotes: dict[str, str],
    review_items: list[ir.ReviewItem],
) -> list[str]:
    sf = blk.source_file
    sl = blk.source_line
    from_tex = doc.source_format == "latex"

    if isinstance(blk, ir.Heading):
        cmd = {2: "section", 3: "subsection", 4: "subsubsection"}.get(blk.level, "subsubsection")
        star = "*" if blk.starred else ""
        title_s = _render_latex_text_preserving_inline_math(blk.title, allow_raw_latex=from_tex)
        if blk.short_title and not blk.starred:
            short_s = _render_latex_text_preserving_inline_math(blk.short_title, allow_raw_latex=from_tex)
            return [f"\\{cmd}[{short_s}]{{{title_s}}}"]
        return [f"\\{cmd}{star}{{{title_s}}}"]

    if isinstance(blk, ir.Paragraph):
        if blk.native_fmt == "latex" and blk.native_source:
            body = _patch_footnotemarks_latex(_safe_tex_fragment(blk.native_source.strip()), footnotes)
            return [body]
        return [_render_latex_inlines(blk.inlines, review_items, sf, sl)]

    if isinstance(blk, ir.MathDisplay):
        body = _safe_tex_fragment(blk.body.strip())
        if blk.dialect == "typst":
            conv, ok, reason = math_bridge.translate_math(blk.body.strip(), "typst", "latex", display=True)
            if not ok:
                review_items.append(ir.ReviewItem(
                    category="untranslatable_math",
                    code=f"math_t2l_display:{reason or 'unsupported'}",
                    message=f"Could not translate Typst display math to LaTeX ({reason}).",
                    action="Rewrite \\cummingsrawmathtodo block using native LaTeX math.",
                    file=sf, line=sl, snippet=blk.body.strip()[:160],
                ))
                return [f"\\cummingsrawmathtodo{{{io_safe.escape_latex_text(reason or 'unsupported')}}}{{{io_safe.escape_latex_text(blk.body.strip())}}}"]
            body = _safe_tex_fragment(conv)
        lbl_line = f"\\label{{{blk.label}}}\n" if blk.label and "\\label{" not in body else ""
        if blk.env in ("equation", "equation*", "align", "align*", "gather", "gather*", "multline", "multline*"):
            return [f"\\begin{{{blk.env}}}\n{lbl_line}{body}\n\\end{{{blk.env}}}"]
        if blk.tag and "\\tag{" not in body:
            body = f"{body} \\tag{{{io_safe.escape_latex_text(blk.tag)}}}"
        return [f"\\[\n{body}\n\\]"]

    if isinstance(blk, ir.Box):
        opt = _format_latex_box_opts(blk, allow_raw_latex=from_tex)
        lines = [f"\\begin{{{blk.kind}}}{opt}"]
        for idx_c, child in enumerate(blk.blocks):
            if idx_c > 0 and _needs_blank_between_latex_blocks(blk.blocks[idx_c - 1], child):
                lines.append("")
            lines.extend(_render_latex_block(child, doc=doc, footnotes=footnotes, review_items=review_items))
        lines.append(f"\\end{{{blk.kind}}}")
        return lines

    if isinstance(blk, ir.Proof):
        if blk.variant == "proof" and blk.starred:
            env = "cummingsproof*"
        else:
            env = _PROOF_ENV_TEX.get(blk.variant, "cummingsproof")
        opt = f"[{_render_latex_text_preserving_inline_math(blk.label_text, allow_raw_latex=from_tex)}]" if blk.label_text else ""
        lines = [f"\\begin{{{env}}}{opt}"]
        for idx_c, child in enumerate(blk.blocks):
            if idx_c > 0 and _needs_blank_between_latex_blocks(blk.blocks[idx_c - 1], child):
                lines.append("")
            lines.extend(_render_latex_block(child, doc=doc, footnotes=footnotes, review_items=review_items))
        lines.append(f"\\end{{{env}}}")
        return lines

    if isinstance(blk, ir.ProofStep):
        return [f"\\proofstep{{{_render_latex_text_preserving_inline_math(blk.title, allow_raw_latex=from_tex)}}}"]

    if isinstance(blk, ir.MarginNote):
        content = _safe_tex_fragment(blk.content) if blk.native_fmt == "latex" else _prose_str_to_latex(blk.content)
        v_opt = f"[{blk.vshift}]" if blk.vshift else ""
        return [f"\\cummingsmarginnote{v_opt}{{{content}}}"]

    if isinstance(blk, ir.UpsideDown):
        content = _safe_tex_fragment(blk.content) if blk.native_fmt == "latex" else _prose_str_to_latex(blk.content)
        return [f"\\cummingsupsidedown{{{content}}}"]

    if isinstance(blk, ir.Figure):
        if blk.native_latex_body and not blk.images:
            body_fig = _safe_tex_fragment(blk.native_latex_body)
            return [f"\\begin{{cummingsfig}}\n{body_fig}\n\\end{{cummingsfig}}"]
        lines = ["\\begin{cummingsfig}"]
        w_hint = blk.width_hint or "0.78\\linewidth"
        for im in blk.images:
            lines.append(f"  \\includegraphics[width={w_hint},keepaspectratio]{{{im}}}")
        if blk.caption:
            cap_clean = _strip_manual_fig_prefix(blk.caption)
            cap_tex = _render_latex_text_preserving_inline_math(cap_clean, allow_raw_latex=from_tex)
            if blk.short_caption:
                sc_tex = _render_latex_text_preserving_inline_math(_strip_manual_fig_prefix(blk.short_caption), allow_raw_latex=from_tex)
                lines.append(f"  \\cummingsfigcaption[{sc_tex}]{{{cap_tex}}}")
            else:
                lines.append(f"  \\cummingsfigcaption{{{cap_tex}}}")
        if blk.label:
            lines.append(f"  \\label{{{blk.label}}}")
        lines.append("\\end{cummingsfig}")
        return lines

    if isinstance(blk, ir.Table):
        if blk.raw_fallback and blk.raw_dialect == "latex":
            raw_t = _safe_tex_fragment(blk.raw_fallback)
            if "\\begin{cummingstable}" in raw_t:
                return [raw_t]
            return [f"\\begin{{cummingstable}}\n{raw_t}\n\\end{{cummingstable}}"]
        cols = max(len(blk.headers), max((len(r) for r in blk.rows), default=1), 1)
        spec = "".join(blk.alignments[:cols]).ljust(cols, "l")
        lines = ["\\begin{cummingstable}", f"\\begin{{tabular}}{{{spec}}}", "\\toprule"]
        if blk.headers:
            hdr = " & ".join(
                f"\\textbf{{{_render_latex_text_preserving_inline_math(c, allow_raw_latex=from_tex)}}}"
                for c in blk.headers
            )
            lines.append(f"{hdr} \\\\")
            lines.append("\\midrule")
        for row in blk.rows:
            padded = list(row) + [""] * max(0, cols - len(row))
            r_tex = " & ".join(
                _render_latex_text_preserving_inline_math(c, allow_raw_latex=from_tex) for c in padded[:cols]
            )
            lines.append(f"{r_tex} \\\\")
        lines.extend(["\\bottomrule", "\\end{tabular}"])
        if blk.caption:
            cap_t = _render_latex_text_preserving_inline_math(_strip_manual_fig_prefix(blk.caption), allow_raw_latex=from_tex)
            lines.append(f"\\par\\smallskip\\noindent\\textit{{{cap_t}}}")
        if blk.label:
            lines.append(f"\\label{{{blk.label}}}")
        lines.append("\\end{cummingstable}")
        return lines

    if isinstance(blk, ir.ListBlock):
        env = blk.kind if blk.kind in ("itemize", "enumerate", "description", "subexlist", "numlist", "romanlist") else "itemize"
        enum_opt = f"[label={{{blk.label_style}}}]" if (env == "enumerate" and blk.label_style) else ""
        lines = [f"\\begin{{{env}}}{enum_opt}"]
        if env in ("enumerate", "numlist") and blk.start > 1:
            lines.append(f"  \\setcounter{{enumi}}{{{blk.start - 1}}}")
        for it in blk.items:
            marker = f"[{_render_latex_text_preserving_inline_math(it.marker, allow_raw_latex=from_tex)}]" if it.marker else ""
            item_lines: list[str] = []
            for c in it.blocks:
                item_lines.extend(_render_latex_block(c, doc=doc, footnotes=footnotes, review_items=review_items))
            joined_it = "\n  ".join(item_lines) if item_lines else ""
            lines.append(f"  \\item{marker} {joined_it}")
        lines.append(f"\\end{{{env}}}")
        return lines

    if isinstance(blk, ir.CodeBlock):
        safe_code = blk.code.replace("\\end{verbatim}", "\\end{verbatim }")
        return ["\\begin{verbatim}", safe_code, "\\end{verbatim}"]

    if isinstance(blk, ir.ExerciseBlock):
        star_tok = "*" if blk.inline else ""
        sup = f"[{_safe_tex_fragment(blk.sup_note)}]" if blk.sup_note else ""
        lines = [f"\\begin{{exercises}}{star_tok}{sup}"]
        for ex in blk.items:
            star = "*" if ex.starred else ""
            num = f"[{_safe_tex_fragment(ex.number)}]" if ex.number else ""
            body_lines: list[str] = []
            for idx_c, c in enumerate(ex.blocks):
                if idx_c > 0 and _needs_blank_between_latex_blocks(ex.blocks[idx_c - 1], c):
                    body_lines.append("")
                body_lines.extend(_render_latex_block(c, doc=doc, footnotes=footnotes, review_items=review_items))
            body_s = "\n  ".join(body_lines)
            lines.append(f"\\exercise{star}{num} {body_s}")
            lines.append("")
        lines.append("\\end{exercises}")
        return lines

    if isinstance(blk, ir.Quote):
        lines = ["\\begin{quotation}"]
        for c in blk.blocks:
            lines.extend(_render_latex_block(c, doc=doc, footnotes=footnotes, review_items=review_items))
        lines.append("\\end{quotation}")
        return lines

    if isinstance(blk, ir.Banner):
        t_s = _render_latex_text_preserving_inline_math(blk.title, allow_raw_latex=from_tex)
        if blk.mini:
            return [f"\\cummingsminibanner{{{t_s}}}"]
        sup = f"[{_safe_tex_fragment(blk.sup_note)}]" if blk.sup_note else ""
        return [f"\\cummingsbanner*{sup}{{{t_s}}}"]

    if isinstance(blk, ir.Connective):
        return [f"\\cummingsconnective{{{_render_latex_text_preserving_inline_math(blk.text, allow_raw_latex=from_tex)}}}"]

    if isinstance(blk, ir.BibSection):
        if doc.metadata.bib_mode == "biblatex" and (blk.bib_files or doc.metadata.bib_files):
            return ["\\printbibliography"]
        bfs = blk.bib_files or doc.metadata.bib_files
        if bfs:
            stems = ", ".join(pathlib.Path(b).stem for b in bfs)
            style = blk.bib_style or "plain"
            return [f"\\bibliographystyle{{{style}}}", f"\\bibliography{{{stems}}}"]
        if blk.entries:
            lines = ["\\begin{thebibliography}{99}"]
            for key, txt in blk.entries:
                lines.append(f"  \\bibitem{{{key}}} {_render_latex_text_preserving_inline_math(txt, allow_raw_latex=from_tex)}")
            lines.append("\\end{thebibliography}")
            return lines
        return []

    if isinstance(blk, ir.IndexSection):
        if blk.is_static_ocr:
            lines = [
                f"\\cummingsindexdisclaimer{{{_prose_str_to_latex(blk.disclaimer or 'Static reference index preserved from source; page numbers may reflect source pagination.')}}}",
                "\\begin{theindex}",
            ]
            for e in blk.entries:
                lines.append(f"  \\item {_render_latex_text_preserving_inline_math(e, allow_raw_latex=from_tex)}")
            lines.append("\\end{theindex}")
            return lines
        return ["\\printindex"]

    if isinstance(blk, ir.RawPassThrough):
        if blk.fmt == "latex":
            return [_safe_tex_fragment(blk.content)]
        review_items.append(ir.ReviewItem(
            category="raw_passthrough",
            code=blk.reason or f"raw_{blk.fmt}",
            message=f"Raw `{blk.fmt}` block could not be automatically lowered into LaTeX.",
            action="Convert raw block manually or remove \\cummingsrawmathtodo.",
            file=sf, line=sl, snippet=blk.content[:160],
        ))
        return [f"\\cummingsrawmathtodo{{{io_safe.escape_latex_text(blk.reason or blk.fmt)}}}{{{io_safe.escape_latex_text(blk.content[:240])}}}"]

    return []


def _inject_custom_macros_adapter(adapter_path: pathlib.Path, custom_macros: list[str]) -> None:
    if not custom_macros or not adapter_path.is_file():
        return
    raw = io_safe.read_text_safe(adapter_path)
    lines_to_add: list[str] = []
    for mac in custom_macros:
        stmt = _safe_tex_fragment(mac.strip())
        if not stmt:
            continue
        m_nc = re.match(r"^\\newcommand(\*?)\s*\{?(\\[A-Za-z@]+)\}?(.*)$", stmt, re.DOTALL)
        m_op = re.match(r"^\\DeclareMathOperator(\*?)\s*\{(\\[A-Za-z@]+)\}(.*)$", stmt, re.DOTALL)
        if m_nc:
            star, cmd, rest = m_nc.groups()
            stmt_safe = f"\\providecommand{star}{{{cmd}}}{rest}"
        elif m_op:
            star, cmd, rest = m_op.groups()
            cname = cmd.lstrip("\\")
            stmt_safe = f"\\@ifundefined{{{cname}}}{{\\DeclareMathOperator{star}{{{cmd}}}{rest}}}{{}}"
        else:
            stmt_safe = stmt
        if stmt_safe not in raw and stmt not in raw and stmt_safe not in lines_to_add:
            lines_to_add.append(stmt_safe)
    if not lines_to_add:
        return
    block = "\n% Source custom macros imported safely:\n" + "\n".join(lines_to_add) + "\n"
    if "\\endinput" in raw:
        updated = raw.replace("\\endinput", block + "\n\\endinput", 1)
    else:
        updated = raw.rstrip() + "\n" + block
    io_safe.atomic_write_text(adapter_path, updated)


def _copy_tex_assets_and_media(
    doc: ir.Document,
    tex_dir: pathlib.Path,
    *,
    input_root: pathlib.Path | None,
) -> list[str]:
    assets = io_safe.find_assets_dir()
    styles_dir = assets / "styles"
    for fname in (
        "cummings-theme-base.sty",
        "cummings-layout.sty",
        "cummings-boxes.sty",
        "cummings-style.sty",
        "cummings.ist",
    ):
        src = styles_dir / fname
        if src.is_file():
            shutil.copy2(src, tex_dir / fname)

    adapter_dst = tex_dir / "cummings-adapter.sty"
    adapter_src = styles_dir / "cummings-adapter-template.sty"
    if adapter_src.is_file() and not adapter_dst.exists():
        shutil.copy2(adapter_src, adapter_dst)
    _inject_custom_macros_adapter(adapter_dst, doc.metadata.custom_macros)

    copied_bibs: list[str] = []
    if input_root and doc.metadata.bib_files:
        for b in doc.metadata.bib_files:
            try:
                src_bib = io_safe.resolve_contained_path(input_root, b, input_root=input_root)
            except ValueError:
                continue
            if src_bib.is_file():
                dst_bib = tex_dir / src_bib.name
                if src_bib.resolve() != dst_bib.resolve():
                    shutil.copy2(src_bib, dst_bib)
                copied_bibs.append(src_bib.name)

    if doc.images:
        img_out = tex_dir / "images"
        img_out.mkdir(parents=True, exist_ok=True)
        for rel_key, src_p in sorted(doc.images.items()):
            fname = pathlib.Path(rel_key).name
            if src_p.is_file():
                dst_p = img_out / fname
                if src_p.resolve() != dst_p.resolve():
                    shutil.copy2(src_p, dst_p)

    return copied_bibs


def emit_latex(
    doc: ir.Document,
    tex_dir: pathlib.Path,
    *,
    input_root: pathlib.Path | None = None,
    docclass: str | None = None,
    theme: str = "playful",
    margins: str = "exact",
    paper: str = "letter",
    openany: bool = False,
    colorlinks: bool = False,
    breakable: bool = False,
    protipsintoc: bool = False,
) -> tuple[list[str], list[ir.ReviewItem]]:
    """Emit modular v5.2 LaTeX project into `tex_dir`, returning emitted body strings + ReviewItems."""
    tex_dir.mkdir(parents=True, exist_ok=True)
    copied_bibs = _copy_tex_assets_and_media(doc, tex_dir, input_root=input_root)
    review_items = list(doc.review_items)
    from_tex = doc.source_format == "latex"

    eff_cls = docclass or doc.metadata.docclass or "book"
    if eff_cls not in ("book", "article"):
        eff_cls = "book"
    eff_paper = "a4" if paper == "a4" else "letter"

    has_dynamic_index = any(
        isinstance(b, ir.IndexSection) and not b.is_static_ocr
        for s in doc.sections for b in s.blocks
    )
    use_biblatex = doc.metadata.bib_mode == "biblatex" and bool(copied_bibs)

    # Emit section files first cleanly
    front_inputs: list[str] = []
    chap_inputs: list[str] = []
    back_inputs: list[str] = []
    emitted_bodies: list[str] = []
    seen_tex_paths: set[str] = set()

    for idx_s, sec in enumerate(doc.sections, 1):
        lines: list[str] = []
        title_s = _render_latex_text_preserving_inline_math(sec.title, allow_raw_latex=from_tex)
        short_s = _render_latex_text_preserving_inline_math(sec.short_title, allow_raw_latex=from_tex) if sec.short_title else ""

        if sec.kind == "front":
            opt = f"[{short_s}]" if short_s else ""
            lines.append(f"\\cummingsunnumchap{opt}{{{title_s}}}")
            sub_dir = tex_dir / "frontmatter"
            slug = sec.rel_slug or f"front_{idx_s:02d}"
            while f"frontmatter/{slug}" in seen_tex_paths:
                slug = f"{slug}_{idx_s:02d}"
            rel_mod = f"frontmatter/{slug}"
            seen_tex_paths.add(rel_mod)
            front_inputs.append(rel_mod)
        elif sec.kind == "back":
            opt = f"[{short_s}]" if short_s else ""
            lines.append(f"\\cummingsunnumchap{opt}{{{title_s}}}")
            sub_dir = tex_dir / "backmatter"
            slug = sec.rel_slug or f"back_{idx_s:02d}"
            while f"backmatter/{slug}" in seen_tex_paths:
                slug = f"{slug}_{idx_s:02d}"
            rel_mod = f"backmatter/{slug}"
            seen_tex_paths.add(rel_mod)
            back_inputs.append(rel_mod)
        else:
            if eff_cls == "book":
                star = "*" if sec.number is None and not sec.blocks else ""
                opt = f"[{short_s}]" if short_s and not star else ""
                lines.append(f"\\chapter{star}{opt}{{{title_s}}}")
            else:
                star = "*" if sec.number is None else ""
                opt = f"[{short_s}]" if short_s and not star else ""
                lines.append(f"\\section{star}{opt}{{{title_s}}}")
            sub_dir = tex_dir / "chapters"
            slug = sec.rel_slug or f"ch{idx_s:02d}"
            while f"chapters/{slug}" in seen_tex_paths:
                slug = f"{slug}_{idx_s:02d}"
            rel_mod = f"chapters/{slug}"
            seen_tex_paths.add(rel_mod)
            chap_inputs.append(rel_mod)

        lines.append("")
        prev_box_iff = False
        for idx_b, blk in enumerate(sec.blocks):
            if idx_b > 0 and _needs_blank_between_latex_blocks(sec.blocks[idx_b - 1], blk):
                lines.append("")
            blk_start_line = len(lines) + 1
            rendered_blk = _render_latex_block(blk, doc=doc, footnotes=sec.footnotes, review_items=review_items)
            _collect_pedagogical_reviews_for_block(
                blk, rendered_blk, fmt="latex", emitted_file=f"{rel_mod}.tex", line=blk_start_line,
                prev_box_has_iff=prev_box_iff, out=review_items,
            )
            if isinstance(blk, ir.Box):
                prev_box_iff = blk.kind.lower() in lexers._IFF_ELIGIBLE_KINDS and bool(lexers._IFF_TRIGGER_RE.search("\n".join(rendered_blk)))
            else:
                prev_box_iff = False
            lines.extend(rendered_blk)

        sec_text = "\n".join(lines).rstrip() + "\n"
        emitted_bodies.append(sec_text)
        sub_dir.mkdir(parents=True, exist_ok=True)
        io_safe.atomic_write_text(sub_dir / f"{slug}.tex", sec_text)

    # Assemble 3-phase main.tex
    main_lines: list[str] = []
    if eff_cls == "book":
        cls_opts = "11pt,twoside,openany" if openany else "11pt,twoside"
        main_lines.append(f"\\documentclass[{cls_opts}]{{book}}")
    else:
        main_lines.append("\\documentclass[11pt,twoside]{article}")

    main_lines.append("")
    main_lines.append("% Phase 1: Packages required BEFORE cummings-style")
    if has_dynamic_index:
        main_lines.append("\\usepackage{makeidx}")
        main_lines.append("\\makeindex")
    if use_biblatex:
        main_lines.append("\\usepackage[backend=biber]{biblatex}")
        for bf in copied_bibs:
            main_lines.append(f"\\addbibresource{{{bf}}}")
    seen_pre: set[str] = set()
    for stmt in doc.metadata.extra_preamble_pre:
        s_clean = _safe_tex_fragment(stmt.strip())
        if s_clean and s_clean not in seen_pre:
            seen_pre.add(s_clean)
            main_lines.append(s_clean)

    main_lines.append("")
    main_lines.append("% Phase 2: Core modular Cummings style suite")
    sty_opts = [f"theme={theme}", f"margins={margins}", f"paper={eff_paper}"]
    if openany:
        sty_opts.append("openany=true")
    if colorlinks:
        sty_opts.append("colorlinks=true")
    if breakable:
        sty_opts.append("breakable=true")
    if protipsintoc:
        sty_opts.append("protipsintoc=true")
    main_lines.append(f"\\usepackage[{','.join(sty_opts)}]{{cummings-style}}")

    main_lines.append("")
    main_lines.append("% Phase 3: Metadata, post-hyperref packages, and 0BSD project adapter")
    allow_raw_meta = bool(doc.source_format == "latex" and doc.source_files)
    main_lines.append(f"\\cummingsbooktitle{{{_render_latex_text_preserving_inline_math(doc.metadata.title, allow_raw_latex=allow_raw_meta)}}}")
    if doc.metadata.headtitle:
        main_lines.append(f"\\cummingsheadtitle{{{_render_latex_text_preserving_inline_math(doc.metadata.headtitle, allow_raw_latex=allow_raw_meta)}}}")
    main_lines.append(f"\\cummingssubtitle{{{_render_latex_text_preserving_inline_math(doc.metadata.subtitle, allow_raw_latex=allow_raw_meta)}}}")
    main_lines.append(f"\\cummingsauthor{{{_render_latex_text_preserving_inline_math(doc.metadata.author, allow_raw_latex=allow_raw_meta)}}}")
    if doc.metadata.affiliation:
        main_lines.append(f"\\cummingsaffiliation{{{_render_latex_text_preserving_inline_math(doc.metadata.affiliation, allow_raw_latex=allow_raw_meta)}}}")

    seen_post: set[str] = set()
    for stmt in doc.metadata.extra_preamble_post:
        s_clean = _safe_tex_fragment(stmt.strip())
        if not s_clean or s_clean in seen_post:
            continue
        seen_post.add(s_clean)
        if "cleveref" in s_clean:
            main_lines.append(f"\\IfFileExists{{cleveref.sty}}{{{s_clean}}}{{}}")
        else:
            main_lines.append(s_clean)
    main_lines.append("\\usepackage{cummings-adapter}")
    main_lines.append("")
    main_lines.append("\\begin{document}")
    if eff_cls == "book":
        main_lines.append("\\frontmatter")
        main_lines.append("\\cummingsmaketitlepage")
        main_lines.append("\\tableofcontents")
        for fm in front_inputs:
            main_lines.append(f"\\input{{{fm}}}")
        main_lines.append("")
        main_lines.append("\\mainmatter")
    else:
        main_lines.append("\\cummingsmaketitlepage")
        if len(chap_inputs) > 1 or front_inputs:
            main_lines.append("\\tableofcontents")
        for fm in front_inputs:
            main_lines.append(f"\\input{{{fm}}}")

    for ch in chap_inputs:
        main_lines.append(f"\\input{{{ch}}}")

    if back_inputs:
        if eff_cls == "book":
            main_lines.append("")
            main_lines.append("\\backmatter")
        for bk in back_inputs:
            main_lines.append(f"\\input{{{bk}}}")

    main_lines.append("\\end{document}")
    main_text = "\n".join(main_lines) + "\n"
    io_safe.atomic_write_text(tex_dir / "main.tex", main_text)
    return emitted_bodies, review_items


# ===========================================================================
# Typst Emitter
# ===========================================================================
_LATEX_TYPO_TO_UNICODE: list[tuple[str, str]] = [
    ("---", "\u2014"),
    ("--", "\u2013"),
    ("``", "\u201c"),
    ("''", "\u201d"),
    (r"\ldots", "..."),
    (r"\dots", "..."),
    (r"\LaTeX", "LaTeX"),
    (r"\TeX", "TeX"),
    ("~", "\u00a0"),
]


def _sanitize_typst_label(raw: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_.:-]+", "-", raw.strip()).strip("-")
    return clean or "ref-anchor"


def _escape_typst_prose(text: str, *, from_latex: bool) -> str:
    s = text
    if from_latex:
        for old, new in _LATEX_TYPO_TO_UNICODE:
            s = s.replace(old, new)
        # Drop harmless spacing tweaks
        s = re.sub(r"\\(?:noindent|ignorespaces|xspace)\b", "", s)
        s = re.sub(r"\\([$&%#_{}])", r"\1", s)
    # Neutralize Typst markup triggers carefully in prose
    s = s.replace("\\", "\\\\")
    for ch in ("#", "@", "$", "[", "]", "<", ">", "*", "_", "`"):
        s = s.replace(ch, f"\\{ch}")
    s = s.replace("//", r"\/" "/")
    # Escape line-leading Typst heading/list syntax (`= `, `- `, `+ `)
    lines = s.splitlines()
    safe_lines: list[str] = []
    for ln in lines:
        lstripped = ln.lstrip()
        indent = ln[: len(ln) - len(lstripped)]
        if lstripped.startswith(("= ", "- ", "+ ", "/ ")):
            lstripped = "\\" + lstripped
        safe_lines.append(indent + lstripped)
    return "\n".join(safe_lines)


def _collect_typst_targets(doc: ir.Document, *, input_root: pathlib.Path | None = None) -> tuple[set[str], set[str]]:
    labels: set[str] = set()
    cites: set[str] = set()

    if input_root and doc.metadata.bib_files:
        for b_rel in doc.metadata.bib_files:
            try:
                bp = io_safe.resolve_contained_path(input_root, b_rel, input_root=input_root)
            except ValueError:
                continue
            if bp.is_file():
                b_txt = io_safe.read_text_safe(bp)
                for m_k in re.finditer(r"@[A-Za-z]+\s*\{\s*([^,\s]+)\s*,", b_txt):
                    key = m_k.group(1).strip()
                    if key.lower() not in ("string", "comment", "preamble"):
                        cites.add(key)

    def _walk(blocks: list[ir.Block]) -> None:
        for b in blocks:
            lbl = getattr(b, "label", None)
            if isinstance(lbl, str) and lbl.strip():
                labels.add(lbl.strip())
                labels.add(_sanitize_typst_label(lbl))
            if isinstance(b, ir.Box):
                _walk(b.blocks)
            elif isinstance(b, ir.Proof):
                _walk(b.blocks)
            elif isinstance(b, ir.ListBlock):
                for it in b.items:
                    _walk(it.blocks)
            elif isinstance(b, ir.ExerciseBlock):
                for ex in b.items:
                    _walk(ex.blocks)
            elif isinstance(b, ir.Quote):
                _walk(b.blocks)
            elif isinstance(b, ir.BibSection):
                for k, _ in b.entries:
                    cites.add(k)

    for s in doc.sections:
        _walk(s.blocks)
    return labels, cites


def _render_typst_inlines(
    inlines: list[ir.Inline],
    review_items: list[ir.ReviewItem],
    *,
    sf: str,
    sl: int,
    from_latex: bool,
    defined_labels: set[str],
    defined_cites: set[str],
) -> str:
    out: list[str] = []
    for node in inlines:
        if isinstance(node, ir.Text):
            out.append(_escape_typst_prose(node.value, from_latex=from_latex))
        elif isinstance(node, ir.Emph):
            inner = _render_typst_inlines(
                node.children, review_items, sf=sf, sl=sl, from_latex=from_latex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            out.append(f"#emph[{inner}]")
        elif isinstance(node, ir.Strong):
            inner = _render_typst_inlines(
                node.children, review_items, sf=sf, sl=sl, from_latex=from_latex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            out.append(f"#strong[{inner}]")
        elif isinstance(node, ir.Underline):
            inner = _render_typst_inlines(
                node.children, review_items, sf=sf, sl=sl, from_latex=from_latex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            out.append(f"#underline[{inner}]")
        elif isinstance(node, ir.Code):
            safe_c = node.value.replace("`", "\\`")
            out.append(f"`{safe_c}`")
        elif isinstance(node, ir.MathInline):
            if node.dialect == "typst":
                out.append(f"${node.body}$")
            else:
                conv, ok, reason = math_bridge.translate_math(node.body, "latex", "typst", display=False)
                if ok:
                    out.append(f"${conv}$")
                else:
                    review_items.append(ir.ReviewItem(
                        category="untranslatable_math",
                        code=f"math_l2t_inline:{reason or 'unsupported'}",
                        message=f"Could not mechanically translate LaTeX inline math to Typst ({reason}).",
                        action="Replace #cummings_raw_math_inline placeholder with native Typst math.",
                        file=sf, line=sl, snippet=node.body[:120],
                    ))
                    out.append(
                        f'#cummings_raw_math_inline(reason: "{io_safe.escape_typst_string(reason or "unsupported")}", '
                        f'raw: "{io_safe.escape_typst_string(node.body)}")'
                    )
        elif isinstance(node, ir.Link):
            lbl_s = _escape_typst_prose(node.label, from_latex=from_latex)
            if node.url:
                out.append(f'#link("{io_safe.escape_typst_string(node.url)}")[{lbl_s}]')
            else:
                out.append(lbl_s)
        elif isinstance(node, ir.Ref):
            s_lbl = _sanitize_typst_label(node.target)
            if node.target in defined_labels or s_lbl in defined_labels:
                out.append(f"@{s_lbl}")
            else:
                out.append(f"#emph[({_escape_typst_prose(node.target, from_latex=False)})]")
        elif isinstance(node, ir.Cite):
            valid = [k for k in node.keys if k in defined_cites]
            if valid:
                out.append(" ".join(f"@{_sanitize_typst_label(k)}" for k in valid))
            else:
                out.append(f"#emph[({_escape_typst_prose(', '.join(node.keys), from_latex=False)})]")
        elif isinstance(node, ir.Footnote):
            inner = _render_typst_inlines(
                node.children, review_items, sf=sf, sl=sl, from_latex=from_latex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            out.append(f"#footnote[{inner}]")
        elif isinstance(node, ir.ImageInline):
            im_ref = f"../images/{pathlib.Path(node.src).name}"
            out.append(f'#image("{io_safe.escape_typst_string(im_ref)}", height: 1.2em)')
        elif isinstance(node, ir.LineBreak):
            out.append(" \\\n")
        elif isinstance(node, ir.RawInline):
            if node.fmt == "typst":
                out.append(node.content)
            else:
                out.append(f'#cummings_raw_math_inline(reason: "raw_{node.fmt}", raw: "{io_safe.escape_typst_string(node.content)}")')
    return "".join(out)


def _render_typst_rich_text(
    raw_txt: str,
    review_items: list[ir.ReviewItem],
    *,
    sf: str,
    sl: int,
    from_latex: bool,
    defined_labels: set[str],
    defined_cites: set[str],
    allow_inline_math: bool = True,
) -> str:
    if not from_latex:
        if not allow_inline_math:
            return _escape_typst_prose(raw_txt, from_latex=False)
        parts = re.split(r"(\$[^$\n]+\$)", raw_txt)
        out_p: list[str] = []
        for p in parts:
            if p.startswith("$") and p.endswith("$") and len(p) >= 2:
                conv, ok, reason = math_bridge.translate_math(p[1:-1], "latex", "typst", display=False)
                if ok:
                    out_p.append(f"${conv}$")
                else:
                    review_items.append(ir.ReviewItem(
                        category="untranslatable_math",
                        code=f"math_l2t_inline:{reason or 'unsupported'}",
                        message=f"Could not translate inline math to Typst ({reason}).",
                        action="Replace #cummings_raw_math_inline placeholder with native Typst math.",
                        file=sf, line=sl, snippet=p[1:-1][:120],
                    ))
                    out_p.append(
                        f'#cummings_raw_math_inline(reason: "{io_safe.escape_typst_string(reason or "unsupported")}", '
                        f'raw: "{io_safe.escape_typst_string(p[1:-1])}")'
                    )
            else:
                out_p.append(_escape_typst_prose(p, from_latex=False))
        return "".join(out_p)
    inlines = parse_latex.parse_latex_inlines(raw_txt, {})
    return _render_typst_inlines(
        inlines, review_items, sf=sf, sl=sl, from_latex=True,
        defined_labels=defined_labels, defined_cites=defined_cites,
    )


def _render_typst_block(
    blk: ir.Block,
    *,
    doc: ir.Document,
    review_items: list[ir.ReviewItem],
    defined_labels: set[str],
    defined_cites: set[str],
    indent: str = "",
) -> list[str]:
    sf = blk.source_file
    sl = blk.source_line
    from_tex = doc.source_format == "latex"

    if isinstance(blk, ir.Heading):
        eq = "=" * min(4, max(2, blk.level))
        t_s = _render_typst_rich_text(
            blk.title, review_items, sf=sf, sl=sl, from_latex=from_tex,
            defined_labels=defined_labels, defined_cites=defined_cites,
        )
        lbl_tail = f" <{_sanitize_typst_label(blk.label)}>" if blk.label else ""
        if blk.starred:
            return [f"{indent}#heading(level: {min(4, max(2, blk.level))}, numbering: none)[{t_s}]{lbl_tail}"]
        return [f"{indent}{eq} {t_s}{lbl_tail}"]

    if isinstance(blk, ir.Paragraph):
        if blk.native_fmt == "typst" and blk.native_source:
            return [f"{indent}{blk.native_source.strip()}"]
        txt = _render_typst_inlines(
            blk.inlines, review_items, sf=sf, sl=sl, from_latex=from_tex,
            defined_labels=defined_labels, defined_cites=defined_cites,
        )
        return [f"{indent}{txt}"]

    if isinstance(blk, ir.MathDisplay):
        body = blk.body.strip()
        if blk.dialect == "typst":
            conv = body
        else:
            conv, ok, reason = math_bridge.translate_math(body, "latex", "typst", display=True)
            if not ok:
                review_items.append(ir.ReviewItem(
                    category="untranslatable_math",
                    code=f"math_l2t_display:{reason or 'unsupported'}",
                    message=f"Could not mechanically translate LaTeX display math to Typst ({reason}).",
                    action="Replace #cummings_raw_math_todo placeholder with native Typst math.",
                    file=sf, line=sl, snippet=body[:160],
                ))
                return [
                    f'{indent}#cummings_raw_math_todo(reason: "{io_safe.escape_typst_string(reason or "unsupported")}", '
                    f'raw: "{io_safe.escape_typst_string(body)}")'
                ]
        if blk.label:
            lbl_s = _sanitize_typst_label(blk.label)
            return [f'{indent}#math.equation(block: true, numbering: "(1)", $', f"{indent}  {conv}", f"{indent}$) <{lbl_s}>"]
        return [f"{indent}$\n{indent}  {conv}\n{indent}$"]

    if isinstance(blk, ir.Box):
        kw: list[str] = []
        if blk.number is not None:
            kw.append(f'num: "{io_safe.escape_typst_string(blk.number)}"')
        if blk.name is not None:
            n_typ = _render_typst_rich_text(
                blk.name, review_items, sf=sf, sl=sl, from_latex=from_tex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            kw.append(f"name: [{n_typ}]")
        if blk.head is not None:
            h_typ = _render_typst_rich_text(
                blk.head, review_items, sf=sf, sl=sl, from_latex=from_tex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            kw.append(f"head: [{h_typ}]")
        if blk.breakable is True and blk.kind != "examplelong":
            kw.append("breakable: true")
        elif blk.breakable is False:
            kw.append("breakable: false")
        opt = f"({', '.join(kw)})" if kw else ""
        lbl_tail = f" <{_sanitize_typst_label(blk.label)}>" if blk.label else ""
        lines = [f"{indent}#{blk.kind}{opt}["]
        for idx_c, child in enumerate(blk.blocks):
            if idx_c > 0:
                lines.append("")
            lines.extend(_render_typst_block(
                child, doc=doc, review_items=review_items,
                defined_labels=defined_labels, defined_cites=defined_cites,
                indent=indent + "  ",
            ))
        lines.append(f"{indent}]{lbl_tail}")
        return lines

    if isinstance(blk, ir.Proof):
        fn = _PROOF_FN_TYPST.get(blk.variant, "cummings_proof")
        kw: list[str] = []
        if blk.label_text:
            kw.append(f'label: "{io_safe.escape_typst_string(blk.label_text)}"')
        if blk.variant == "proof" and blk.starred:
            kw.append("starred: true")
        opt = f"({', '.join(kw)})" if kw else ""
        lines = [f"{indent}#{fn}{opt}["]
        for idx_c, child in enumerate(blk.blocks):
            if idx_c > 0:
                lines.append("")
            lines.extend(_render_typst_block(
                child, doc=doc, review_items=review_items,
                defined_labels=defined_labels, defined_cites=defined_cites,
                indent=indent + "  ",
            ))
        lines.append(f"{indent}]")
        return lines

    if isinstance(blk, ir.ProofStep):
        t_s = _render_typst_rich_text(
            blk.title, review_items, sf=sf, sl=sl, from_latex=from_tex,
            defined_labels=defined_labels, defined_cites=defined_cites,
        )
        return [f"{indent}#proof_step([{t_s}])[]"]

    if isinstance(blk, ir.MarginNote):
        txt = blk.content if blk.native_fmt == "typst" else _escape_typst_prose(blk.content, from_latex=from_tex)
        return [f"{indent}#cummings_marginnote[{txt}]"]

    if isinstance(blk, ir.UpsideDown):
        txt = blk.content if blk.native_fmt == "typst" else _escape_typst_prose(blk.content, from_latex=from_tex)
        return [f"{indent}#cummings_upsidedown[{txt}]"]

    if isinstance(blk, ir.Figure):
        if blk.native_latex_body and not blk.images:
            review_items.append(ir.ReviewItem(
                category="raw_passthrough",
                code="native_latex_figure",
                message="LaTeX-native TikZ/diagram figure cannot be rendered directly in Typst.",
                action="Export figure to SVG/PDF or rewrite with CeTZ, then replace #cummings_raw_math_todo.",
                file=sf, line=sl, snippet=blk.native_latex_body[:160],
            ))
            cap_text = blk.caption or _strip_manual_fig_prefix(
                re.search(r"\\(?:caption|cummingsfigcaption)\{([^}]*)\}", blk.native_latex_body).group(1)
                if re.search(r"\\(?:caption|cummingsfigcaption)\{([^}]*)\}", blk.native_latex_body) else ""
            )
            todo_block = (
                f'#cummings_raw_math_todo(reason: "native_latex_figure", '
                f'raw: "{io_safe.escape_typst_string(blk.native_latex_body)}")'
            )
            lbl_tail = f" <{_sanitize_typst_label(blk.label)}>" if blk.label else ""
            if cap_text:
                cap_typ = _render_typst_rich_text(
                    cap_text, review_items, sf=sf, sl=sl, from_latex=from_tex,
                    defined_labels=defined_labels, defined_cites=defined_cites,
                )
                return [f"{indent}#cummings_fig(caption: [{cap_typ}])[\n{indent}  {todo_block}\n{indent}]{lbl_tail}"]
            return [f"{indent}{todo_block}{lbl_tail}"]
        if not blk.images:
            return []
        cap = _strip_manual_fig_prefix(blk.caption or "")
        if cap:
            cap_typ = _render_typst_rich_text(
                cap, review_items, sf=sf, sl=sl, from_latex=from_tex,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            cap_opt = f"caption: [{cap_typ}]"
        else:
            cap_opt = "caption: none"
        lines = [f"{indent}#cummings_fig({cap_opt})["]
        for im in blk.images:
            im_name = f"../images/{pathlib.Path(im).name}"
            # Typst cannot embed native .eps/.ps images cleanly; warn and pass placeholder
            if pathlib.Path(im).suffix.lower() in (".eps", ".ps"):
                review_items.append(ir.ReviewItem(
                    category="raw_passthrough",
                    code="eps_image_in_typst",
                    message=f"EPS image `{im_name}` is unsupported natively by Typst.",
                    action="Convert EPS image to SVG or PNG and update #image(...).",
                    file=sf, line=sl, snippet=im_name,
                ))
                lines.append(f'{indent}  #cummings_raw_math_todo(reason: "eps_image", raw: "{io_safe.escape_typst_string(im_name)}")')
            else:
                lines.append(f'{indent}  #image("{io_safe.escape_typst_string(im_name)}", width: 78%)')
        lbl_tail = f" <{_sanitize_typst_label(blk.label)}>" if blk.label else ""
        lines.append(f"{indent}]{lbl_tail}")
        return lines

    if isinstance(blk, ir.Table):
        lbl_tail = f" <{_sanitize_typst_label(blk.label)}>" if blk.label else ""
        if blk.raw_fallback and blk.raw_dialect == "typst":
            raw_t = blk.raw_fallback
            if blk.label and f"<{_sanitize_typst_label(blk.label)}>" not in raw_t:
                raw_t = f"{raw_t}{lbl_tail}"
            return [f"{indent}{raw_t}"]
        if not blk.headers and not blk.rows:
            if blk.raw_fallback:
                review_items.append(ir.ReviewItem(
                    category="raw_passthrough",
                    code="raw_table_typst",
                    message="Complex raw table could not be lowered structurally into Typst.",
                    action="Rewrite #table(...) in Typst.",
                    file=sf, line=sl, snippet=blk.raw_fallback[:160],
                ))
                return [
                    f'{indent}#cummings_raw_math_todo(reason: "raw_table", '
                    f'raw: "{io_safe.escape_typst_string(blk.raw_fallback[:240])}"){lbl_tail}'
                ]
            return []
        cols = max(len(blk.headers), max((len(r) for r in blk.rows), default=1), 1)
        cap_opt = f"caption: [{_escape_typst_prose(blk.caption, from_latex=from_tex)}]" if blk.caption else "caption: none"
        lines = [f"{indent}#cummings_table({cap_opt})[#table(", f"{indent}  columns: {cols},"]
        if blk.headers:
            hdr_cells = ", ".join(
                f"[{_render_typst_rich_text(c, review_items, sf=sf, sl=sl, from_latex=from_tex, defined_labels=defined_labels, defined_cites=defined_cites)}]"
                for c in blk.headers
            )
            lines.append(f"{indent}  {hdr_cells},")
        for row in blk.rows:
            padded = list(row) + [""] * max(0, cols - len(row))
            r_cells = ", ".join(
                f"[{_render_typst_rich_text(c, review_items, sf=sf, sl=sl, from_latex=from_tex, defined_labels=defined_labels, defined_cites=defined_cites)}]"
                for c in padded[:cols]
            )
            lines.append(f"{indent}  {r_cells},")
        lines.append(f"{indent})]{lbl_tail}")
        return lines

    if isinstance(blk, ir.ListBlock):
        if blk.kind == "romanlist" or (blk.kind == "enumerate" and blk.label_style):
            if blk.kind == "romanlist":
                num_pat = '"(i)"'
            elif blk.label_style and "arabic" in blk.label_style:
                num_pat = '"(1)"'
            elif blk.label_style and "roman" in blk.label_style:
                num_pat = '"(i)"'
            else:
                num_pat = '"(a)"'
            lines = [f"{indent}#enum("]
            if blk.start > 1:
                lines.append(f"{indent}  start: {blk.start},")
            lines.append(f"{indent}  numbering: {num_pat},")
            for it in blk.items:
                sub: list[str] = []
                for c in it.blocks:
                    sub.extend(_render_typst_block(
                        c, doc=doc, review_items=review_items,
                        defined_labels=defined_labels, defined_cites=defined_cites,
                        indent="",
                    ))
                body_s = " ".join(x.strip() for x in sub if x.strip())
                lines.append(f"{indent}  [{body_s}],")
            lines.append(f"{indent})")
            return lines
        bullet = "+" if blk.kind in ("enumerate", "numlist", "romanlist") else "-"
        lines: list[str] = []
        for it in blk.items:
            sub: list[str] = []
            for c in it.blocks:
                sub.extend(_render_typst_block(
                    c, doc=doc, review_items=review_items,
                    defined_labels=defined_labels, defined_cites=defined_cites,
                    indent="",
                ))
            body_s = " ".join(x.strip() for x in sub if x.strip())
            if blk.kind == "description" and it.marker:
                lines.append(f"{indent}/ {_escape_typst_prose(it.marker, from_latex=from_tex)}: {body_s}")
            else:
                lines.append(f"{indent}{bullet} {body_s}")
        return lines

    if isinstance(blk, ir.CodeBlock):
        fence = "````" if "```" in blk.code else "```"
        lang = re.sub(r"[^A-Za-z0-9_+-]+", "", blk.language)
        return [f"{indent}{fence}{lang}", blk.code, f"{indent}{fence}"]

    if isinstance(blk, ir.ExerciseBlock):
        inline_opt = "true" if blk.inline else "false"
        lines = [f"{indent}#exercises(inline: {inline_opt})["]
        for ex in blk.items:
            kw: list[str] = []
            if ex.number is not None:
                kw.append(f'num: "{io_safe.escape_typst_string(ex.number)}"')
            if ex.starred:
                kw.append("starred: true")
            opt = f"({', '.join(kw)})" if kw else ""
            lines.append(f"{indent}  #exercise{opt}[")
            for c in ex.blocks:
                lines.extend(_render_typst_block(
                    c, doc=doc, review_items=review_items,
                    defined_labels=defined_labels, defined_cites=defined_cites,
                    indent=indent + "    ",
                ))
            lines.append(f"{indent}  ]")
        lines.append(f"{indent}]")
        return lines

    if isinstance(blk, ir.Quote):
        lines = [f"{indent}#quote(block: true)["]
        for c in blk.blocks:
            lines.extend(_render_typst_block(
                c, doc=doc, review_items=review_items,
                defined_labels=defined_labels, defined_cites=defined_cites,
                indent=indent + "  ",
            ))
        lines.append(f"{indent}]")
        return lines

    if isinstance(blk, ir.Banner):
        t_s = _escape_typst_prose(blk.title, from_latex=from_tex)
        if blk.mini:
            return [f"{indent}#cummings_minibanner[{t_s}]"]
        return [f"{indent}#cummings_banner([{t_s}], inline: true)"]

    if isinstance(blk, ir.Connective):
        return [f"{indent}#cummings_connective[{_escape_typst_prose(blk.text, from_latex=from_tex)}]"]

    if isinstance(blk, ir.BibSection):
        bfs = blk.bib_files or doc.metadata.bib_files
        if bfs:
            first_bib = f"../{pathlib.Path(bfs[0]).name}"
            return [f'{indent}#bibliography("{io_safe.escape_typst_string(first_bib)}")']
        if blk.entries:
            lines = [f"{indent}#heading(level: 1, numbering: none)[References]"]
            for k, txt in blk.entries:
                lines.append(f"{indent}+ *[{k}]* {_escape_typst_prose(txt, from_latex=from_tex)}")
            return lines
        return []

    if isinstance(blk, ir.IndexSection):
        if blk.is_static_ocr:
            lines = [
                f"{indent}#heading(level: 1, numbering: none)[Index]",
                f"{indent}#emph[{_escape_typst_prose(blk.disclaimer or 'Static reference index preserved from source.', from_latex=from_tex)}]",
            ]
            for e in blk.entries:
                lines.append(f"{indent}- {_escape_typst_prose(e, from_latex=from_tex)}")
            return lines
        return [f"{indent}// Dynamic book index omitted in Typst; see Named Results outline."]

    if isinstance(blk, ir.RawPassThrough):
        if blk.fmt == "typst":
            return [f"{indent}{blk.content}"]
        review_items.append(ir.ReviewItem(
            category="raw_passthrough",
            code=blk.reason or f"raw_{blk.fmt}",
            message=f"Raw `{blk.fmt}` environment preserved as TODO block in Typst.",
            action="Rewrite #cummings_raw_math_todo block manually in Typst.",
            file=sf, line=sl, snippet=blk.content[:160],
        ))
        return [
            f'{indent}#cummings_raw_math_todo(reason: "{io_safe.escape_typst_string(blk.reason or blk.fmt)}", '
            f'raw: "{io_safe.escape_typst_string(blk.content[:240])}")'
        ]

    return []


def _copy_typst_assets_and_media(
    doc: ir.Document,
    typ_dir: pathlib.Path,
    *,
    input_root: pathlib.Path | None,
) -> list[str]:
    assets = io_safe.find_assets_dir()
    src_style = assets / "typst" / "cummings-style.typ"
    if src_style.is_file():
        shutil.copy2(src_style, typ_dir / "cummings-style.typ")

    copied_bibs: list[str] = []
    if input_root and doc.metadata.bib_files:
        for b in doc.metadata.bib_files:
            try:
                src_bib = io_safe.resolve_contained_path(input_root, b, input_root=input_root)
            except ValueError:
                continue
            if src_bib.is_file():
                dst_bib = typ_dir / src_bib.name
                if src_bib.resolve() != dst_bib.resolve():
                    shutil.copy2(src_bib, dst_bib)
                copied_bibs.append(src_bib.name)

    if doc.images:
        img_out = typ_dir / "images"
        img_out.mkdir(parents=True, exist_ok=True)
        for rel_key, src_p in sorted(doc.images.items()):
            fname = pathlib.Path(rel_key).name
            if src_p.is_file():
                dst_p = img_out / fname
                if src_p.resolve() != dst_p.resolve():
                    shutil.copy2(src_p, dst_p)

    return copied_bibs


def emit_typst(
    doc: ir.Document,
    typ_dir: pathlib.Path,
    *,
    input_root: pathlib.Path | None = None,
    docclass: str | None = None,
    theme: str = "playful",
    margins: str = "exact",
    paper: str = "letter",
    openany: bool = False,
    colorlinks: bool = False,
) -> tuple[list[str], list[ir.ReviewItem]]:
    """Emit modular v5.2 Typst project into `typ_dir`, returning emitted body strings + ReviewItems."""
    typ_dir.mkdir(parents=True, exist_ok=True)
    _copy_typst_assets_and_media(doc, typ_dir, input_root=input_root)
    review_items = list(doc.review_items)
    from_tex = doc.source_format == "latex"
    defined_labels, defined_cites = _collect_typst_targets(doc, input_root=input_root)

    eff_cls = docclass or doc.metadata.docclass or "book"
    if eff_cls not in ("book", "article"):
        eff_cls = "book"
    eff_paper = "a4" if paper == "a4" else "us-letter"

    front_includes: list[str] = []
    chap_includes: list[str] = []
    back_includes: list[str] = []
    emitted_bodies: list[str] = []
    seen_typ_slugs: set[str] = set()

    chap_dir = typ_dir / "chapters"
    chap_dir.mkdir(parents=True, exist_ok=True)

    for idx_s, sec in enumerate(doc.sections, 1):
        lines: list[str] = ['#import "../cummings-style.typ": *', ""]
        title_s = _escape_typst_prose(sec.title, from_latex=from_tex)
        if sec.kind in ("front", "back"):
            lines.append(f"#cummings_unnumchap[{title_s}]")
        else:
            if sec.number is None and eff_cls == "book" and not sec.blocks:
                lines.append(f"#heading(level: 1, numbering: none)[{title_s}]")
            else:
                lines.append(f"= {title_s}")
        lines.append("")
        prev_box_iff_t = False
        for idx_b, blk in enumerate(sec.blocks):
            if idx_b > 0:
                lines.append("")
            blk_start_line = len(lines) + 1
            rendered_blk = _render_typst_block(
                blk, doc=doc, review_items=review_items,
                defined_labels=defined_labels, defined_cites=defined_cites,
            )
            _collect_pedagogical_reviews_for_block(
                blk,
                rendered_blk,
                fmt="typst",
                emitted_file=f"chapters/{re.sub(r'[^A-Za-z0-9_-]+', '_', sec.rel_slug or f'sec_{idx_s:02d}')}.typ",
                line=blk_start_line,
                prev_box_has_iff=prev_box_iff_t,
                out=review_items,
            )
            if isinstance(blk, ir.Box):
                prev_box_iff_t = blk.kind.lower() in lexers._IFF_ELIGIBLE_KINDS and bool(lexers._IFF_TRIGGER_RE.search("\n".join(rendered_blk)))
            else:
                prev_box_iff_t = False
            lines.extend(rendered_blk)

        slug = re.sub(r"[^A-Za-z0-9_-]+", "_", sec.rel_slug or f"sec_{idx_s:02d}")
        while slug in seen_typ_slugs:
            slug = f"{slug}_{idx_s:02d}"
        seen_typ_slugs.add(slug)
        rel_f = f"chapters/{slug}.typ"
        sec_txt = "\n".join(lines).rstrip() + "\n"
        emitted_bodies.append(sec_txt)
        io_safe.atomic_write_text(typ_dir / rel_f, sec_txt)
        if sec.kind == "front":
            front_includes.append(rel_f)
        elif sec.kind == "back":
            back_includes.append(rel_f)
        else:
            chap_includes.append(rel_f)

    # Assemble main.typ
    m_lines = [
        '#import "cummings-style.typ": *',
        "",
        "#show: doc => cummings_book(",
        f'  title: "{io_safe.escape_typst_string(doc.metadata.title)}",',
        f'  subtitle: "{io_safe.escape_typst_string(doc.metadata.subtitle)}",',
        f'  author: "{io_safe.escape_typst_string(doc.metadata.author)}",',
        f'  theme: "{io_safe.escape_typst_string(theme)}",',
        f'  margins: "{io_safe.escape_typst_string(margins)}",',
        f'  paper: "{eff_paper}",',
        f'  openany: {"true" if openany else "false"},',
        f'  colorlinks: {"true" if colorlinks else "false"},',
        f'  docclass: "{eff_cls}",',
        "  doc,",
        ")",
        "",
        "#cummings_title_page(",
        f'  title: "{io_safe.escape_typst_string(doc.metadata.title)}",',
        f'  subtitle: "{io_safe.escape_typst_string(doc.metadata.subtitle)}",',
        f'  author: "{io_safe.escape_typst_string(doc.metadata.author)}",',
        f'  theme: "{io_safe.escape_typst_string(theme)}",',
        ")",
        "",
        "#show: cummings_frontmatter",
        '#outline(title: "Contents", depth: 2)',
    ]
    if any(isinstance(b, ir.Box) for s in doc.sections for b in s.blocks):
        m_lines.append('#cummings_results_outline(title: "Named Results")')
    for fm in front_includes:
        m_lines.append(f'#include "{fm}"')
    m_lines.extend(["", "#show: cummings_mainmatter"])
    for ch in chap_includes:
        m_lines.append(f'#include "{ch}"')
    if back_includes:
        m_lines.extend(["", "#show: cummings_backmatter"])
        for bk in back_includes:
            m_lines.append(f'#include "{bk}"')

    io_safe.atomic_write_text(typ_dir / "main.typ", "\n".join(m_lines) + "\n")
    return emitted_bodies, review_items


# ===========================================================================
# Unified Dispatch & DB JSON Persistence
# ===========================================================================
def _load_source_texts(doc: ir.Document, input_root: pathlib.Path | None) -> list[str]:
    if input_root and doc.source_files:
        texts: list[str] = []
        for rf in doc.source_files:
            try:
                fp = io_safe.resolve_contained_path(input_root, rf, input_root=input_root)
                if fp.is_file():
                    texts.append(io_safe.read_text_safe(fp))
            except ValueError:
                continue
        if texts:
            return texts

    # Fallback: harvest raw paragraphs/headings directly from IR
    chunks: list[str] = []

    def _walk(blocks: list[ir.Block]) -> None:
        for b in blocks:
            if isinstance(b, ir.Paragraph):
                if b.native_source:
                    chunks.append(b.native_source)
                else:
                    chunks.append(" ".join(i.value for i in b.inlines if isinstance(i, (ir.Text, ir.Code))))
            elif isinstance(b, ir.Box):
                _walk(b.blocks)
            elif isinstance(b, ir.Proof):
                _walk(b.blocks)
            elif isinstance(b, ir.ListBlock):
                for it in b.items:
                    _walk(it.blocks)
            elif isinstance(b, ir.ExerciseBlock):
                for ex in b.items:
                    _walk(ex.blocks)

    for s in doc.sections:
        chunks.append(s.title)
        _walk(s.blocks)
    return chunks


def emit_document(
    doc: ir.Document,
    workspace: pathlib.Path,
    *,
    input_root: pathlib.Path | None = None,
    to: str = "tex",
    docclass: str | None = None,
    theme: str = "playful",
    margins: str = "exact",
    paper: str = "letter",
    openany: bool = False,
    colorlinks: bool = False,
    breakable: bool = False,
    protipsintoc: bool = False,
    extra_review_items: list[ir.ReviewItem] | None = None,
) -> dict[str, Any]:
    """Emit `doc` into `tex` / `typst` / `both` workspaces and persist `db/ir_summary.json` + `db/review_queue.json`."""
    workspace = workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    if to not in ("tex", "typst", "both"):
        raise ValueError(f"Unsupported emission target: {to}")

    targets = ["tex", "typst"] if to == "both" else [to]
    workspaces: dict[str, str | None] = {
        "tex": str(workspace / "tex") if to == "both" else (str(workspace) if to == "tex" else None),
        "typst": str(workspace / "typst") if to == "both" else (str(workspace) if to == "typst" else None),
    }
    summary_workspaces: dict[str, str | None] = {
        "tex": "tex" if to == "both" else ("." if to == "tex" else None),
        "typst": "typst" if to == "both" else ("." if to == "typst" else None),
    }

    src_texts = _load_source_texts(doc, input_root)
    combined_reviews: list[ir.ReviewItem] = list(extra_review_items or [])
    tex_ret: dict[str, Any] | None = None
    typ_ret: dict[str, Any] | None = None

    if "tex" in targets and workspaces["tex"]:
        tex_bodies, r_tex = emit_latex(
            doc, pathlib.Path(workspaces["tex"]), input_root=input_root,
            docclass=docclass, theme=theme, margins=margins, paper=paper,
            openany=openany, colorlinks=colorlinks, breakable=breakable,
            protipsintoc=protipsintoc,
        )
        combined_reviews.extend(r_tex)
        tex_ret = ir.compute_word_retention(
            src_texts, tex_bodies, source_fmt=doc.source_format, target_fmt="latex",
        )
        if tex_ret["status"] == "FIX_REQUIRED":
            combined_reviews.append(ir.ReviewItem(
                category="word_retention_drop",
                code="tex_word_retention",
                message=f"LaTeX prose word retention dropped to {tex_ret['ratio']:.1%} (< 95%).",
                action="Inspect omitted paragraphs or truncated blocks against source.",
                file="main.tex", line=1,
            ))

    if "typst" in targets and workspaces["typst"]:
        typ_bodies, r_typ = emit_typst(
            doc, pathlib.Path(workspaces["typst"]), input_root=input_root,
            docclass=docclass, theme=theme, margins=margins, paper=paper,
            openany=openany, colorlinks=colorlinks,
        )
        # Avoid double-counting parser-level doc.review_items if both targets ran
        start_slice = len(doc.review_items) if "tex" in targets else 0
        combined_reviews.extend(r_typ[start_slice:])
        typ_ret = ir.compute_word_retention(
            src_texts, typ_bodies, source_fmt=doc.source_format, target_fmt="typst",
        )
        if typ_ret["status"] == "FIX_REQUIRED":
            combined_reviews.append(ir.ReviewItem(
                category="word_retention_drop",
                code="typst_word_retention",
                message=f"Typst prose word retention dropped to {typ_ret['ratio']:.1%} (< 95%).",
                action="Inspect Typst output for dropped prose spans.",
                file="main.typ", line=1,
            ))

    chosen_ret = tex_ret or typ_ret
    if tex_ret and typ_ret:
        chosen_ret = tex_ret if tex_ret["ratio"] <= typ_ret["ratio"] else typ_ret

    summary = doc.to_summary_dict(targets=targets, workspaces=summary_workspaces, review_items=combined_reviews)
    queue = ir.build_review_queue(combined_reviews, mode="convert", word_retention=chosen_ret)

    db_dir = workspace / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    io_safe.atomic_write_json(db_dir / "ir_summary.json", summary)
    io_safe.atomic_write_json(db_dir / "review_queue.json", queue)

    return {
        "schema_version": "2.0",
        "workspace": workspace.as_posix(),
        "targets": targets,
        "workspaces": summary_workspaces,
        "resolved_workspaces": workspaces,
        "ir_summary_path": (db_dir / "ir_summary.json").as_posix(),
        "review_queue_path": (db_dir / "review_queue.json").as_posix(),
        "ir_summary": summary,
        "review_queue": queue,
        "raw_review_items": combined_reviews,
    }

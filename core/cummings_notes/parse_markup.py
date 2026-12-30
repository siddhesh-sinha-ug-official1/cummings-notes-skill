# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Pure-stdlib parsers for Markdown, HTML, and Typst -> canonical Block-Level IR."""

from __future__ import annotations

import html as html_lib
import pathlib
import re
from html.parser import HTMLParser
from typing import Any

from . import io_safe, ir, lexers

_BOX_KINDS_LOWER = {k.lower(): k for k in ir.BOX_KINDS}
_MD_ADMONITION_MAP = {
    "note": "notebox",
    "tip": "remark",
    "important": "principle",
    "warning": "fakeproposition",
    "caution": "conjecture",
    "theorem": "theorem",
    "definition": "definition",
    "lemma": "lemma",
    "proposition": "proposition",
    "corollary": "corollary",
    "example": "example",
    "remark": "remark",
    "fact": "fact",
    "axiom": "axiom",
    "notation": "notation",
    "property": "property",
    "principle": "principle",
    "conjecture": "conjecture",
}


def _find_contained_media(src: str, *, base_dir: pathlib.Path, input_root: pathlib.Path, image_map: dict[str, pathlib.Path]) -> str | None:
    s = src.strip()
    if s.startswith(("http://", "https://", "data:")):
        return None
    cand = io_safe.resolve_contained_path(base_dir, s, input_root=input_root)
    if cand.is_file():
        key = cand.name
        if key in image_map and image_map[key].resolve() != cand.resolve():
            parent_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", cand.resolve().relative_to(input_root.resolve()).parent.as_posix()).strip("_") or "sub"
            key = f"{parent_slug}_{cand.name}"
        image_map[key] = cand.resolve()
        return f"images/{key}"
    return None


def _inlines_to_markup_str(inlines: list[ir.Inline]) -> str:
    parts: list[str] = []
    for node in inlines:
        if isinstance(node, ir.Text):
            parts.append(node.value)
        elif isinstance(node, ir.Strong):
            parts.append(f"**{_inlines_to_markup_str(node.children)}**")
        elif isinstance(node, ir.Emph):
            parts.append(f"*{_inlines_to_markup_str(node.children)}*")
        elif isinstance(node, ir.Code):
            parts.append(f"`{node.value}`")
        elif isinstance(node, ir.MathInline):
            parts.append(f"${node.body}$")
        elif isinstance(node, ir.Link):
            parts.append(f"[{node.label}]({node.url})" if node.url else node.label)
        elif isinstance(node, ir.Ref):
            parts.append(f"@{node.target}")
        elif isinstance(node, ir.Footnote):
            parts.append(f"[{_inlines_to_markup_str(node.children)}]")
        elif isinstance(node, ir.LineBreak):
            parts.append(" ")
        elif isinstance(node, ir.RawInline):
            parts.append(node.content)
    return "".join(parts)


def _lift_inline_lists_in_markup_blocks(
    blocks: list[ir.Block],
    *,
    fmt: str,
    parse_fn: Any,
    sf: str,
    sl: int,
) -> list[ir.Block]:
    """Group consecutive paragraphs inside a Box and lift collapsed inline sequential lists."""
    out: list[ir.Block] = []
    para_run: list[ir.Paragraph] = []
    is_typ = fmt.lower() in ("typst", "typ")

    def _make_para(src_txt: str) -> ir.Paragraph:
        if is_typ:
            return ir.Paragraph(
                inlines=parse_fn(src_txt),
                native_fmt="typst",
                native_source=src_txt,
                source_file=sf,
                source_line=sl,
            )
        return ir.Paragraph(inlines=parse_fn(src_txt), source_file=sf, source_line=sl)

    def _flush_run() -> None:
        if not para_run:
            return
        sources = [
            (p.native_source.strip() if p.native_source else _inlines_to_markup_str(p.inlines).strip())
            for p in para_run
        ]
        joined = "\n\n".join(s for s in sources if s)
        lifted = lexers.detect_inline_list_segments(joined, fmt=fmt)
        if lifted is None:
            out.extend(para_run)
            para_run.clear()
            return
        lead_in, lkind, litems = lifted
        if lead_in:
            out.append(_make_para(lead_in))
        ir_kind = "enumerate" if lkind == "parennum" else lkind
        lbl_style = r"(\arabic*)" if lkind == "parennum" else None
        list_items: list[ir.ListItem] = []
        for marker_lbl, item_body in litems:
            list_items.append(ir.ListItem(
                marker=marker_lbl if ir_kind == "description" else None,
                blocks=[_make_para(item_body)],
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


# ===========================================================================
# Markdown Parser (YAML frontmatter, headings, fences, math, GFM tables,
#                  admonitions, footnotes, images, exercises, inline AST)
# ===========================================================================
def _parse_md_inlines(text: str, footnotes: dict[str, str]) -> list[ir.Inline]:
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
        # Inline math $...$
        if ch == "$" and (i == 0 or text[i - 1] != "\\") and i + 1 < n and text[i + 1] != "$":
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
        # Inline code `...`
        if ch == "`":
            j = text.find("`", i + 1)
            if j != -1:
                _flush()
                out.append(ir.Code(text[i + 1 : j]))
                i = j + 1
                continue
        # Strong **...**
        if text.startswith("**", i):
            j = text.find("**", i + 2)
            if j != -1:
                _flush()
                out.append(ir.Strong(_parse_md_inlines(text[i + 2 : j], footnotes)))
                i = j + 2
                continue
        # Emph *...*
        if ch == "*" and (i == 0 or text[i - 1] != "*"):
            j = text.find("*", i + 1)
            if j != -1 and "\n" not in text[i:j]:
                _flush()
                out.append(ir.Emph(_parse_md_inlines(text[i + 1 : j], footnotes)))
                i = j + 1
                continue
        # Footnote [^id]
        if text.startswith("[^", i):
            close = text.find("]", i + 2)
            if close != -1:
                fid = text[i + 2 : close].strip()
                if fid in footnotes:
                    _flush()
                    out.append(ir.Footnote(children=_parse_md_inlines(footnotes[fid], footnotes), marker=fid))
                    i = close + 1
                    continue
        # Citation [@key]
        if text.startswith("[@", i):
            close = text.find("]", i + 2)
            if close != -1:
                raw_k = text[i + 2 : close]
                keys = [k.strip().lstrip("@") for k in raw_k.split(";") if k.strip()]
                _flush()
                out.append(ir.Cite(keys=keys))
                i = close + 1
                continue
        # Link [label](url)
        if ch == "[":
            m_lnk = re.match(r"\[([^\]]+)\]\(([^)\s]+)\)", text[i:])
            if m_lnk:
                _flush()
                out.append(ir.Link(label=m_lnk.group(1), url=m_lnk.group(2)))
                i += len(m_lnk.group(0))
                continue
        buf.append(ch)
        i += 1

    _flush()
    return out


def parse_markdown_project(input_path: pathlib.Path, *, input_root: pathlib.Path | None = None) -> ir.Document:
    """Parse single `.md` or folder of `.md` files into canonical Document IR."""
    res_in = input_path.resolve()
    if not res_in.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    root_dir = (input_root or (res_in if res_in.is_dir() else res_in.parent)).resolve()
    if res_in.is_dir():
        cands = sorted(res_in.rglob("*.md"))
        non_readme = [p for p in cands if p.name.lower() != "readme.md"]
        files = non_readme or cands
        if not files:
            raise ValueError(f"No .md files found in {res_in}")
    else:
        files = [res_in]

    meta = ir.DocMetadata(docclass="article" if len(files) == 1 else "book")
    image_map: dict[str, pathlib.Path] = {}
    sections: list[ir.SectionUnit] = []
    source_files = [f.resolve().relative_to(root_dir.resolve()).as_posix() for f in files]

    # Pre-scan YAML frontmatter from first file
    first_raw = io_safe.read_text_safe(files[0])
    m_yaml = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", first_raw, re.DOTALL)
    if m_yaml:
        for yln in m_yaml.group(1).splitlines():
            if ":" in yln:
                k, v = yln.split(":", 1)
                k = k.strip().lower()
                v = v.strip().strip('"').strip("'")
                if k == "title" and v:
                    meta.title = v
                elif k == "subtitle" and v:
                    meta.subtitle = v
                elif k == "author" and v:
                    meta.author = v
                elif k == "theme" and v in ("playful", "grayscale", "cobalt", "forest", "burgundy"):
                    meta.theme = v
                elif k == "margins" and v in ("exact", "balanced", "compact"):
                    meta.margins = v

    chap_no = 0
    cur_sec = ir.SectionUnit(id="ch01", kind="chapter", number=None, title=meta.title, rel_slug="ch01")

    for md_path in files:
        rel_f = md_path.resolve().relative_to(root_dir.resolve()).as_posix()
        txt = io_safe.read_text_safe(md_path)
        if md_path == files[0] and m_yaml:
            txt = txt[m_yaml.end() :]

        # Extract [^id]: footnote definitions first
        fn_defs: dict[str, str] = {}
        body_lines: list[tuple[int, str]] = []
        raw_lines = txt.splitlines()
        i = 0
        while i < len(raw_lines):
            m_fn = re.match(r"^\[\^([^\]]+)\]:\s*(.*)$", raw_lines[i])
            if m_fn:
                fn_defs[m_fn.group(1).strip()] = m_fn.group(2).strip()
                i += 1
                continue
            body_lines.append((i + 1, raw_lines[i]))
            i += 1
        cur_sec.footnotes.update(fn_defs)

        idx = 0
        n = len(body_lines)
        para_lines: list[tuple[int, str]] = []
        in_exercises = False
        in_open_proof = False

        _QED_TAIL_RE = re.compile(r"(?:\s*(?:□|■|\$\\square\$|\$\\blacksquare\$|\\qed))+\s*$")
        _PROOF_CONT_RE = re.compile(
            r"^(?:(?:Conversely|For\s+the\s+converse|For\s+the\s+reverse|In\s+the\s+reverse|"
            r"On\s+the\s+other\s+hand|Next|Finally|Similarly|Step\s+\d+|Case\s+\d+|"
            r"Therefore|Hence|Thus)\b|\(\$\\(?:Left|Right)arrow\$\)|\(\$\\(?:sub|sup)seteq\$\))"
        )

        def _md_body_blocks(txt: str, *, sl: int) -> list[ir.Block]:
            blocks_out: list[ir.Block] = []
            for chunk in [c.strip() for c in re.split(r"\n\s*\n", txt.strip()) if c.strip()]:
                if (chunk.startswith("$$") and chunk.endswith("$$") and len(chunk) > 4) or (
                    chunk.startswith(r"\[") and chunk.endswith(r"\]") and len(chunk) > 4
                ):
                    blocks_out.append(ir.MathDisplay(
                        body=chunk[2:-2].strip(), dialect="latex", env="displaymath",
                        source_file=rel_f, source_line=sl,
                    ))
                else:
                    joined_c = " ".join(ln.strip() for ln in chunk.splitlines()).strip()
                    blocks_out.append(ir.Paragraph(
                        inlines=_parse_md_inlines(joined_c, cur_sec.footnotes),
                        source_file=rel_f, source_line=sl,
                    ))
            return blocks_out or [ir.Paragraph(inlines=[], source_file=rel_f, source_line=sl)]

        def _inlines_plain_tail(inls: list[ir.Inline]) -> str:
            parts: list[str] = []
            for node in inls:
                val = getattr(node, "value", None)
                if isinstance(val, str):
                    parts.append(val)
                elif isinstance(node, ir.MathInline):
                    parts.append(node.body)
                else:
                    ch = getattr(node, "children", None)
                    if ch:
                        parts.append(_inlines_plain_tail(ch))
            return "".join(parts).strip()

        def _flush_md_para() -> None:
            nonlocal in_exercises, in_open_proof
            if not para_lines:
                return
            sl0 = para_lines[0][0]
            joined = " ".join(ln.strip() for _, ln in para_lines).strip()
            para_lines.clear()
            if not joined:
                return
            if re.match(r"^\*\*Exercises\.?\*\*\s*$", joined, re.IGNORECASE):
                in_exercises = True
                in_open_proof = False
                return
            # Bold theorem/proof detection: **Theorem 1.2 (Name).** Body
            m_box = re.match(
                r"^\*\*(Theorem|Definition|Proposition|Lemma|Corollary|Conjecture|Example|Remark|Fact|Axiom|Notation|Property|Principle)(?:\s+([0-9A-Za-z.\-]+))?(?:\s*\(([^)]+)\))?\.?\*\*\s*(.+)\Z",
                joined,
            )
            if m_box:
                in_exercises = False
                in_open_proof = False
                kind_s, num_s, name_s, rest_s = m_box.groups()
                canon = _BOX_KINDS_LOWER.get(kind_s.lower(), "theorem")
                raw_inner = [ir.Paragraph(inlines=_parse_md_inlines(rest_s, cur_sec.footnotes), source_file=rel_f, source_line=sl0)]
                cur_sec.blocks.append(ir.Box(
                    kind=canon, number=num_s, name=name_s,
                    blocks=_lift_inline_lists_in_markup_blocks(
                        raw_inner, fmt="markdown",
                        parse_fn=lambda s: _parse_md_inlines(s, cur_sec.footnotes),
                        sf=rel_f, sl=sl0,
                    ),
                    source_file=rel_f, source_line=sl0,
                ))
                return
            m_prf = re.match(r"^(?:\*\*|\*|_)(Proof(?:\s+of\s+[^.*_]+)?|Solution|Fake Proof)\.?(?:\*\*|\*|_)\s*(.+)\Z", joined)
            if m_prf:
                lbl_s, rest_s = m_prf.groups()
                has_explicit_qed = bool(_QED_TAIL_RE.search(rest_s))
                rest_s = _QED_TAIL_RE.sub("", rest_s).strip()
                cur_sec.blocks.append(ir.Proof(
                    variant="fake" if "Fake" in lbl_s else ("solution" if "Solution" in lbl_s else "proof"),
                    label_text=lbl_s.rstrip(".") + ".",
                    blocks=[ir.Paragraph(inlines=_parse_md_inlines(rest_s, cur_sec.footnotes), source_file=rel_f, source_line=sl0)],
                    source_file=rel_f, source_line=sl0,
                ))
                in_exercises = False
                in_open_proof = not has_explicit_qed
                return
            if in_open_proof and cur_sec.blocks and isinstance(cur_sec.blocks[-1], ir.Proof):
                has_qed = bool(_QED_TAIL_RE.search(joined))
                if has_qed or _PROOF_CONT_RE.match(joined):
                    cleaned_p = _QED_TAIL_RE.sub("", joined).strip()
                    cur_sec.blocks[-1].blocks.append(
                        ir.Paragraph(inlines=_parse_md_inlines(cleaned_p, cur_sec.footnotes), source_file=rel_f, source_line=sl0)
                    )
                    if has_qed:
                        in_open_proof = False
                    in_exercises = False
                    return
            in_open_proof = False
            in_exercises = False
            cur_sec.blocks.append(ir.Paragraph(inlines=_parse_md_inlines(joined, cur_sec.footnotes), source_file=rel_f, source_line=sl0))

        while idx < n:
            lno, ln = body_lines[idx]
            st = ln.strip()

            # Code fence
            m_fence = re.match(r"^(```+|~~~+)\s*([A-Za-z0-9_+-]*)", st)
            if m_fence:
                _flush_md_para()
                fence = m_fence.group(1)
                lang = m_fence.group(2)
                code_lns: list[str] = []
                idx += 1
                while idx < n and not body_lines[idx][1].strip().startswith(fence[0] * len(fence)):
                    code_lns.append(body_lines[idx][1])
                    idx += 1
                idx += 1
                cur_sec.blocks.append(ir.CodeBlock(language=lang, code="\n".join(code_lns), source_file=rel_f, source_line=lno))
                in_open_proof = False
                in_exercises = False
                continue

            # Display math $$...$$ or \[...\]
            if st.startswith("$$") or st.startswith(r"\["):
                _flush_md_para()
                end_d = "$$" if st.startswith("$$") else r"\]"
                if len(st) > 2 and st.endswith(end_d):
                    body_m = st[2:-2].strip()
                    idx += 1
                else:
                    mlns = [st[2:]]
                    idx += 1
                    while idx < n:
                        cur_l = body_lines[idx][1]
                        if end_d in cur_l:
                            mlns.append(cur_l.split(end_d, 1)[0])
                            idx += 1
                            break
                        mlns.append(cur_l)
                        idx += 1
                    body_m = "\n".join(mlns).strip()
                mdisp = ir.MathDisplay(body=body_m, dialect="latex", env="displaymath", source_file=rel_f, source_line=lno)
                attached = False
                if cur_sec.blocks and isinstance(cur_sec.blocks[-1], (ir.Box, ir.Proof)):
                    last_container = cur_sec.blocks[-1]
                    if isinstance(last_container, ir.Proof) and in_open_proof:
                        attached = True
                    elif last_container.blocks and isinstance(last_container.blocks[-1], ir.Paragraph):
                        if _inlines_plain_tail(last_container.blocks[-1].inlines).endswith((":", ",")):
                            attached = True
                if attached:
                    cur_sec.blocks[-1].blocks.append(mdisp)
                else:
                    in_open_proof = False
                    cur_sec.blocks.append(mdisp)
                in_exercises = False
                continue

            # Pandoc/Quarto div ::: theorem [Name] ... :::
            m_div = re.match(r"^:::\s*\{?\.?([A-Za-z_]+)(?:\s+(.*?))?\}?\s*$", st)
            if m_div:
                _flush_md_para()
                dtype = m_div.group(1).lower()
                dtitle = (m_div.group(2) or "").strip().strip('"') or None
                div_lns: list[str] = []
                idx += 1
                while idx < n and body_lines[idx][1].strip() != ":::":
                    div_lns.append(body_lines[idx][1])
                    idx += 1
                idx += 1
                inner_txt = "\n".join(div_lns).strip()
                if dtype == "proof":
                    cur_sec.blocks.append(ir.Proof(
                        variant="proof", label_text=dtitle or "Proof.",
                        blocks=_md_body_blocks(inner_txt, sl=lno),
                        source_file=rel_f, source_line=lno,
                    ))
                else:
                    canon = _MD_ADMONITION_MAP.get(dtype, "notebox")
                    cur_sec.blocks.append(ir.Box(
                        kind=canon, name=dtitle,
                        blocks=_lift_inline_lists_in_markup_blocks(
                            _md_body_blocks(inner_txt, sl=lno), fmt="markdown",
                            parse_fn=lambda s: _parse_md_inlines(s, cur_sec.footnotes),
                            sf=rel_f, sl=lno,
                        ),
                        source_file=rel_f, source_line=lno,
                    ))
                in_open_proof = False
                in_exercises = False
                continue

            # ATX heading
            m_h = re.match(r"^(#{1,4})\s+(.+)$", st)
            if m_h:
                _flush_md_para()
                in_open_proof = False
                lvl = len(m_h.group(1))
                htitle = m_h.group(2).strip()
                if re.match(r"^Exercises\b", htitle, re.IGNORECASE):
                    in_exercises = True
                    idx += 1
                    continue
                in_exercises = False
                if lvl == 1:
                    meta.docclass = "book"
                    if cur_sec.blocks or cur_sec.footnotes:
                        sections.append(cur_sec)
                    chap_no += 1
                    cur_sec = ir.SectionUnit(
                        id=f"ch{chap_no:02d}", kind="chapter", number=str(chap_no),
                        title=htitle, rel_slug=f"ch{chap_no:02d}", footnotes=dict(fn_defs),
                    )
                else:
                    cur_sec.blocks.append(ir.Heading(level=lvl, title=htitle, source_file=rel_f, source_line=lno))
                idx += 1
                continue

            # Setext heading (=== / ---)
            if idx + 1 < n and re.match(r"^(?:={3,}|-{3,})\s*$", body_lines[idx + 1][1].strip()) and st:
                _flush_md_para()
                in_open_proof = False
                in_exercises = False
                is_lvl1 = body_lines[idx + 1][1].strip().startswith("=")
                if is_lvl1:
                    meta.docclass = "book"
                    if cur_sec.blocks or cur_sec.footnotes:
                        sections.append(cur_sec)
                    chap_no += 1
                    cur_sec = ir.SectionUnit(
                        id=f"ch{chap_no:02d}", kind="chapter", number=str(chap_no),
                        title=st, rel_slug=f"ch{chap_no:02d}", footnotes=dict(fn_defs),
                    )
                else:
                    cur_sec.blocks.append(ir.Heading(level=2, title=st, source_file=rel_f, source_line=lno))
                idx += 2
                continue

            # Standalone Image ![alt](src)
            m_img = re.match(r"^!\[([^\]]*)\]\(([^)\s]+)\)\s*$", st)
            if m_img:
                _flush_md_para()
                in_open_proof = False
                in_exercises = False
                alt, img_src = m_img.group(1), m_img.group(2)
                mp = _find_contained_media(img_src, base_dir=md_path.parent, input_root=root_dir, image_map=image_map)
                if mp:
                    cur_sec.blocks.append(ir.Figure(images=[mp], caption=alt, source_file=rel_f, source_line=lno))
                idx += 1
                continue

            # GFM Pipe Table
            if "|" in st and idx + 1 < n and re.match(r"^\|?[\s:|-]+\|[\s:|-]*$", body_lines[idx + 1][1].strip()):
                _flush_md_para()
                in_open_proof = False
                in_exercises = False
                hdrs = [c.strip() for c in st.strip("|").split("|")]
                sep_cols = [c.strip() for c in body_lines[idx + 1][1].strip().strip("|").split("|")]
                aligns = [
                    "c" if (s.startswith(":") and s.endswith(":")) else ("r" if s.endswith(":") else "l")
                    for s in sep_cols
                ]
                idx += 2
                trows: list[list[str]] = []
                while idx < n and "|" in body_lines[idx][1]:
                    trows.append([c.strip() for c in body_lines[idx][1].strip().strip("|").split("|")])
                    idx += 1
                cur_sec.blocks.append(ir.Table(headers=hdrs, rows=trows, alignments=aligns, source_file=rel_f, source_line=lno))
                continue

            # Admonition / Blockquote > ...
            if st.startswith(">"):
                _flush_md_para()
                in_open_proof = False
                in_exercises = False
                q_lns: list[str] = []
                while idx < n and body_lines[idx][1].strip().startswith(">"):
                    q_lns.append(re.sub(r"^>\s?", "", body_lines[idx][1].lstrip()))
                    idx += 1
                first_q = q_lns[0].strip() if q_lns else ""
                m_adm = re.match(r"^\[!([A-Za-z]+)\]\s*(.*)$", first_q)
                if m_adm:
                    akind = _MD_ADMONITION_MAP.get(m_adm.group(1).lower(), "notebox")
                    abody = "\n".join(([m_adm.group(2)] if m_adm.group(2) else []) + q_lns[1:]).strip()
                    cur_sec.blocks.append(ir.Box(
                        kind=akind,
                        blocks=_lift_inline_lists_in_markup_blocks(
                            _md_body_blocks(abody, sl=lno), fmt="markdown",
                            parse_fn=lambda s: _parse_md_inlines(s, cur_sec.footnotes),
                            sf=rel_f, sl=lno,
                        ),
                        source_file=rel_f, source_line=lno,
                    ))
                else:
                    qbody = " ".join(q_lns).strip()
                    cur_sec.blocks.append(ir.Quote(
                        blocks=[ir.Paragraph(inlines=_parse_md_inlines(qbody, cur_sec.footnotes), source_file=rel_f, source_line=lno)],
                        source_file=rel_f, source_line=lno,
                    ))
                continue

            # Lists & Exercise items (-, *, 1.)
            m_li = re.match(r"^([-*+]|\d+\.)\s+(.+)$", st)
            if m_li:
                _flush_md_para()
                in_open_proof = False
                is_ordered = m_li.group(1)[0].isdigit()
                if in_exercises:
                    ex_items: list[ir.ExerciseItem] = []
                    while idx < n and re.match(r"^(?:[-*+]|\d+\.)\s+", body_lines[idx][1].strip()):
                        cur_li = body_lines[idx][1].strip()
                        m_item = re.match(r"^(?:[-*+]|\d+\.)\s+(.*)$", cur_li)
                        ebody = m_item.group(1) if m_item else cur_li
                        ex_items.append(ir.ExerciseItem(
                            number=None, starred=ebody.startswith("*"),
                            blocks=[ir.Paragraph(inlines=_parse_md_inlines(ebody.lstrip("* "), cur_sec.footnotes), source_file=rel_f, source_line=lno)],
                        ))
                        idx += 1
                    cur_sec.blocks.append(ir.ExerciseBlock(inline=True, items=ex_items, source_file=rel_f, source_line=lno))
                    in_exercises = False
                else:
                    litems: list[ir.ListItem] = []
                    while idx < n and re.match(r"^(?:[-*+]|\d+\.)\s+", body_lines[idx][1].strip()):
                        cur_li = body_lines[idx][1].strip()
                        m_item = re.match(r"^(?:[-*+]|\d+\.)\s+(.*)$", cur_li)
                        lbody = m_item.group(1) if m_item else cur_li
                        litems.append(ir.ListItem(blocks=[ir.Paragraph(inlines=_parse_md_inlines(lbody, cur_sec.footnotes), source_file=rel_f, source_line=lno)]))
                        idx += 1
                    cur_sec.blocks.append(ir.ListBlock(kind="enumerate" if is_ordered else "itemize", items=litems, source_file=rel_f, source_line=lno))
                continue

            if not st:
                _flush_md_para()
                idx += 1
                continue

            para_lines.append((lno, ln))
            idx += 1

        _flush_md_para()

    if cur_sec.blocks or cur_sec.footnotes or not sections:
        sections.append(cur_sec)

    return ir.Document(
        metadata=meta,
        sections=sections,
        images=image_map,
        source_format="markdown",
        source_files=source_files,
        review_items=[],
    )


# ===========================================================================
# HTML Parser (Stdlib HTMLParser DOM tree, MathJax/KaTeX, semantic nodes)
# ===========================================================================
class _DomNode:
    def __init__(self, tag: str, attrs: dict[str, str] | None = None) -> None:
        self.tag = tag
        self.attrs = attrs or {}
        self.children: list[_DomNode | str] = []


class _SimpleHTMLDOM(HTMLParser):
    _VOID_TAGS = {"br", "img", "hr", "meta", "link", "input", "source", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.root = _DomNode("root")
        self.stack: list[_DomNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        node = _DomNode(t, ad)
        self.stack[-1].children.append(node)
        if t not in self._VOID_TAGS:
            self.stack.append(node)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for k in range(len(self.stack) - 1, 0, -1):
            if self.stack[k].tag == t:
                del self.stack[k:]
                break

    def _append_text(self, s: str) -> None:
        if not s:
            return
        kids = self.stack[-1].children
        if kids and isinstance(kids[-1], str):
            kids[-1] = kids[-1] + s
        else:
            kids.append(s)

    def handle_data(self, data: str) -> None:
        self._append_text(data)

    def handle_entityref(self, name: str) -> None:
        self._append_text(html_lib.unescape(f"&{name};"))

    def handle_charref(self, name: str) -> None:
        self._append_text(html_lib.unescape(f"&#{name};"))


def _dom_text(node: _DomNode | str) -> str:
    if isinstance(node, str):
        return node
    return "".join(_dom_text(c) for c in node.children)


def _split_inline_math_text(txt: str) -> list[ir.Inline]:
    out: list[ir.Inline] = []
    # Match \(...\), or $...$
    pat = re.compile(r"\\\((.+?)\\\)|(?<!\\)\$([^$\n]+)(?<!\\)\$", re.DOTALL)
    pos = 0
    for m in pat.finditer(txt):
        if m.start() > pos:
            out.append(ir.Text(txt[pos : m.start()]))
        body = m.group(1) if m.group(1) is not None else m.group(2)
        out.append(ir.MathInline(body=body.strip(), dialect="latex"))
        pos = m.end()
    if pos < len(txt):
        out.append(ir.Text(txt[pos:]))
    return out


def _dom_to_inlines(nodes: list[_DomNode | str], footnotes: dict[str, str]) -> list[ir.Inline]:
    merged: list[_DomNode | str] = []
    for item in nodes:
        if isinstance(item, str) and merged and isinstance(merged[-1], str):
            merged[-1] = merged[-1] + item
        else:
            merged.append(item)

    out: list[ir.Inline] = []
    for ch in merged:
        if isinstance(ch, str):
            out.extend(_split_inline_math_text(ch))
            continue
        t = ch.tag
        cls = set(ch.attrs.get("class", "").split())
        if t == "script":
            stype = ch.attrs.get("type", "").lower()
            if "math/tex" in stype and "mode=display" not in stype:
                out.append(ir.MathInline(body=_dom_text(ch).strip(), dialect="latex"))
            continue
        if "math" in cls and "inline" in cls:
            raw = _dom_text(ch).strip()
            if raw.startswith(r"\(") and raw.endswith(r"\)"):
                raw = raw[2:-2].strip()
            out.append(ir.MathInline(body=raw, dialect="latex"))
            continue
        if t in ("em", "i"):
            out.append(ir.Emph(_dom_to_inlines(ch.children, footnotes)))
        elif t in ("strong", "b"):
            out.append(ir.Strong(_dom_to_inlines(ch.children, footnotes)))
        elif t in ("code", "tt", "kbd"):
            out.append(ir.Code(_dom_text(ch)))
        elif t == "br":
            out.append(ir.LineBreak())
        elif t == "a":
            href = ch.attrs.get("href", "")
            lbl = _dom_text(ch).strip()
            if href.startswith("#fn"):
                fid = href.lstrip("#")
                if fid in footnotes:
                    out.append(ir.Footnote(children=_split_inline_math_text(footnotes[fid]), marker=lbl or fid))
                    continue
            if href:
                out.append(ir.Link(label=lbl or href, url=href))
            else:
                out.append(ir.Text(lbl))
        elif t == "sup" and "footnote" in cls:
            lbl = _dom_text(ch).strip()
            if lbl in footnotes:
                out.append(ir.Footnote(children=_split_inline_math_text(footnotes[lbl]), marker=lbl))
            else:
                out.extend(_dom_to_inlines(ch.children, footnotes))
        else:
            out.extend(_dom_to_inlines(ch.children, footnotes))
    return out


def parse_html_project(input_path: pathlib.Path, *, input_root: pathlib.Path | None = None) -> ir.Document:
    """Parse HTML file or directory (`index.html` preferred) into canonical Document IR."""
    res_in = input_path.resolve()
    if not res_in.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    root_dir = (input_root or (res_in if res_in.is_dir() else res_in.parent)).resolve()
    if res_in.is_dir():
        idx_cand = res_in / "index.html"
        if idx_cand.is_file():
            files = [idx_cand]
        else:
            files = sorted(list(res_in.rglob("*.html")) + list(res_in.rglob("*.htm")))
        if not files:
            raise ValueError(f"No .html/.htm files found in {res_in}")
    else:
        files = [res_in]

    meta = ir.DocMetadata(docclass="article" if len(files) == 1 else "book")
    image_map: dict[str, pathlib.Path] = {}
    sections: list[ir.SectionUnit] = []
    source_files = [f.resolve().relative_to(root_dir.resolve()).as_posix() for f in files]

    chap_no = 0
    cur_sec = ir.SectionUnit(id="ch01", kind="chapter", title=meta.title, rel_slug="ch01")

    for hpath in files:
        rel_f = hpath.resolve().relative_to(root_dir.resolve()).as_posix()
        parser = _SimpleHTMLDOM()
        parser.feed(io_safe.read_text_safe(hpath))
        parser.close()

        # Harvest <head> title & author meta + footnotes
        footnotes: dict[str, str] = {}

        def _scan_meta(node: _DomNode) -> None:
            if node.tag == "title":
                t = _dom_text(node).strip()
                if t and meta.title == "Lecture Notes and Textbook":
                    meta.title = t
            elif node.tag == "meta":
                nm = node.attrs.get("name", "").lower()
                cnt = node.attrs.get("content", "").strip()
                if nm == "author" and cnt:
                    meta.author = cnt
            elif node.tag in ("li", "div", "p") and node.attrs.get("id", "").startswith("fn"):
                fid = node.attrs["id"]
                footnotes[fid] = re.sub(r"\s+", " ", _dom_text(node)).strip()
            for c in node.children:
                if isinstance(c, _DomNode):
                    _scan_meta(c)

        _scan_meta(parser.root)
        cur_sec.footnotes.update(footnotes)

        # Find body or root
        def _find_body(n: _DomNode) -> _DomNode:
            for c in n.children:
                if isinstance(c, _DomNode):
                    if c.tag == "body":
                        return c
                    found = _find_body(c)
                    if found.tag == "body":
                        return found
            return n

        body_node = _find_body(parser.root)

        def _walk_blocks(nodes: list[_DomNode | str]) -> list[ir.Block]:
            blocks: list[ir.Block] = []
            for ch in nodes:
                if isinstance(ch, str):
                    st = ch.strip()
                    if st:
                        if st.startswith("$$") and st.endswith("$$") and len(st) > 4:
                            blocks.append(ir.MathDisplay(body=st[2:-2].strip(), dialect="latex", source_file=rel_f))
                        elif st.startswith(r"\[") and st.endswith(r"\]") and len(st) > 4:
                            blocks.append(ir.MathDisplay(body=st[2:-2].strip(), dialect="latex", source_file=rel_f))
                        else:
                            blocks.append(ir.Paragraph(inlines=_split_inline_math_text(st), source_file=rel_f))
                    continue

                t = ch.tag
                cls = set(ch.attrs.get("class", "").lower().split())
                if t in ("nav", "footer", "style", "head", "header"):
                    continue
                if t == "script":
                    if "math/tex" in ch.attrs.get("type", "").lower() and "mode=display" in ch.attrs.get("type", "").lower():
                        blocks.append(ir.MathDisplay(body=_dom_text(ch).strip(), dialect="latex", source_file=rel_f))
                    continue
                if "math" in cls and "display" in cls:
                    raw_m = _dom_text(ch).strip()
                    if raw_m.startswith(r"\[") and raw_m.endswith(r"\]"):
                        raw_m = raw_m[2:-2].strip()
                    elif raw_m.startswith("$$") and raw_m.endswith("$$"):
                        raw_m = raw_m[2:-2].strip()
                    blocks.append(ir.MathDisplay(body=raw_m, dialect="latex", source_file=rel_f))
                    continue
                if "footnotes" in cls:
                    continue
                if "bibliography" in cls:
                    items = [re.sub(r"\s+", " ", _dom_text(c)).strip() for c in ch.children if isinstance(c, _DomNode)]
                    blocks.append(ir.BibSection(entries=[(f"ref{i+1}", txt) for i, txt in enumerate(items) if txt], source_file=rel_f))
                    continue
                if "index" in cls:
                    items = [re.sub(r"\s+", " ", _dom_text(c)).strip() for c in ch.children if isinstance(c, _DomNode)]
                    blocks.append(ir.IndexSection(entries=[it for it in items if it], source_file=rel_f))
                    continue

                if t in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    lvl = min(4, int(t[1]))
                    htxt = re.sub(r"\s+", " ", _dom_text(ch)).strip()
                    if htxt:
                        blocks.append(ir.Heading(level=lvl, title=htxt, source_file=rel_f))
                    continue

                # Box / Proof semantic divs
                matched_box = next((_BOX_KINDS_LOWER[c] for c in cls if c in _BOX_KINDS_LOWER), None)
                if matched_box:
                    inner_blks = _walk_blocks(ch.children) or [ir.Paragraph(inlines=_dom_to_inlines(ch.children, cur_sec.footnotes), source_file=rel_f)]
                    blocks.append(ir.Box(
                        kind=matched_box,
                        name=ch.attrs.get("data-title") or ch.attrs.get("title") or None,
                        blocks=_lift_inline_lists_in_markup_blocks(
                            inner_blks, fmt="html",
                            parse_fn=_split_inline_math_text,
                            sf=rel_f, sl=1,
                        ),
                        source_file=rel_f,
                    ))
                    continue
                if "proof" in cls:
                    inner_blks = _walk_blocks(ch.children)
                    blocks.append(ir.Proof(variant="proof", blocks=inner_blks, source_file=rel_f))
                    continue

                if t == "figure" or t == "img":
                    imgs: list[str] = []
                    cap = ""
                    def _find_imgs(nd: _DomNode) -> None:
                        nonlocal cap
                        if nd.tag == "img" and nd.attrs.get("src"):
                            mp = _find_contained_media(nd.attrs["src"], base_dir=hpath.parent, input_root=root_dir, image_map=image_map)
                            if mp:
                                imgs.append(mp)
                            elif nd.attrs.get("alt") and not cap:
                                cap = nd.attrs["alt"]
                        elif nd.tag == "figcaption":
                            cap = re.sub(r"\s+", " ", _dom_text(nd)).strip()
                        for cc in nd.children:
                            if isinstance(cc, _DomNode):
                                _find_imgs(cc)
                    _find_imgs(ch)
                    if imgs:
                        blocks.append(ir.Figure(images=imgs, caption=cap, source_file=rel_f))
                    continue

                if t == "table":
                    headers: list[str] = []
                    rows: list[list[str]] = []
                    tcap = None
                    def _scan_tr(nd: _DomNode) -> None:
                        nonlocal tcap
                        if nd.tag == "caption":
                            tcap = re.sub(r"\s+", " ", _dom_text(nd)).strip()
                        elif nd.tag == "tr":
                            cells: list[str] = []
                            is_th = False
                            for tc in nd.children:
                                if isinstance(tc, _DomNode) and tc.tag in ("th", "td"):
                                    if tc.tag == "th":
                                        is_th = True
                                    cells.append(re.sub(r"\s+", " ", _dom_text(tc)).strip())
                            if cells:
                                if is_th and not headers:
                                    headers.extend(cells)
                                else:
                                    rows.append(cells)
                        else:
                            for cc in nd.children:
                                if isinstance(cc, _DomNode):
                                    _scan_tr(cc)
                    _scan_tr(ch)
                    if not headers and rows:
                        headers = rows.pop(0)
                    blocks.append(ir.Table(headers=headers, rows=rows, caption=tcap, source_file=rel_f))
                    continue

                if t in ("ul", "ol", "dl"):
                    lkind = "enumerate" if t == "ol" else ("description" if t == "dl" else "itemize")
                    litems: list[ir.ListItem] = []
                    for lc in ch.children:
                        if isinstance(lc, _DomNode) and lc.tag in ("li", "dd", "dt"):
                            litems.append(ir.ListItem(blocks=[ir.Paragraph(inlines=_dom_to_inlines(lc.children, cur_sec.footnotes), source_file=rel_f)]))
                    blocks.append(ir.ListBlock(kind=lkind, items=litems, source_file=rel_f))
                    continue

                if t == "pre":
                    blocks.append(ir.CodeBlock(language="", code=_dom_text(ch), source_file=rel_f))
                    continue
                if t == "blockquote":
                    blocks.append(ir.Quote(blocks=_walk_blocks(ch.children), source_file=rel_f))
                    continue
                if t == "p":
                    raw_p = _dom_text(ch).strip()
                    if (raw_p.startswith("$$") and raw_p.endswith("$$")) or (raw_p.startswith(r"\[") and raw_p.endswith(r"\]")):
                        blocks.append(ir.MathDisplay(body=raw_p[2:-2].strip(), dialect="latex", source_file=rel_f))
                    else:
                        inl = _dom_to_inlines(ch.children, cur_sec.footnotes)
                        if inl:
                            blocks.append(ir.Paragraph(inlines=inl, source_file=rel_f))
                    continue

                blocks.extend(_walk_blocks(ch.children))
            return blocks

        parsed_blocks = _walk_blocks(body_node.children)
        for blk in parsed_blocks:
            if isinstance(blk, ir.Heading) and blk.level == 1:
                if cur_sec.blocks or cur_sec.footnotes:
                    sections.append(cur_sec)
                chap_no += 1
                meta.docclass = "book" if len(files) > 1 or chap_no > 1 else meta.docclass
                cur_sec = ir.SectionUnit(
                    id=f"ch{chap_no:02d}", kind="chapter", number=str(chap_no),
                    title=blk.title, rel_slug=f"ch{chap_no:02d}", footnotes=dict(footnotes),
                )
            else:
                cur_sec.blocks.append(blk)

    if cur_sec.blocks or cur_sec.footnotes or not sections:
        sections.append(cur_sec)
    if meta.title == "Lecture Notes and Textbook" and sections and sections[0].title:
        meta.title = sections[0].title

    return ir.Document(
        metadata=meta,
        sections=sections,
        images=image_map,
        source_format="html",
        source_files=source_files,
        review_items=[],
    )


# ===========================================================================
# Typst Parser (scan_typst_spans driven + cycle-safe #include containment)
# ===========================================================================
def _read_typst_call(txt: str, open_pos: int) -> tuple[str, int]:
    """Read matched `(...)` call args starting at `(` ignoring MATH/STRING/RAW_BLOCK/COMMENT."""
    return lexers.read_typst_balanced(txt, open_pos, "(", ")")


def _extract_typst_kwarg(arg_opts: str, key: str) -> str | None:
    """Extract `[...]` or `\"...\"` named argument value preserving math/brackets inside."""
    m = re.search(rf"\b{re.escape(key)}\s*:\s*", arg_opts)
    if not m:
        return None
    pos = m.end()
    if pos >= len(arg_opts):
        return None
    if arg_opts[pos] == "[":
        val, end_p = lexers.read_typst_balanced(arg_opts, pos, "[", "]")
        return val if end_p != -1 else None
    if arg_opts[pos] == '"':
        j = pos + 1
        while j < len(arg_opts):
            if arg_opts[j] == "\\":
                j += 2
                continue
            if arg_opts[j] == '"':
                return arg_opts[pos + 1 : j].replace('\\"', '"').replace("\\\\", "\\")
            j += 1
    return None


def _parse_typst_inlines(text: str) -> list[ir.Inline]:
    out: list[ir.Inline] = []
    spans = lexers.scan_typst_spans(text)
    for sp in spans:
        if sp.kind in ("LINE_COMMENT", "BLOCK_COMMENT"):
            continue
        if sp.kind == "MATH":
            inner = sp.text[1:-1] if sp.text.endswith("$") and len(sp.text) >= 2 else sp.text[1:]
            out.append(ir.MathInline(body=inner.strip(), dialect="typst"))
            continue
        if sp.kind == "RAW_BLOCK":
            code = sp.text.strip("`")
            out.append(ir.Code(code))
            continue
        # Parse simple Typst markup (*strong*, _emph_, #strong[...], #emph[...], #footnote[...], @ref)
        seg = sp.text
        pat = re.compile(r"\*([^*]+)\*|_([^_]+)_|#strong\[([^\]]+)\]|#emph\[([^\]]+)\]|#footnote\[([^\]]+)\]|@([A-Za-z0-9:_-]+)")
        pos = 0
        for m in pat.finditer(seg):
            if m.start() > pos:
                out.append(ir.Text(seg[pos : m.start()]))
            if m.group(1) is not None:
                out.append(ir.Strong([ir.Text(m.group(1))]))
            elif m.group(2) is not None:
                out.append(ir.Emph([ir.Text(m.group(2))]))
            elif m.group(3) is not None:
                out.append(ir.Strong([ir.Text(m.group(3))]))
            elif m.group(4) is not None:
                out.append(ir.Emph([ir.Text(m.group(4))]))
            elif m.group(5) is not None:
                out.append(ir.Footnote(children=[ir.Text(m.group(5).strip())]))
            elif m.group(6) is not None:
                out.append(ir.Ref(target=m.group(6)))
            pos = m.end()
        if pos < len(seg):
            out.append(ir.Text(seg[pos:]))
    return out


def parse_typst_project(input_path: pathlib.Path, *, input_root: pathlib.Path | None = None) -> ir.Document:
    """Parse `.typ` file or directory (`main.typ` / include-edge root) into canonical Document IR."""
    res_in = input_path.resolve()
    if not res_in.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")
    root_dir = (input_root or (res_in if res_in.is_dir() else res_in.parent)).resolve()
    if res_in.is_dir():
        cands = [p for p in sorted(res_in.rglob("*.typ")) if "cummings-style" not in p.name]
        if not cands:
            raise ValueError(f"No entry .typ file found in {res_in}")
        main_cand = next((p for p in cands if p.name.lower() == "main.typ"), None)
        entry_typ = main_cand or max(
            cands,
            key=lambda p: (len(re.findall(r"#include\s+\"([^\"]+)\"", io_safe.read_text_safe(p))), p.as_posix()),
        )
    else:
        entry_typ = res_in

    visited: set[pathlib.Path] = set()
    expanded_chunks: list[tuple[str, int, str]] = []
    source_files: list[str] = []

    def _walk_typ(p: pathlib.Path) -> None:
        rp = p.resolve()
        if rp in visited or not rp.is_file():
            return
        visited.add(rp)
        rel = rp.relative_to(root_dir.resolve()).as_posix()
        source_files.append(rel)
        raw = io_safe.read_text_safe(rp)
        # Check ALL Typst resource/include/import path escapes cleanly on contiguous masked text
        masked_typ = "".join(
            sp_t.text if sp_t.kind not in ("LINE_COMMENT", "BLOCK_COMMENT", "RAW_BLOCK")
            else "\n" * sp_t.text.count("\n")
            for sp_t in lexers.scan_typst_spans(raw)
        )
        for m_imp in lexers.TYPST_INCLUDE_IMPORT_RE.finditer(masked_typ):
            t_ref = m_imp.group(1)
            if not t_ref.startswith("@"):
                io_safe.resolve_contained_path(rp.parent, t_ref, input_root=root_dir)
        for m_fn in lexers.TYPST_RESOURCE_CALL_RE.finditer(masked_typ):
            args_s, end_a = lexers.read_typst_balanced(masked_typ, m_fn.end() - 1, "(", ")")
            if end_a == -1:
                continue
            for t_ref in lexers.extract_typst_resource_arg_strings(args_s):
                if not t_ref.startswith("@"):
                    io_safe.resolve_contained_path(rp.parent, t_ref, input_root=root_dir)

        for lno, ln in enumerate(raw.splitlines(), 1):
            st = ln.strip()
            m_inc = re.match(r'^#include\s*"([^"]+)"\s*$', st)
            if m_inc:
                target = io_safe.resolve_contained_path(rp.parent, m_inc.group(1), input_root=root_dir)
                if target.is_file():
                    _walk_typ(target)
                    continue
            expanded_chunks.append((rel, lno, ln))

    _walk_typ(entry_typ)
    full_text = "\n".join(x[2] for x in expanded_chunks)

    meta = ir.DocMetadata(docclass="book")
    m_doc = re.search(r'#set\s+document\(([^)]*)\)', full_text)
    if m_doc:
        for k, attr in (("title", "title"), ("author", "author")):
            mv = re.search(rf'\b{k}\s*:\s*"([^"]*)"', m_doc.group(1))
            if mv:
                setattr(meta, attr, mv.group(1))
    m_let_title = re.search(r'#let\s+TITLE\s*=\s*"([^"]*)"', full_text)
    if m_let_title:
        meta.title = m_let_title.group(1)
    m_let_sub = re.search(r'#let\s+SUBTITLE\s*=\s*"([^"]*)"', full_text)
    if m_let_sub:
        meta.subtitle = m_let_sub.group(1)
    m_let_auth = re.search(r'#let\s+AUTHOR\s*=\s*"([^"]*)"', full_text)
    if m_let_auth:
        meta.author = m_let_auth.group(1)
    m_let_th = re.search(r'#let\s+THEME\s*=\s*"([^"]*)"', full_text)
    if m_let_th and m_let_th.group(1) in ("playful", "grayscale", "cobalt", "forest", "burgundy"):
        meta.theme = m_let_th.group(1)

    image_map: dict[str, pathlib.Path] = {}
    sections: list[ir.SectionUnit] = []
    chap_no = 0
    front_mode = False
    back_mode = False
    cur_sec = ir.SectionUnit(id="sec_00", kind="front", title="Introduction", rel_slug="sec_00")

    # Strip header setup boilerplates (#import/#show/#let/#set/#outline/#cummings_title_page)
    lines = [(rf, sl, ln) for rf, sl, ln in expanded_chunks]
    n = len(lines)
    idx = 0
    para_buf: list[tuple[int, str]] = []

    def _flush_typ_para() -> None:
        if not para_buf:
            return
        sl0 = para_buf[0][0]
        raw_p = "\n".join(x[1] for x in para_buf).strip()
        para_buf.clear()
        if not raw_p:
            return
        # Check display math block `$ ... $` (has spaces inside $ and $)
        if raw_p.startswith("$") and raw_p.endswith("$") and len(raw_p) > 2:
            inner = raw_p[1:-1]
            if inner.startswith(" ") or inner.endswith(" ") or "\n" in inner:
                cur_sec.blocks.append(ir.MathDisplay(body=inner.strip(), dialect="typst", source_line=sl0))
                return
        cur_sec.blocks.append(ir.Paragraph(
            inlines=_parse_typst_inlines(raw_p),
            native_fmt="typst",
            native_source=raw_p,
            source_line=sl0,
        ))

    def _typst_body_blocks(body_txt: str, *, src_file: str, src_line: int) -> list[ir.Block]:
        blocks_out: list[ir.Block] = []
        # Split cleanly around standalone #cummings_connective[...] lines as well as blank lines
        raw_parts = re.split(
            r'(\n[ \t]*#cummings_connective\s*(?:\[[^\]]*\]|\(\s*"[^"]*"\s*\))[ \t]*(?:\n|\Z)|^[ \t]*#cummings_connective\s*(?:\[[^\]]*\]|\(\s*"[^"]*"\s*\))[ \t]*\n)',
            body_txt.strip(),
            flags=re.MULTILINE,
        )
        for part in raw_parts:
            if not part or not part.strip():
                continue
            st_p = part.strip()
            m_conn = re.match(r'^#cummings_connective\s*(?:\[([^\]]*)\]|\(\s*"([^"]*)"\s*\))\s*$', st_p)
            if m_conn:
                blocks_out.append(ir.Connective(
                    text=(m_conn.group(1) if m_conn.group(1) is not None else m_conn.group(2) or "").strip(),
                    source_file=src_file,
                    source_line=src_line,
                ))
                continue
            for ch in [c.strip() for c in re.split(r"\n\s*\n", part.strip()) if c.strip()]:
                if ch.startswith("$") and ch.endswith("$") and len(ch) > 2:
                    inner = ch[1:-1]
                    if inner.startswith(" ") or inner.endswith(" ") or "\n" in inner:
                        blocks_out.append(ir.MathDisplay(body=inner.strip(), dialect="typst", source_file=src_file, source_line=src_line))
                        continue
                blocks_out.append(ir.Paragraph(
                    inlines=_parse_typst_inlines(ch),
                    native_fmt="typst",
                    native_source=ch,
                    source_file=src_file,
                    source_line=src_line,
                ))
        return blocks_out or [ir.Paragraph(inlines=[], native_fmt="typst", native_source="", source_file=src_file, source_line=src_line)]

    def _typst_cell_to_tex_text(cell: str) -> str:
        from . import math_bridge
        parts = re.split(r"(\$[^$\n]+\$)", cell.strip())
        out_c: list[str] = []
        for p in parts:
            if p.startswith("$") and p.endswith("$") and len(p) >= 2:
                conv, ok, _ = math_bridge.translate_math(p[1:-1], "typst", "latex", display=False)
                out_c.append(f"${conv if ok else p[1:-1]}$")
            else:
                out_c.append(re.sub(r"\*([^*]+)\*", r"\1", p))
        return "".join(out_c).strip()

    box_call_names = set(ir.BOX_KINDS)
    proof_call_names = {"cummings_proof": "proof", "fake_proof": "fake", "proof_idea": "idea", "proof_sketch": "sketch", "scratch_work": "scratch", "solution": "solution"}

    while idx < n:
        rf, sl, ln = lines[idx]
        st = ln.strip()

        if re.match(r'^#show:\s*cummings_frontmatter\b', st):
            _flush_typ_para()
            front_mode = True
            back_mode = False
            idx += 1
            continue
        if re.match(r'^#show:\s*cummings_mainmatter\b', st):
            _flush_typ_para()
            front_mode = False
            back_mode = False
            idx += 1
            continue
        if re.match(r'^#show:\s*cummings_backmatter\b', st):
            _flush_typ_para()
            front_mode = False
            back_mode = True
            idx += 1
            continue

        m_unnum_t = re.match(r'^#(?:heading\(\s*level:\s*1\s*,\s*numbering:\s*none\s*\)|cummings_unnumchap)\s*\[([^\]]+)\]\s*$', st)
        if m_unnum_t:
            _flush_typ_para()
            if cur_sec.blocks:
                sections.append(cur_sec)
            k_sec: Any = "back" if back_mode else "front"
            u_idx = len(sections) + 1
            cur_sec = ir.SectionUnit(
                id=f"{k_sec}_{u_idx:02d}", kind=k_sec,
                title=m_unnum_t.group(1).strip(), rel_slug=f"{k_sec}_{u_idx:02d}",
            )
            idx += 1
            continue

        if re.match(r'^#(?:import\b|set\s+(?:heading|document)\b|show\s*:|let\s+[A-Z_]+\b|cummings_title_page\b|cummings_frontmatter\b|cummings_mainmatter\b|cummings_backmatter\b|cummings_results_outline\b|outline\b)', st):
            # Skip multi-line parens if open
            depth = st.count("(") - st.count(")")
            idx += 1
            while idx < n and depth > 0:
                depth += lines[idx][2].count("(") - lines[idx][2].count(")")
                idx += 1
            continue

        # Comment lines
        if st.startswith("//"):
            idx += 1
            continue

        # Typst Heading = ...
        m_h = re.match(r"^(=+)\s+(.+)$", st)
        if m_h:
            _flush_typ_para()
            lvl = min(4, len(m_h.group(1)))
            htitle = m_h.group(2).strip()
            if lvl == 1:
                if cur_sec.blocks:
                    sections.append(cur_sec)
                chap_no += 1
                cur_sec = ir.SectionUnit(
                    id=f"ch{chap_no:02d}", kind="chapter", number=str(chap_no),
                    title=htitle, rel_slug=f"ch{chap_no:02d}",
                )
            else:
                cur_sec.blocks.append(ir.Heading(level=lvl, title=htitle, source_file=rf, source_line=sl))
            idx += 1
            continue

        # #theorem / #definition / #cummings_proof / #exercise calls
        m_call = re.match(r"^#([A-Za-z_][A-Za-z0-9_]*)\b", st)
        if m_call and (m_call.group(1) in box_call_names or m_call.group(1) in proof_call_names or m_call.group(1) in ("exercise", "exercises", "cummings_banner", "cummings_connective", "cummings_fig", "cummings_table", "figure", "bibliography")):
            _flush_typ_para()
            cname = m_call.group(1)
            # Rejoin multi-line call using span-aware delimiter balance (ignores MATH/STRING/RAW_BLOCK/COMMENTS)
            def _markup_balance(chunk_s: str) -> tuple[int, int]:
                pb = 0
                bb = 0
                for sp_b in lexers.scan_typst_spans(chunk_s):
                    if sp_b.kind != "MARKUP":
                        continue
                    pb += sp_b.text.count("(") - sp_b.text.count(")")
                    bb += sp_b.text.count("[") - sp_b.text.count("]")
                return pb, bb

            buf_chunks = [ln]
            p_bal, b_bal = _markup_balance(ln)
            idx += 1
            while idx < n and (p_bal > 0 or b_bal > 0 or (lines[idx][2].lstrip().startswith("["))):
                nxt = lines[idx][2]
                buf_chunks.append(nxt)
                p_bal, b_bal = _markup_balance("\n".join(buf_chunks))
                idx += 1
            call_txt = "\n".join(buf_chunks).strip()
            lbl = None
            m_lbl = re.search(r"<([A-Za-z0-9:_-]+)>\s*$", call_txt)
            if m_lbl:
                lbl = m_lbl.group(1)
                call_txt = call_txt[: m_lbl.start()].strip()

            arg_opts = ""
            body_inner = ""
            pos = len(cname) + 1
            while pos < len(call_txt) and call_txt[pos].isspace():
                pos += 1
            if pos < len(call_txt) and call_txt[pos] == "(":
                arg_opts, pos_next = _read_typst_call(call_txt, pos)
                pos = pos_next if pos_next != -1 else len(call_txt)
            while pos < len(call_txt) and call_txt[pos].isspace():
                pos += 1
            if pos < len(call_txt) and call_txt[pos] == "[":
                body_inner, pos_body = lexers.read_typst_balanced(call_txt, pos, "[", "]")
                if pos_body == -1:
                    body_inner = call_txt[pos + 1 :]

            if cname in box_call_names:
                m_num = re.search(r'num\s*:\s*"([^"]*)"', arg_opts)
                name_val = _extract_typst_kwarg(arg_opts, "name")
                head_val = _extract_typst_kwarg(arg_opts, "head")
                cur_sec.blocks.append(ir.Box(
                    kind=cname,
                    number=m_num.group(1) if m_num else None,
                    name=name_val, head=head_val, label=lbl,
                    blocks=_lift_inline_lists_in_markup_blocks(
                        _typst_body_blocks(body_inner, src_file=rf, src_line=sl),
                        fmt="typst", parse_fn=_parse_typst_inlines,
                        sf=rf, sl=sl,
                    ),
                    source_file=rf, source_line=sl,
                ))
            elif cname in proof_call_names:
                m_pl = re.search(r'label\s*:\s*"([^"]*)"', arg_opts)
                cur_sec.blocks.append(ir.Proof(
                    variant=proof_call_names[cname],
                    label_text=m_pl.group(1) if m_pl else None,
                    starred=("starred: true" in arg_opts),
                    blocks=_typst_body_blocks(body_inner, src_file=rf, src_line=sl),
                    source_file=rf, source_line=sl,
                ))
            elif cname == "exercise":
                m_exn = re.search(r'num\s*:\s*"([^"]*)"', arg_opts)
                cur_sec.blocks.append(ir.ExerciseBlock(
                    inline=True,
                    items=[ir.ExerciseItem(
                        number=m_exn.group(1) if m_exn else None,
                        starred=("starred: true" in arg_opts),
                        blocks=_typst_body_blocks(body_inner, src_file=rf, src_line=sl),
                    )],
                    source_file=rf, source_line=sl,
                ))
            elif cname == "exercises":
                ex_items: list[ir.ExerciseItem] = []
                p_ex = 0
                while True:
                    m_ex = re.search(r"#exercise\b", body_inner[p_ex:])
                    if not m_ex:
                        break
                    q_pos = p_ex + m_ex.end()
                    while q_pos < len(body_inner) and body_inner[q_pos].isspace():
                        q_pos += 1
                    arg_ex = ""
                    if q_pos < len(body_inner) and body_inner[q_pos] == "(":
                        arg_ex, q_next = _read_typst_call(body_inner, q_pos)
                        if q_next == -1:
                            p_ex += m_ex.end() + 1
                            continue
                        q_pos = q_next
                    while q_pos < len(body_inner) and body_inner[q_pos].isspace():
                        q_pos += 1
                    ex_body = ""
                    if q_pos < len(body_inner) and body_inner[q_pos] == "[":
                        ex_body, q_next = lexers.read_typst_balanced(body_inner, q_pos, "[", "]")
                        if q_next == -1:
                            p_ex += m_ex.end() + 1
                            continue
                        q_pos = q_next
                    m_exn = re.search(r'num\s*:\s*"([^"]*)"', arg_ex)
                    ex_items.append(ir.ExerciseItem(
                        number=m_exn.group(1) if m_exn else None,
                        starred=("starred: true" in arg_ex),
                        blocks=_typst_body_blocks(ex_body, src_file=rf, src_line=sl),
                    ))
                    p_ex = max(q_pos, p_ex + m_ex.end() + 1)
                if ex_items:
                    cur_sec.blocks.append(ir.ExerciseBlock(
                        inline=("inline: true" in arg_opts),
                        items=ex_items,
                        source_file=rf, source_line=sl,
                    ))
            elif cname == "cummings_table":
                cap_t = _extract_typst_kwarg(arg_opts, "caption")
                cols_m = re.search(r"columns\s*:\s*(\d+)", body_inner)
                ncols = int(cols_m.group(1)) if cols_m else 0
                raw_cells: list[str] = []
                p_tb = body_inner.find("#table(")
                if p_tb >= 0:
                    tbl_args, tbl_end = _read_typst_call(body_inner, p_tb + len("#table"))
                    if tbl_end == -1:
                        tbl_args = ""
                    scan_p = 0
                    while scan_p < len(tbl_args):
                        if tbl_args[scan_p] == "[":
                            cell_raw, next_sp = lexers.read_typst_balanced(tbl_args, scan_p, "[", "]")
                            if next_sp == -1:
                                scan_p += 1
                                continue
                            raw_cells.append(_typst_cell_to_tex_text(cell_raw))
                            scan_p = next_sp
                        else:
                            scan_p += 1
                hdrs: list[str] = []
                trows: list[list[str]] = []
                if ncols > 0 and raw_cells:
                    hdrs = raw_cells[:ncols]
                    for ri in range(ncols, len(raw_cells), ncols):
                        trows.append(raw_cells[ri : ri + ncols])
                cur_sec.blocks.append(ir.Table(
                    headers=hdrs, rows=trows, caption=cap_t, label=lbl,
                    raw_fallback=call_txt + (f" <{lbl}>" if lbl else ""),
                    raw_dialect="typst",
                    source_file=rf, source_line=sl,
                ))
            elif cname == "cummings_banner":
                b_title = arg_opts.strip().strip('"') or body_inner.strip()
                cur_sec.blocks.append(ir.Banner(title=b_title, mini=False, source_file=rf, source_line=sl))
            elif cname == "cummings_connective":
                c_word = arg_opts.strip().strip('"') or body_inner.strip()
                cur_sec.blocks.append(ir.Connective(text=c_word, source_file=rf, source_line=sl))
            elif cname in ("cummings_fig", "figure"):
                m_im = re.search(r'image\(\s*"([^"]+)"', call_txt)
                imgs = []
                if m_im:
                    mp = _find_contained_media(m_im.group(1), base_dir=root_dir, input_root=root_dir, image_map=image_map)
                    if mp:
                        imgs.append(mp)
                cap = _extract_typst_kwarg(arg_opts, "caption") or ""
                if imgs or cap:
                    cur_sec.blocks.append(ir.Figure(images=imgs, caption=cap, label=lbl, source_file=rf, source_line=sl))
            elif cname == "bibliography":
                bib_f = arg_opts.strip().strip('"')
                if bib_f:
                    bib_rel = io_safe.resolve_contained_path(root_dir, bib_f, input_root=root_dir)
                    if bib_rel.is_file():
                        meta.bib_files.append(bib_rel.resolve().relative_to(root_dir.resolve()).as_posix())
                cur_sec.blocks.append(ir.BibSection(bib_files=list(meta.bib_files), source_file=rf, source_line=sl))
            continue

        # Multi-line display math `$ ... $` ONLY when the entire line is a single unclosed MATH span
        if st.startswith("$"):
            spans_line = lexers.scan_typst_spans(st)
            if len(spans_line) == 1 and spans_line[0].kind == "MATH" and (st == "$" or not spans_line[0].text.endswith("$")):
                _flush_typ_para()
                m_chunks = [st[1:]]
                idx += 1
                while idx < n:
                    nxt_ln = lines[idx][2]
                    if "$" in nxt_ln:
                        m_chunks.append(nxt_ln.split("$", 1)[0])
                        idx += 1
                        break
                    m_chunks.append(nxt_ln)
                    idx += 1
                cur_sec.blocks.append(ir.MathDisplay(body="\n".join(m_chunks).strip(), dialect="typst", source_file=rf, source_line=sl))
                continue

        if not st:
            _flush_typ_para()
            idx += 1
            continue

        para_buf.append((sl, ln))
        idx += 1

    _flush_typ_para()
    if cur_sec.blocks or not sections:
        sections.append(cur_sec)

    return ir.Document(
        metadata=meta,
        sections=sections,
        images=image_map,
        source_format="typst",
        source_files=source_files,
        review_items=[],
    )


def detect_input_format(input_path: pathlib.Path) -> str:
    """Detect source format (`latex` | `typst` | `markdown` | `html`) cleanly; fail closed on `.pdf`."""
    p = input_path.resolve()
    suf = p.suffix.lower()
    if suf == ".pdf":
        raise ValueError("Unsupported raw PDF input (--input *.pdf). Run external OCR (e.g., Mathpix) into .tex/.md first, and pass the original PDF via --ref-pdf for targeted visual PNG verification.")
    if suf == ".tex":
        return "latex"
    if suf == ".typ":
        return "typst"
    if suf in (".md", ".markdown"):
        return "markdown"
    if suf in (".html", ".htm"):
        return "html"
    if p.is_dir():
        for fmt, exts in (("latex", ("*.tex",)), ("typst", ("*.typ",)), ("html", ("*.html", "*.htm")), ("markdown", ("*.md",))):
            for ex in exts:
                if any(p.rglob(ex)):
                    return fmt
    raise ValueError(f"Unsupported input file or directory format: {input_path}")

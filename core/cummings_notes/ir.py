# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Canonical Block-Level Document IR, dialect-tagged math nodes,
prose-only multiset word retention, and bounded review queue clustering."""

from __future__ import annotations

import collections
import html
import json
import pathlib
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Sequence

from .lexers import scan_tex_spans, scan_typst_spans

Dialect = Literal["latex", "typst"]

BOX_KINDS: tuple[str, ...] = (
    "definition", "fact", "notation", "axiom", "property",
    "proposition", "theorem", "lemma", "corollary", "principle",
    "conjecture", "fakeproposition", "example", "examplelong",
    "remark", "notebox",
)

UNNUMBERED_BOX_KINDS = {"remark", "notebox"}

SEVERITY_RANK = {"blocker": 0, "warning": 1, "info": 2}

CATEGORY_DEFAULT_SEVERITY: dict[str, str] = {
    "lint_error": "blocker",
    "ocr_corrupted_tag": "blocker",
    "word_retention_drop": "blocker",
    "untranslatable_math": "warning",
    "raw_passthrough": "warning",
    "lint_warning": "warning",
    "undefined_macro": "warning",
    "pedagogical_structure": "info",
}


# ---------------------------------------------------------------------------
# Inline AST (used for cross-format markup/structured emission)
# ---------------------------------------------------------------------------
@dataclass
class Text:
    value: str


@dataclass
class Emph:
    children: list[Inline]


@dataclass
class Strong:
    children: list[Inline]


@dataclass
class Code:
    value: str


@dataclass
class Underline:
    children: list[Inline]


@dataclass
class MathInline:
    body: str
    dialect: Dialect = "latex"


@dataclass
class Link:
    label: str
    url: str


@dataclass
class Ref:
    target: str


@dataclass
class Cite:
    keys: list[str]
    note: str = ""


@dataclass
class Footnote:
    children: list[Inline]
    marker: str | None = None


@dataclass
class ImageInline:
    src: str
    alt: str = ""


@dataclass
class LineBreak:
    pass


@dataclass
class RawInline:
    fmt: Dialect
    content: str


Inline = Text | Emph | Strong | Underline | Code | MathInline | Link | Ref | Cite | Footnote | ImageInline | LineBreak | RawInline


# ---------------------------------------------------------------------------
# Block-Level Document IR (preserves same-format inline prose/math spans)
# ---------------------------------------------------------------------------
@dataclass
class Heading:
    level: int  # 1=chapter/main section, 2=section, 3=subsection, 4=subsubsection
    title: str
    short_title: str | None = None
    number: str | None = None
    starred: bool = False
    label: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Paragraph:
    inlines: list[Inline] = field(default_factory=list)
    native_fmt: Dialect | None = None
    native_source: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class MathDisplay:
    body: str
    dialect: Dialect = "latex"
    env: str = "displaymath"  # displaymath | equation | align | gather | multline
    label: str | None = None
    tag: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Box:
    kind: str  # canonical member of BOX_KINDS
    number: str | None = None
    name: str | None = None
    head: str | None = None
    label: str | None = None
    breakable: bool | None = None
    blocks: list[Block] = field(default_factory=list)
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Proof:
    variant: str = "proof"  # proof | fake | idea | sketch | scratch | solution | outline
    label_text: str | None = None
    starred: bool = False
    blocks: list[Block] = field(default_factory=list)
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class ProofStep:
    title: str
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class MarginNote:
    content: str
    vshift: str = "0pt"
    native_fmt: Dialect | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class UpsideDown:
    content: str
    native_fmt: Dialect | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Figure:
    images: list[str]
    caption: str = ""
    short_caption: str | None = None
    label: str | None = None
    width_hint: str | None = None
    native_latex_body: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]
    alignments: list[str] = field(default_factory=list)  # l | c | r
    caption: str | None = None
    label: str | None = None
    raw_fallback: str | None = None
    raw_dialect: Dialect | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class ListItem:
    blocks: list[Block]
    marker: str | None = None


@dataclass
class ListBlock:
    kind: str = "itemize"  # itemize | enumerate | description | numlist | romanlist | subexlist
    items: list[ListItem] = field(default_factory=list)
    start: int = 1
    label_style: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class CodeBlock:
    language: str
    code: str
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class ExerciseItem:
    number: str | None
    starred: bool
    blocks: list[Block] = field(default_factory=list)


@dataclass
class ExerciseBlock:
    inline: bool = False
    sup_note: str | None = None
    items: list[ExerciseItem] = field(default_factory=list)
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Quote:
    blocks: list[Block] = field(default_factory=list)
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Banner:
    title: str
    mini: bool = False
    sup_note: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class Connective:
    text: str
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class BibSection:
    entries: list[tuple[str, str]] = field(default_factory=list)  # (key, text)
    bib_files: list[str] = field(default_factory=list)
    bib_style: str = "plain"
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class IndexSection:
    entries: list[str] = field(default_factory=list)
    is_static_ocr: bool = False
    disclaimer: str | None = None
    source_file: str | None = None
    source_line: int | None = None


@dataclass
class RawPassThrough:
    fmt: Dialect
    content: str
    reason: str = "unrecognized_construct"
    source_file: str | None = None
    source_line: int | None = None


Block = (
    Heading | Paragraph | MathDisplay | Box | Proof | ProofStep | MarginNote |
    UpsideDown | Figure | Table | ListBlock | CodeBlock | ExerciseBlock |
    Quote | Banner | Connective | BibSection | IndexSection | RawPassThrough
)


@dataclass
class DocMetadata:
    title: str = "Lecture Notes and Textbook"
    headtitle: str = ""
    subtitle: str = "Typeset in Calibrated v5.2 Cummings Style"
    author: str = "Author Name"
    affiliation: str = ""
    date: str = ""
    language: str = "en"
    docclass: str = "book"  # book | article
    theme: str = "playful"
    margins: str = "exact"
    paper: str = "letter"
    openany: bool = False
    colorlinks: bool = False
    bib_mode: str = "bibtex"  # bibtex | biblatex
    bib_files: list[str] = field(default_factory=list)
    extra_preamble_pre: list[str] = field(default_factory=list)
    extra_preamble_post: list[str] = field(default_factory=list)
    custom_macros: list[str] = field(default_factory=list)


@dataclass
class SectionUnit:
    id: str
    kind: Literal["front", "chapter", "appendix", "back"] = "chapter"
    number: str | None = None
    title: str = ""
    short_title: str | None = None
    rel_slug: str = "ch01"
    blocks: list[Block] = field(default_factory=list)
    footnotes: dict[str, str] = field(default_factory=dict)


@dataclass
class ReviewItem:
    category: str
    code: str
    message: str
    action: str
    file: str = ""
    line: int = 0
    snippet: str = ""
    severity: str | None = None


@dataclass
class Document:
    metadata: DocMetadata = field(default_factory=DocMetadata)
    sections: list[SectionUnit] = field(default_factory=list)
    images: dict[str, pathlib.Path] = field(default_factory=dict)
    source_format: str = "latex"
    source_files: list[str] = field(default_factory=list)
    review_items: list[ReviewItem] = field(default_factory=list)

    def to_summary_dict(
        self,
        *,
        targets: Sequence[str],
        workspaces: dict[str, str | None],
        review_items: Sequence[ReviewItem] | None = None,
    ) -> dict[str, Any]:
        counts = collections.Counter()
        sec_rows: list[dict[str, Any]] = []

        def _count_inlines(inlines: Sequence[Inline]) -> int:
            words = 0
            for node in inlines:
                if isinstance(node, (Text, Code)):
                    words += len(re.findall(r"[A-Za-z0-9]{2,}", node.value))
                elif isinstance(node, MathInline):
                    counts["math_spans"] += 1
                else:
                    children = getattr(node, "children", None)
                    if children:
                        words += _count_inlines(children)
            return words

        def _count_blocks(blocks: Sequence[Block]) -> int:
            words = 0
            for b in blocks:
                if isinstance(b, Box):
                    counts["boxes"] += 1
                    words += _count_blocks(b.blocks)
                elif isinstance(b, Proof):
                    counts["proofs"] += 1
                    words += _count_blocks(b.blocks)
                elif isinstance(b, Figure):
                    counts["figures"] += 1
                elif isinstance(b, Table):
                    counts["tables"] += 1
                elif isinstance(b, ListBlock):
                    for it in b.items:
                        words += _count_blocks(it.blocks)
                elif isinstance(b, ExerciseBlock):
                    counts["exercises"] += len(b.items)
                    for ex in b.items:
                        words += _count_blocks(ex.blocks)
                elif isinstance(b, Quote):
                    words += _count_blocks(b.blocks)
                elif isinstance(b, MathDisplay):
                    counts["math_spans"] += 1
                elif isinstance(b, RawPassThrough):
                    counts["raw_passthrough"] += 1
                elif isinstance(b, Paragraph):
                    if b.native_source:
                        words += len(re.findall(r"[A-Za-z0-9]{2,}", b.native_source))
                    else:
                        words += _count_inlines(b.inlines)
            return words

        for sec in self.sections:
            wc = _count_blocks(sec.blocks)
            sec_rows.append({
                "id": sec.id,
                "kind": sec.kind,
                "title": sec.title,
                "block_count": len(sec.blocks),
                "word_count": wc,
            })

        eff_reviews = review_items if review_items is not None else self.review_items
        math_placeholders = sum(1 for r in eff_reviews if r.category == "untranslatable_math")
        raw_pass_items = sum(1 for r in eff_reviews if r.category == "raw_passthrough")
        return {
            "schema_version": "2.0",
            "source_format": self.source_format,
            "source_files": list(self.source_files),
            "targets": list(targets),
            "workspaces": dict(workspaces),
            "sections": sec_rows,
            "counts": {
                "boxes": counts["boxes"],
                "proofs": counts["proofs"],
                "figures": counts["figures"],
                "tables": counts["tables"],
                "exercises": counts["exercises"],
                "math_spans": counts["math_spans"],
                "raw_passthrough": max(counts["raw_passthrough"], raw_pass_items),
                "math_placeholders": math_placeholders,
            },
            "images_copied": len(self.images),
        }


# ---------------------------------------------------------------------------
# Prose-Only Multiset Word Retention
# ---------------------------------------------------------------------------
def _extract_tex_prose_tokens(text: str, *, strip_toc: bool) -> list[str]:
    # Strip TikZ/tikzcd diagram blocks and standalone macro option noise before prose scan
    clean_text = re.sub(
        r"\\begin\{(?:tikzpicture|tikzcd|pgfplots|axis)\}.*?\\end\{(?:tikzpicture|tikzcd|pgfplots|axis)\}",
        " ",
        text,
        flags=re.DOTALL,
    )
    # Keep ONLY PROSE spans; drop COMMENT, VERBATIM, MATH_INLINE, MATH_DISPLAY
    prose = " ".join(sp.text for sp in scan_tex_spans(clean_text) if sp.kind == "PROSE")
    # Drop document preamble if full document passed
    m_doc = re.search(r"\\begin\{document\}", prose)
    if m_doc:
        prose = prose[m_doc.end() :]
    m_end = re.search(r"\\end\{document\}", prose)
    if m_end:
        prose = prose[: m_end.start()]
    if strip_toc:
        prose = re.sub(
            r"\\(?:section|chapter)\*?\{\s*Contents\s*\}.*?(?=\\(?:section|chapter)\*?\{|\Z)",
            " ",
            prose,
            flags=re.DOTALL | re.IGNORECASE,
        )
    # Strip structural/non-prose arguments & commands
    for cmd in (
        "documentclass", "usepackage", "cummingsbooktitle", "cummingsheadtitle",
        "cummingssubtitle", "cummingsauthor", "cummingsaffiliation", "graphicspath",
        "label", "ref", "pageref", "cref", "Cref", "index", "hyperlink",
        "includegraphics", "bibliographystyle", "bibliography", "addbibresource",
        "input", "include", "hypersetup", "newtheorem", "declaretheorem",
        "cummingsrawmathtodo", "cummingsrawmathinline", "cummingsbanner", "cummingsminibanner",
    ):
        prose = re.sub(rf"\\{cmd}\*?(?:\[[^\]]*\])?(?:\{{[^}}]*\}}){{1,3}}(?:\[[^\]]*\])?", " ", prose)
    prose = re.sub(r"\\begin\{(?:tabular|tabularx)\}(?:\{[^}]*\})?\{[^}]*\}", " ", prose)
    prose = re.sub(r"\\(?:begin|end)\*?\{[^}]*\}", " ", prose)
    prose = re.sub(r"\b(?:num|label|tab|breakable|width|height|scale)\s*=\s*(?:\{[^}]*\}|[^\s,\]]+)", " ", prose)
    prose = re.sub(r"\b(?:name|head|title)\s*=", " ", prose)
    prose = re.sub(r"\\item\[([^\]]*)\]", r" \1 ", prose)
    prose = re.sub(r"\\[A-Za-z@]+\*?(?:\[[^\]]*\])?", " ", prose)
    return re.findall(r"[A-Za-z0-9\u00C0-\u024F]{2,}", prose.lower())


def _extract_typst_prose_tokens(text: str, *, strip_toc: bool) -> list[str]:
    # Strip Typst comments & raw blocks, plus preamble/import/image calls, while keeping readable titles/captions
    parts: list[str] = []
    spans = scan_typst_spans(text)
    for idx_s, sp in enumerate(spans):
        if sp.kind == "MARKUP":
            parts.append(sp.text)
        elif sp.kind == "STRING":
            # Include string content only when preceded by readable kwargs like name:/head:/caption:
            prev = spans[idx_s - 1].text if idx_s > 0 else ""
            if re.search(r"(?:name|head|caption)\s*:\s*$", prev):
                parts.append(" " + sp.text.strip('"') + " ")
    markup = " ".join(parts)
    if strip_toc:
        markup = re.sub(r"#outline\([^)]*\)", " ", markup, flags=re.DOTALL)
    markup = re.sub(r"#show\s*:\s*[^=]*=>\s*cummings_book\([^)]*\)", " ", markup, flags=re.DOTALL)
    markup = re.sub(r"#(?:cummings_raw_math_todo|cummings_raw_math_inline|image|bibliography|cummings_book|cummings_title_page|cummings_results_outline|heading)\([^)]*\)", " ", markup, flags=re.DOTALL)
    markup = re.sub(r"#set\s+[A-Za-z_][A-Za-z0-9_-]*\([^)]*\)", " ", markup, flags=re.DOTALL)
    markup = re.sub(r"#(?:import|include|set|show|let)\b[^\n]*", " ", markup)
    markup = re.sub(r"#(?:cummings_frontmatter|cummings_mainmatter|cummings_backmatter)\b", " ", markup)
    markup = re.sub(r"<[A-Za-z0-9:_-]+>|@[A-Za-z0-9:_-]+", " ", markup)
    markup = re.sub(
        r"\b(?:name|head|num|tab|label|caption|title|subtitle|author|theme|margins|paper|kind|token|breakable|starred|inline|docclass|openany|colorlinks|level|numbering|depth|columns)\s*:\s*(?:true|false|none|auto|[0-9]+(?:\.[0-9]+)?(?:pt|em|mm|cm|%)?)?",
        " ",
        markup,
    )
    markup = re.sub(r"#[A-Za-z_][A-Za-z0-9_-]*", " ", markup)
    return re.findall(r"[A-Za-z0-9\u00C0-\u024F]{2,}", markup.lower())


def _extract_markdown_prose_tokens(text: str) -> list[str]:
    # Strip YAML frontmatter, code fences, math $$/$, links/URLs, HTML tags
    s = re.sub(r"\A---\r?\n.*?\r?\n---\r?\n", " ", text, flags=re.DOTALL)
    s = re.sub(r"```.*?```|~~~.*?~~~", " ", s, flags=re.DOTALL)
    s = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]", " ", s, flags=re.DOTALL)
    s = re.sub(r"(?<!\\)\$[^$\n]+(?<!\\)\$", " ", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.findall(r"[A-Za-z0-9\u00C0-\u024F]{2,}", s.lower())


def _extract_html_prose_tokens(text: str) -> list[str]:
    s = re.sub(r"<head[^>]*>.*?</head>|<script[^>]*>.*?</script>|<style[^>]*>.*?</style>|<nav[^>]*>.*?</nav>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)", " ", s, flags=re.DOTALL)
    s = re.sub(r"(?<!\\)\$[^$\n]+(?<!\\)\$", " ", s)
    return re.findall(r"[A-Za-z0-9\u00C0-\u024F]{2,}", s.lower())


def _extract_prose_tokens(texts: Sequence[str], fmt: str, *, strip_toc: bool) -> list[str]:
    f = fmt.lower()
    out: list[str] = []
    for chunk in texts:
        if not chunk:
            continue
        if f in ("latex", "tex"):
            out.extend(_extract_tex_prose_tokens(chunk, strip_toc=strip_toc))
        elif f in ("typst", "typ"):
            out.extend(_extract_typst_prose_tokens(chunk, strip_toc=strip_toc))
        elif f in ("markdown", "md"):
            out.extend(_extract_markdown_prose_tokens(chunk))
        elif f in ("html", "htm"):
            out.extend(_extract_html_prose_tokens(chunk))
        else:
            out.extend(_extract_tex_prose_tokens(chunk, strip_toc=strip_toc))
    return out


def compute_word_retention(
    source_texts: Sequence[str],
    emitted_texts: Sequence[str],
    *,
    source_fmt: str = "latex",
    target_fmt: str = "latex",
    fail_threshold: float = 0.95,
    warn_threshold: float = 0.97,
) -> dict[str, Any]:
    """Compute prose-only multiset overlap ratio across body units."""
    src_tokens = _extract_prose_tokens(source_texts, source_fmt, strip_toc=True)
    out_tokens = _extract_prose_tokens(emitted_texts, target_fmt, strip_toc=True)
    src_cnt = collections.Counter(src_tokens)
    out_cnt = collections.Counter(out_tokens)
    overlap = sum((src_cnt & out_cnt).values())
    src_total = len(src_tokens)
    if src_total == 0:
        ratio = 1.0
        status = "OK"
    else:
        ratio = round(overlap / src_total, 4)
        if ratio < fail_threshold:
            status = "FIX_REQUIRED"
        elif ratio < warn_threshold:
            status = "WARN"
        else:
            status = "OK"
    return {
        "source_words": src_total,
        "emitted_words": len(out_tokens),
        "overlap_words": overlap,
        "ratio": ratio,
        "status": status,
    }


# ---------------------------------------------------------------------------
# Pattern-Clustered Queue Builder
# ---------------------------------------------------------------------------
def build_review_queue(
    items: Sequence[ReviewItem],
    *,
    mode: Literal["convert", "polish"],
    word_retention: dict[str, Any] | None = None,
    cap: int = 60,
    max_bytes: int = 128 * 1024,
) -> dict[str, Any]:
    """Cluster review items by signature, sort deterministically, and cap within budget."""
    clusters: dict[str, dict[str, Any]] = {}
    by_category: collections.Counter[str] = collections.Counter()
    total_blocker_raw = 0
    total_raw = 0

    for raw_item in items:
        sev = raw_item.severity or CATEGORY_DEFAULT_SEVERITY.get(raw_item.category, "warning")
        sig = f"{raw_item.category}:{raw_item.code}".strip(":")
        total_raw += 1
        by_category[raw_item.category] += 1
        if sev == "blocker":
            total_blocker_raw += 1

        entry = clusters.get(sig)
        if entry is None:
            entry = {
                "severity": sev,
                "category": raw_item.category,
                "signature": sig,
                "count": 0,
                "message": raw_item.message,
                "action": raw_item.action,
                "samples": [],
                "_seen_ctx": set(),
            }
            clusters[sig] = entry
        elif SEVERITY_RANK.get(sev, 2) < SEVERITY_RANK.get(entry["severity"], 2):
            entry["severity"] = sev

        entry["count"] += 1
        snip = re.sub(r"\s+", " ", raw_item.snippet).strip()[:240]
        if len(entry["samples"]) < 3:
            ctx_key = (raw_item.file, snip[:60])
            if ctx_key not in entry["_seen_ctx"] or len(entry["samples"]) == 0:
                entry["_seen_ctx"].add(ctx_key)
                entry["samples"].append({
                    "file": raw_item.file,
                    "line": raw_item.line,
                    "snippet": snip,
                })

    ordered = sorted(
        clusters.values(),
        key=lambda e: (SEVERITY_RANK.get(e["severity"], 2), -int(e["count"]), e["signature"]),
    )
    total_clusters = len(ordered)
    selected = ordered[:cap]
    formatted: list[dict[str, Any]] = []
    for idx, c in enumerate(selected, 1):
        formatted.append({
            "id": f"Q{idx:03d}",
            "severity": c["severity"],
            "category": c["category"],
            "signature": str(c["signature"])[:200],
            "count": c["count"],
            "samples_truncated": bool(c["count"] > len(c["samples"])),
            "message": str(c["message"])[:400],
            "action": str(c["action"])[:400],
            "samples": c["samples"],
        })

    def _assemble(cur_items: list[dict[str, Any]]) -> dict[str, Any]:
        ret_block = word_retention or {
            "source_words": 0, "emitted_words": 0, "overlap_words": 0, "ratio": 1.0, "status": "OK",
        }
        has_blocker = total_blocker_raw > 0 or ret_block.get("status") == "FIX_REQUIRED"
        payload: dict[str, Any] = {
            "schema_version": "2.0",
            "mode": mode,
            "status": "FIX_REQUIRED" if has_blocker else "OK",
            "total_raw_count": total_raw,
            "total_blocker_raw_count": total_blocker_raw,
            "total_clusters": total_clusters,
            "omitted_clusters": max(0, total_clusters - len(cur_items)),
            "cap": cap,
            "by_category": dict(sorted(by_category.items())),
            "word_retention": ret_block,
            "items": cur_items,
        }
        if by_category.get("pedagogical_structure", 0) > 0:
            payload["pedagogical_catalog"] = "db/pedagogical_catalog.json"
        return payload

    payload = _assemble(formatted)
    while len(formatted) > 1 and len((json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")) > max_bytes:
        formatted.pop()
        payload = _assemble(formatted)
    return payload

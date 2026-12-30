# Input & Output Backend Adapters (v2.0)

Deterministic converters accept **LaTeX** (`.tex`/`.zip`), **Typst** (`.typ`/`.zip`), **Markdown** (`.md`), and **HTML** (`.html`/`.htm`) and emit **Calibrated v5.2 LaTeX** and/or **Native Typst >= 0.12.0**.

> **Input Policy:** Raw `--input *.pdf` fails closed (`exit 1`). Run external OCR (such as Mathpix) into `.tex`/`.md` first; pass the original PDF only via `--ref-pdf` for 150-dpi visual verification.

---

## 1. Input Formats & Intake Rules

| Format | Parser Behavior | What Goes into `db/review_queue.json` |
|---|---|---|
| **LaTeX (`.tex`, Overleaf/Mathpix `.zip`)** | Expands `\input`/`\include` cleanly via contained path checks, harvests `\newtheorem` / `\declaretheorem` aliases, `\graphicspath`, `.bib` (`bibtex`/`biblatex`), and custom operators into `cummings-adapter.sty`; runs `preclean_latex`. | Only residual syntax errors, missing images, `raw_double_dollar`, OCR tags, or math macros untranslatable to Typst (when `--to typst\|both`). |
| **Typst (`.typ`, directory/`.zip`)** | Follows `#include "..."` recursively; parses `cummings_box`, `#theorem`–`#notebox`, proofs, figures, tables, display/inline `$ ... $` math; enforces `typst >= 0.12.0` on compile. | Unsupported Typst math expressions or image formats (e.g. EPS) needing manual adjustment when converting to LaTeX. |
| **Markdown (`.md`, dir)** | Parses YAML frontmatter, ATX headings, fenced code blocks, `$...$` / `$$...$$`, GFM tables, admonitions (`**Theorem.**` / `> [!NOTE]`), footnotes, and inline links/images. | Only complex untranslatable math or missing media links. |
| **HTML (`.html`/`.htm`, dir)** | Stdlib `HTMLParser` DOM extraction (`index.html` preferred in dirs), `<head>` title/author meta, `<h1..h4>`, semantic theorem `<div>`/callout blocks, MathJax/KaTeX `$` spans, `<table>`, `<figure>`. | Raw HTML widgets/SVG blocks preserved as reviewable TODO items. |

---

## 2. LaTeX v5.2 Output Contract (`theme=playful` Default)

1. **Strict 3-Phase `main.tex`:**
   - **Phase 1:** `\documentclass[11pt,twoside]{book}` (or `article`), `\usepackage{makeidx}\makeindex`, `biblatex` / pre-hyperref packages.
   - **Phase 2:** `\usepackage[theme=playful,margins=exact,paper=letter]{cummings-style}` (`theme=playful|grayscale|cobalt|forest|burgundy`, `margins=exact|balanced|compact`, `paper=letter|a4`, optional `openany=true`, `colorlinks=true`, `breakable=true`, `protipsintoc=true`, `nohyperref=true`).
   - **Phase 3:** `\cummingsbooktitle`, `\cummingssubtitle`, `\cummingsauthor`, `\cummingsheadtitle`, `cleveref`, and `\usepackage{cummings-adapter}` (`0BSD` editable).
   - **Document Order:** In `book`, always place `\frontmatter` BEFORE `\cummingsmaketitlepage` and `\tableofcontents` so Roman front pages never collide with Arabic `\mainmatter` PDF page anchors (`page.i` vs `page.1`).
2. **Complete 16-Box Suite + Proofs:** `definition`, `fact`, `notation`, `axiom`, `property`, `proposition`, `theorem`, `lemma`, `corollary`, `principle`, `conjecture`, `fakeproposition`, `example`, `examplelong` (breakable by default), `remark`, `notebox`, plus unboxed `cummingsproof`, `cummingsproof*`, `fakeproof`, `proofidea`, `proofsketch`, `scratchwork`, `solution`, `proofoutline`.
3. **Tables & Figures:** `cummingsfig` (non-floating inline `\caption[short]{long}` or backward-compatible `\cummingsfigcaption`), `cummingstable` (`adjustbox max width=\linewidth`), `\begin{exercises}` / `\begin{exercises}*`.

---

## 3. Typst >= 0.12.0 v5.2 Output Contract (`--to typst|both`)

1. **Master (`main.typ`) & Modules (`chapters/*.typ`):** Imports `cummings-style.typ`, applies `#show: doc => cummings_book(...)` with bundled fonts `("New Computer Modern", "Libertinus Serif")`, `#cummings_title_page(...)`, `#show: cummings_frontmatter`, `#outline(...)`, `#cummings_results_outline(title: "Named Results")`, `#show: cummings_mainmatter`.
2. **Interactive Boxes & Cross-Refs:** All 16 boxes wrap an outermost `figure(kind: "cummings-result", ...)` enabling native `@label` cross-references (`@thm:foo`) and automatic `Named Results` population. Breakable `examplelong` uses zero-gap sticky top strips.
3. **Compile & Audit:** Compiled cleanly via `typst compile --root <workspace> main.typ main.pdf` (`0` warnings) and audited identically by `audit_pdf`.

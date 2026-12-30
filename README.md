# Cummings Notes Suite

Deterministic pure-Python conversion pipeline and context-safe AI agent skills for transforming **LaTeX** (`.tex` / Overleaf & Mathpix `.zip`), **Typst** (`.typ`), **Markdown** (`.md`), and **HTML** notes into publication-grade **Calibrated v5.2 Jay Cummings–style LaTeX and Typst** textbooks and lecture notes.

[![CI](https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill/actions/workflows/ci.yml)
**License:** [`GNU AGPL-3.0-only`](LICENSE) + [Section 7 Exceptions & `0BSD` Scaffolds](LICENSE-EXCEPTIONS.md) · **Attribution & Non-Endorsement:** [`NOTICE`](NOTICE)

---

## Why Cummings Notes Suite?

1. **Multi-Format Input -> Dual Publication Output:** Parses multi-file LaTeX (`\input`/`\include`, `\newtheorem`, `.bib`), Typst, Markdown, and HTML into one canonical block IR (`core/cummings_notes/`), emitting **Calibrated v5.2 LaTeX** (`book` + `article`, `letter` + `A4`, `pdflatex`/`lualatex`/`xelatex`) and/or **Native Typst `>= 0.12.0`**.
2. **Quota-Safe `$z = x + iy$` Harness:** Deterministic Python handles parsing, Unicode cleaning, soft-hyphen healing, math bridging, linting, TeX log unwrapping, and PyMuPDF PDF geometry audits (`0` LLM tokens). AI edits inspect only a compact pattern-clustered `db/review_queue.json` (`<= 60` clusters, `<= 128 KB`), skipping prose edits whenever checks already pass.
3. **16 Distinct Floating-Tab Boxes (`theme=playful` Default):** Switch themes globally (`playful`, `grayscale`, `cobalt`, `forest`, `burgundy`) via one package option, with unboxed `Proof.` (`\cummingsproof` / `□`), breakable `examplelong`, clickable Named Results + `makeindex` indexing, and `4.26pt` calibrated running headers.

---

## Quick Start

**Prerequisites:** Python 3.9+ (stdlib only); LaTeX (`pdflatex` / `lualatex`) and/or `typst >= 0.12.0`; optional `pymupdf` for PDF font/bookmark/geometry verification and PNG rendering.

```sh
# 1. Check installed compilers and packages (use `python -B` on Windows)
python -B -m pip install -e .
# Offline venvs with setuptools>=68 preinstalled: --no-deps --no-build-isolation
cummings-notes probe

# 2. Convert Markdown, HTML, Typst, or LaTeX (.tex/.zip) to LaTeX, Typst, or both
cummings-notes convert --input notes.md --workspace out_book --to both

# 3. Compile with deterministic lint + log + PyMuPDF audit (`db/audit.json`)
cummings-notes compile --workspace out_book/tex --makeindex --reproducible
cummings-notes compile --workspace out_book/typst --reproducible

# 4. Polish an existing Cummings LaTeX project conservatively
cummings-notes polish --workspace existing_tex --dry-run
cummings-notes verify-audit --workspace out_book/tex
```

> **Raw PDF Policy:** Direct `--input notes.pdf` fails closed (`exit 1`). Run external OCR (such as Mathpix) into `.tex` or `.md` first, then pass `--ref-pdf notes.pdf` for optional bounded 150-dpi verification.

---

## Multi-Platform AI Installation

Skill packages live unpacked under [`skills/`](skills/), while deterministic CI release `.zip` archives live on [GitHub Releases](https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill/releases) verified against [`RELEASE_CHECKSUMS.json`](RELEASE_CHECKSUMS.json) (see [`docs/PLATFORM_INSTALL_GUIDE.md`](docs/PLATFORM_INSTALL_GUIDE.md)).

| Platform / Host | Installation Method |
|---|---|
| **Vercel Skills CLI** | `npx skills add siddhesh-sinha-ug-official1/cummings-notes-skill` |
| **Claude Code** | `/plugin marketplace add siddhesh-sinha-ug-official1/cummings-notes-skill` then `/plugin install cummings-notes-suite@cummings-notes-marketplace` |
| **Claude Cowork** | Download `cummings-notes-suite-cowork-v2.0.0.zip` from Releases -> **Customize -> Plugins -> Upload Plugin** |
| **Antigravity / Codex / Cursor / Gemini CLI / Windsurf / OpenCode** | `python -B tools/install_skills.py --target <auto\|agy\|agy-plugin\|claude\|claude-plugin\|codex\|cursor\|gemini-cli\|windsurf\|opencode>` |
| **ChatGPT (Custom GPT / Projects / Zero-Tool Chat)** | Paste [`skills/cummings-notes-synchronous/SKILL.md`](skills/cummings-notes-synchronous/SKILL.md) (`<= 7,800` chars) |

---

## Showcase Examples (`examples/`)

Every example uses 100% original synthetic mathematics notes:

| Showcase | Outputs | Verified Highlights |
|---|---|---|
| [`01-analysis-notes-latex`](examples/01-analysis-notes-latex/) | [`Playful PDF`](examples/01-analysis-notes-latex/Analysis_Notes_Playful.pdf) · [`Grayscale PDF`](examples/01-analysis-notes-latex/Analysis_Notes_Grayscale.pdf) | All box families, unboxed `\cummingsproof`, `\iint`, `tikz-cd`, `cummingstable`, live `makeindex`, `0` Type 3 fonts |
| [`02-algebra-notes-typst`](examples/02-algebra-notes-typst/) | [`Algebra_Notes_Playful.pdf`](examples/02-algebra-notes-typst/Algebra_Notes_Playful.pdf) | Native Typst `>= 0.12.0` v5.2 with `@ref` cross-links, `Named Results` outline, `0` warnings |
| [`03-ocr-repair-demo`](examples/03-ocr-repair-demo/) | [`main.pdf`](examples/03-ocr-repair-demo/main.pdf) | Healed `Sim-\n\nilarly`, stray `\footnotetext{\begin{itemize}...}`, `(\textit{)`, `\mathrm{v}`, `$$`, trailing `\square`, `verify-audit` passing `db/audit.json` |
| [`04-markdown-html-notes`](examples/04-markdown-html-notes/) | [`Sample_Notes_LaTeX.pdf`](examples/04-markdown-html-notes/Sample_Notes_LaTeX.pdf) · [`Sample_Notes_Typst.pdf`](examples/04-markdown-html-notes/Sample_Notes_Typst.pdf) | End-to-end `--to both` conversion from synthetic Markdown & HTML sources |

<table>
  <tr>
    <td align="center"><strong>v5.2 Double-Ruled Title Page</strong></td>
    <td align="center"><strong>Playful Floating-Tab Boxes</strong></td>
    <td align="center"><strong>Single-Option Grayscale Mode</strong></td>
  </tr>
  <tr>
    <td><img src="examples/01-analysis-notes-latex/previews/title_page.png" alt="Title page preview" width="280"/></td>
    <td><img src="examples/01-analysis-notes-latex/previews/boxes_playful.png" alt="Playful boxes preview" width="280"/></td>
    <td><img src="examples/01-analysis-notes-latex/previews/boxes_grayscale.png" alt="Grayscale boxes preview" width="280"/></td>
  </tr>
</table>

---

## Attribution & Licensing

The floating-tab theorem/definition aesthetic is visually inspired by Dr. Jay Cummings's mathematics textbooks (*Proofs*, *Real Analysis*). This is an **independent, unaffiliated** open-source project neither authored nor endorsed by Jay Cummings (`NOTICE`).

- **Core Code & Style Suite:** `GNU AGPL-3.0-only` ([`LICENSE`](LICENSE)) with Section 7 Additional Permissions exempting compiled document outputs and unmodified Core Style Files bundled in user document sources ([`LICENSE-EXCEPTIONS.md`](LICENSE-EXCEPTIONS.md)).
- **Editable Project Templates:** `cummings-adapter-template.sty` and `wrapper.typ` are licensed under **`0BSD`**.
- **Commercial Dual-License:** Contact `siddhesh.sinha.ug.official1@gmail.com`.

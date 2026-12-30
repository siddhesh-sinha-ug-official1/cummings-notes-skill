---
name: cummings-notes-asynchronous
description: "[SUBAGENT / MULTI-AGENT ONLY] Converts LaTeX (.tex/.zip), Typst (.typ), Markdown (.md), or HTML notes into Calibrated v5.2 Jay Cummings LaTeX & Typst textbooks via deterministic pure-Python IR conversion, clustered review queues, TeX/Typst audit gates, and isolated cold visual review. Route to cummings-notes-synchronous in single-agent or chat-only hosts."
license: AGPL-3.0-only
compatibility: "Python 3.9+ stdlib; optional LaTeX, Typst >= 0.12.0, and PyMuPDF; multi-agent hosts."
---

# Cummings Notes Suite — Asynchronous Coordinator (v2.0)

Orchestrate deterministic $z = x + iy$ conversion: **all mechanical parsing, Unicode cleaning, math translation, linting, compiling, and PDF metric checks run deterministically in zero-token Python CLI calls**, while LLM edits target ONLY flagged clusters in `db/review_queue.json`.

---

## 1. Routing & Context-Safety Pre-Flight

| Situation | Action |
|---|---|
| **Subagent spawning unavailable OR user asks for synchronous / quick mode** | Route immediately to `cummings-notes-synchronous`. |
| **Input is a raw `.pdf`** | Do **NOT** pass `--input *.pdf` (CLI fails closed `exit 1`). Require Mathpix / external OCR into `.tex` or `.md` first; stage the original PDF via `--ref-pdf` only for targeted 150-dpi verification. |
| **Existing Cummings LaTeX workspace needs cleanup** | Run `polish --workspace "<W>" --dry-run` (or `--apply --upgrade-styles --compile`) instead of re-converting from scratch. |
| **Reference PDF `> 40` pages (`> 2 MB`)** | Keep Coordinator ultra-thin: never ingest large PDFs into parent Coordinator turns. Render targeted 2–4 page PNG strips via `render-ref` into `<WORKSPACE>/previews/ref/` for child workers. |

Set once:
- `SKILL_DIR`: Directory containing this `SKILL.md`.
- `WORKSPACE`: Clean shared output directory outside private session metadata folders.

---

## 2. Hard Stop Gates & Worker Pipeline

```text
[Gate 1: probe] -> [Gate 2: convert / polish --apply]
                -> [Gate 3: 3-Round Catalog & Edit]
                     3A: catalog (db/catalog_summary.json + db/pedagogical_catalog.json)
                     3B: <=5 Inspectors -> db/proposals/<slug>.json -> catalog --merge-proposals
                     3C: <=5 Appliers -> lint -> catalog --verify (db/catalog_verification.json)
                -> [Gate 4: compile (writes db/audit.json)]
                -> [Gate 5: render-pages -> Cold Reviewer (db/visual_review.json) -> verify-audit]
```

### Gate 1 — Toolchain Probe
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" probe
```
Confirm required engine (`pdflatex`/`lualatex`/`xelatex` or `typst >= 0.12.0`).

### Gate 2 — Deterministic Intake & Conversion
Convert source notes (`.tex`, Overleaf/Mathpix `.zip`, `.typ`, `.md`, `.html`) cleanly (`convert` also runs `catalog` automatically):
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" convert \
  --input "<SOURCE>" --workspace "<WORKSPACE>" --to tex \
  --theme playful --margins exact --paper letter
```
*(Pass `--to typst` or `--to both` when targeting Typst; `--docclass article` for short notes; optional `--ref-pdf "<REF.pdf>"` for bounded preview rendering. For an existing Cummings workspace, run `polish --workspace "<W>" --apply --upgrade-styles` + `catalog --workspace "<W>"`.)*

Inspect ONLY the compact summaries:
- `<WORKSPACE>/db/ir_summary.json` (sections, counts, emitted target workspaces)
- `<WORKSPACE>/db/review_queue.json` (syntax/TODO blockers ONLY — note `samples[:3]` never replaces the full catalog!)
- `<SUB_WORKSPACE>/db/catalog_summary.json` (compact `<= 8 KB` file map of 100% of book-wide readability & OCR sites in `db/pedagogical_catalog.json`)

### Gate 3 — 3-Round Exhaustive Catalog, Inspect & Apply (`<= 5` Workers / Wave)
- **Fast Path:** Skip Gate 3 completely ONLY when `review_queue.status == "OK"`, `counts.math_placeholders == 0`, `counts.raw_passthrough == 0`, `review_queue.total_clusters == 0`, AND `catalog_summary.total_items == 0`.
- **Round 3A — Exhaustive Mark (Deterministic, 0 LLM tokens):** Run `python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<SUB_WORKSPACE>"` if needed to refresh `db/pedagogical_catalog.json` (`P0001..PNNNN`) and `db/catalog_summary.json`.
- **Round 3B — Inspect & Suggest (`references/role-inspector.md`):** Dispatch `<= 5` parallel Inspectors per wave scoped by file `slug` from `db/catalog_summary.json`. Each Inspector fetches its file's items (`catalog --workspace "<SUB_WORKSPACE>" --file "<REL_FILE>" --stdout-items`), checks targeted `[line..end_line]` windows, and writes `<SUB_WORKSPACE>/db/proposals/<slug>.json` with `decision` (`"apply" | "skip"`) and `rationale` for EVERY `P####`. Merge deterministically:
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<SUB_WORKSPACE>" --merge-proposals
  ```
  *(Must return `"status": "OK"` with `unreviewed_count == 0`.)*
- **Round 3C — Apply & Verify (`references/role-editor.md`):** Dispatch `<= 5` parallel Appliers per wave scoped strictly to `Q###` syntax blockers + their file's `decision == "apply"` proposals in `db/proposals/<slug>.json`, preserving author prose verbatim and logging genuine source typos in `CHANGELOG.md`. Each worker MUST pass `lint`. Once all waves finish, verify 100% resolution:
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<SUB_WORKSPACE>" --verify
  ```
  *(Confirms `unreviewed_count == 0` and every `"apply"` fingerprint resolved in `<SUB_WORKSPACE>/db/catalog_verification.json`.)*

### Gate 4 — Deterministic Compile Gate (`db/audit.json`)
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" compile --workspace "<WORKSPACE>" --makeindex --reproducible
```
- Notice: `compile` holds **exclusive write ownership** over `<WORKSPACE>/db/audit.json` (enforcing `0` Type 3 fonts, `0` TeX errors, `0` severe overflows, valid bookmarks, `4.26 ± 0.75pt` header rule gap).
- Never redirect TeX compiler streams via PowerShell `>` (creates UTF-16LE logs rejected by `parse_tex_log`); the CLI captures native logs automatically.

### Gate 5 — Cold Visual Review (`db/visual_review.json`) & Verify
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" render-pages --workspace "<WORKSPACE>" --pages auto --dpi 150
```
Dispatch ONE read-only Reviewer (`role-reviewer.md`) inspecting `db/audit.json` + bounded PNGs (3–4 pages/batch) to write `<WORKSPACE>/db/visual_review.json` (`verdict: "PASS" | "FIX_REQUIRED"`). After any needed fixes and re-compile, run:
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" verify-audit --workspace "<WORKSPACE>"
```
Report verified metrics (pages, word retention %, `0` Type 3 fonts, PDF path, and any noted source quirks).

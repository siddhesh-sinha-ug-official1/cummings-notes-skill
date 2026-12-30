# Stage A: Probe, Deterministic Convert / Polish & Triage (Gates 1–2)

Load ONLY this stage first to minimize single-agent context overhead.

---

## 1. Probe Available Toolchain (Gate 1)

```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" probe
```
Confirm local engines (`pdflatex`/`lualatex`/`xelatex` or `typst >= 0.12.0`), `makeindex`/`bibtex`/`biber`, and optional `pymupdf`. Notice: on MiKTeX, `cummings_book.py compile` automatically detects MiKTeX and injects `--disable-installer -no-shell-escape`.

---

## 2. Run Deterministic Conversion or Repair Dry-Run (Gate 2)

- **New conversion from LaTeX (`.tex`/`.zip`), Typst (`.typ`), Markdown (`.md`), or HTML (`.html`):**
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" convert \
    --input "<SOURCE>" --workspace "<WORKSPACE>" \
    --to tex --theme playful --margins exact --paper letter
  ```
  *(Pass `--to typst` or `--to both` when emitting Typst; add `--ref-pdf "<NOTES.pdf>"` only to render bounded 150-dpi verification PNGs under `<WORKSPACE>/previews/ref/`. Raw `--input *.pdf` fails closed `exit 1`.)*

- **Repairing an existing Cummings LaTeX project:**
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" polish --workspace "<WORKSPACE>" --dry-run
  ```
  Inspect pending fixes safely with zero disk mutations.

---

## 3. Inspect Compact DB Summaries (Hard Stop Check)

Read ONLY:
- `<WORKSPACE>/db/ir_summary.json` (sections, box/proof/figure/math counts, placeholder count)
- `<WORKSPACE>/db/review_queue.json` (syntax/TODO blockers ONLY — note `samples[:3]` never replaces the full book catalog!)
- `<SUB_WORKSPACE>/db/catalog_summary.json` (`<= 8 KB` file map pointing to 100% of readability items in `db/pedagogical_catalog.json`)

Then proceed to `references/stage-b-convert-build.md`.

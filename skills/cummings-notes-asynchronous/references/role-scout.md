# Role Playbook: Scout (Gate 1 Probe & Gate 2 Intake)

Scope strictly to environment probing, clean shared workspace setup, deterministic conversion/polish triage, and verifying compact DB manifests before any slice repair workers launch.

---

## 1. Probe Toolchain & Stage Workspace

1. Check compilers & optional renderers:
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" probe
   ```
   Confirm `pdflatex`/`lualatex`/`xelatex` or `typst >= 0.12.0`, plus `makeindex` / `pymupdf` availability.
2. Select a clean `<WORKSPACE>` readable by all workers (avoid storing heavy working inputs inside internal session metadata directories). Never modify original user source directories in place unless running `polish` deliberately.

---

## 2. Deterministic Conversion (`convert`) or Repair Dry-Run (`polish`)

- **From LaTeX / Typst / Markdown / HTML:**
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" convert \
    --input "<SOURCE>" --workspace "<WORKSPACE>" \
    --to tex --theme playful --margins exact --paper letter
  ```
  *(Use `--to typst` or `--to both` when Typst output is desired; pass `--ref-pdf "<NOTES.pdf>"` to pre-render bounded 150-dpi reference strips under `previews/ref/`.)*
  - If `--input *.pdf` is passed, `convert` fails closed (`exit 1`) — stop and inform Coordinator that external OCR (e.g., Mathpix -> `.tex`/`.md`) is required first.
- **On an Existing Cummings LaTeX Project:**
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" polish --workspace "<WORKSPACE>" --dry-run
  ```

---

## 3. Triage Compact Queue & Adapter Readiness

1. Inspect `<WORKSPACE>/db/ir_summary.json` (sections, counts, target paths) and `<WORKSPACE>/db/review_queue.json` (`<= 60` clustered items, blockers first).
2. If custom math macros/motifs are needed in LaTeX, keep edits strictly inside `<WORKSPACE>/cummings-adapter.sty` (`0BSD`), leaving core v5.2 `.sty` files untouched.
3. Run quick compile smoke if `cummings-adapter.sty` was customized:
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" compile --smoke --workspace "<WORKSPACE>" --engine pdflatex
   ```

---

## 4. Return to Coordinator

Return ONLY:
- Target workspaces (`tex`, `typst`, or both) and active style settings (`theme`, `margins`, `paper`, `docclass`).
- `db/ir_summary.json` totals (`boxes`, `proofs`, `figures`, `math_placeholders`, `raw_passthrough`).
- `db/review_queue.json` summary (`status`, `word_retention.ratio`, clustered `Q001..` signatures sorted blockers-first) stating explicitly whether Wave Editors can be skipped cleanly (`OK` + 0 placeholders).

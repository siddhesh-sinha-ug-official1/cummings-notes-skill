# Coordinator Reference: Wave Dispatch, Indexing & Review Gate

Follow this deterministic coordination flow for multi-chapter or flagged conversions while keeping Coordinator context minimal.

---

## 1. Pre-Fanout Gate (`probe` + `convert`)

1. Run `python -B "<SKILL_DIR>/scripts/cummings_book.py" probe` cleanly once.
2. Run `convert` (with `--to tex|typst|both`, `--theme playful` default, optional `--ref-pdf`). For `--to both`, outputs live in `<WORKSPACE>/tex/` and `<WORKSPACE>/typst/` with shared summaries under `<WORKSPACE>/db/`.
3. Never read full `.sty` files or full chapters into Coordinator context. Read ONLY `<WORKSPACE>/db/ir_summary.json` and `<WORKSPACE>/db/review_queue.json`.

---

## 2. Wave-Batched Cluster Repair (`<= 5` Workers per Wave)

Skip this stage completely if `review_queue.status == "OK"` and `math_placeholders == 0` and `raw_passthrough == 0`.

Otherwise, partition unresolved `Q001..Q060` clusters by target file and dispatch `<= 5` parallel workers using `references/role-editor.md`:
- Pass in each worker brief: `SKILL_DIR`, `WORKSPACE`, `TARGET_FILE`, assigned `db/review_queue.json` cluster IDs (`Q###`), and bounded `--ref-pdf` page range if visual OCR cross-check is required.
- Require each worker to edit only its assigned file and pass:
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" lint --workspace "<SUB_WORKSPACE>" --files "<TARGET_FILE>"
  ```
  before returning.

---

## 3. Compile, Named Index & Subject Index Remap

1. Optional Named Results label injection (for LaTeX projects):
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" build-named-index --workspace "<TEX_WORKSPACE>" --apply
   ```
2. Run the gated compiler (automatically handles MiKTeX `--disable-installer`, `-no-shell-escape`, `openin_any=p`, `makeindex -s cummings.ist`, `bibtex`/`biber`, log unwrapping, and PyMuPDF PDF verification):
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" compile --workspace "<SUB_WORKSPACE>" --makeindex --reproducible
   ```
3. If remapping a static original-edition `theindex` against compiled page numbers:
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" remap-index --input "<TEX_WORKSPACE>/backmatter/index.tex" --pdf "<TEX_WORKSPACE>/main.pdf" --in-place
   ```
4. Render bounded 150-dpi inspection pages (`<= 12` pages total):
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" render-pages --workspace "<SUB_WORKSPACE>" --pages auto --dpi 150
   ```

---

## 4. Cold Visual Review (`db/visual_review.json`) & Final Gate

1. Launch ONE read-only Reviewer (`references/role-reviewer.md`) pointing only to `<SUB_WORKSPACE>/db/audit.json` and `<SUB_WORKSPACE>/previews/`.
2. Reviewer writes ONLY `<SUB_WORKSPACE>/db/visual_review.json` (`verdict: "PASS" | "FIX_REQUIRED"`). Do **NOT** ask Reviewer to modify `db/audit.json` (strictly compiler-owned).
3. If `FIX_REQUIRED` (max `2` repair rounds), route layout/adapter adjustments or file repairs cleanly, re-run `compile` + `render-pages`, and re-verify cold.
4. Run final tamper check:
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" verify-audit --workspace "<SUB_WORKSPACE>"
   ```
   Confirm `exit 0` and `"status": "OK"` before delivering results.

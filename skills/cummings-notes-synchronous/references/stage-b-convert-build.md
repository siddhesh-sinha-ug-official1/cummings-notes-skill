# Stage B: 3-Round Exhaustive Catalog, Repair, Lint & Compile Gate (Gates 3–4)

Load ONLY after finishing Stage A.

---

## 1. Gate 3 — Fast Path vs. 3-Round Exhaustive Catalog & Repair

- **Fast Path:** Skip edits completely ONLY if `review_queue.status == "OK"`, `counts.math_placeholders == 0`, `counts.raw_passthrough == 0`, `review_queue.total_clusters == 0`, AND `catalog_summary.total_items == 0`.
- **Existing LaTeX Polish:** If `polish --dry-run` showed clean OCR/Unicode repairs (`>= 98%` retention guard passes), run `--apply --upgrade-styles` first (this also updates `db/pedagogical_catalog.json` and `db/catalog_summary.json`):
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" polish --workspace "<WORKSPACE>" --apply --upgrade-styles
  ```
- **Round 3A (Mark):** Run if needed to generate/refresh 100% of book-wide `P0001..PNNNN` sites (`zero` 3-sample truncation):
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<WORKSPACE>"
  ```
- **Round 3B (Inspect & Suggest):** For each file listed in `db/catalog_summary.json`, fetch its items (`catalog --workspace "<WORKSPACE>" --file "<REL_FILE>" --stdout-items`), inspect ONLY the narrow `[line..end_line]` windows, decide `"apply"` vs `"skip"` with `rationale` for EVERY `P####`, write `<WORKSPACE>/db/proposals/<slug>.json`, and merge deterministically:
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<WORKSPACE>" --merge-proposals
  ```
  *(Must return `"status": "OK"` with `unreviewed_count == 0`.)*
- **Round 3C (Apply & Verify):** Repair every `Q###` syntax/TODO blocker plus every `"decision": "apply"` item in `db/pedagogical_proposals.json` (`references/conversion-patterns.md`: `dense_iff_statement` / `iff_candidate`, `unstructured_multipart_proof` with `Conversely,` / `N1`..`N5`, `splittable_definition_condition` with `\cummingsconnective{if}`, `unhighlighted_definiendum` / `unhighlighted_prose_definiendum`, `adjacent_formulas`, `collapsed_inline_list`, flat `d\left(a,a_n\right)`, leading `\label`+blank lines). Preserve author wording and genuine source typos untouched; put project macros inside `0BSD` `cummings-adapter.sty`. Confirm 100% completion:
  ```sh
  python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog --workspace "<WORKSPACE>" --verify
  ```

---

## 2. Deterministic Lint Check

Before compiling, confirm modified files report zero blockers:
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" lint --workspace "<WORKSPACE>"
```

---

## 3. Gate 4 — Compiler Execution & `db/audit.json`

Run the gated compiler (`--makeindex` and `--reproducible` recommended for deterministic books):
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" compile --workspace "<WORKSPACE>" --makeindex --reproducible
```
- `compile` enforces `-no-shell-escape`, `openin_any=p`/`openout_any=p`, UTF-16LE log rejection, log unwrapping, PyMuPDF font/link/bookmark/header-gap verification, and holds **sole write authority** over `<WORKSPACE>/db/audit.json`.
- If `--to both` was used, compile `<WORKSPACE>/tex` and `<WORKSPACE>/typst` separately (or pass explicit `--workspace`).

Continue to `references/stage-c-visual-audit.md` once `compile` returns `"status": "OK"`.

# Stage C: Cold Visual Inspection & `verify-audit` Gate (Gate 5)

Load ONLY after `compile` reports `"status": "OK"` and writes `<WORKSPACE>/db/audit.json`.

---

## 1. Inspect `db/audit.json` & Render Bounded PNGs

1. Confirm `<WORKSPACE>/db/audit.json` reports:
   - `status == "OK"`, `lint.error_count == 0`, `lint.warning_count == 0`
   - `pdf_audit.type3_fonts == []`, `broken_links == []`, `bookmark_mismatches == []`
   - `header_rule_gap_pt` within `4.26 ± 0.75pt` (whenever multi-page chapter headers appear).
   Also confirm `<WORKSPACE>/db/catalog_verification.json` reports `status == "OK"` (`0` unreviewed items, `0` unresolved `apply` items).
2. Render bounded 150-dpi preview pages (`<= 12` pages total):
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" render-pages --workspace "<WORKSPACE>" --pages auto --dpi 150
   ```

---

## 2. Visual Verification & `db/visual_review.json`

Inspect rendered PNGs in batches of `3–4` images (`title_page`, `Contents`/`Named Results`, chapter opener, floating-tab boxes + breakable `examplelong`, proofs + flush `□`, exercises, tables/figures). Check for clipped text, overlapping tabs/labels, broken diagrams, premature box splits, orphan `Proof.` headers, collapsed `N1.`–`N5.`/`(1)`–`(k)` paragraph walls, monolithic multi-part proofs, unhighlighted definition terms, comma-adjacent formula collisions, spurious box/proof-open/continuation indents (`or equivalently,`), ambiguous `iff` blocks, or orphan captions.

Write `<WORKSPACE>/db/visual_review.json` (UTF-8 without BOM):
```json
{
  "schema_version": "2.0",
  "verdict": "PASS",
  "checked_pages": [1, 2, 5, 7],
  "issues": []
}
```
Do **NOT** manually edit `db/audit.json`.

---

## 3. Cryptographic Verification Gate (`verify-audit`)

Run final hash verification checking that `db/audit.json` matches every current workspace input and the compiled `main.pdf`:
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" verify-audit --workspace "<WORKSPACE>"
```
Deliver final PDF path, target formats, verified page/box/retention metrics, and any noted source quirks.

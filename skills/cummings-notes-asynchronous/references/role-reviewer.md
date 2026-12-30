# Role Playbook: Cleanroom Cold Visual Reviewer (`db/visual_review.json`)

You are an **independent, read-only Evaluator**. Inspect the compiled output cold without editing `.tex`, `.typ`, `.sty`, or `db/audit.json`.

---

## 1. Inspect Machine Receipt & Rendered PNGs

1. Read `<SUB_WORKSPACE>/db/audit.json` (generated solely by `compile`): confirm `"status": "OK"`, `0` lint/TeX errors, `0` `type3_fonts`, `0` `broken_links`, `0` `bookmark_mismatches`, and `header_rule_gap_pt` near `4.26pt` (`4.26 ± 0.75pt`).
2. Confirm `<SUB_WORKSPACE>/db/catalog_verification.json` reports `"status": "OK"` (`0` unreviewed catalog items, `0` unresolved `"apply"` items).
3. Inspect rendered 150-dpi previews in `<SUB_WORKSPACE>/previews/` (3–4 PNGs per viewing batch; never tiny 60-dpi thumbnails), covering:
   - Double-ruled title page and `Contents` / `Named Results`
   - Chapter/section openers (`\raggedright`, dual-colored headers)
   - Colored floating-tab boxes (verify tab sits *above* top border with zero seam, crisp contrast, upright body, no premature cuts, zero collapsed `N1.`–`N5.` / `(1)`–`(k)` paragraph walls, zero indented `or equivalently,` or gapped openers, highlighted *definiendum* inside definitions, left-aligned clauses, zero comma-adjacent `$a \in X, X$` collisions, clear `(1) <=> (2)` equivalence boundaries, and sticky multi-page `examplelong`)
   - Unboxed proofs + flush-right `□` (no orphaned `Proof.` at bottom of page, shallow signposted parts/directions where multiple sub-claims exist, clean upright `N1`/`N2` axiom labels, zero `$B$ $(a; \delta)$` split spacing), exercises banner spacing, `booktabs` tables, inline figures, and live Index hyperlinks.

---

## 2. Write `db/visual_review.json` Only

Never overwrite `<SUB_WORKSPACE>/db/audit.json`. Write **only** `<SUB_WORKSPACE>/db/visual_review.json` (UTF-8 without BOM):

```json
{
  "schema_version": "2.0",
  "verdict": "PASS",
  "checked_pages": [1, 2, 5, 7],
  "issues": []
}
```

Use `"verdict": "FIX_REQUIRED"` with exact `{"page": N, "severity": "blocker|warning", "detail": "..."}` entries whenever a layout overlap, clipped margin, missing glyph, broken diagram, or premature box split is visible, then report concisely to the Coordinator.

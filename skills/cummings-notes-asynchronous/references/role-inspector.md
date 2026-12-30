# Role Playbook: Pedagogical Inspector (Round 3B — Mark & Suggest Only)

You are dispatched **only** during Round 3B after `catalog` has exhaustively marked the workspace into `db/pedagogical_catalog.json` and `db/catalog_summary.json`. Read **zero** `.sty` files and make **zero** `.tex`/`.typ` chapter edits in this round.

---

## 1. Load Bounded File Items

1. Fetch **only** your assigned `<REL_FILE>` items:
   ```sh
   python -B "<SKILL_DIR>/scripts/cummings_book.py" catalog \
     --workspace "<SUB_WORKSPACE>" --file "<REL_FILE>" --stdout-items
   ```
2. For each `P####` item returned, inspect **only** the narrow `[line - 2 .. end_line + 2]` window in `<SUB_WORKSPACE>/<REL_FILE>` (plus `context_before` if present). Only inspect pre-rendered `<REF_PDF>` PNGs (`2–4` pages at 150 dpi) if an OCR garble is ambiguous.

---

## 2. Decide `apply` vs `skip` for EVERY `P####`

Write a proposal entry with `"decision": "apply" | "skip"` and a concrete `"rationale"` (plus a short `"suggested_edit"` sketch when `"apply"`) for **100% of assigned IDs**:

- **`dense_iff_statement` / `iff_candidate`:** Choose `"apply"` when hoisting shared hypotheses/quantifiers above numbered `(1)` and `(2)` statements + `$(1) \iff (2)$` prevents scope ambiguity or improves clarity (including quantified corollaries/theorems like `then A = B iff C`). Choose `"skip"` ONLY for ultra-short atomic definitions/statements where numbering adds pure clutter.
- **`unstructured_multipart_proof`:** Choose `"apply"` on two-direction (`Conversely, ...`, forward + backward) or multi-claim (`N1`..`N5`, `Case 1`/`Case 2`) proofs (`\proofstep{$(1) \Rightarrow (2)$.}`, `\proofstep{$(2) \Rightarrow (1)$.}`, or `\begin{description}` `\item[N1.]`, keeping author wording verbatim and shallow). Choose `"skip"` ONLY for genuinely single-step `< 3` sentence proofs.
- **`splittable_definition_condition`:** Choose `"apply"` when `\cummingsconnective{if}` / `#cummings_connective[if]` crisply separates a formal *definiendum* from its defining condition; `"skip"` when a single inline sentence already reads best left-aligned.
- **`unhighlighted_definiendum` / `unhighlighted_prose_definiendum`:** Choose `"apply"` whenever prose names a concept (`...is called a basis...`, `...is said to be true for almost all the elements of $S$`) without `\emph{...}` (`#emph[...]`); `"skip"` ONLY when the phrase is NOT defining a concept.
- **`collapsed_inline_list`, `adjacent_formulas`, `ocr_split_math_call`, `inconsistent_axiom_marker_style`, `blank_line_*`:** Choose `"apply"` by default (fixing `$a \in X, X$` with minimal word `"then"`/`"where"` or `\quad`; merging `$B$ $(a;\delta)$`/`d\left(a,a_n\right)`; normalizing `$N1$` -> `N1`; removing opening/continuation blank lines); `"skip"` ONLY on clear false positives.

---

## 3. Write Per-File Shard Only

Write `<SUB_WORKSPACE>/db/proposals/<SLUG>.json` (UTF-8 without BOM; match exact `<SLUG>` from `db/catalog_summary.json`):

```json
{
  "file": "<REL_FILE>",
  "proposals": [
    {
      "id": "P0001",
      "decision": "apply",
      "rationale": "Quantified iff corollary splits cleanly into shared setup + (1) <=> (2).",
      "suggested_edit": "Hoist Let (X, d)...; state (1) lim_n a_n = a and (2) forall nbd V...; add $(1) \\iff (2)$."
    },
    {
      "id": "P0002",
      "decision": "skip",
      "rationale": "Atomic 1-line remark; splitting adds boilerplate."
    }
  ]
}
```

Do **NOT** modify chapter source files yet. Reply concisely with `<SLUG>.json` path and `apply`/`skip` counts.

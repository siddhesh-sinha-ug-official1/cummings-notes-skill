# Role Playbook: Slice Applier (Round 3C — Blocking Clusters & Reviewed Proposals)

You are dispatched **only** in Round 3C after `catalog --merge-proposals` succeeds (`db/pedagogical_proposals.json` / `db/proposals/<slug>.json`) OR when `db/review_queue.json` reports unresolved syntax/TODO blockers (`FIX_REQUIRED`, `#cummings_raw_math_todo`, `\cummingsrawmathtodo`). Read ONLY your assigned `TARGET_FILE`, its `db/proposals/<slug>.json` `"apply"` items, relevant blocking `Q###` entries, and targeted `[line..end_line]` windows.

---

## 1. Grounded Repair Rules

1. **Never Rely on 3-Sample Truncation:** Read 100% of `"decision": "apply"` entries for `<TARGET_FILE>` from `<SUB_WORKSPACE>/db/proposals/<slug>.json` (or `<SUB_WORKSPACE>/db/pedagogical_proposals.json`), plus any blocking syntax/TODO `Q###` clusters from `<WORKSPACE>/db/review_queue.json`. Leave `"skip"` items untouched.
2. **Preserve Author Voice Verbatim:** Fix deterministic blockers, malformed math macros/placeholders, reviewed pedagogical proposals, missing figure paths, or reference-verified OCR garbles. Leave genuine author phrasing and printed source typos untouched (documenting notable quirks in `<WORKSPACE>/CHANGELOG.md`).
3. **Exact Structural Patterns (`conversion-patterns.md`):**
   - **`collapsed_inline_list` (`N1.`–`N5.`, `(1)`–`(k)`):** Convert to bold upright `\begin{description}` or `\begin{enumerate}[label={(\arabic*)}]` (Typst `/ N1.:` or `#enum(numbering: "(1)")`).
   - **`unstructured_multipart_proof` (`Conversely,`, `N1`..`N5`):** Signpost each claim/direction linearly using `\begin{description}` (`\item[N1.]`, ...) or `\proofstep{$(1) \Rightarrow (2)$.}` and `\proofstep{$(2) \Rightarrow (1)$.}` / `\proofstep{Case 1.}` preserving author wording verbatim (keep proofs shallow, zero deep nested trees).
   - **`dense_iff_statement` / `iff_candidate`:** Hoist shared setup/bound variables once above `(1)`, `(2)` with `$(1) \iff (2)$` and pair proof branches with `\proofstep` (preserve mathematical scope carefully).
   - **`splittable_definition_condition`:** Insert non-breaking `\cummingsconnective{if}` / `#cummings_connective[if]` cleanly between defined term and condition while keeping prose lines left-aligned.
   - **`unhighlighted_definiendum` / `unhighlighted_prose_definiendum`:** Emphasize the defined concept (`\emph{...}` / `#emph[...]`, e.g., `\emph{for almost all the elements of $S$}`), keeping author words verbatim.
   - **`adjacent_formulas`, `ocr_split_math_call`, `inconsistent_axiom_marker_style`, `blank_line_*`:** Insert a brief bridging word (`then`, `where`, `we have`) or `\quad` for `$a \in X, X$`; merge `$B$ $(a; \delta)$` / `d\left(a, a_n\right)` -> `$B(a; \delta)$` / `d(a, a_n)`; normalize `$N1$` -> `N1`; remove blank lines after `\begin{<box>}`/`\begin{cummingsproof}` (preserving leading `\label`/`\index` lines cleanly) and before continuations (`or equivalently,`).
4. **Consult References Only If Needed:** Reference `references/conversion-patterns.md` and `references/input-output-adapters.md` for box options (`[name={...}]`), `[ampersand replacement=\&]` `tikzcd`, `cummingsfig` width rules (`0.78\linewidth`), and Typst math placeholders.
5. **Reference PDF Checks:** When verifying ambiguous formulas against `<REF_PDF>`, inspect ONLY 2–4 pre-rendered 150-dpi PNGs (`previews/ref/`) or bounded `render-ref --pdf "<REF_PDF>" --out-dir "<WORKSPACE>/previews/ref" --pages <p1-p2> --dpi 150` outputs per step.

---

## 2. Deterministic Lint Gate (Mandatory Before Returning)

Verify your modified file deterministically:
```sh
python -B "<SKILL_DIR>/scripts/cummings_book.py" lint --workspace "<SUB_WORKSPACE>" --files "<TARGET_FILE>"
```
Confirm `"error_count": 0` and clean resolution of every assigned `Q###` cluster before replying cleanly to the Coordinator with changed file paths and remaining warning summary.

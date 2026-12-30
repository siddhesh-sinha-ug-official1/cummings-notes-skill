# Cummings Notes Suite (v2.0) — Architecture & System Contracts

> Copyright (c) 2026 Siddhesh Sinha (`@siddhesh-sinha-ug-official1`).  
> Licensed under `GNU AGPL-3.0-only` ([`../LICENSE`](../LICENSE)) with Section 7 Output & Core Style Redistribution Exceptions and `0BSD` starter scaffolds ([`../LICENSE-EXCEPTIONS.md`](../LICENSE-EXCEPTIONS.md)). See [`../NOTICE`](../NOTICE) for Jay Cummings inspiration & non-endorsement notice.

---

## 1. Orthogonalized Pipeline ($z = x + iy$)

Mechanical parsing, validation, math translation, compilation, log parsing, and PDF auditing live in pure Python 3.9+ stdlib (`core/cummings_notes/`), reserving LLMs strictly for targeted ambiguous sites flagged in compact `db/review_queue.json`.

| Module | Deterministic Responsibilities |
|---|---|
| `io_safe.py` | UTF-8 stdio/atomic writes (PID+UUID temp + `fsync` + NTFS retry), symlink-safe `resolve_contained_path()`, 250 MB/5,000-file `safe_extract_zip()`, SHA-256 input fingerprinting, UTF-8/UTF-16LE PII scanning. |
| `lexers.py` | Non-recursive `scan_tex_spans()` (`PROSE`, `COMMENT`, `VERBATIM`, `MATH_INLINE`, `MATH_DISPLAY`) and `scan_typst_spans()`, iterative `read_balanced()`, span-safe `preclean_latex()` with compound-hyphen whitelist. |
| `ir.py` | Canonical `Document` IR (`Heading`, 16 `Box` kinds, 7 `Proof` variants, `MathDisplay`/`MathInline`, `Figure`, `Table`, `ExerciseBlock`, `RawPassThrough`), prose word retention, pattern-clustered `build_review_queue()` (`<= 60` clusters, `<= 128 KB`). |
| `math_bridge.py` | Bidirectional LaTeX <-> Typst math translator with implicit-multiplication splitting, multi-letter operator wrapping, and compilable unknown-construct cushioning. |
| `parse_latex.py`, `parse_markup.py` | Multi-file `\input`/`#include` graph loaders for LaTeX, Typst, Markdown, and HTML (`index.html`), harvesting `\newtheorem` aliases, `.bib`, and project `.sty` operators; raw `--input *.pdf` rejected fail-closed (`rc=1`). |
| `emitters.py` | Emits 3-phase LaTeX v5.2 (`book`/`article`, `letter`/`a4`, `0BSD` `cummings-adapter.sty`) and Typst `>= 0.12.0` v5.2 (`--to tex|typst|both`). |
| `quality.py` | 20+ TeX/Typst lint checks on span streams (with local custom adapter `.sty` box/proof discovery), UTF-16LE log rejection + 79-char log unwrap, context-managed PyMuPDF audit (`type3_fonts`, `broken_links`, bookmarks + mojibake + XMP metadata, `4.26±0.75pt` header rule gap), conservative `polish` (`>= 98%` guard), exhaustive 3-round `catalog` (`--semantic-only`, `--merge-proposals`, `--verify`), index remapping, and `verify_audit`. |
| `compiler.py`, `cli.py` | Cached MiKTeX `--disable-installer` check, `-no-shell-escape`, `openin_any=p`, move-aside lock detection, log-driven multi-pass (`<= 5`), `--reproducible` (`SOURCE_DATE_EPOCH`), and 12 JSON CLI subcommands. |

---

## 2. Strict Writer Ownership & Exit Codes

1. **Workspace DB Ownership:**
   - `db/ir_summary.json` -> written solely by `convert` / `init`.
   - `db/review_queue.json` -> written solely by `convert` / `polish` (`status: "OK" | "FIX_REQUIRED"`, `<= 60` clusters).
   - `db/audit.json` -> written solely by `compile` (cryptographic `pdf_sha256` + workspace `input_hashes` checked by `verify-audit`).
   - `db/visual_review.json` -> written solely by an AI visual reviewer inspecting 150-dpi PNGs (`verdict: "PASS" | "FIX_REQUIRED"`).
2. **CLI Exit Codes:**
   - `0` (`OK`): Command completed and all checks passed.
   - `1` (`BUILD_FAILED`): Missing path/engine, unsupported raw `.pdf`, invalid Typst target for `polish`, security path violation, or non-zero compiler exit.
   - `2` (`FIX_REQUIRED`): Blocking lint/log/PDF/word-retention defect, or `verify-audit` hash mismatch.

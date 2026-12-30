# Changelog

## v2.0.0 (2026-12-30)

### Architecture & Converter Pipeline
- Replaced fragmented v1.0 helper scripts with unified pure-Python 3.9+ stdlib package [`core/cummings_notes/`](core/cummings_notes/) (`pyproject.toml` console script `cummings-notes`) supporting **LaTeX** (`.tex`/`.zip`), **Typst** (`.typ`), **Markdown** (`.md`), and **HTML** (`.html`) inputs with dual **LaTeX v5.2** and **Typst >= 0.12.0 v5.2** output (`--to tex|typst|both`).
- Implemented token-based bidirectional math translation (`math_bridge.py`) with LaTeX -> Typst implicit-multiplication splitting, multi-letter operator preservation, and compilable unknown-construct cushioning (`#cummings_raw_math_todo` / `\cummingsrawmathtodo`).
- Added iterative span lexers (`scan_tex_spans()`, `scan_typst_spans()`), deterministic pattern-clustered `db/review_queue.json` (`<= 60` clusters, `<= 128 KB`), strict writer ownership (`db/audit.json` written solely by `compile`; `db/visual_review.json` by AI visual reviewer), `>= 98%` `polish` retention guard, and fail-closed rejection of raw `--input *.pdf`.
- Added 3-round exhaustive pedagogical catalog (`catalog [--semantic-only]`, `--merge-proposals`, `--verify` with line-shift-proof SHA-256 fingerprints), deterministic lifting of collapsed inline lists (`N1.`–`N5.`, `(1)`–`(k)`, `(a)`–`(k)`, `(i)`–`(k)`), dense `(1) <=> (2)` equivalence & multipart-proof detectors, definiendum and adjacent-formula checks, custom adapter `.sty` box/proof environment discovery, and PDF bookmark mojibake + XMP metadata auditing.
- Enforced security hardening: strict zip containment (`safe_extract_zip`), path traversal/symlink rejection (`resolve_contained_path`), `-no-shell-escape` + `openin_any=p`/`openout_any=p`, MiKTeX `--disable-installer` gating, move-aside PDF lock detection, and UTF-8/UTF-16LE PII scanning.

### Style Suites (LaTeX v5.2 & Typst v5.2)
- Upgraded LaTeX `.sty` suite for `book` + `article` parity, `paper=letter|a4`, localizable box labels, Unicode engine (`lualatex`/`xelatex`) safety, eager `hyperref[unicode=true]` + optional `hyperxmp` (`keeppdfinfo=true`) guards, ambiguity-free box option parsing (`[breakable]` vs `[breakable=true]`), balanced `head=` parenthetical splitting, `\cref`-aware zero-indent anchors, proof-orphan guards (`\displaywidowpenalty=10000`, `\needspace`), `\cummingsconnective`, and local `exercises` spacing.
- Rebuilt native `cummings-style.typ` (`>= 0.12.0`) with outermost `figure` wrappers enabling `@ref` + `Named Results` outline, zero-gap sticky breakable `examplelong`, `#cummings_connective`, `palette_override`, and calibrated `~4.26pt` header rule gaps.

### Distribution, Licensing & CI
- Switched to source-only repository layout (removed committed binary `.zip` blobs from git tree); CI builds deterministic POSIX/LF release archives (`cummings-notes-asynchronous-v2.0.0.zip`, `cummings-notes-synchronous-v2.0.0.zip`, `cummings-notes-suite-cowork-v2.0.0.zip`) verified against `RELEASE_CHECKSUMS.json` with GitHub Artifact Attestations.
- Added GNU AGPL-3.0 Section 7 Unmodified Core Style-File Redistribution Exception, `0BSD` starter templates (`cummings-adapter-template.sty`, `wrapper.typ`), explicit Jay Cummings attribution & non-endorsement notice (`NOTICE`), `examples/04-markdown-html-notes`, and SHA-pinned `.github/workflows/{ci,release}.yml`.

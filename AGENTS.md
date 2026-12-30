# Agent Discovery & Installation Instructions (`AGENTS.md`)

**Cummings Notes Suite (v2.0.0)** — `https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill`  
License: `GNU AGPL-3.0-only` ([`LICENSE`](LICENSE)) + Section 7 Output & Core Style Redistribution Exceptions + `0BSD` starter scaffolds ([`LICENSE-EXCEPTIONS.md`](LICENSE-EXCEPTIONS.md)), unaffiliated typographic tribute to Jay Cummings ([`NOTICE`](NOTICE)).

---

## A. If a User Shared This Repository URL to Install the Skills

Do **not** dump repository docs (`README.md`, `AGENTS.md`, `llms.txt`, `docs/`, `examples/`, `tools/`, `tests/`, `core/`) into an agent's skills folder. Install **only** the verified skill package(s) or point native plugin discovery to the repo root.

### 1. Choose Which Skill(s) to Install
- **Multi-agent / subagent-capable environments** (Antigravity, Claude Code, Codex): install **`both`** (`cummings-notes-asynchronous` + `cummings-notes-synchronous`).
- **Single-agent CLI/IDE environments**: install **`sync`** (`cummings-notes-synchronous`).
- **Zero-tool web chat UIs / Custom GPT / Gem / Claude Project (Mode B):** load raw [`skills/cummings-notes-synchronous/SKILL.md`](https://raw.githubusercontent.com/siddhesh-sinha-ug-official1/cummings-notes-skill/v2.0.0/skills/cummings-notes-synchronous/SKILL.md) into project/system instructions.

### 2. Platform-Specific Installs

- **Vercel Skills CLI (`npx skills add`):**
  ```sh
  npx skills add siddhesh-sinha-ug-official1/cummings-notes-skill
  ```
- **Claude Code:**
  ```text
  /plugin marketplace add siddhesh-sinha-ug-official1/cummings-notes-skill
  /plugin install cummings-notes-suite@cummings-notes-marketplace
  ```
- **Claude Cowork (Desktop / Web UI):** Download `cummings-notes-suite-cowork-v2.0.0.zip` from [GitHub Releases](https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill/releases/latest) (verify against [`RELEASE_CHECKSUMS.json`](RELEASE_CHECKSUMS.json)) and upload under **Customize -> Plugins -> Upload Plugin** (or upload individual skill zips under **Customize -> Skills**).
- **Antigravity / Cursor / Codex / Claude Skills / Gemini CLI / Windsurf / OpenCode:**
  ```sh
  python -B tools/install_skills.py --target <auto|agy|agy-plugin|claude|claude-plugin|codex|cursor|gemini-cli|windsurf|opencode> --skills both
  ```
  (Standalone remote installs outside a repo clone require `--checksum-file RELEASE_CHECKSUMS.json` or `SHA256SUMS.txt` and fail closed otherwise; `--target agy-plugin` requires a local clone.)

### 3. Post-Install Readiness Check
Run `python -B skills/cummings-notes-synchronous/scripts/cummings_book.py probe` and report available compilers (`pdflatex`, `lualatex`, `xelatex`, `makeindex`, `typst >= 0.12.0`) and optional `pymupdf`. On Windows 10/11, always run `python -B ...` rather than the Microsoft Store `python3` alias.

---

## B. Working Inside This Repository Checkout

- Single source of truth lives in `core/cummings_notes/` (including `_assets/`). Never edit mirrored files inside `skills/*/scripts/` or `skills/*/assets/` manually—run `python -B tools/sync_skills.py` after any edit in `core/`.
- Keep git source-only: never commit generated `dist/*.zip` bundles. Release checksums are tracked in `RELEASE_CHECKSUMS.json` and asserted in CI.
- Input contract: convert **LaTeX**, **Typst**, **Markdown**, or **HTML** sources. Reject raw `--input *.pdf` with exit code `1` (direct users to external OCR like Mathpix -> `.tex`/`.md` first; use `--ref-pdf` only for 150-dpi visual verification).
- Before declaring changes done, verify:
  - `python -B tools/sync_skills.py --check`
  - `python -B tools/build_release.py --verify-manifest`
  - `python -B -m unittest discover -s tests -p "*.py" -v`
- Never commit copyrighted textbook content or local home paths/usernames into `examples/` or `tests/`.

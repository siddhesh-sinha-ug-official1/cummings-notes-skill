# Cummings Notes Suite (v2.0.0)

Context-safe toolkit converting **LaTeX** (`.tex`/`.zip`), **Typst** (`.typ`), **Markdown** (`.md`), and **HTML** (`.html`) into **Calibrated v5.2 Jay Cummings-style LaTeX and Typst** textbooks and lecture notes (`theme=playful` default).

- **Skills:** Use `skills/cummings-notes-asynchronous/SKILL.md` when subagents are available on multi-file books; use `skills/cummings-notes-synchronous/SKILL.md` in single-agent or zero-tool Mode B chats.
- **Unified CLI (`python -B <skill_dir>/scripts/cummings_book.py ...`):**
  - `probe` -> check `pdflatex`/`lualatex`/`typst >= 0.12.0`/`makeindex`/`pymupdf`
  - `convert --input <src> --workspace <dir> [--to tex|typst|both] [--ref-pdf <notes.pdf>]` -> parses deterministically (`db/ir_summary.json` + clustered `db/review_queue.json`)
  - `polish --workspace <dir> [--dry-run|--apply] [--upgrade-styles] [--compile]` -> repairs existing Cummings LaTeX workspaces
  - `compile --workspace <dir>` & `verify-audit --workspace <dir>` -> enforces cryptographic input/PDF audit parity (`db/audit.json`)
- **Hard Guardrails:**
  - Never ingest raw `.pdf` files directly via `--input` (run external OCR like Mathpix to `.tex`/`.md` first; use `--ref-pdf` only for 150-dpi verification).
  - Never edit synced files inside `skills/*/scripts/` or `skills/*/assets/` directly inside this repo; edit `core/cummings_notes/` and run `python -B tools/sync_skills.py`.
  - Use `python -B` on Windows (avoids Microsoft Store `python3` alias failure) and read native `.log` files directly.

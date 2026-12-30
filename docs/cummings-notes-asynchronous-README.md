# Cummings Notes Asynchronous (`cummings-notes-asynchronous`)

> Copyright (c) 2026 Siddhesh Sinha (`@siddhesh-sinha-ug-official1`). Licensed under `GNU AGPL-3.0-only` ([`../LICENSE`](../LICENSE)) with Section 7 Exceptions + `0BSD` templates ([`../LICENSE-EXCEPTIONS.md`](../LICENSE-EXCEPTIONS.md)).

## Overview

`cummings-notes-asynchronous` is the **multi-agent orchestrator** skill in Cummings Notes Suite v2.0.0:

- **Hard Stop Gate Pipeline:** Runs deterministic `probe` -> `convert` / `polish` first, summarizes work into compact `db/ir_summary.json` and pattern-clustered `db/review_queue.json` (`<= 60` clusters, `<= 128 KB`), and skips LLM slice editing completely whenever checks already pass.
- **Wave Repair Workers (`<= 5`/wave):** Dispatches isolated editors (`role-editor.md`) strictly to unresolved `Q###` file:line clusters (`conversion-patterns.md`).
- **Compiler-Owned Verification:** Runs `compile` (`db/audit.json`), optional read-only 150-dpi Cold Visual Reviewer (`role-reviewer.md` writing ONLY `db/visual_review.json`), and cryptographic `verify-audit` (`exit 0`).
- **Synced Single-Source Tooling:** Bundles the synced `cummings_notes` pure-Python core (`scripts/cummings_notes/`) and LaTeX/Typst v5.2 styles (`assets/`).

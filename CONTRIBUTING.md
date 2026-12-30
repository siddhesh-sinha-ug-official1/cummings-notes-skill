# Contributing & Development Workflow

Contributions, bug reports, adapter improvements, and commercial licensing inquiries are welcome.

---

## 1. Single Source of Truth Architecture

- **Core Library:** [`core/cummings_notes/`](core/cummings_notes/) contains the pure-Python stdlib implementation and canonical LaTeX/Typst style assets under `core/cummings_notes/_assets/`.
- **Synced Skill Bundles:** `skills/cummings-notes-asynchronous/{scripts,assets}/` and `skills/cummings-notes-synchronous/{scripts,assets}/` are deterministically synced mirrors managed solely by [`tools/sync_skills.py`](tools/sync_skills.py). **Never edit mirrored files inside `skills/*/scripts/` or `skills/*/assets/` directly**—edit `core/cummings_notes/` and run:

```sh
python -B tools/sync_skills.py
```

- **Release Checksums:** Source-only git keeps binary `.zip` bundles out of commits (`.gitignore` excludes `dist/`). Whenever synced skills change, update and verify deterministic archive checksums cleanly:

```sh
python -B tools/build_release.py --write-manifest
python -B tools/build_release.py --verify-manifest
```

---

## 2. Running Local Verification

Prerequisites: **Python 3.9+** (standard library only; `pymupdf` optional for PDF audit checks).

```sh
# 1. Verify skills mirror parity with core/cummings_notes
python -B tools/sync_skills.py --check

# 2. Build deterministic release zips into dist/ & verify RELEASE_CHECKSUMS.json parity
python -B tools/build_release.py --verify-manifest

# 3. Run full test & 7-axis pipeline torture suite
python -B -m unittest discover -s tests -p "*.py" -v
```

---

## 3. Issues & Licensing

- **Bug Reports:** Open an issue via [GitHub Issues](https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill/issues/new/choose) including your OS, AI host, Python/TeX/Typst version, and CLI JSON diagnostics (`db/audit.json`).
- **Licensing:** Governed by **GNU AGPL-3.0-only** ([`LICENSE`](LICENSE)), subject to Section 7 Compiled Document Output & Unmodified Core Style-File Redistribution Exceptions plus `0BSD` starter templates ([`LICENSE-EXCEPTIONS.md`](LICENSE-EXCEPTIONS.md)), and attribution/non-endorsement terms in [`NOTICE`](NOTICE). Commercial licensing: `siddhesh.sinha.ug.official1@gmail.com`.

# Cross-Platform Installation & Porting Guide (v2.0.0)

**Cummings Notes Suite (`cummings-notes-suite` v2.0.0)** ships unpacked Agent Skills (`skills/`), platform manifests across 9 ecosystems, an editable Python package (`pyproject.toml`), and deterministic CI-built release zips verified via [`../RELEASE_CHECKSUMS.json`](../RELEASE_CHECKSUMS.json).

---

## 1. Python Package & Multi-Platform Installer

Install the CLI package directly or run the cross-platform installer:

```sh
# Editable Python package installation (Python 3.9+, zero mandatory runtime deps)
python -B -m pip install -e .
# Offline venvs with setuptools>=68 preinstalled: --no-deps --no-build-isolation
cummings-notes probe

# Install skill bundles into local agent directories (local checkout = local-first copy)
python -B tools/install_skills.py --target <auto|agy|agy-plugin|claude|claude-plugin|codex|cursor|gemini-cli|windsurf|opencode> --skills both
```

For standalone remote installations outside a repo checkout, pass `--checksum-file RELEASE_CHECKSUMS.json` or `--checksum-file SHA256SUMS.txt` (`tools/install_skills.py` fails closed without verified SHA-256 checksums; `--target agy-plugin` requires a local checkout).

---

## 2. Platform Discovery Matrix

| Platform / Host | Manifest / Bundle | Setup Command / Action |
|---|---|---|
| **Vercel Skills CLI** | `skills/*/SKILL.md` | `npx skills add siddhesh-sinha-ug-official1/cummings-notes-skill` |
| **Claude Code** | `.claude-plugin/marketplace.json`, `.claude-plugin/plugin.json` | `/plugin marketplace add siddhesh-sinha-ug-official1/cummings-notes-skill` -> `/plugin install cummings-notes-suite@cummings-notes-marketplace` |
| **Claude Cowork** | `cummings-notes-suite-cowork-v2.0.0.zip` (CI Release) | **Customize -> Plugins -> Upload Plugin** (or individual skill zips under **Customize -> Skills**) |
| **OpenAI Codex** | `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json` | `python -B tools/install_skills.py --target codex` or point Codex plugin loader to repo root |
| **ChatGPT (Custom GPT / Projects)** | Mode B `skills/cummings-notes-synchronous/SKILL.md` (`<= 7,800` chars) | Copy `SKILL.md` directly into Custom GPT / Project Instructions |
| **Cursor** | `.cursor-plugin/plugin.json`, `.cursor-plugin/marketplace.json` | Add repo plugin or run `python -B tools/install_skills.py --target cursor` |
| **Google Antigravity** | `plugin.json` (Antigravity plugin schema) + `skills/` | `python -B tools/install_skills.py --target agy-plugin` (or `--target agy`) |
| **Gemini CLI / Gems** | `gemini-extension.json`, `GEMINI.md` | `gemini extensions install https://github.com/siddhesh-sinha-ug-official1/cummings-notes-skill` (or paste `synchronous/SKILL.md` into Gem) |
| **Windsurf / OpenCode** | Agent Skills Standard (`skills/`) | `python -B tools/install_skills.py --target windsurf` / `opencode` |

On Windows, run `python -B ...` to bypass the Microsoft Store `python3` execution stub.

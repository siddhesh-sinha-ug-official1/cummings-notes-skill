# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Repository parity, manifest compliance, hygiene, and CLI smoke tests."""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CORE_DIR = REPO_ROOT / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from cummings_notes import io_safe  # type: ignore


class SmokeTests(unittest.TestCase):
    def test_no_root_zip_blobs_committed(self) -> None:
        self.assertEqual(list(REPO_ROOT.glob("*.zip")), [])

    def test_manifest_schemas_all_platforms(self) -> None:
        ag = json.loads((REPO_ROOT / "plugin.json").read_text("utf-8"))
        allowed_agy = {
            "name", "displayName", "version", "description", "logo",
            "suggestedPrompts", "author", "homepage", "repository", "disabled",
        }
        self.assertTrue(set(ag.keys()) <= allowed_agy, f"Disallowed plugin.json keys: {set(ag.keys()) - allowed_agy}")
        for forbidden_k in ("license", "keywords", "skills"):
            self.assertNotIn(forbidden_k, ag)
        self.assertEqual(ag["version"], "2.0.0")
        self.assertNotIn("raw pdf", ag["description"].lower())

        cp = json.loads((REPO_ROOT / ".claude-plugin" / "plugin.json").read_text("utf-8"))
        self.assertNotIn("displayName", cp)
        self.assertEqual(cp["version"], "2.0.0")

        cm = json.loads((REPO_ROOT / ".claude-plugin" / "marketplace.json").read_text("utf-8"))
        self.assertNotIn("displayName", cm)
        self.assertEqual(cm["metadata"]["version"], "2.0.0")
        for p in cm["plugins"]:
            self.assertNotIn("displayName", p)

        cx = json.loads((REPO_ROOT / ".codex-plugin" / "plugin.json").read_text("utf-8"))
        self.assertNotIn("$schema", cx)
        self.assertEqual(cx["skills"], "./skills/")
        self.assertLessEqual(len(cx["interface"]["shortDescription"]), 30)
        prompts = cx["interface"]["defaultPrompt"]
        self.assertLessEqual(len(prompts), 3)
        for pr in prompts:
            self.assertLessEqual(len(pr), 128)

        codex_mkt = json.loads((REPO_ROOT / ".agents" / "plugins" / "marketplace.json").read_text("utf-8"))
        self.assertEqual(codex_mkt["plugins"][0]["name"], "cummings-notes-suite")

        cur = json.loads((REPO_ROOT / ".cursor-plugin" / "plugin.json").read_text("utf-8"))
        self.assertEqual(cur["version"], "2.0.0")
        cur_mkt = json.loads((REPO_ROOT / ".cursor-plugin" / "marketplace.json").read_text("utf-8"))
        self.assertEqual(set(cur_mkt["plugins"][0].keys()), {"name", "source", "description"})

        gem = json.loads((REPO_ROOT / "gemini-extension.json").read_text("utf-8"))
        self.assertEqual(gem["contextFileName"], "GEMINI.md")
        gemini_md_lines = (REPO_ROOT / "GEMINI.md").read_text("utf-8").splitlines()
        self.assertLess(len(gemini_md_lines), 35)

    def test_sync_skills_and_release_checksums(self) -> None:
        sync_proc = subprocess.run(
            [sys.executable, "-B", str(REPO_ROOT / "tools" / "sync_skills.py"), "--check"],
            cwd=str(REPO_ROOT), capture_output=True, text=True,
        )
        self.assertEqual(sync_proc.returncode, 0, sync_proc.stdout + sync_proc.stderr)

        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2:
            p1 = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "tools" / "build_release.py"), "--out-dir", td1, "--verify-manifest"],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            p2 = subprocess.run(
                [sys.executable, "-B", str(REPO_ROOT / "tools" / "build_release.py"), "--out-dir", td2, "--verify-manifest"],
                cwd=str(REPO_ROOT), capture_output=True, text=True,
            )
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            j1 = json.loads(p1.stdout)["artifacts"]
            j2 = json.loads(p2.stdout)["artifacts"]
            self.assertEqual(j1, j2)

            for zname in ("cummings-notes-asynchronous-v2.0.0.zip", "cummings-notes-synchronous-v2.0.0.zip"):
                zp = pathlib.Path(td1) / zname
                skill_prefix = zname.split("-v2.0.0.zip")[0]
                self.assertLess(zp.stat().st_size, 250 * 1024, f"{zname} exceeds 250 KB target")
                with zipfile.ZipFile(zp, "r") as zf:
                    names = set(zf.namelist())
                    for legal_fn in ("LICENSE", "LICENSE-EXCEPTIONS.md", "NOTICE"):
                        self.assertIn(f"{skill_prefix}/{legal_fn}", names, f"Missing {legal_fn} in {zname}")
                    for info in zf.infolist():
                        self.assertFalse(any(seg.startswith(".") for seg in info.filename.split("/")), info.filename)
                        self.assertEqual(info.create_system, 3)
                        self.assertEqual(info.date_time, (2026, 1, 1, 0, 0, 0))

    def test_mode_b_cap_licensing_and_hygiene(self) -> None:
        sync_md = (REPO_ROOT / "skills" / "cummings-notes-synchronous" / "SKILL.md").read_text("utf-8")
        async_md = (REPO_ROOT / "skills" / "cummings-notes-asynchronous" / "SKILL.md").read_text("utf-8")
        self.assertLessEqual(len(sync_md), 7800, f"Mode B SKILL.md is {len(sync_md)} chars (> 7800)")
        for sk_name, sk_txt in (("sync", sync_md), ("async", async_md)):
            self.assertIn("license: AGPL-3.0-only", sk_txt, sk_name)
            self.assertIn("compatibility:", sk_txt, sk_name)

        exc_txt = (REPO_ROOT / "LICENSE-EXCEPTIONS.md").read_text("utf-8")
        self.assertIn("Unmodified Core Style-File", exc_txt)
        self.assertIn("0BSD", exc_txt)
        notice_txt = (REPO_ROOT / "NOTICE").read_text("utf-8")
        self.assertIn("Jay Cummings", notice_txt)
        self.assertIn("NOT authored by", notice_txt)

        pii_hits = io_safe.scan_pii_bytes(REPO_ROOT)
        self.assertEqual(pii_hits, [], f"PII leaked in repo: {pii_hits}")

        forbidden = (
            "read_file", "write_file", "run_command", "BypassSandbox",
            ".gemini/brain", "brain/<id>", "Gemini parent threads",
            "preclean-slice", "merge-changelogs", "lint_book.py", "remap_index.py",
        )
        for root_p in [
            REPO_ROOT / "skills",
            REPO_ROOT / "docs",
            REPO_ROOT / ".github",
            REPO_ROOT / "README.md",
            REPO_ROOT / "AGENTS.md",
            REPO_ROOT / "GEMINI.md",
            REPO_ROOT / "CONTRIBUTING.md",
        ]:
            files = [root_p] if root_p.is_file() else [p for p in root_p.rglob("*") if p.is_file() and p.suffix in (".md", ".json", ".yml", ".yaml")]
            for fp in files:
                txt = fp.read_text("utf-8", errors="replace")
                for tok in forbidden:
                    self.assertNotIn(tok, txt, f"Forbidden token `{tok}` found in {fp}")

    def test_crlf_cleanliness_tracked_text(self) -> None:
        for base in ("core", "tools", "tests", "skills", "docs", ".github"):
            for fp in (REPO_ROOT / base).rglob("*"):
                if not fp.is_file() or "__pycache__" in fp.parts:
                    continue
                if fp.suffix.lower() in (".py", ".sty", ".typ", ".ist", ".md", ".json", ".yml", ".toml", ".cff"):
                    raw = fp.read_bytes()
                    self.assertNotIn(b"\r\n", raw, f"CRLF found in {fp}")

    def test_examples_and_cli_smoke(self) -> None:
        for rel in (
            "examples/01-analysis-notes-latex/Analysis_Notes_Playful.pdf",
            "examples/01-analysis-notes-latex/Analysis_Notes_Grayscale.pdf",
            "examples/01-analysis-notes-latex/previews/title_page.png",
            "examples/01-analysis-notes-latex/previews/boxes_playful.png",
            "examples/01-analysis-notes-latex/previews/boxes_grayscale.png",
            "examples/02-algebra-notes-typst/Algebra_Notes_Playful.pdf",
            "examples/03-ocr-repair-demo/main.pdf",
            "examples/03-ocr-repair-demo/db/audit.json",
            "examples/04-markdown-html-notes/sample_notes.md",
            "examples/04-markdown-html-notes/sample_notes.html",
            "examples/04-markdown-html-notes/Sample_Notes_LaTeX.pdf",
            "examples/04-markdown-html-notes/Sample_Notes_Typst.pdf",
        ):
            fp = REPO_ROOT / rel
            self.assertTrue(fp.is_file() and fp.stat().st_size > 100, f"Missing/empty showcase file: {rel}")
        self.assertFalse((REPO_ROOT / "examples" / "03-ocr-repair-demo" / "OCR_Repair_Demo.pdf").exists())

        cli = str(REPO_ROOT / "skills" / "cummings-notes-synchronous" / "scripts" / "cummings_book.py")
        va = subprocess.run([sys.executable, "-B", cli, "verify-audit", "--workspace", str(REPO_ROOT / "examples" / "03-ocr-repair-demo")], capture_output=True, text=True)
        self.assertEqual(va.returncode, 0, va.stdout + va.stderr)
        self.assertEqual(json.loads(va.stdout)["status"], "OK")

        with tempfile.TemporaryDirectory() as td:
            for tgt in ("tex", "typst"):
                ws = pathlib.Path(td) / tgt
                p_init = subprocess.run([sys.executable, "-B", cli, "init", "--workspace", str(ws), "--target", tgt, "--title", "Smoke & Check"], capture_output=True, text=True)
                self.assertEqual(p_init.returncode, 0, p_init.stdout + p_init.stderr)
                p_lint = subprocess.run([sys.executable, "-B", cli, "lint", "--workspace", str(ws)], capture_output=True, text=True)
                self.assertEqual(p_lint.returncode, 0, p_lint.stdout + p_lint.stderr)
                if tgt == "tex":
                    ad = (ws / "cummings-adapter.sty").read_text("utf-8")
                    self.assertIn("SPDX-License-Identifier: 0BSD", ad)


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Comprehensive 7-Axis Torture Suite covering security, faults, 4-format round-trips,
hermetic isolated boots, visual pixel checks, cross-OS args, and 17k-line profiling."""

from __future__ import annotations

import concurrent.futures
import io
import json
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import tracemalloc
import unittest
import zipfile
from unittest import mock

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
CORE_DIR = REPO_ROOT / "core"
if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

from cummings_notes import compiler, emitters, io_safe, ir, lexers, math_bridge, parse_latex, parse_markup, quality  # type: ignore

CLI_SCRIPT = REPO_ROOT / "skills" / "cummings-notes-synchronous" / "scripts" / "cummings_book.py"
INSTALLER_SCRIPT = REPO_ROOT / "tools" / "install_skills.py"
REQUIRE_COMPILERS = os.environ.get("CUMMINGS_REQUIRE_COMPILERS") == "1"

_TEX_CAN_RUN_CACHE: bool | None = None


def _pdflatex_usable() -> bool:
    global _TEX_CAN_RUN_CACHE
    if _TEX_CAN_RUN_CACHE is not None:
        return _TEX_CAN_RUN_CACHE
    pdfl = shutil.which("pdflatex")
    if not pdfl:
        _TEX_CAN_RUN_CACHE = False
        return False
    try:
        r = compiler.run_smoke(engine="pdflatex")
        _TEX_CAN_RUN_CACHE = r["status"] in ("OK", "FIX_REQUIRED")
    except Exception:
        _TEX_CAN_RUN_CACHE = False
    return _TEX_CAN_RUN_CACHE


def _skip_or_fail_no_tex(test_obj: unittest.TestCase) -> None:
    if REQUIRE_COMPILERS:
        test_obj.fail("CUMMINGS_REQUIRE_COMPILERS=1 set, but pdflatex runtime is unavailable or failed.")
    raise unittest.SkipTest("TeX compiler unavailable/blocked in current sandbox (set CUMMINGS_REQUIRE_COMPILERS=1 outside sandbox).")


def _build_malicious_zip(zip_path: pathlib.Path, entries: list[tuple[str, bytes, int]]) -> None:
    with zipfile.ZipFile(zip_path, "w") as zf:
        for name, data, ext_attr in entries:
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.create_system = 3
            zi.external_attr = ext_attr
            zf.writestr(zi, data)


class TorturePipelineTests(unittest.TestCase):
    # =========================================================================
    # AXIS 1: Boundary, Protocol, Security Fuzzing & 15 Regressions
    # =========================================================================
    def test_axis1_boundary_and_fail_closed_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            # Empty 0-byte file
            empty_tex = td_p / "empty.tex"
            empty_tex.write_text("", encoding="utf-8")
            doc = parse_latex.parse_latex_project(empty_tex)
            self.assertGreaterEqual(len(doc.sections), 1)

            # UTF-8 BOM + CRLF + 1-line input + spaced/quoted directory
            sp_dir = td_p / "notes with spaces"
            sp_dir.mkdir()
            bom_tex = sp_dir / "bom.tex"
            bom_tex.write_bytes(b"\xef\xbb\xbfHello world.\r\n")
            res = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "convert", "--input", str(bom_tex), "--workspace", str(td_p / "out sp"), "--to", "both"],
                capture_output=True, text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            # Missing input file fails closed
            with self.assertRaises(FileNotFoundError):
                parse_latex.parse_latex_project(td_p / "does_not_exist.tex")

            # Raw PDF fails closed rc=1
            fake_pdf = td_p / "raw.pdf"
            fake_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            p_pdf = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "convert", "--input", str(fake_pdf), "--workspace", str(td_p / "pdf_ws")],
                capture_output=True, text=True,
            )
            self.assertEqual(p_pdf.returncode, 1)
            self.assertIn("ocr", p_pdf.stdout.lower())

            # polish on Typst fails closed rc=1
            typ_ws = td_p / "typ_ws"
            typ_ws.mkdir()
            (typ_ws / "main.typ").write_text("= Hi\n", encoding="utf-8")
            p_pol = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "polish", "--workspace", str(typ_ws)],
                capture_output=True, text=True,
            )
            self.assertEqual(p_pol.returncode, 1)

            # dpi > 300 rejected
            with self.assertRaises(ValueError):
                compiler.render_pdf_to_pngs(fake_pdf, td_p / "pngs", dpi=301)

    def test_axis1_security_zip_slip_traversal_and_tex_primitives(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            bad_cases = [
                ("backslash", [("..\\..\\evil.tex", b"x", 0o100644 << 16)]),
                ("dotdot", [("../evil.tex", b"x", 0o100644 << 16)]),
                ("drive", [("C:evil.tex", b"x", 0o100644 << 16)]),
                ("abs", [("/etc/passwd", b"x", 0o100644 << 16)]),
                ("win_reserved", [("CON.tex", b"x", 0o100644 << 16)]),
                ("case_collide", [("Ch1.tex", b"a", 0o100644 << 16), ("ch1.tex", b"b", 0o100644 << 16)]),
                ("long_name", [("a" * 185 + ".tex", b"x", 0o100644 << 16)]),
                ("symlink", [("sym.tex", b"/etc/passwd", 0o120777 << 16)]),
            ]
            for label, entries in bad_cases:
                zp = td_p / f"{label}.zip"
                dest = td_p / f"ext_{label}"
                _build_malicious_zip(zp, entries)
                with self.assertRaises(ValueError, msg=f"Failed to block {label}"):
                    io_safe.safe_extract_zip(zp, dest)

            # Zip bomb cap enforced on actual decompressed bytes even with forged header
            bomb_zip = td_p / "bomb.zip"
            _build_malicious_zip(bomb_zip, [("big.tex", b"A" * (128 * 1024), 0o100644 << 16)])
            with self.assertRaises(ValueError):
                io_safe.safe_extract_zip(bomb_zip, td_p / "bomb_out", max_bytes=32 * 1024)

            # Path traversal in LaTeX \input and \includegraphics + \write18 blocked
            ws = td_p / "sec_ws"
            ws.mkdir()
            (ws / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "\\input{../secret.tex}\n"
                "\\includegraphics{../../secret.png}\n"
                "\\immediate\\write18{calc}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            l_res = quality.lint_workspace(ws)
            codes = {e["code"] for e in l_res["lint"]["errors"]}
            self.assertIn("unsafe_tex_io_primitive", codes)

            # Typst #image("../..") containment check
            tws = td_p / "tsec"
            tws.mkdir()
            (tws / "main.typ").write_text('#image("../../secret.png")\n', encoding="utf-8")
            lt_res = quality.lint_workspace(tws)
            self.assertEqual({e["code"] for e in lt_res["lint"]["errors"]}, {"unsafe_tex_io_primitive"})

            # Metadata injection in init --title safely escaped & lints cleanly
            inj_ws = td_p / "inj"
            p_inj = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "init", "--workspace", str(inj_ws), "--title", r"A & B 100% #1 _x \input{/etc/passwd}"],
                capture_output=True, text=True,
            )
            self.assertEqual(p_inj.returncode, 0, p_inj.stdout)
            main_t = (inj_ws / "main.tex").read_text("utf-8")
            self.assertIn(r"\&", main_t)
            self.assertNotIn("\\input{/etc/passwd}", main_t)

    def test_axis1_15_sanitized_regressions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)

            # 1. Token fusion \langle\mathrm{v} -> \langle v (preserving d/e/i/T/O/U)
            fixed_tex, stats, _ = quality.polish_tex_text(r"$f(\langle\mathrm{v}, w\rangle) + \mathrm{d}x$")
            self.assertIn(r"\langle v", fixed_tex)
            self.assertNotIn(r"\langlev", fixed_tex)
            self.assertIn(r"\mathrm{d}x", fixed_tex)

            # 2-5. Balanced options, [breakable] title vs [breakable=true], \label+\cref, proof positioning
            doc = ir.Document(
                metadata=ir.DocMetadata(title="Regression Doc", extra_preamble_post=["\\usepackage{cleveref}"]),
                sections=[
                    ir.SectionUnit(
                        id="ch01", kind="chapter", title="Ch1", rel_slug="ch01",
                        blocks=[
                            ir.Box(kind="theorem", number="3.2.3", head="Interval (0, 1]", label="thm:int", blocks=[ir.Paragraph(inlines=[ir.Text("Statement.")])]),
                            ir.Box(kind="definition", name="Case [0, 1)", breakable=True, blocks=[ir.Paragraph(inlines=[ir.Text("Body.")])]),
                            ir.Box(kind="lemma", name="breakable", blocks=[ir.Paragraph(inlines=[ir.Text("Positional breakable title.")])]),
                            ir.Proof(variant="proof", blocks=[ir.Paragraph(inlines=[ir.Text("Wave: "), ir.MathInline(r"\square u = 0", "latex"), ir.Text(".")])]),
                        ],
                    )
                ],
                source_format="latex",
            )
            emit_res = emitters.emit_document(doc, td_p / "reg_emit", to="both")
            ch_tex = (td_p / "reg_emit" / "tex" / "chapters" / "ch01.tex").read_text("utf-8")
            self.assertIn("head={Interval (0, 1]}", ch_tex)
            self.assertIn("name={Case [0, 1)}", ch_tex)
            self.assertIn("name={breakable}", ch_tex)
            self.assertIn(r"\square u = 0", ch_tex)
            main_tex = (td_p / "reg_emit" / "tex" / "main.tex").read_text("utf-8")
            self.assertLess(main_tex.find("\\usepackage[theme="), main_tex.find("cleveref"))
            self.assertLess(main_tex.find("\\frontmatter"), main_tex.find("\\cummingsmaketitlepage"))

            # 6. Prose-verb exclusion on plain Theorem lines
            pv_tex = td_p / "pv.tex"
            pv_tex.write_text("\\documentclass{book}\\begin{document}\nTheorem 1.2 states that metrics agree.\n\\end{document}\n", encoding="utf-8")
            pv_doc = parse_latex.parse_latex_project(pv_tex)
            self.assertIsInstance(pv_doc.sections[0].blocks[0], ir.Paragraph)

            # 7-12. Lint rules on span streams
            ws_lint = td_p / "ws_lint"
            ws_lint.mkdir()
            (ws_lint / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "Reference (\\textit{see} Prop 1.1) and \\href{https://example.org/foo/bar}{link}.\n"
                "Here is well-\ndefined text while Sim-\n\nilarly breaks.\n"
                "\\begin{verbatim}\n\tliteral tab and $\\alpha$ ignored in verbatim\n\\end{verbatim}\n"
                "% comment line $\\mathrm{z}$ ignored\n"
                "\\begin{cummingsproof}\nWe have $\\square u = 0$ identically.\n\\end{cummingsproof}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            lr_clean = quality.lint_workspace(ws_lint)
            err_codes = {e["code"] for e in lr_clean["lint"]["errors"]}
            self.assertNotIn("ocr_corrupted_tag", err_codes)
            self.assertNotIn("raw_control_or_tab_in_prose", err_codes)
            self.assertNotIn("duplicate_qed_in_proof", err_codes)
            self.assertNotIn("slash_in_word", {w["code"] for w in lr_clean["lint"]["warnings"]})

            # Now test failing cases: broken (\textit{) + trailing \square + align Unicode no double $
            pre_u, _ = lexers.preclean_latex("\\begin{align*}\n  \\alpha + \\beta &= \\gamma\n\\end{align*}\nSim-\n\nilarly\n", unicode_ok=False)
            self.assertNotIn("$$", pre_u)
            self.assertIn("Similarly", pre_u)
            (ws_lint / "bad.tex").write_text(
                "\\begin{cummingsproof}\nBroken (\\textit{) tag.\n\\square\n\\end{cummingsproof}\n",
                encoding="utf-8",
            )
            e_bad, _ = quality.lint_tex_file(ws_lint / "bad.tex", ws_lint, defined_envs=set(), graphics_paths=[])
            bad_codes = {e["code"] for e in e_bad}
            self.assertIn("ocr_corrupted_tag", bad_codes)
            self.assertIn("duplicate_qed_in_proof", bad_codes)

            # 13. Typst span lint allows $[0, 1)$, 5", and #link("https://...")
            tw = td_p / "typ_span"
            tw.mkdir()
            (tw / "main.typ").write_text(
                '#let s = "5 inches"\nLet $x in [0, 1)$ with length 5" and #link("https://example.org")[home].\n',
                encoding="utf-8",
            )
            tl = quality.lint_workspace(tw)
            self.assertEqual(tl["lint"]["errors"], [])

            # 15. LaTeX implicit multiplication ax + by -> a x + b y
            t_math, ok, _ = math_bridge.translate_math("ax + by = c", "latex", "typst")
            self.assertTrue(ok)
            self.assertEqual(t_math, "a x + b y = c")

            # 16. Markdown box display-math continuation, multi-paragraph proof, and Exercises heading
            md_doc = parse_markup.parse_markdown_project(REPO_ROOT / "examples" / "04-markdown-html-notes" / "sample_notes.md")
            md_blocks = md_doc.sections[0].blocks
            cor_boxes = [b for b in md_blocks if isinstance(b, ir.Box) and b.kind == "corollary"]
            self.assertEqual(len(cor_boxes), 1)
            self.assertTrue(any(isinstance(cb, ir.MathDisplay) for cb in cor_boxes[0].blocks))
            prf_blocks = [b for b in md_blocks if isinstance(b, ir.Proof)]
            self.assertEqual(len(prf_blocks), 1)
            self.assertEqual(len(prf_blocks[0].blocks), 2)
            self.assertIsInstance(md_blocks[-1], ir.ExerciseBlock)
            self.assertEqual(len(md_blocks[-1].items), 2)

    # =========================================================================
    # AXIS 2: Fault Injection, Concurrency, Locks & Clustering
    # =========================================================================
    def test_axis2_faults_locks_concurrency_and_clustering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)

            # 1. Mocked MiKTeX 0xC0000409 crash moves aside stale main.pdf & records BUILD_FAILED
            f_ws = td_p / "fault_ws"
            f_ws.mkdir()
            (f_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}Hi\\end{document}\n", encoding="utf-8")
            (f_ws / "main.pdf").write_bytes(b"%PDF-STALE")
            (f_ws / "main.log").write_text("stale", encoding="utf-8")
            fake_proc = mock.MagicMock(returncode=3221226505, stdout="crash", stderr="")
            with mock.patch("cummings_notes.compiler.shutil.which", return_value="pdflatex"), \
                 mock.patch("cummings_notes.compiler.is_miktex_engine", return_value=True), \
                 mock.patch("cummings_notes.compiler.subprocess.run", return_value=fake_proc):
                c_res = compiler.compile_workspace(f_ws, engine="pdflatex")
            self.assertEqual(c_res["status"], "BUILD_FAILED")
            self.assertEqual(c_res["error_code"], "miktex_runtime_error")
            self.assertFalse((f_ws / "main.pdf").exists())

            # 2. Locked PDF PermissionError -> pdf_locked_by_viewer
            (f_ws / "main.pdf").write_bytes(b"%PDF-LOCKED")
            orig_replace = os.replace
            def _lock_pdf_replace(s: object, d: object) -> None:
                if ".prev_main.pdf" in str(d):
                    raise PermissionError("locked")
                orig_replace(s, d)  # type: ignore[arg-type]
            with mock.patch("cummings_notes.compiler.os.replace", side_effect=_lock_pdf_replace):
                c_lock = compiler.compile_workspace(f_ws, engine="pdflatex")
            self.assertEqual(c_lock["status"], "BUILD_FAILED")
            self.assertEqual(c_lock["error_code"], "pdf_locked_by_viewer")

            # 3. UTF-16LE log detection + UTF-16LE PII check
            u16_log = td_p / "utf16.log"
            u16_log.write_bytes("This is TeX\n".encode("utf-16-le"))
            lp = quality.parse_tex_log(u16_log)
            self.assertTrue(lp["fatal_utf16le_log"])
            self.assertEqual(lp["status"], "FIX_REQUIRED")
            pii_dir = td_p / "pii_chk"
            pii_dir.mkdir()
            fake_home_path = "".join(["C:", "\\Us", "ers\\", "alice_test_secret", "\\docs"])
            (pii_dir / "leak.bin").write_bytes(fake_home_path.encode("utf-16-le"))
            self.assertGreaterEqual(len(io_safe.scan_pii_bytes(pii_dir, ("alice_test_secret",))), 1)

            # 4. polish --dry-run preserves files untouched + destructive retention guard aborts > 2% drop
            ro_ws = td_p / "ro_ws"
            ro_ws.mkdir()
            ro_tex = ro_ws / "main.tex"
            ro_tex.write_text("\\documentclass{book}\\begin{document}\n\\chapter{One}\nSim-\n\nilarly $d(x,y) > 0$.\n\\end{document}\n", encoding="utf-8")
            os.chmod(ro_tex, stat.S_IREAD)
            try:
                p_dry = quality.polish_workspace(ro_ws, apply=False)
                self.assertIn("Sim-\n\nilarly", ro_tex.read_text("utf-8"))
                self.assertEqual(p_dry["applied"], False)
            finally:
                os.chmod(ro_tex, stat.S_IWRITE)

            with mock.patch("cummings_notes.quality.polish_tex_text", return_value=("short", {}, [])):
                big_ws = td_p / "big_ws"
                big_ws.mkdir()
                (big_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}\n" + "Word " * 120 + "\n\\end{document}\n", encoding="utf-8")
                p_abort = quality.polish_workspace(big_ws, apply=True)
                self.assertEqual(p_abort["review_queue"]["status"], "FIX_REQUIRED")
                self.assertGreater(len((big_ws / "main.tex").read_text("utf-8")), 400)

            # 5. Concurrent atomic JSON writes from 8 threads (0 failures, 0 .tmp residue)
            target_json = td_p / "concurrent.json"
            def _writer(tid: int) -> None:
                for step in range(10):
                    io_safe.atomic_write_json(target_json, {"thread": tid, "step": step, "payload": "x" * 200})

            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(_writer, range(8)))
            loaded = json.loads(target_json.read_text("utf-8"))
            self.assertIn("thread", loaded)
            self.assertEqual(list(td_p.glob("*.tmp")), [])

            # 6. Missing pymupdf mock + handle leak check on real PDF (stdlib-only CI safe)
            _, typ_ok = compiler.get_typst_version()
            if REQUIRE_COMPILERS and not typ_ok:
                self.fail("Typst compiler required under CUMMINGS_REQUIRE_COMPILERS=1.")
            if typ_ok:
                typ_ws = td_p / "typ_nopdf"
                typ_ws.mkdir()
                shutil.copy2(REPO_ROOT / "core" / "cummings_notes" / "_assets" / "typst" / "cummings-style.typ", typ_ws / "cummings-style.typ")
                (typ_ws / "main.typ").write_text('#import "cummings-style.typ": *\n#show: doc => cummings_book(doc)\n= One\nHello.\n', encoding="utf-8")
                with mock.patch.dict(sys.modules, {"pymupdf": None, "fitz": None}):
                    c_no = compiler.compile_workspace(typ_ws, engine="typst", passes=1)
                    self.assertEqual(c_no["status"], "OK")
                    self.assertEqual(c_no["pdf_audit"]["status"], "SKIPPED_NO_PYMUPDF")
                    c_req = compiler.compile_workspace(typ_ws, engine="typst", passes=1, require_pdf_audit=True)
                    self.assertEqual(c_req["status"], "FIX_REQUIRED")

                # Verify fitz.open context cleanup lets Windows unlink main.pdf cleanly right after audit
                a_real = quality.audit_pdf(typ_ws / "main.pdf")
                if a_real["status"] != "SKIPPED_NO_PYMUPDF":
                    (typ_ws / "main.pdf").unlink()
                    self.assertFalse((typ_ws / "main.pdf").exists())

            # 7. Queue clustering: 120 repeated defects across 75 signatures -> cap <= 60 & <= 128 KB on disk (indent=2)
            many_items = [
                ir.ReviewItem(category="undefined_macro", code=f"macro_{i % 75}", message="Unknown", action="Define it.", file="ch01.tex", line=i + 1, snippet="\\foo " * 20)
                for i in range(120)
            ]
            q_big = ir.build_review_queue(many_items, mode="convert")
            self.assertEqual(q_big["total_raw_count"], 120)
            self.assertEqual(q_big["total_clusters"], 75)
            self.assertEqual(len(q_big["items"]), 60)
            self.assertEqual(q_big["omitted_clusters"], 15)
            self.assertLessEqual(len((json.dumps(q_big, indent=2, ensure_ascii=False) + "\n").encode("utf-8")), 128 * 1024)

    # =========================================================================
    # AXIS 3: 4-Format Differential Round-Trip & Dual Compilation Parity
    # =========================================================================
    def test_axis3_four_format_roundtrip_and_compile(self) -> None:
        tex_ok = _pdflatex_usable()
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)

            # 1) Multi-file LaTeX .zip with \newtheorem alias, \graphicspath, .bib, \index
            src_zip_dir = td_p / "src_latex_proj"
            (src_zip_dir / "chapters").mkdir(parents=True)
            (src_zip_dir / "refs.bib").write_text("@book{euclid, author={Euclid}, title={Elements}, year={2026}}\n", encoding="utf-8")
            (src_zip_dir / "main.tex").write_text(
                "\\documentclass[11pt]{book}\n"
                "\\newtheorem{mythm}{Theorem}[chapter]\n"
                "\\title{Unified Number Notes}\\author{Test Author}\n"
                "\\begin{document}\n"
                "\\input{chapters/ch01}\n"
                "\\bibliography{refs}\n"
                "\\printindex\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (src_zip_dir / "chapters" / "ch01.tex").write_text(
                "\\chapter{Modular Congruence}\n"
                "In elementary number theory, modular arithmetic reduces divisibility questions over the integers into finite algebraic rings whose arithmetic properties illuminate prime factorization and quadratic reciprocity.\n\n"
                "\\begin{mythm}[Euler Congruence]\\label{thm:euler}\n"
                "For coprime integers $a$ and $m > 0$, we have $a^{\\phi(m)} \\equiv 1 \\pmod{m}$\\index{Euler theorem}, extending Fermat's classic observation on prime moduli \\cite{euclid}.\n"
                "\\end{mythm}\n\n"
                "\\begin{proof}\nMultiply the reduced residue classes modulo $m$ cleanly and apply cancellation across invertible units in the quotient ring.\n\\end{proof}\n",
                encoding="utf-8",
            )
            z_in = td_p / "latex_bundle.zip"
            with zipfile.ZipFile(z_in, "w") as zf:
                for fp in src_zip_dir.rglob("*"):
                    if fp.is_file():
                        zf.write(fp, fp.relative_to(src_zip_dir).as_posix())

            # 2) Markdown, 3) HTML, 4) Typst sources
            md_in = REPO_ROOT / "examples" / "04-markdown-html-notes" / "sample_notes.md"
            html_in = REPO_ROOT / "examples" / "04-markdown-html-notes" / "sample_notes.html"
            typ_in = REPO_ROOT / "examples" / "02-algebra-notes-typst" / "main.typ"

            _, typ_ok = compiler.get_typst_version()
            if REQUIRE_COMPILERS and not typ_ok:
                self.fail("Typst compiler required under CUMMINGS_REQUIRE_COMPILERS=1.")

            for tag, src in [("latex_zip", z_in), ("markdown", md_in), ("html", html_in), ("typst", typ_in)]:
                ws = td_p / f"out_{tag}"
                cv = subprocess.run(
                    [sys.executable, "-B", str(CLI_SCRIPT), "convert", "--input", str(src), "--workspace", str(ws), "--to", "both"],
                    capture_output=True, text=True,
                )
                self.assertEqual(cv.returncode, 0, f"{tag}: {cv.stdout} {cv.stderr}")
                if typ_ok:
                    c_typ = compiler.compile_workspace(ws / "typst", engine="typst", reproducible=True, require_pdf_audit=False)
                    self.assertEqual(c_typ["status"], "OK", f"{tag} typst: {c_typ}")
                    self.assertEqual(c_typ["pdf_audit"]["type3_fonts"], [])

                if tex_ok:
                    c_tex = compiler.compile_workspace(ws / "tex", engine="pdflatex", makeindex=(tag == "latex_zip"), reproducible=True, strict_warnings=False)
                    self.assertEqual(c_tex["status"], "OK", f"{tag} tex: {c_tex}")
                    self.assertEqual(c_tex["pdf_audit"]["type3_fonts"], [])

            if not tex_ok and not typ_ok:
                _skip_or_fail_no_tex(self)
            elif not tex_ok:
                _skip_or_fail_no_tex(self)

            # Verify live Typst @eq:ref & head: [Custom Theorem]
            if typ_ok:
                eq_ws = td_p / "typ_eq_test"
                eq_ws.mkdir()
                shutil.copy2(REPO_ROOT / "core" / "cummings_notes" / "_assets" / "typst" / "cummings-style.typ", eq_ws / "cummings-style.typ")
                (eq_ws / "main.typ").write_text(
                    '#import "cummings-style.typ": *\n#show: doc => cummings_book(doc)\n'
                    '#cummings_results_outline(title: "Named Results")\n'
                    '= One\n#theorem(head: [Custom Theorem])[Let $a = 1$.] <thm:c>\n'
                    '#math.equation(block: true, numbering: "(1)", $ x^2 + 1 = 0 $) <eq:foo>\n'
                    'See @eq:foo and @thm:c.\n',
                    encoding="utf-8",
                )
                c_eq = compiler.compile_workspace(eq_ws, engine="typst", passes=1)
                self.assertEqual(c_eq["status"], "OK", c_eq)

            # Verify live Mode B LaTeX preamble shell + head={Theorem 2 ($\mathbb{Z}$)} + \cref{thm:a,thm:b}
            if tex_ok:
                sk_txt = (REPO_ROOT / "skills" / "cummings-notes-synchronous" / "SKILL.md").read_text("utf-8")
                m_shell = re.search(r"```latex\s*\n(.*?)```", sk_txt, re.DOTALL)
                self.assertIsNotNone(m_shell)
                assert m_shell is not None
                mb_ws = td_p / "mode_b_shell"
                mb_ws.mkdir()
                (mb_ws / "main.tex").write_text(
                    m_shell.group(1).replace("% Emit converted chapters/sections cleanly here.", "\\chapter{Test}\n\\begin{theorem}[Alpha] Ok.\\end{theorem}\n\\begin{cummingsproof}Done.\\end{cummingsproof}\n"),
                    encoding="utf-8",
                )
                c_mb = compiler.compile_workspace(mb_ws, engine="pdflatex", passes=2, strict_warnings=False)
                self.assertEqual(c_mb["status"], "OK", c_mb)

                cr_ws = td_p / "head_cref_test"
                cr_ws.mkdir()
                for fn in ("cummings-theme-base.sty", "cummings-layout.sty", "cummings-boxes.sty", "cummings-style.sty"):
                    shutil.copy2(REPO_ROOT / "core" / "cummings_notes" / "_assets" / "styles" / fn, cr_ws / fn)
                (cr_ws / "main.tex").write_text(
                    "\\documentclass[11pt,twoside]{book}\n"
                    "\\usepackage[theme=playful,margins=exact]{cummings-style}\n"
                    "\\IfFileExists{cleveref.sty}{\\usepackage{cleveref}}{}\n"
                    "\\begin{document}\\mainmatter\\chapter{Refs}\n"
                    "\\begin{theorem}[head={Theorem 2 ($\\mathbb{Z}$)}, label=thm:a] First.\\end{theorem}\n"
                    "\\begin{theorem}[label=thm:b] Second.\\end{theorem}\n"
                    "See \\ref{thm:a} and \\ref{thm:b}.\n"
                    "\\IfFileExists{cleveref.sty}{See \\cref{thm:a,thm:b}.}{}\n"
                    "\\end{document}\n",
                    encoding="utf-8",
                )
                c_cr = compiler.compile_workspace(cr_ws, engine="pdflatex", passes=2, strict_warnings=False)
                self.assertEqual(c_cr["status"], "OK", c_cr)

            # Verify LuaLaTeX Unicode + article/compact/a4 compile cleanly when compilers live
            art_ws = td_p / "article_a4"
            p_init = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "init", "--workspace", str(art_ws), "--docclass", "article", "--margins", "compact", "--paper", "a4", "--theme", "cobalt"],
                capture_output=True, text=True,
            )
            self.assertEqual(p_init.returncode, 0)
            c_art = compiler.compile_workspace(art_ws, engine="pdflatex", reproducible=True, require_pdf_audit=True)
            self.assertEqual(c_art["status"], "OK", c_art)

    # =========================================================================
    # AXIS 4: Hermetic Isolated (-B -I) & All 9 Installer Targets
    # =========================================================================
    def test_axis4_isolated_boot_and_all_9_installer_targets(self) -> None:
        p_iso = subprocess.run(
            [sys.executable, "-B", "-I", str(CLI_SCRIPT), "probe"],
            capture_output=True, text=True,
        )
        iso_json = json.loads(p_iso.stdout)
        self.assertEqual(iso_json["schema_version"], "2.0", p_iso.stdout + p_iso.stderr)
        self.assertEqual(iso_json["command"], "probe")
        has_any_comp = bool(iso_json["summary"]["ready_tex"] or iso_json["summary"]["ready_typst"])
        self.assertEqual(p_iso.returncode, 0 if has_any_comp else 1, p_iso.stdout + p_iso.stderr)

        with tempfile.TemporaryDirectory() as td:
            mock_home = pathlib.Path(td) / "home"
            mock_home.mkdir()
            env = os.environ.copy()
            env["HOME"] = str(mock_home)

            for tgt in ("agy", "agy-plugin", "claude", "codex", "cursor", "gemini-cli", "windsurf", "opencode"):
                inst = subprocess.run(
                    [sys.executable, "-B", str(INSTALLER_SCRIPT), "--target", tgt, "--skills", "both"],
                    env=env, capture_output=True, text=True,
                )
                self.assertEqual(inst.returncode, 0, f"{tgt}: {inst.stdout} {inst.stderr}")
                payload = json.loads(inst.stdout)
                self.assertEqual(payload["status"], "OK")
                for p_str in payload["installations"][0]["paths"]:
                    self.assertTrue(pathlib.Path(p_str).exists(), f"Missing installed target {p_str}")

            # Verify claude-plugin writes 0 files and emits instructions_only JSON
            cp = subprocess.run(
                [sys.executable, "-B", str(INSTALLER_SCRIPT), "--target", "claude-plugin"],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(cp.returncode, 0)
            cp_json = json.loads(cp.stdout)
            self.assertEqual(cp_json["mode"], "instructions_only")
            self.assertEqual(cp_json["files_written"], 0)

            # Fail closed on remote install when checksum manifest missing
            rem_fail = subprocess.run(
                [sys.executable, "-B", str(INSTALLER_SCRIPT), "--target", "agy", "--remote", "--checksum-file", str(pathlib.Path(td) / "missing.json")],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(rem_fail.returncode, 1)

            # Reject bad SHA-256 checksum on mocked download
            import tools.install_skills as inst_mod  # type: ignore
            bad_zip = pathlib.Path(td) / "dl.zip"
            bad_zip.write_bytes(b"corrupt zip data")
            fake_opener = mock.MagicMock()
            fake_opener.open.return_value.__enter__.return_value.read.side_effect = [b"corrupt", b""]
            with mock.patch("tools.install_skills.urllib.request.build_opener", return_value=fake_opener):
                with self.assertRaises(RuntimeError):
                    inst_mod._download_verified_zip("https://example.invalid/x.zip", "0" * 64, bad_zip)

            # Standalone copy of install_skills.py outside repo clone (no cummings_notes on sys.path)
            standalone_dir = pathlib.Path(td) / "standalone"
            standalone_dir.mkdir()
            sa_script = standalone_dir / "install_skills.py"
            shutil.copy2(REPO_ROOT / "tools" / "install_skills.py", sa_script)
            sa_chk = standalone_dir / "RELEASE_CHECKSUMS.json"
            shutil.copy2(REPO_ROOT / "RELEASE_CHECKSUMS.json", sa_chk)
            p_sa = subprocess.run(
                [sys.executable, "-B", "-I", str(sa_script), "--target", "agy", "--remote", "--checksum-file", str(sa_chk), "--check-only"],
                capture_output=True, text=True,
            )
            self.assertEqual(p_sa.returncode, 0, p_sa.stdout + p_sa.stderr)
            p_sa_bad = subprocess.run(
                [sys.executable, "-B", "-I", str(sa_script), "--target", "agy-plugin", "--remote", "--checksum-file", str(sa_chk), "--check-only"],
                capture_output=True, text=True,
            )
            self.assertEqual(p_sa_bad.returncode, 1)

            # Non-HTTPS redirect rejected
            redir = inst_mod._HttpsOnlyRedirectHandler()
            with self.assertRaises(RuntimeError):
                redir.redirect_request(None, None, 302, "Found", {}, "http://evil.invalid/x.zip")

            # Round-1 Red-Team Core Security, Parser, Math, Linter, Index & Verify-Audit Regressions
            self.assertNotIn("/etc/passwd", emitters._safe_tex_fragment(r"\input{/etc/passwd}"))
            self.assertNotIn("../../x", emitters._safe_tex_fragment(r"\input ../../x"))
            self.assertNotIn("write 18", emitters._safe_tex_fragment(r"\write 18{id}"))
            self.assertNotIn("directlua", emitters._safe_tex_fragment(r"\directlua{os.execute('id')}"))

            # Unclosed delimiters must terminate cleanly (no infinite loop)
            self.assertIsInstance(parse_latex.parse_latex_inlines(r"{a} \emph[x ", {}), list)
            uncl_typ = pathlib.Path(td) / "uncl.typ"
            uncl_typ.write_text('#cummings_table(caption: [T])[#table(columns: 1, [interval $[0, 1)$])]\n', encoding="utf-8")
            self.assertIsInstance(parse_markup.parse_typst_project(uncl_typ), ir.Document)

            # Math bridge Greek backslashes & \Leftarrow
            g_tex, ok_g, _ = math_bridge.translate_math("alpha + beta = pi", "typst", "latex")
            self.assertTrue(ok_g)
            self.assertEqual(g_tex, r"\alpha + \beta = \pi")
            la_typ, ok_la, _ = math_bridge.translate_math(r"A \Leftarrow B", "latex", "typst")
            self.assertTrue(ok_la)
            self.assertEqual(la_typ, "A arrow.l.double B")

            # ir_summary math_placeholders accurately reflects emitted TODO items
            mp_ws = pathlib.Path(td) / "mp_ws"
            mp_doc = ir.Document(
                sections=[ir.SectionUnit(id="ch01", kind="chapter", title="M", rel_slug="ch01", blocks=[
                    ir.MathDisplay(body=r"\begin{unknownenv}x\end{unknownenv}", dialect="latex")
                ])],
                source_format="latex",
            )
            mp_em = emitters.emit_document(mp_doc, mp_ws, to="typst")
            self.assertGreater(mp_em["ir_summary"]["counts"]["math_placeholders"], 0)

            # remap_subject_index_text rewrites destination page.N & display number with nested braces
            rm_out, rm_info = quality.remap_subject_index_text(
                r"\item Foo, \hyperlink{page.15}{\textbf{15}}", pathlib.Path(td) / "absent.pdf", main_start_page=11
            )
            self.assertIn(r"\hyperlink{page.5}{\textbf{5}}", rm_out)
            self.assertEqual(rm_info["remapped_links"], 1)

            # verify-audit checks visual_review.json & blocks pdf path traversal
            va_ws = pathlib.Path(td) / "va_ws"
            (va_ws / "db").mkdir(parents=True)
            (va_ws / "main.pdf").write_bytes(b"%PDF-1.4")
            (va_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}Hi\\end{document}\n", encoding="utf-8")
            io_safe.atomic_write_json(va_ws / "db" / "audit.json", {
                "schema_version": "2.0", "status": "OK", "pdf": "main.pdf",
                "pdf_sha256": io_safe.sha256_file(va_ws / "main.pdf"),
                "pdf_audit": {"status": "OK"},
                "input_hashes": io_safe.sha256_workspace_inputs(va_ws, exclude_files=("main.pdf",)),
            })
            io_safe.atomic_write_json(va_ws / "db" / "visual_review.json", {"schema_version": "2.0", "verdict": "FIX_REQUIRED"})
            self.assertEqual(quality.verify_audit(va_ws)["status"], "FIX_REQUIRED")
            io_safe.atomic_write_json(va_ws / "db" / "audit.json", {"schema_version": "2.0", "status": "OK", "pdf": "../../secret.pdf"})
            self.assertEqual(quality.verify_audit(va_ws)["status"], "FIX_REQUIRED")

            # Linter: well-\ndefined allowed, (\textit{where $x > 0$}) allowed, unclosed $ rejected
            lw = pathlib.Path(td) / "lint_reg"
            lw.mkdir()
            (lw / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "A well-\ndefined map (\\textit{where $x > 0$}) works.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            lr_ok = quality.lint_workspace(lw, strict_warnings=True)
            self.assertEqual(lr_ok["lint"]["errors"], [])
            self.assertEqual(lr_ok["lint"]["warnings"], [])
            (lw / "main.tex").write_text("\\documentclass{book}\\begin{document}\nPrice is $5 here.\n\\end{document}\n", encoding="utf-8")
            lr_bad = quality.lint_workspace(lw, strict_warnings=True)
            self.assertTrue(any(e["code"] == "unbalanced_env_or_delim" for e in lr_bad["lint"]["errors"]))

            # --- Round-2 Cold Red-Team Regressions ---
            # 1. CI workflow uses shell: bash on heredoc step (windows-latest pwsh safety)
            ci_txt = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text("utf-8")
            self.assertIn("shell: bash", ci_txt)

            # 2. build_release.py avoids Path.write_text(..., newline=...) (Python 3.9 compat)
            br_txt = (REPO_ROOT / "tools" / "build_release.py").read_text("utf-8")
            self.assertNotIn('newline="\\n"', br_txt)

            # 4. Extensionless with_suffix symlink escape blocked across parse_latex & quality
            sym_ws = pathlib.Path(td) / "sym_extless"
            (sym_ws / "images").mkdir(parents=True)
            outside_f = pathlib.Path(td) / "outside_secret.tex"
            outside_f.write_text("SECRET", encoding="utf-8")
            secret_tex_link = sym_ws / "secret.tex"
            secret_img_link = sym_ws / "images" / "fig.png"
            use_real_sym = False
            try:
                secret_tex_link.symlink_to(outside_f)
                secret_img_link.symlink_to(outside_f)
                use_real_sym = True
            except (OSError, NotImplementedError):
                pass
            if use_real_sym:
                with self.assertRaises(ValueError):
                    parse_latex._resolve_tex_source(sym_ws, "secret", sym_ws)
                with self.assertRaises(ValueError):
                    parse_latex._find_contained_image("images/fig", source_file_dir=sym_ws, input_root=sym_ws, graphics_paths=[], image_map={})
                (sym_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}\\input{secret}\\end{document}\n", encoding="utf-8")
                _, disc_errs = quality._discover_tex_project_files(sym_ws)
                self.assertTrue(any(e["code"] == "unsafe_tex_io_primitive" for e in disc_errs))
            else:
                orig_is_symlink = pathlib.Path.is_symlink
                def _fake_symlink(self_p: pathlib.Path) -> bool:
                    if self_p.name in ("secret.tex", "fig.png"):
                        return True
                    return orig_is_symlink(self_p)
                with mock.patch.object(pathlib.Path, "is_symlink", _fake_symlink):
                    with self.assertRaises(ValueError):
                        parse_latex._resolve_tex_source(sym_ws, "secret", sym_ws)
                    with self.assertRaises(ValueError):
                        parse_latex._find_contained_image("images/fig", source_file_dir=sym_ws, input_root=sym_ws, graphics_paths=[], image_map={})
                    (sym_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}\\input{secret}\\end{document}\n", encoding="utf-8")
                    _, disc_errs = quality._discover_tex_project_files(sym_ws)
                    self.assertTrue(any(e["code"] == "unsafe_tex_io_primitive" for e in disc_errs))
                    (sym_ws / "main.tex").write_text("\\documentclass{book}\\begin{document}\\includegraphics{images/fig}\\end{document}\n", encoding="utf-8")
                    img_errs, _ = quality.lint_tex_file(sym_ws / "main.tex", sym_ws, defined_envs=set(), graphics_paths=[])
                    self.assertTrue(any(e["code"] == "unsafe_tex_io_primitive" for e in img_errs))

            # 5. Quoted TeX paths, mid-path .., non-canonical \write, \usepackage escape, math sanitization
            for bad_tex, forbidden_tok in (
                (r'\input "/etc/passwd"', "/etc/passwd"),
                (r'\input{sub/../../etc/passwd}', "/etc/passwd"),
                (r'\write 018{id}', "018"),
                (r'\write"12{id}', '"12'),
                (r"\write'22{id}", "'22"),
                (r'\immediate\write\mycmd{id}', r"\mycmd"),
                (r'\usepackage{../../evil}', "../../evil"),
            ):
                san = emitters._safe_tex_fragment(bad_tex).strip()
                self.assertTrue(san.startswith(r"\relax"), f"Failed to neutralize: {bad_tex} -> {san}")
                self.assertNotIn(forbidden_tok, san, f"Token leaked: {bad_tex} -> {san}")
            # Legitimate nested chapter include & standard packages remain intact
            self.assertEqual(emitters._safe_tex_fragment(r'\include{chapters/ch01}'), r'\include{chapters/ch01}')
            self.assertEqual(emitters._safe_tex_fragment(r'\usepackage{amsmath}'), r'\usepackage{amsmath}')
            # Unsafe \usepackage and quoted \input rejected by parse_latex
            bad_pkg_tex = pathlib.Path(td) / "bad_pkg"
            bad_pkg_tex.mkdir()
            (bad_pkg_tex / "main.tex").write_text("\\documentclass{book}\\usepackage{../../evil}\\begin{document}Hi\\end{document}\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_latex.parse_latex_project(bad_pkg_tex / "main.tex")
            (bad_pkg_tex / "main.tex").write_text('\\documentclass{book}\\begin{document}\\input "/etc/passwd"\\end{document}\n', encoding="utf-8")
            with self.assertRaises(ValueError):
                parse_latex.parse_latex_project(bad_pkg_tex / "main.tex")
            # MathInline/MathDisplay sanitization in emit_latex
            math_sec_ws = pathlib.Path(td) / "math_san_ws"
            math_sec_doc = ir.Document(
                sections=[ir.SectionUnit(id="ch01", kind="chapter", title="S", rel_slug="ch01", blocks=[
                    ir.Paragraph(inlines=[ir.MathInline(body=r"\write 018{id}", dialect="latex")]),
                    ir.MathDisplay(body=r"\input{sub/../../etc/passwd}", dialect="latex"),
                ])],
                source_format="latex",
            )
            emitters.emit_document(math_sec_doc, math_sec_ws, to="tex")
            em_ch = (math_sec_ws / "chapters" / "ch01.tex").read_text("utf-8")
            self.assertNotIn("018", em_ch)
            self.assertNotIn("/etc/passwd", em_ch)

            # 6. Typst zero-space #include, code-mode import, named-arg-first #image, and style: kwarg
            typ_sec_dir = pathlib.Path(td) / "typ_sec"
            typ_sec_dir.mkdir()
            for bad_typ in (
                '#include"../../x.typ"',
                '#{ import "../../x.typ": * }',
                '#image(width: 50%, "../../x.png")',
                '#bibliography("refs.bib", style: "../../evil.csl")',
            ):
                t_fp = typ_sec_dir / "main.typ"
                t_fp.write_text(bad_typ + "\n", encoding="utf-8")
                with self.assertRaises(ValueError, msg=bad_typ):
                    parse_markup.parse_typst_project(t_fp)
                t_errs, _ = quality.lint_typst_workspace(typ_sec_dir)
                self.assertTrue(any(e["code"] == "unsafe_tex_io_primitive" for e in t_errs), f"Linter missed: {bad_typ}")

            # 7. Typst $[0, 1)$ & $(0, 1]$ preserved inside boxes, name:, tables, and exercises
            typ_br_fp = pathlib.Path(td) / "typ_brackets.typ"
            typ_br_fp.write_text(
                '#theorem(name: [Half-open $[0, 1)$])[\n'
                '  Let $x in [0, 1)$ and $y in (0, 1]$.\n'
                '] <thm:br>\n\n'
                '#cummings_table(caption: [Intervals $[0, 1)$])[#table(\n'
                '  columns: 1,\n'
                '  [$[0, 1)$],\n'
                ')] <tab:br>\n\n'
                '#exercises[\n'
                '  #exercise(num: "1")[Check $(0, 1]$ and $[0, 1)$.]\n'
                ']\n',
                encoding="utf-8",
            )
            br_doc = parse_markup.parse_typst_project(typ_br_fp)
            br_blocks = br_doc.sections[0].blocks
            self.assertEqual(len(br_blocks), 3)
            self.assertIsInstance(br_blocks[0], ir.Box)
            self.assertIn("$[0, 1)$", br_blocks[0].name or "")
            self.assertIsInstance(br_blocks[1], ir.Table)
            self.assertIn("[0, 1)", br_blocks[1].headers[0])
            self.assertIsInstance(br_blocks[2], ir.ExerciseBlock)
            self.assertEqual(len(br_blocks[2].items), 1)
            self.assertIn("(0, 1]", br_blocks[2].items[0].blocks[0].native_source)

            # 9. math_bridge Typst->LaTeX long arrows and <=>
            for t_expr, expected_tex in (
                ("A <=> B", r"A \Leftrightarrow B"),
                ("A --> B", r"A \longrightarrow B"),
                ("A <-- B", r"A \longleftarrow B"),
                ("A <--> B", r"A \longleftrightarrow B"),
                ("x |--> f(x)", r"x \longmapsto f(x)"),
            ):
                got_t, ok_t, _ = math_bridge.translate_math(t_expr, "typst", "latex")
                self.assertTrue(ok_t, t_expr)
                self.assertEqual(re.sub(r"\s+", " ", got_t).strip(), expected_tex, t_expr)

            # 10. parse_latex exercises enumerate wrapper, greedy Proof of prose, single-line \begin{document}...\end{document}
            pl_r2 = pathlib.Path(td) / "pl_r2.tex"
            pl_r2.write_text(
                "\\documentclass{book}\\begin{document}Single line lead.\n\n"
                "Proof of Theorem 1 is given below. We proceed directly.\n\n"
                "\\begin{exercises}\n\\begin{enumerate}\n\\item First.\n\\item Second.\n\\end{enumerate}\n\\end{exercises}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            pl_r2_doc = parse_latex.parse_latex_project(pl_r2)
            r2_blks = pl_r2_doc.sections[0].blocks
            self.assertIsInstance(r2_blks[0], ir.Paragraph)
            self.assertIn("Single line lead.", r2_blks[0].native_source)
            self.assertIsInstance(r2_blks[1], ir.Paragraph)
            self.assertNotIsInstance(r2_blks[1], ir.Proof)
            ex_blk = next(b for b in r2_blks if isinstance(b, ir.ExerciseBlock))
            self.assertEqual(len(ex_blk.items), 2)
            self.assertNotIn(r"\end{enumerate}", ex_blk.items[-1].blocks[0].native_source)

            # Single-line doc with body between \begin{document} and \end{document}
            pl_sl = pathlib.Path(td) / "pl_sl.tex"
            pl_sl.write_text("\\documentclass{book}\\begin{document}One-line body.\\end{document}\n", encoding="utf-8")
            pl_sl_doc = parse_latex.parse_latex_project(pl_sl)
            self.assertIn("One-line body.", pl_sl_doc.sections[0].blocks[0].native_source)

            # 11. scan_typst_spans allows dotted #math.equation(..., numbering: "1)") without false delimiter error
            typ_eq_ws = pathlib.Path(td) / "typ_eq_ws"
            typ_eq_ws.mkdir()
            (typ_eq_ws / "main.typ").write_text(
                '#math.equation(block: true, numbering: "1)", $ x = 1 $) <eq:foo>\n',
                encoding="utf-8",
            )
            eq_errs, _ = quality.lint_typst_workspace(typ_eq_ws)
            self.assertEqual(eq_errs, [], f"False Typst lint errors on #math.equation: {eq_errs}")

            # 12. safe_extract_zip blocks implicit-dir/file collision ["foo/bar.tex", "FOO"]
            z_col = pathlib.Path(td) / "col_impl.zip"
            with zipfile.ZipFile(z_col, "w") as zf:
                zf.writestr("foo/bar.tex", "hi")
                zf.writestr("FOO", "collide")
            with self.assertRaises(ValueError):
                io_safe.safe_extract_zip(z_col, pathlib.Path(td) / "col_impl_out")
            # Legitimate explicit dir entry matching parent of file still extracts cleanly
            z_ok_dir = pathlib.Path(td) / "ok_dir.zip"
            with zipfile.ZipFile(z_ok_dir, "w") as zf:
                zf.writestr("foo/bar.tex", "hi")
                zf.writestr("foo/", "")
            self.assertEqual(len(io_safe.safe_extract_zip(z_ok_dir, pathlib.Path(td) / "ok_dir_out")), 1)

            # 13. Typst "$a$ implies $b +\nc$." stays inline Paragraph (never MathDisplay)
            typ_il_fp = pathlib.Path(td) / "typ_inline_nl.typ"
            typ_il_fp.write_text("$a$ implies $b +\nc$.\n", encoding="utf-8")
            il_doc = parse_markup.parse_typst_project(typ_il_fp)
            self.assertEqual(len(il_doc.sections[0].blocks), 1)
            self.assertIsInstance(il_doc.sections[0].blocks[0], ir.Paragraph)

            # 14. compiler._aux_has_citation detects \citation inside \@input chapter aux
            aux_ws = pathlib.Path(td) / "aux_ws"
            (aux_ws / "chapters").mkdir(parents=True)
            (aux_ws / "main.aux").write_text(r"\@input{chapters/ch01.aux}" + "\n", encoding="utf-8")
            (aux_ws / "chapters" / "ch01.aux").write_text(r"\citation{euclid}" + "\n", encoding="utf-8")
            self.assertTrue(compiler._aux_has_citation(aux_ws / "main.aux", aux_ws))
            (aux_ws / "chapters" / "ch01.aux").write_text(r"\relax" + "\n", encoding="utf-8")
            self.assertFalse(compiler._aux_has_citation(aux_ws / "main.aux", aux_ws))

            # 8. emit_typst emits <label> on Heading, Table, and native_latex_body Figure; live Typst cross-refs compile
            ref_src_doc = ir.Document(
                metadata=ir.DocMetadata(title="NatFig", docclass="book"),
                sections=[ir.SectionUnit(id="ch01", kind="chapter", number="1", title="N", rel_slug="ch01", blocks=[
                    ir.Figure(images=[], caption="Diag", label="fig:nat", native_latex_body=r"\begin{tikzpicture}\end{tikzpicture}"),
                ])],
                source_format="latex",
            )
            emitters.emit_document(ref_src_doc, pathlib.Path(td) / "typ_natfig_ws", to="typst")
            self.assertIn("<fig:nat>", (pathlib.Path(td) / "typ_natfig_ws" / "chapters" / "ch01.typ").read_text("utf-8"))

            ref_ws = pathlib.Path(td) / "typ_refs_ws"
            tiny_png_src = pathlib.Path(td) / "dot.png"
            tiny_png_src.write_bytes(
                b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
                b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
            )
            ref_doc = ir.Document(
                metadata=ir.DocMetadata(title="Ref Test", docclass="book"),
                sections=[ir.SectionUnit(id="ch01", kind="chapter", number="1", title="Refs", rel_slug="ch01", blocks=[
                    ir.Heading(level=2, title="Sub", label="sec:sub"),
                    ir.Box(kind="theorem", label="thm:c", blocks=[ir.Paragraph(inlines=[ir.Text("Main.")])]),
                    ir.Box(kind="remark", label="rem:a", blocks=[ir.Paragraph(inlines=[ir.Text("Note.")])]),
                    ir.MathDisplay(body="x = 1", dialect="typst", label="eq:foo"),
                    ir.Table(headers=["A"], rows=[["1"]], caption="T", label="tab:a"),
                    ir.Figure(images=["images/dot.png"], caption="Diag", label="fig:a"),
                    ir.Paragraph(inlines=[
                        ir.Text("See "), ir.Ref("sec:sub"), ir.Text(", "), ir.Ref("thm:c"),
                        ir.Text(", "), ir.Ref("rem:a"), ir.Text(", "), ir.Ref("eq:foo"),
                        ir.Text(", "), ir.Ref("tab:a"), ir.Text(", "), ir.Ref("fig:a"), ir.Text("."),
                    ]),
                ])],
                images={"dot.png": tiny_png_src},
                source_format="latex",
            )
            emitters.emit_document(ref_doc, ref_ws, to="typst")
            em_typ_ch = (ref_ws / "chapters" / "ch01.typ").read_text("utf-8")
            for want_lbl in ("<sec:sub>", "<thm:c>", "<rem:a>", "<eq:foo>", "<tab:a>", "<fig:a>"):
                self.assertIn(want_lbl, em_typ_ch)
            typ_bin = compiler.find_typst_bin()
            if typ_bin is not None:
                c_res = compiler.compile_workspace(ref_ws, engine="typst", strict_warnings=True, require_pdf_audit=False)
                self.assertEqual(c_res["status"], "OK", c_res)
            elif REQUIRE_COMPILERS:
                self.fail("Typst required under CUMMINGS_REQUIRE_COMPILERS=1.")

            # --- Inline List Lifting, Box Continuation Hygiene & Dense-IFF Regressions ---
            # 1. Anti-false-positive checks for detect_inline_list_segments
            for non_list in (
                "By (1) and (2), we conclude $x = y$.",
                "See (1). (2) follows directly from the definition.",
                "We check $x + N1 = 0$ and $y + N2 = 0$.",
            ):
                self.assertIsNone(lexers.detect_inline_list_segments(non_list, fmt="latex"), non_list)

            # 2. Synthetic 5-axiom collar box convert --to both, lint, and polish
            m48_src = pathlib.Path(td) / "syn_axioms"
            m48_src.mkdir()
            (m48_src / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "\\chapter{Local Structure}\n"
                "\\begin{theorem}[num=2.4]\n\n"
                "Let $(Z, \\rho)$ be a proximity space. $N1$. Every point $p \\in Z$ admits at least one collar around $p$. "
                "N2. Whenever $U$ is a collar around $p \\in Z$, the base point satisfies $p \\in U$. "
                "$N3$. Any superset $U' \\supset U$ of a collar $U$ around $p$ is itself a collar around $p$.\n\n"
                "N4. The intersection $U \\cap V$ of two collars $U, V$ around $p$ remains a collar around $p$. "
                "$N5$. Every collar $U$ around $p$ encloses an inner collar $W \\subset U$ around $p$ that serves as a collar around each point of $W$.\n"
                "\\end{theorem}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            m48_doc = parse_latex.parse_latex_project(m48_src / "main.tex")
            m48_out = pathlib.Path(td) / "m48_both"
            m48_em = emitters.emit_document(m48_doc, m48_out, input_root=m48_src, to="both")
            m48_tex = (m48_out / "tex" / "chapters" / "ch01.tex").read_text("utf-8")
            m48_typ = (m48_out / "typst" / "chapters" / "ch01.typ").read_text("utf-8")
            self.assertIn(r"\begin{description}", m48_tex)
            for mk in ("N1.", "N2.", "N3.", "N4.", "N5."):
                self.assertIn(rf"\item[{mk}]", m48_tex)
                self.assertIn(f"/ {mk}:", m48_typ)
            self.assertNotIn("\\begin{theorem}[num={2.4}]\n\n", m48_tex)
            self.assertGreaterEqual(m48_em["review_queue"]["word_retention"]["ratio"], 0.99)
            if typ_bin is not None:
                m48_typ_c = compiler.compile_workspace(m48_out / "typst", engine="typst", strict_warnings=True, require_pdf_audit=False)
                self.assertEqual(m48_typ_c["status"], "OK", m48_typ_c)

            # Dirty workspace lint + polish auto-repair for collapsed inline axioms + continuation blank
            dirty_ws = pathlib.Path(td) / "dirty_syn_axioms"
            dirty_ws.mkdir()
            shutil.copy2(m48_src / "main.tex", dirty_ws / "main.tex")
            dirty_text = (dirty_ws / "main.tex").read_text("utf-8").replace(
                "\\end{document}",
                "\\begin{theorem}[num=2.2]\n\nLet $g : Z \\to W$. We have\n\\[\ng(U) \\subset V,\n\\]\n\nor equivalently,\n\\[\nU \\subset g^{-1}(V).\n\\]\n\\end{theorem}\n\\end{document}",
            )
            (dirty_ws / "main.tex").write_text(dirty_text, encoding="utf-8")
            dirty_lint = quality.lint_workspace(dirty_ws, strict_warnings=True)
            warn_codes = {w["code"] for w in dirty_lint["lint"]["warnings"]}
            self.assertTrue({"blank_line_after_box_open", "blank_line_before_continuation", "collapsed_inline_list"} <= warn_codes, warn_codes)
            pol_res = quality.polish_workspace(dirty_ws, apply=True)
            self.assertFalse(pol_res["aborted_by_retention_guard"])
            self.assertGreaterEqual(pol_res["stats"].get("blank_box_open_stripped", 0), 1)
            self.assertGreaterEqual(pol_res["stats"].get("continuation_blanks_stripped", 0), 1)
            self.assertGreaterEqual(pol_res["stats"].get("inline_lists_lifted", 0), 1)
            self.assertGreaterEqual(pol_res["review_queue"]["word_retention"]["ratio"], 0.99)
            self.assertIn(r"\begin{description}", (dirty_ws / "main.tex").read_text("utf-8"))
            clean_lint = quality.lint_workspace(dirty_ws, strict_warnings=True)
            self.assertEqual(clean_lint["lint"]["errors"], [])
            self.assertEqual(clean_lint["lint"]["warnings"], [])

            # Typst linter warns on collapsed inline list inside #theorem
            typ_il_warn_ws = pathlib.Path(td) / "typ_il_warn"
            typ_il_warn_ws.mkdir()
            (typ_il_warn_ws / "main.typ").write_text(
                "#theorem[Let $(X, d)$ be a metric space. N1. First axiom holds. N2. Second axiom holds too.]\n",
                encoding="utf-8",
            )
            tw_errs, tw_warns = quality.lint_typst_workspace(typ_il_warn_ws)
            self.assertEqual(tw_errs, [])
            self.assertTrue(any(w["code"] == "collapsed_inline_list" for w in tw_warns), tw_warns)

            # Markdown & HTML boxes lift inline lists cleanly too
            md_il_fp = pathlib.Path(td) / "il_box.md"
            md_il_fp.write_text(
                "**Theorem 1.1.** Let $X$ be a set. **A1.** First property holds here. **A2.** Second property holds here.\n",
                encoding="utf-8",
            )
            md_il_doc = parse_markup.parse_markdown_project(md_il_fp)
            self.assertTrue(any(isinstance(b, ir.ListBlock) and b.kind == "description" for b in md_il_doc.sections[0].blocks[0].blocks))

            # 3. Synthetic dense iff review flagging + continuation zero-blank + skip when structured/short
            iff_src = pathlib.Path(td) / "syn_iff"
            iff_src.mkdir()
            (iff_src / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "\\chapter{Local Structure}\n"
                "\\begin{theorem}[num=2.2]\n"
                "Let $g : (Z, \\rho) \\to (W, \\sigma)$. The map $g$ is locally bounded at a point $p \\in Z$ if and only if for each collar $V$ around $g(p)$ "
                "one can pick a collar $U$ around $p$, satisfying\n"
                "\\[\n  g(U) \\subset V,\n\\]\n\n"
                "or equivalently,\n\n"
                "\\[\n  U \\subset g^{-1}(V).\n\\]\n"
                "\\end{theorem}\n\n"
                "\\begin{theorem}[num=2.3]\n"
                "Let $g : (Z, \\rho) \\to (W, \\sigma)$. The map $g$ is locally bounded at a point $p \\in Z$ if and only if for every collar $V$ around $g(p)$, the preimage $g^{-1}(V)$ is a collar around $p$.\n"
                "\\end{theorem}\n\n"
                "\\begin{theorem}[num=2.5]\n"
                "Let $g : (Z, \\rho) \\to (W, \\sigma)$ and fix $p \\in Z$. The following assertions are equivalent:\n"
                "\\begin{enumerate}[label={(\\arabic*)}]\n"
                "  \\item $g$ is locally bounded at $p$.\n"
                "  \\item For every collar $V$ around $g(p)$, $g^{-1}(V)$ is a collar around $p$.\n"
                "\\end{enumerate}\n"
                "So $(1) \\iff (2)$.\n"
                "\\end{theorem}\n\n"
                "\\begin{definition}[num=2.1]\n"
                "A subset $U$ is open if and only if each point is interior.\n"
                "\\end{definition}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            iff_doc = parse_latex.parse_latex_project(iff_src / "main.tex")
            iff_out = pathlib.Path(td) / "iff_out"
            iff_em = emitters.emit_document(iff_doc, iff_out, input_root=iff_src, to="tex")
            iff_tex = (iff_out / "chapters" / "ch01.tex").read_text("utf-8")
            self.assertNotIn("\\]\n\nor equivalently,", iff_tex)
            self.assertNotIn("or equivalently,\n\n\\[", iff_tex)
            rq = iff_em["review_queue"]
            self.assertEqual(rq["status"], "OK")
            dense_items = [it for it in rq["items"] if it["signature"] == "pedagogical_structure:dense_iff_statement"]
            self.assertEqual(len(dense_items), 1)
            self.assertEqual(dense_items[0]["severity"], "info")
            self.assertEqual(dense_items[0]["count"], 2)  # Theorem 2.2 and Theorem 2.3 only!
            self.assertIsNone(lexers.detect_dense_iff_box("definition", "A set $U$ is open if and only if each point is interior.", fmt="latex"))
            self.assertIsNone(lexers.detect_dense_iff_box("theorem", r"TFAE: (1) A and (2) B, so $(1) \iff (2)$.", fmt="latex"))

            # --- Empirical Readability, Orphan Proof, & Connective Layout Regressions ---
            # 1. Anti-false-positive checks for Knuth Rule #1 & mixed axiom detectors
            self.assertEqual(lexers.detect_adjacent_formulas("Let $a$, $b$, and $c$ be reals with $x \\in (a, b)$ and $\\{\\delta_1, \\delta_2\\}$.", fmt="latex"), [])
            self.assertEqual(lexers.detect_adjacent_formulas(r"For all $x, y \in X$, $d(x, y) \ge 0$.", fmt="latex"), [])
            self.assertEqual(lexers.detect_mixed_axiom_refs(r"Let $N_1$ and $N_2$ satisfy $i = 1, 2$."), {})

            # 2. Synthetic multi-part proof lint + polish + review queue
            m48_prf_ws = pathlib.Path(td) / "syn_prf_ws"
            m48_prf_ws.mkdir()
            (m48_prf_ws / "main.tex").write_text(
                "\\documentclass{book}\\begin{document}\n"
                "\\begin{theorem}[num=2.4]\n"
                "\\begin{description}\n  \\item[N1.] First.\n  \\item[N2.] Second.\n\\end{description}\n"
                "\\end{theorem}\n\n"
                "\\begin{cummingsproof}\n\n"
                "For $p \\in Z, Z$ is itself a collar around $p$, giving $N1$. N2 holds directly and N3 follows from the definition. "
                "To prove $N4$, take collars $U$ and $V$ around $p$. Then $U$ and $V$ contain open disks $D$ $(p; r_1)$ and "
                "$D\\ (p; r_2)$ respectively, so $U \\cap V$ encloses the disk $D(p; r)$, where $r = \\min\\{r_1, r_2\\}$. "
                "To prove $N5$, take any collar $U$ around $p$. Then $U$ contains $D(p; r)$ and by Lemma 2.1, the inner disk $W$ is open.\n"
                "\\end{cummingsproof}\n\n"
                "\\begin{definition}[num=2.5]\n"
                "Fix a point $p$ in a proximity space $Z$. A family $\\mathcal{C}_p$ of collars around $p$ is called a generating family at $p$ if every collar $U$ around $p$ contains some member $D$ of $\\mathcal{C}_p$.\n"
                "\\end{definition}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            prf_lint = quality.lint_workspace(m48_prf_ws, strict_warnings=True)
            pw_codes = {w["code"] for w in prf_lint["lint"]["warnings"]}
            self.assertTrue({"blank_line_after_proof_open", "ocr_split_math_call", "inconsistent_axiom_marker_style"} <= pw_codes, pw_codes)
            prf_pol = quality.polish_workspace(m48_prf_ws, apply=True)
            self.assertFalse(prf_pol["aborted_by_retention_guard"])
            self.assertGreaterEqual(prf_pol["review_queue"]["word_retention"]["ratio"], 0.99)
            self.assertGreaterEqual(prf_pol["stats"].get("blank_proof_open_stripped", 0), 1)
            self.assertGreaterEqual(prf_pol["stats"].get("ocr_split_math_merged", 0), 2)
            self.assertGreaterEqual(prf_pol["stats"].get("axiom_refs_normalized", 0), 3)
            pol_tex = (m48_prf_ws / "main.tex").read_text("utf-8")
            self.assertIn(r"$D(p; r_1)$", pol_tex)
            self.assertIn(r"$D(p; r_2)$", pol_tex)
            self.assertNotIn("$N1$", pol_tex)
            self.assertNotIn("\\begin{cummingsproof}\n\n", pol_tex)
            post_lint = quality.lint_workspace(m48_prf_ws, strict_warnings=True)
            self.assertEqual(post_lint["lint"]["errors"], [])
            self.assertEqual(post_lint["lint"]["warnings"], [])

            rq_sigs = {it["signature"]: it for it in prf_pol["review_queue"]["items"]}
            self.assertIn("pedagogical_structure:unhighlighted_definiendum", rq_sigs)
            self.assertIn("pedagogical_structure:unstructured_multipart_proof", rq_sigs)
            self.assertIn("pedagogical_structure:adjacent_formulas", rq_sigs)
            self.assertEqual(rq_sigs["pedagogical_structure:unhighlighted_definiendum"]["severity"], "info")

            # Highlighted definiendum no longer triggers unhighlighted_definiendum
            self.assertIsNone(lexers.detect_unhighlighted_definiendum(
                "definition",
                r"A family $\mathcal{C}_p$ is called a \emph{generating family at $p$} if ...",
                fmt="latex",
            ))

            # 3. \cummingsconnective{if} round-trips cleanly across LaTeX <-> Typst
            conn_src = pathlib.Path(td) / "conn_def.tex"
            conn_src.write_text(
                "\\documentclass{book}\\begin{document}\n"
                "\\begin{definition}[num=2.5]\n"
                "Fix a point $p$ in a proximity space $Z$. A family $\\mathcal{C}_p$ of collars around $p$ is called a \\emph{generating family}\n"
                "\\cummingsconnective{if}\n"
                "every collar $U$ around $p$ contains some member $D$ of $\\mathcal{C}_p$.\n"
                "\\end{definition}\n\\end{document}\n",
                encoding="utf-8",
            )
            conn_doc = parse_latex.parse_latex_project(conn_src)
            conn_out = pathlib.Path(td) / "conn_both"
            emitters.emit_document(conn_doc, conn_out, to="both")
            conn_tex_out = (conn_out / "tex" / "chapters" / "ch01.tex").read_text("utf-8")
            conn_typ_out = (conn_out / "typst" / "chapters" / "ch01.typ").read_text("utf-8")
            self.assertIn(r"\cummingsconnective{if}", conn_tex_out)
            self.assertNotIn("\\cummingsconnective{if}\n\n", conn_tex_out)
            self.assertIn("#cummings_connective[if]", conn_typ_out)
            conn_typ_rt = parse_markup.parse_typst_project(conn_out / "typst" / "main.typ")
            self.assertTrue(any(isinstance(b, ir.Connective) and b.text == "if" for b in conn_typ_rt.sections[0].blocks[0].blocks))
            if typ_bin is not None:
                c_conn = compiler.compile_workspace(conn_out / "typst", engine="typst", strict_warnings=True, require_pdf_audit=False)
                self.assertEqual(c_conn["status"], "OK", c_conn)

            # --- 3-Round Exhaustive Catalog, Synthetic Multi-Chapter Book, flat \left/\right & Typst Catalog ---
            # 1. Flat \left(...\right) fix preserves tall operators like \frac
            tall_src = r"Compute $f\left(\frac{a}{b}\right)$ and $q\left(p, p_k\right) < \varepsilon$."
            tall_clean, lr_stats = lexers.preclean_latex(tall_src, unicode_ok=False)
            self.assertIn(r"f\left(\frac{a}{b}\right)", tall_clean)
            self.assertIn(r"q(p, p_k) < \varepsilon", tall_clean)
            self.assertEqual(lr_stats.get("flat_left_right_fixed", 0), 1)

            # 2. Synthetic multi-chapter textbook with >3 iff statements, multipart proof, prose definiendum, + splittable def
            cat_ws = pathlib.Path(td) / "cat_book_ws"
            (cat_ws / "chapters").mkdir(parents=True)
            (cat_ws / "main.tex").write_text(
                "\\documentclass{book}\n\\begin{document}\n"
                "\\include{chapters/ch04}\n"
                "\\include{chapters/ch05}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            (cat_ws / "chapters" / "ch04.tex").write_text(
                "\\chapter{Local Structure}\n"
                "\\begin{theorem}[num=4.1]\n"
                "Let $g : Z \\to W$. For each $p \\in Z$, $g$ is tail-preserving at $p$ if and only if $g$ maps every convergent sequence at $p$ to a convergent sequence at $g(p)$.\n"
                "\\end{theorem}\n\n"
                "\\begin{theorem}[num=4.2]\n"
                "Let $(Z, \\rho)$ be a proximity space. For each $E \\subset Z$, $E$ is tail-closed if and only if whenever a sequence in $E$ approaches $p \\in Z$ we have $p \\in E$.\n"
                "\\end{theorem}\n\n"
                "\\begin{definition}[num=4.9]\n"
                "Fix a point $p$ in a proximity space $Z$. A family $\\mathcal{C}_p$ of collars around $p$ is called a generating family at $p$ if every collar $U$ around $p$ contains some member $D$ of $\\mathcal{C}_p$.\n"
                "\\end{definition}\n",
                encoding="utf-8",
            )
            (cat_ws / "chapters" / "ch05.tex").write_text(
                "\\chapter{Tail Convergence}\n"
                "\\begin{corollary}[num=5.3]\n"
                "\\label{cor:5.3}\n\n"
                "Let $(Z, \\rho)$ be a proximity space and let $p_1, p_2, \\dots$ be a sequence in $Z$. "
                "Then $\\lim_k p_k = p$ for a point $p \\in Z$ if and only if for every collar $V$ around $p$ "
                "there exists an index $K$ such that $p_k \\in V$ whenever $k > K$.\n"
                "\\end{corollary}\n\n"
                "\\begin{cummingsproof}\n"
                "Take any collar $V$ around $p$. For some $\\varepsilon > 0, p \\in D(p; \\varepsilon) \\subset V$. "
                "Hence when $\\lim_k p_k = p$ one finds an index $K$ so that whenever $k > K, q\\left(p, p_k\\right) < \\varepsilon$ "
                "and thus $p_k \\in V$. Conversely, given $\\varepsilon > 0, D(p; \\varepsilon)$ forms a collar around $p$. "
                "If there is an index $K$ such that for $k > K, p_k \\in D(p; \\varepsilon)$, then $q\\left(p, p_k\\right) < \\varepsilon$ and $\\lim_k p_k = p$.\n"
                "\\end{cummingsproof}\n\n"
                "Given an infinite collection $S$ whose elements satisfy a predicate except on a finite subset of $S$, "
                "the predicate is said to be true for cofinally many indices of $S$. Hence $\\lim_k p_k = p$ whenever every collar $V$ around $p$ captures all tail terms $p_k$.\n\n"
                "\\begin{proposition}[num=5.4]\n"
                "Let $(Z, \\rho)$ be a proximity space and let $E \\subset Z$. Then $E$ is tail-compact if and only if every filtered net in $E$ admits a cluster point inside $E$.\n"
                "\\end{proposition}\n\n"
                "\\begin{lemma}[num=5.5]\n"
                "Let $g : Z \\to W$ be continuous on a path-connected space $Z$. Then $g(Z)$ is discrete if and only if for each $p \\in Z$ there is a collar where $g$ stays constant.\n"
                "\\end{lemma}\n\n"
                "\\begin{lemma}[num=5.6]\n"
                "$E$ is void iff $E = \\emptyset$.\n"
                "\\end{lemma}\n",
                encoding="utf-8",
            )
            pol_cat = quality.polish_workspace(cat_ws, apply=True)
            self.assertGreaterEqual(pol_cat["stats"].get("blank_box_open_stripped", 0), 1)
            self.assertGreaterEqual(pol_cat["stats"].get("flat_left_right_fixed", 0), 2)
            ch05_pol = (cat_ws / "chapters" / "ch05.tex").read_text("utf-8")
            self.assertIn("\\begin{corollary}[num=5.3]\n\\label{cor:5.3}\nLet $(Z, \\rho)$", ch05_pol)
            self.assertNotIn(r"\left(p, p_k\right)", ch05_pol)

            cat_doc = json.loads((cat_ws / "db" / "pedagogical_catalog.json").read_text("utf-8"))
            rq_cat = pol_cat["review_queue"]
            self.assertTrue(any(it.get("samples_truncated") is True for it in rq_cat["items"]))
            self.assertEqual(rq_cat.get("pedagogical_catalog"), "db/pedagogical_catalog.json")

            all_items = cat_doc["items"]
            codes_cnt = cat_doc["by_code"]
            # All 6 iff boxes captured (5 dense_iff_statement + 1 short iff_candidate -> zero 3-sample truncation!)
            self.assertEqual(codes_cnt.get("dense_iff_statement", 0), 5, codes_cnt)
            self.assertEqual(codes_cnt.get("iff_candidate", 0), 1, codes_cnt)
            self.assertGreaterEqual(codes_cnt.get("unstructured_multipart_proof", 0), 1, codes_cnt)
            self.assertGreaterEqual(codes_cnt.get("adjacent_formulas", 0), 4, codes_cnt)
            self.assertGreaterEqual(codes_cnt.get("unhighlighted_prose_definiendum", 0), 1, codes_cnt)
            self.assertGreaterEqual(codes_cnt.get("splittable_definition_condition", 0), 1, codes_cnt)
            self.assertGreaterEqual(codes_cnt.get("unhighlighted_definiendum", 0), 1, codes_cnt)

            # Fail closed on --merge-proposals when any P#### is unreviewed (rc = 2)
            prop_dir = cat_ws / "db" / "proposals"
            prop_dir.mkdir(parents=True)
            partial_id = all_items[0]["id"]
            (prop_dir / "chapters_ch04_tex.json").write_text(json.dumps({
                "file": "chapters/ch04.tex",
                "proposals": [{"id": partial_id, "decision": "skip", "rationale": "Partial test shard."}],
            }), encoding="utf-8")
            m_partial = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "catalog", "--workspace", str(cat_ws), "--merge-proposals"],
                capture_output=True, text=True,
            )
            self.assertEqual(m_partial.returncode, 2, m_partial.stdout + m_partial.stderr)

            # Write complete per-file shards marking ch05 Corollary 5.3 + Proof + prose + ch04 Def 4.9 as "apply"
            apply_ids: set[str] = set()
            by_file_props: dict[str, list[dict[str, str]]] = {}
            for it in all_items:
                f_rel = it["file"]
                should_apply = (
                    f_rel == "chapters/ch05.tex"
                    and (
                        (it["code"] == "dense_iff_statement" and "5.3" in it.get("context_before", ""))
                        or it["code"] in ("unstructured_multipart_proof", "adjacent_formulas", "unhighlighted_prose_definiendum")
                    )
                ) or (f_rel == "chapters/ch04.tex" and it["code"] in ("splittable_definition_condition", "unhighlighted_definiendum"))
                dec = "apply" if should_apply else "skip"
                if dec == "apply":
                    apply_ids.add(it["id"])
                by_file_props.setdefault(f_rel, []).append({
                    "id": it["id"],
                    "decision": dec,
                    "rationale": "Verified in automated catalog regression.",
                })
            slug_map = {fr["file"]: fr["slug"] for fr in cat_doc["files"]}
            for f_rel, plist in by_file_props.items():
                (prop_dir / f"{slug_map[f_rel]}.json").write_text(json.dumps({"file": f_rel, "proposals": plist}), encoding="utf-8")

            m_full = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "catalog", "--workspace", str(cat_ws), "--merge-proposals"],
                capture_output=True, text=True,
            )
            self.assertEqual(m_full.returncode, 0, m_full.stdout + m_full.stderr)

            # --verify fails closed BEFORE applying fixes (rc = 2)
            v_before = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "catalog", "--workspace", str(cat_ws), "--verify"],
                capture_output=True, text=True,
            )
            self.assertEqual(v_before.returncode, 2, v_before.stdout + v_before.stderr)

            # Apply approved items cleanly (inducing line shifts too!) and re-verify (rc = 0)
            (cat_ws / "chapters" / "ch04.tex").write_text(
                "\\chapter{Local Structure}\n"
                "% Comment shifting line numbers cleanly.\n"
                "\\begin{theorem}[num=4.1]\n"
                "Let $g : Z \\to W$. For each $p \\in Z$, $g$ is tail-preserving at $p$ if and only if $g$ maps every convergent sequence at $p$ to a convergent sequence at $g(p)$.\n"
                "\\end{theorem}\n\n"
                "\\begin{theorem}[num=4.2]\n"
                "Let $(Z, \\rho)$ be a proximity space. For each $E \\subset Z$, $E$ is tail-closed if and only if whenever a sequence in $E$ approaches $p \\in Z$ we have $p \\in E$.\n"
                "\\end{theorem}\n\n"
                "\\begin{definition}[num=4.9]\n"
                "Fix a point $p$ in a proximity space $Z$.\n\n"
                "A family $\\mathcal{C}_p$ of collars around $p$ is called a \\emph{generating family at $p$}\n"
                "\\cummingsconnective{if}\n"
                "every collar $U$ around $p$ contains some member $D$ of $\\mathcal{C}_p$.\n"
                "\\end{definition}\n",
                encoding="utf-8",
            )
            (cat_ws / "chapters" / "ch05.tex").write_text(
                "\\chapter{Tail Convergence}\n"
                "\\begin{corollary}[num=5.3]\n"
                "\\label{cor:5.3}\n"
                "Let $(Z, \\rho)$ be a proximity space and let $p_1, p_2, \\dots$ be a sequence in $Z$. Fix $p \\in Z$. The following assertions are equivalent:\n"
                "\\begin{enumerate}[label={(\\arabic*)}]\n"
                "  \\item $\\lim_k p_k = p$.\n"
                "  \\item For every collar $V$ around $p$ there exists an index $K$ such that $p_k \\in V$ whenever $k > K$.\n"
                "\\end{enumerate}\n"
                "So $(1) \\iff (2)$.\n"
                "\\end{corollary}\n\n"
                "\\begin{cummingsproof}\n"
                "Take any collar $V$ around $p$. Then for some $\\varepsilon > 0$, we have $p \\in D(p; \\varepsilon) \\subset V$.\n"
                "\\proofstep{$(1) \\Rightarrow (2)$.}\n"
                "When $\\lim_k p_k = p$, one finds an index $K$ so that whenever $k > K$, we have $q(p, p_k) < \\varepsilon$ and thus $p_k \\in V$.\n"
                "\\proofstep{$(2) \\Rightarrow (1)$.}\n"
                "Conversely, given $\\varepsilon > 0$, the disk $D(p; \\varepsilon)$ forms a collar around $p$. "
                "If there is an index $K$ such that for $k > K$ we have $p_k \\in D(p; \\varepsilon)$, then $q(p, p_k) < \\varepsilon$ and $\\lim_k p_k = p$.\n"
                "\\end{cummingsproof}\n\n"
                "Given an infinite collection $S$ whose elements satisfy a predicate except on a finite subset of $S$, "
                "the predicate is said to be true \\emph{for cofinally many indices of $S$}. Hence $\\lim_k p_k = p$ whenever every collar $V$ around $p$ captures all tail terms $p_k$.\n\n"
                "\\begin{proposition}[num=5.4]\n"
                "Let $(Z, \\rho)$ be a proximity space and let $E \\subset Z$. Then $E$ is tail-compact if and only if every filtered net in $E$ admits a cluster point inside $E$.\n"
                "\\end{proposition}\n\n"
                "\\begin{lemma}[num=5.5]\n"
                "Let $g : Z \\to W$ be continuous on a path-connected space $Z$. Then $g(Z)$ is discrete if and only if for each $p \\in Z$ there is a collar where $g$ stays constant.\n"
                "\\end{lemma}\n\n"
                "\\begin{lemma}[num=5.6]\n"
                "$E$ is void iff $E = \\emptyset$.\n"
                "\\end{lemma}\n",
                encoding="utf-8",
            )
            v_after = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "catalog", "--workspace", str(cat_ws), "--verify"],
                capture_output=True, text=True,
            )
            self.assertEqual(v_after.returncode, 0, v_after.stdout + v_after.stderr)
            v_after_json = json.loads(v_after.stdout)
            self.assertEqual(v_after_json["summary"]["unresolved_apply_count"], 0)
            self.assertEqual(v_after_json["summary"]["skip_count"], 5)

            # 2b. --semantic-only scopes catalog items to semantic pedagogical codes & --verify preserves semantic_only
            sem_cat = subprocess.run(
                [sys.executable, "-B", str(CLI_SCRIPT), "catalog", "--workspace", str(cat_ws), "--semantic-only"],
                capture_output=True, text=True,
            )
            self.assertEqual(sem_cat.returncode, 0, sem_cat.stdout + sem_cat.stderr)
            sem_payload = json.loads(sem_cat.stdout)
            self.assertTrue(sem_payload["summary"]["semantic_only"])
            self.assertTrue(set(sem_payload["summary"]["by_code"].keys()) <= quality.SEMANTIC_CATALOG_CODES)

            # 2c. Hardened v5.2+ checks: custom adapter box/proof discovery, unicode/hyperxmp, mojibake regex, umlaut/imprint lint
            sty_txt = (REPO_ROOT / "core" / "cummings_notes" / "_assets" / "styles" / "cummings-style.sty").read_text("utf-8")
            self.assertIn("unicode=true", sty_txt)
            self.assertIn("hyperxmp.sty", sty_txt)
            self.assertIsNotNone(quality._BOOKMARK_MOJIBAKE_RE.search("Chapter 1 \u00e2\u0080\u0094 Intro"))
            self.assertIsNotNone(quality._BOOKMARK_MOJIBAKE_RE.search("Section \\textparen"))
            self.assertIsNone(quality._BOOKMARK_MOJIBAKE_RE.search("Chapter 1 — Intro"))

            adapter_ws = pathlib.Path(td) / "adapter_env_ws"
            adapter_ws.mkdir()
            (adapter_ws / "custom-adapter.sty").write_text(
                "\\NewDocumentEnvironment{customthm}{O{Theorem}}{\\begin{tcolorbox}[cummings/floatingtab,title={Theorem.}]}{\\end{tcolorbox}}\n"
                "\\NewDocumentEnvironment{customprf}{O{Proof.}}{\\cummingsProofHeadFont #1}{}\n",
                encoding="utf-8",
            )
            (adapter_ws / "main.tex").write_text(
                "\\documentclass{book}\n\\usepackage{custom-adapter}\n\\begin{document}\n"
                "\\begin{customthm}\n"
                "Let $g : Z \\to W$ be locally bounded at $p \\in Z$ if and only if for every collar $V$ around $g(p)$, $g^{-1}(V)$ is a collar around $p$.\\textsuperscript{1}\n"
                "\\end{customthm}\n"
                "\\begin{customprf}\n"
                "By G\\\"odel's lemma (Springer, Berlin/Heidelberg/New York), we call this the \"effective radius $r_0$\" of the collar.\n"
                "\\end{customprf}\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{x} Author, $L^2$ Spaces and Groups/Rings, 2020.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            ad_lint = quality.lint_workspace(adapter_ws, strict_warnings=True)
            self.assertEqual(ad_lint["lint"]["errors"], [], ad_lint)
            ad_warn_codes = {w["code"] for w in ad_lint["lint"]["warnings"]}
            self.assertNotIn("odd_straight_quotes_in_para", ad_warn_codes)
            self.assertNotIn("slash_in_word", ad_warn_codes)
            self.assertNotIn("box_premature_close", ad_warn_codes)
            ad_cat = quality.scan_pedagogical_catalog(adapter_ws, write_db=False, semantic_only=True)
            self.assertGreaterEqual(ad_cat["summary"]["by_code"].get("dense_iff_statement", 0), 1, ad_cat["summary"])

            # 3. Typst workspace pedagogical catalog works natively
            typ_cat_ws = pathlib.Path(td) / "typ_cat_ws"
            (typ_cat_ws / "chapters").mkdir(parents=True)
            (typ_cat_ws / "main.typ").write_text('#include "chapters/ch01.typ"\n', encoding="utf-8")
            (typ_cat_ws / "chapters" / "ch01.typ").write_text(
                '#theorem(num: "5.3")[\n'
                '  Let $(X, d)$ be a metric space and $a in X$. Then $lim_n a_n = a$ if and only if for each neighborhood $V$ of $a$, $a_n in V$ eventually.\n'
                ']\n\n'
                '#cummings_proof[\n'
                '  Let $V$ be a neighborhood of $a$. Suppose $lim_n a_n = a$ and choose an open ball inside $V$ so all tail terms lie in $V$. '
                'Conversely, picking balls of radius $epsilon > 0$ gives $d(a, a_n) < epsilon$ for all sufficiently large $n$.\n'
                ']\n\n'
                '#definition(num: "4.9")[\n'
                '  Let $a$ be a point in a metric space $X$. A collection $B_a$ of neighborhoods of $a$ is called a basis for $a$ if every neighborhood $N$ of $a$ contains some element of $B_a$.\n'
                ']\n',
                encoding="utf-8",
            )
            tc_res = quality.scan_pedagogical_catalog(typ_cat_ws, write_db=True)
            tc_codes = tc_res["summary"]["by_code"]
            self.assertGreaterEqual(tc_codes.get("dense_iff_statement", 0), 1, tc_codes)
            self.assertGreaterEqual(tc_codes.get("unstructured_multipart_proof", 0), 1, tc_codes)
            self.assertGreaterEqual(tc_codes.get("splittable_definition_condition", 0), 1, tc_codes)
            self.assertGreaterEqual(tc_codes.get("unhighlighted_definiendum", 0), 1, tc_codes)

    # =========================================================================
    # AXIS 5 & 6: Live Visual Pixel Check + Cross-OS / Pipe / TeX Live Argv
    # =========================================================================
    def test_axis5_axis6_visual_and_cross_os(self) -> None:
        fitz = None
        try:
            try:
                import pymupdf as fitz  # type: ignore
            except ImportError:
                import fitz  # type: ignore
        except ImportError:
            if REQUIRE_COMPILERS:
                self.fail("PyMuPDF required under CUMMINGS_REQUIRE_COMPILERS=1.")

        for png in (
            REPO_ROOT / "examples" / "01-analysis-notes-latex" / "previews" / "title_page.png",
            REPO_ROOT / "examples" / "01-analysis-notes-latex" / "previews" / "boxes_playful.png",
            REPO_ROOT / "examples" / "01-analysis-notes-latex" / "previews" / "boxes_grayscale.png",
        ):
            dims = io_safe.read_image_size(png)
            self.assertIsNotNone(dims, str(png))
            assert dims is not None
            self.assertGreater(dims[0], 600)
            self.assertGreater(dims[1], 800)
            if fitz is not None:
                # Confirm image has real rendered contrast (not blank white)
                with fitz.open(png) as doc:
                    pix = doc[0].get_pixmap(alpha=False)
                    self.assertGreater(len(set(pix.samples)), 1)

        # Axis 6: TeX Live non-MiKTeX argv omits --disable-installer
        argv_tl = compiler.build_tex_compile_argv("/usr/bin/pdflatex", "main.tex", miktex=False)
        self.assertIn("-no-shell-escape", argv_tl)
        self.assertNotIn("--disable-installer", argv_tl)
        argv_mk = compiler.build_tex_compile_argv("pdflatex.exe", "main.tex", miktex=True)
        self.assertIn("--disable-installer", argv_mk)

        # BrokenPipeError swallowed cleanly
        broken_stream = mock.MagicMock()
        broken_stream.write.side_effect = BrokenPipeError()
        with mock.patch("sys.stdout", broken_stream):
            io_safe.safe_print("test")

    # =========================================================================
    # AXIS 7: Resource, Bundle, Latency & Cost Profiling (17,000-line Book)
    # =========================================================================
    def test_axis7_17000_line_latency_and_footprint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            book_dir = td_p / "big_book"
            (book_dir / "chapters").mkdir(parents=True)
            (book_dir / "main.tex").write_text(
                "\\documentclass[11pt]{book}\\title{Scale Benchmark}\\author{Tester}\\begin{document}\n"
                + "\n".join(f"\\include{{chapters/ch{i:02d}}}" for i in range(1, 6))
                + "\n\\end{document}\n",
                encoding="utf-8",
            )
            block = (
                "\\begin{theorem}[Scale]\nLet $(X, d)$ be a metric space and $x \\in X$.\n\\end{theorem}\n\n"
                "\\begin{cummingsproof}\nConsider a neighborhood $B(x; r)$ and converge directly.\n\\end{cummingsproof}\n\n"
            )
            for i in range(1, 6):
                # 5 chapters x ~3,450 lines = ~17,250 lines
                (book_dir / "chapters" / f"ch{i:02d}.tex").write_text(
                    f"\\chapter{{Scale Chapter {i}}}\n" + block * 490,
                    encoding="utf-8",
                )

            out_ws = td_p / "out_big"
            t0 = time.perf_counter()
            doc = parse_latex.parse_latex_project(book_dir / "main.tex")
            emitters.emit_document(doc, out_ws, input_root=book_dir, to="tex")
            dt_conv = time.perf_counter() - t0
            t1 = time.perf_counter()
            quality.polish_workspace(out_ws, apply=False)
            dt_pol = time.perf_counter() - t1

            tracemalloc.start()
            doc_mem = parse_latex.parse_latex_project(book_dir / "main.tex")
            _, peak_bytes = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            self.assertLess(dt_conv + dt_pol, 15.0, f"Exceeded 15s ceiling: conv={dt_conv:.2f}s pol={dt_pol:.2f}s")
            self.assertLess(peak_bytes, 160 * 1024 * 1024, f"High peak trace RAM: {peak_bytes}")
            self.assertGreater(len(doc_mem.sections[0].blocks), 500)


if __name__ == "__main__":
    unittest.main()

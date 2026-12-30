# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Toolchain probing, hermetic LaTeX/Typst compilation, smoke checks, & PNG rendering."""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import tempfile
from typing import Any

from . import io_safe, ir, lexers, quality

_TEX_PACKAGES_TO_PROBE = (
    "tcolorbox", "pgf", "fancyhdr", "titlesec", "tocloft", "enumitem",
    "etoolbox", "kvoptions", "geometry", "lmodern", "microtype",
    "hyperref", "bookmark", "adjustbox", "booktabs", "multicol",
    "tabularx", "ragged2e", "xparse", "amsmath", "amssymb", "mathtools",
    "makeidx", "biblatex", "csquotes", "marvosym", "wasysym", "cleveref",
)

_MIKTEX_CACHE: dict[str, bool] = {}
_TYPST_VER_CACHE: dict[str, tuple[int, ...] | None] = {}
_RERUN_RE = re.compile(
    r"(?:Rerun to get (?:cross-references|outline|the references|citations)|Please \(re\)run Biber|Label\(s\) may have changed|Table widths have changed)",
    re.IGNORECASE,
)


def find_typst_bin() -> pathlib.Path | None:
    """Locate `typst` binary on PATH or user-space local install."""
    found = shutil.which("typst")
    if found:
        return pathlib.Path(found)
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA", "")
        if local_app:
            cand = pathlib.Path(local_app) / "Programs" / "typst" / "typst.exe"
            if cand.is_file():
                return cand
    else:
        cand = pathlib.Path.home() / ".local" / "bin" / "typst"
        if cand.is_file():
            return cand
    return None


def get_typst_version(typst_bin: pathlib.Path | None = None) -> tuple[str | None, bool]:
    """Return `(version_str, is_ge_0_12_0)` cached per binary path."""
    bp = typst_bin or find_typst_bin()
    if bp is None or not bp.is_file():
        return None, False
    key = str(bp)
    if key in _TYPST_VER_CACHE:
        ver_t = _TYPST_VER_CACHE[key]
        if ver_t is None:
            return None, False
        return ".".join(str(x) for x in ver_t), ver_t >= (0, 12, 0)
    try:
        proc = subprocess.run([key, "--version"], capture_output=True, text=True, timeout=15)
        out = (proc.stdout or "") + " " + (proc.stderr or "")
        m = re.search(r"\b(\d+)\.(\d+)\.(\d+)\b", out)
        if m:
            ver_t = tuple(int(g) for g in m.groups())
            _TYPST_VER_CACHE[key] = ver_t
            return ".".join(str(x) for x in ver_t), ver_t >= (0, 12, 0)
    except Exception:
        pass
    _TYPST_VER_CACHE[key] = None
    return None, False


def is_miktex_engine(engine_bin: str) -> bool:
    """Detect MiKTeX once via `--version` banner and cache per binary path."""
    if engine_bin in _MIKTEX_CACHE:
        return _MIKTEX_CACHE[engine_bin]
    is_mk = False
    try:
        proc = subprocess.run([engine_bin, "--version"], capture_output=True, text=True, timeout=15)
        banner = ((proc.stdout or "") + "\n" + (proc.stderr or "")).lower()
        is_mk = "miktex" in banner
    except Exception:
        is_mk = False
    _MIKTEX_CACHE[engine_bin] = is_mk
    return is_mk


def build_tex_compile_argv(
    engine_bin: str,
    tex_file: str = "main.tex",
    *,
    miktex: bool | None = None,
    allow_miktex_install: bool = False,
) -> list[str]:
    """Construct safe TeX argv (injecting `--disable-installer` ONLY for MiKTeX)."""
    is_mk = is_miktex_engine(engine_bin) if miktex is None else miktex
    argv = [
        engine_bin,
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        "-no-shell-escape",
    ]
    if is_mk and not allow_miktex_install:
        argv.append("--disable-installer")
    if not tex_file or tex_file.startswith("-"):
        raise ValueError(f"Unsafe TeX entry filename blocked: {tex_file}")
    argv.append("--")
    argv.append(tex_file)
    return argv


def probe_toolchain() -> dict[str, Any]:
    """Inspect local TeX, Typst (>= 0.12.0), PDF rendering, and package availability."""
    engines: dict[str, Any] = {}
    for eng in ("pdflatex", "lualatex", "xelatex"):
        p = shutil.which(eng)
        engines[eng] = {"available": bool(p), "path": p, "is_miktex": is_miktex_engine(p) if p else False}

    typ_p = find_typst_bin()
    typ_ver, typ_ok = get_typst_version(typ_p)
    engines["typst"] = {"available": bool(typ_p and typ_ok), "path": str(typ_p) if typ_p else None, "version": typ_ver, "supported": typ_ok}

    tools = {t: shutil.which(t) for t in ("makeindex", "bibtex", "biber", "pdftoppm", "kpsewhich")}
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        pymupdf_ver = getattr(fitz, "__version__", "installed")
    except ImportError:
        pymupdf_ver = None

    pkg_present: list[str] = []
    pkg_missing: list[str] = []
    kpse = tools.get("kpsewhich")
    if kpse:
        queries = [f"{p}.sty" for p in _TEX_PACKAGES_TO_PROBE]
        try:
            proc = subprocess.run([kpse] + queries, capture_output=True, text=True, timeout=20)
            # kpsewhich returns non-zero whenever >= 1 file is missing; inspect resolved lines!
            found_names = {pathlib.Path(ln.strip()).stem.lower() for ln in (proc.stdout or "").splitlines() if ln.strip()}
            for p in _TEX_PACKAGES_TO_PROBE:
                if p.lower() in found_names:
                    pkg_present.append(p)
                else:
                    pkg_missing.append(p)
        except Exception:
            pkg_missing = list(_TEX_PACKAGES_TO_PROBE)

    install_hints: list[str] = []
    if pkg_missing:
        if any(e.get("is_miktex") for e in engines.values() if isinstance(e, dict)):
            install_hints.append(f"MiKTeX packages missing ({', '.join(pkg_missing)}): install via MiKTeX Console or `mpm --install=<pkg>`.")
        else:
            install_hints.append(f"TeX Live packages missing: `tlmgr install {' '.join(pkg_missing)}`.")
    if not engines["typst"]["available"]:
        install_hints.append("Typst >= 0.12.0: install via `winget install Typst.Typst` / `brew install typst` or GitHub releases.")
    if not pymupdf_ver:
        install_hints.append("Optional PDF audit/PNG renderer: `pip install pymupdf` (fallback: `pdftoppm`).")

    return {
        "engines": engines,
        "tools": {k: {"available": bool(v), "path": v} for k, v in tools.items()},
        "pymupdf": {"available": bool(pymupdf_ver), "version": pymupdf_ver},
        "tex_packages": {"present": pkg_present, "missing": pkg_missing},
        "install_hints": install_hints,
        "ready_tex": bool(engines["pdflatex"]["available"] or engines["lualatex"]["available"]),
        "ready_typst": bool(engines["typst"]["available"]),
    }


def _move_aside_existing(workspace: pathlib.Path, stems: tuple[str, ...] = ("main.pdf", "main.log")) -> tuple[bool, list[tuple[pathlib.Path, pathlib.Path]]]:
    moved: list[tuple[pathlib.Path, pathlib.Path]] = []
    for name in stems:
        src = workspace / name
        if src.is_file():
            bak = workspace / f".prev_{name}"
            try:
                if bak.exists():
                    bak.unlink()
                os.replace(str(src), str(bak))
                moved.append((src, bak))
            except PermissionError:
                return False, moved
    return True, moved


def _restore_backups(moved: list[tuple[pathlib.Path, pathlib.Path]]) -> None:
    for orig, bak in moved:
        if not bak.exists():
            continue
        for attempt in range(5):
            try:
                os.replace(str(bak), str(orig))
                break
            except PermissionError:
                if attempt == 4:
                    break
                time.sleep(0.05 * (attempt + 1))
            except OSError:
                break


def _cleanup_backups(moved: list[tuple[pathlib.Path, pathlib.Path]]) -> None:
    for _, bak in moved:
        try:
            if bak.exists():
                bak.unlink()
        except OSError:
            pass


def _aux_has_citation(
    aux_path: pathlib.Path,
    ws: pathlib.Path,
    _seen: set[pathlib.Path] | None = None,
) -> bool:
    """Recursively scan `main.aux` and `\\@input{...}` chapter aux files for `\\citation{`."""
    seen = _seen if _seen is not None else set()
    ws_res = ws.resolve()
    try:
        if aux_path.is_absolute():
            try:
                rel = aux_path.relative_to(ws)
            except ValueError:
                rel = aux_path.resolve().relative_to(ws_res)
        else:
            rel = aux_path
        rp = io_safe.resolve_contained_path(ws_res, rel, input_root=ws_res)
    except ValueError:
        return False
    if rp in seen or not rp.is_file():
        return False
    seen.add(rp)
    txt = io_safe.read_text_safe(rp)
    if r"\citation{" in txt:
        return True
    for m_sub in re.finditer(r"\\@input\{([^}]+)\}", txt):
        sub_ref = m_sub.group(1).strip()
        if not sub_ref:
            continue
        try:
            sub_p = io_safe.resolve_contained_path(rp.parent, sub_ref, input_root=ws_res)
        except ValueError:
            continue
        if _aux_has_citation(sub_p, ws_res, seen):
            return True
    return False


def _infer_bib_tool(workspace: pathlib.Path, main_tex_txt: str, bib_opt: str) -> str:
    if bib_opt in ("bibtex", "biber", "none"):
        return bib_opt
    clean = lexers.strip_tex_comments(main_tex_txt)
    if re.search(r"\\addbibresource\b|\\usepackage(?:\[[^\]]*\])?\{biblatex\}", clean):
        return "biber"
    if re.search(r"\\bibliography\{", clean):
        return "bibtex"
    # Search included files briefly
    for tf in workspace.rglob("*.tex"):
        if tf.name == "main.tex":
            continue
        t_c = lexers.strip_tex_comments(io_safe.read_text_safe(tf))
        if re.search(r"\\bibliography\{", t_c):
            return "bibtex"
        if re.search(r"\\printbibliography\b", t_c):
            return "biber"
    return "none"


def compile_workspace(
    workspace: pathlib.Path,
    *,
    engine: str = "auto",
    passes: int = 2,
    max_passes: int = 5,
    makeindex: bool = False,
    bib: str = "auto",
    strict_warnings: bool = True,
    require_pdf_audit: bool = False,
    reproducible: bool = False,
    timeout: int = 180,
    allow_miktex_install: bool = False,
) -> dict[str, Any]:
    """Compile LaTeX or Typst workspace with strict safety, move-aside lock guard, and `db/audit.json`."""
    ws = workspace.resolve()
    if not ws.is_dir():
        raise FileNotFoundError(f"Workspace directory not found: {workspace}")

    has_tex = (ws / "main.tex").is_file()
    has_typ = (ws / "main.typ").is_file()
    if has_tex and has_typ and engine == "auto":
        raise ValueError("Ambiguous workspace containing both `main.tex` and `main.typ`; pass `--engine pdflatex|lualatex|xelatex|typst`.")

    if engine == "auto":
        eff_engine = "typst" if has_typ else "pdflatex"
    else:
        eff_engine = engine
    target = "typst" if eff_engine == "typst" else "tex"

    if target == "tex" and not has_tex:
        raise FileNotFoundError(f"No `main.tex` in workspace: {workspace}")
    if target == "typst" and not has_typ:
        raise FileNotFoundError(f"No `main.typ` in workspace: {workspace}")

    env = os.environ.copy()
    env["openin_any"] = "p"
    env["openout_any"] = "p"
    if reproducible:
        env.setdefault("SOURCE_DATE_EPOCH", "1767225600")

    ok_move, moved_backups = _move_aside_existing(ws)
    if not ok_move:
        _restore_backups(moved_backups)
        audit_fail = {
            "schema_version": "2.0",
            "target": target,
            "engine": eff_engine,
            "status": "BUILD_FAILED",
            "error_code": "pdf_locked_by_viewer",
            "message": "Pre-existing `main.pdf` or `main.log` is locked by another process (close PDF viewer and retry).",
            "pdf": "main.pdf",
            "pdf_sha256": None,
            "lint": {"status": "SKIPPED", "error_count": 0, "warning_count": 0, "errors": [], "warnings": []},
            "tex_log": {"status": "SKIPPED", "fatal_utf16le_log": False, "errors": [], "warnings": [], "missing_characters": [], "overfull_vbox": [], "overfull_hbox": []},
            "pdf_audit": {"status": "SKIPPED", "page_count": 0, "type3_fonts": [], "broken_links": [], "bookmark_mismatches": [], "header_rule_gap_pt": None},
            "input_hashes": io_safe.sha256_workspace_inputs(ws),
        }
        db_dir = ws / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        io_safe.atomic_write_json(db_dir / "audit.json", audit_fail)
        return audit_fail

    build_error_code: str | None = None
    build_error_msg: str | None = None
    compile_stdout = ""
    compile_stderr = ""

    try:
        if target == "typst":
            typ_bin = find_typst_bin()
            ver, ok_ver = get_typst_version(typ_bin)
            if not typ_bin or not ok_ver:
                raise RuntimeError(f"Typst >= 0.12.0 is required (found: {ver or 'none'}).")
            proc = subprocess.run(
                [str(typ_bin), "compile", "--root", str(ws), "main.typ", "main.pdf"],
                cwd=str(ws), env=env, capture_output=True, text=True, timeout=timeout,
            )
            compile_stdout = proc.stdout or ""
            compile_stderr = proc.stderr or ""
            if proc.returncode != 0 or not (ws / "main.pdf").is_file():
                build_error_code = "typst_compile_failed"
                build_error_msg = (compile_stderr or compile_stdout or f"typst exited {proc.returncode}")[-500:]
        else:
            eng_bin = shutil.which(eff_engine)
            if not eng_bin:
                raise RuntimeError(f"TeX engine `{eff_engine}` not found on PATH.")
            argv = build_tex_compile_argv(eng_bin, "main.tex", allow_miktex_install=allow_miktex_install)
            main_txt = io_safe.read_text_safe(ws / "main.tex")
            bib_tool = _infer_bib_tool(ws, main_txt, bib)
            need_idx = makeindex or bool(re.search(r"\\makeindex\b", lexers.strip_tex_comments(main_txt)))

            idx_hash_prev = ""
            ran_bib = False
            max_p = max(1, max_passes)
            min_p = max(1, min(passes, max_p))

            for pass_no in range(1, max_p + 1):
                proc = subprocess.run(argv, cwd=str(ws), env=env, capture_output=True, text=True, timeout=timeout)
                compile_stdout = proc.stdout or ""
                compile_stderr = proc.stderr or ""
                if proc.returncode in (3221226505, -1073740791):
                    build_error_code = "miktex_runtime_error"
                    build_error_msg = (
                        f"TeX engine `{eff_engine}` terminated with Windows exit {proc.returncode} "
                        "(0xC0000409: registry/sandbox access restriction or corrupt MiKTeX state)."
                    )
                    break
                if proc.returncode != 0:
                    build_error_code = "tex_compile_failed"
                    combined_out = (compile_stdout + "\n" + compile_stderr).strip()
                    build_error_msg = (combined_out or f"{eff_engine} exited {proc.returncode}")[-500:]
                    break

                # Aux/bib/index tools cleanly after first pass (bounded 60s aux timeout + exit-code gating)
                aux_timeout = min(timeout, 60)
                if pass_no == 1 and bib_tool != "none" and not ran_bib:
                    ran_bib = True
                    aux_p = ws / "main.aux"
                    # In auto mode, recursively inspect main.aux and \@input{...} chapter aux files for \citation{
                    if bib == "auto" and bib_tool == "bibtex" and not _aux_has_citation(aux_p, ws):
                        pass
                    else:
                        b_bin = shutil.which(bib_tool)
                        if not b_bin:
                            build_error_code = "missing_bib_tool"
                            build_error_msg = f"Required bibliography tool `{bib_tool}` not found on PATH."
                            break
                        b_proc = subprocess.run([b_bin, "main"], cwd=str(ws), env=env, capture_output=True, text=True, timeout=aux_timeout)
                        if b_proc.returncode != 0:
                            build_error_code = "bib_tool_failed"
                            build_error_msg = ((b_proc.stdout or "") + "\n" + (b_proc.stderr or "") or f"{bib_tool} exited {b_proc.returncode}")[-500:]
                            break

                idx_file = ws / "main.idx"
                idx_changed = False
                if need_idx and idx_file.is_file():
                    new_idx_h = io_safe.sha256_file(idx_file)
                    if new_idx_h != idx_hash_prev:
                        idx_changed = True
                        idx_hash_prev = new_idx_h
                        mi_bin = shutil.which("makeindex")
                        if not mi_bin:
                            build_error_code = "missing_makeindex"
                            build_error_msg = "Required index tool `makeindex` not found on PATH."
                            break
                        mi_argv = [mi_bin]
                        if (ws / "cummings.ist").is_file():
                            mi_argv.extend(["-s", "cummings.ist"])
                        mi_argv.append("main.idx")
                        mi_proc = subprocess.run(mi_argv, cwd=str(ws), env=env, capture_output=True, text=True, timeout=aux_timeout)
                        if mi_proc.returncode != 0:
                            build_error_code = "makeindex_failed"
                            build_error_msg = ((mi_proc.stdout or "") + "\n" + (mi_proc.stderr or "") or f"makeindex exited {mi_proc.returncode}")[-500:]
                            break

                log_txt = io_safe.read_text_safe(ws / "main.log") if (ws / "main.log").is_file() else ""
                wants_rerun = bool(_RERUN_RE.search(log_txt)) or idx_changed or (pass_no == 1 and ran_bib)
                if pass_no >= min_p and not wants_rerun:
                    break

            if not build_error_code and not (ws / "main.pdf").is_file():
                build_error_code = "missing_output_pdf"
                build_error_msg = "TeX compilation finished without producing `main.pdf`."
    except subprocess.TimeoutExpired:
        build_error_code = "compile_timeout"
        build_error_msg = f"Compiler timed out after {timeout}s."
    except Exception as err:
        build_error_code = "compile_exception"
        build_error_msg = str(err)
    finally:
        _cleanup_backups(moved_backups)

    if build_error_code:
        # Even on TeX build fail, collect tex_log if it exists to help diagnosis!
        log_res = quality.parse_tex_log(ws / "main.log") if (target == "tex" and (ws / "main.log").is_file()) else {
            "status": "SKIPPED", "fatal_utf16le_log": False, "errors": [], "warnings": [],
            "missing_characters": [], "overfull_vbox": [], "overfull_hbox": [],
        }
        audit_err = {
            "schema_version": "2.0",
            "target": target,
            "engine": eff_engine,
            "status": "BUILD_FAILED",
            "error_code": build_error_code,
            "message": build_error_msg or "Compilation failed.",
            "pdf": "main.pdf",
            "pdf_sha256": None,
            "lint": {"status": "SKIPPED", "error_count": 0, "warning_count": 0, "errors": [], "warnings": []},
            "tex_log": log_res,
            "pdf_audit": {"status": "SKIPPED", "page_count": 0, "type3_fonts": [], "broken_links": [], "bookmark_mismatches": [], "header_rule_gap_pt": None},
            "input_hashes": io_safe.sha256_workspace_inputs(ws),
        }
        db_dir = ws / "db"
        db_dir.mkdir(parents=True, exist_ok=True)
        io_safe.atomic_write_json(db_dir / "audit.json", audit_err)
        return audit_err

    # Success compiling PDF -> run full post-compile lint + log + PyMuPDF audit!
    unicode_ok = eff_engine in ("lualatex", "xelatex", "typst")
    l_res = quality.lint_workspace(
        ws, unicode_ok=unicode_ok, strict_warnings=strict_warnings, require_pdf_audit=require_pdf_audit,
    )
    overall_status = "OK" if l_res["lint"]["status"] == "OK" and l_res["tex_log"]["status"] != "FIX_REQUIRED" else "FIX_REQUIRED"
    if target == "typst" and strict_warnings and compile_stderr.strip():
        l_res["lint"]["warnings"].append({
            "code": "typst_compiler_warning",
            "message": compile_stderr.strip()[:240],
            "file": "main.typ",
            "line": 1,
            "snippet": "",
        })
        l_res["lint"]["warning_count"] += 1
        l_res["lint"]["status"] = "FIX_REQUIRED"
        overall_status = "FIX_REQUIRED"

    audit_ok = {
        "schema_version": "2.0",
        "target": target,
        "engine": eff_engine,
        "status": overall_status,
        "pdf": "main.pdf",
        "pdf_sha256": io_safe.sha256_file(ws / "main.pdf"),
        "lint": l_res["lint"],
        "tex_log": l_res["tex_log"],
        "pdf_audit": l_res["pdf_audit"],
        "input_hashes": io_safe.sha256_workspace_inputs(ws, exclude_files=("main.pdf",)),
    }
    db_dir = ws / "db"
    db_dir.mkdir(parents=True, exist_ok=True)
    io_safe.atomic_write_json(db_dir / "audit.json", audit_ok)
    return audit_ok


def run_smoke(
    *,
    engine: str = "auto",
    reproducible: bool = True,
    allow_miktex_install: bool = False,
    workspace: pathlib.Path | None = None,
) -> dict[str, Any]:
    """Compile a minimal self-contained v5.2 synthetic smoke project cleanly in temp dir."""
    if engine == "auto":
        typ_bin, typ_ok = get_typst_version()
        if typ_ok:
            engine = "typst"
        elif shutil.which("pdflatex"):
            engine = "pdflatex"
        else:
            raise RuntimeError("Neither `typst >= 0.12.0` nor `pdflatex` is installed for --smoke.")

    td = pathlib.Path(tempfile.mkdtemp(prefix="cummings_smoke_"))
    try:
        assets = io_safe.find_assets_dir()
        if engine == "typst":
            shutil.copy2(assets / "typst" / "cummings-style.typ", td / "cummings-style.typ")
            shutil.copy2(assets / "typst" / "wrapper.typ", td / "main.typ")
            # Append minimal verifiable content matching wrapper shell
            (td / "main.typ").write_text(
                (td / "main.typ").read_text("utf-8") + "\n= First Chapter\n\n#theorem[Every prime $p > 2$ is odd.]\n\n#cummings_proof[Clear.]\n",
                encoding="utf-8",
            )
            return compile_workspace(td, engine="typst", passes=1, strict_warnings=True, reproducible=reproducible)
        else:
            for fn in ("cummings-theme-base.sty", "cummings-layout.sty", "cummings-boxes.sty", "cummings-style.sty"):
                shutil.copy2(assets / "styles" / fn, td / fn)
            ws_adapter = (workspace.resolve() / "cummings-adapter.sty") if workspace is not None else None
            if ws_adapter and ws_adapter.is_file():
                shutil.copy2(ws_adapter, td / "cummings-adapter.sty")
            else:
                shutil.copy2(assets / "styles" / "cummings-adapter-template.sty", td / "cummings-adapter.sty")
            (td / "main.tex").write_text(
                "\\documentclass[11pt,twoside]{book}\n"
                "\\usepackage[theme=playful,margins=exact]{cummings-style}\n"
                "\\usepackage{cummings-adapter}\n"
                "\\begin{document}\n"
                "\\frontmatter\\cummingsmaketitlepage\\tableofcontents\n"
                "\\mainmatter\\chapter{Smoke Test}\n"
                "\\begin{theorem}[Smoke] Every smoke check passes.\\end{theorem}\n"
                "\\begin{cummingsproof}Done.\\end{cummingsproof}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            return compile_workspace(td, engine=engine, passes=2, strict_warnings=True, reproducible=reproducible, allow_miktex_install=allow_miktex_install)
    finally:
        shutil.rmtree(td, ignore_errors=True)


# ===========================================================================
# PDF -> PNG Renderers (`render-pages` & `render-ref`)
# ===========================================================================
def _parse_page_spec(spec: str, total_pages: int, limit: int) -> list[int]:
    """Parse `'1,3,5-8'` or `'auto'` into sorted 1-based page indices bounded by `limit`."""
    if total_pages <= 0:
        return []
    if spec.strip().lower() == "auto":
        picks: list[int] = [1]
        for p in (2, 3, max(1, total_pages // 3), max(1, total_pages // 2), max(1, (2 * total_pages) // 3), total_pages):
            if 1 <= p <= total_pages and p not in picks:
                picks.append(p)
        if len(picks) < limit and total_pages <= limit:
            picks = list(range(1, total_pages + 1))
        elif len(picks) < min(limit, total_pages):
            for p in range(1, total_pages + 1):
                if p not in picks:
                    picks.append(p)
                if len(picks) >= limit:
                    break
        return sorted(picks)[:limit]

    chosen: list[int] = []
    seen: set[int] = set()
    for part in spec.split(","):
        if len(chosen) >= limit:
            break
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_s, b_s = part.split("-", 1)
            a, b = max(1, int(a_s)), min(total_pages, int(b_s))
            for p in range(a, b + 1):
                if p not in seen:
                    seen.add(p)
                    chosen.append(p)
                    if len(chosen) >= limit:
                        break
        else:
            p = int(part)
            if 1 <= p <= total_pages and p not in seen:
                seen.add(p)
                chosen.append(p)
    return chosen[:limit]


def render_pdf_to_pngs(
    pdf_path: pathlib.Path,
    out_dir: pathlib.Path,
    *,
    pages: str = "auto",
    dpi: int = 150,
    max_pages: int = 12,
    allow_large: bool = False,
    prefix: str = "page",
) -> dict[str, Any]:
    """Render bounded PDF page PNGs via PyMuPDF (`fitz`) or `pdftoppm` fallback."""
    pdf = pdf_path.resolve()
    if not pdf.is_file():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
    if dpi <= 0 or dpi > 300:
        raise ValueError(f"--dpi must be in 1..300 (got {dpi}).")
    hard_cap = 50 if allow_large else 12
    eff_limit = min(max(1, max_pages), hard_cap)
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    rendered: list[str] = []
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        with fitz.open(pdf) as doc:
            selected = _parse_page_spec(pages, doc.page_count, eff_limit)
            zoom = dpi / 72.0
            mat = fitz.Matrix(zoom, zoom)
            for p1 in selected:
                pix = doc[p1 - 1].get_pixmap(matrix=mat, alpha=False)
                out_f = out_dir / f"{prefix}_{p1:03d}.png"
                pix.save(str(out_f))
                rendered.append(out_f.name)
        return {"method": "pymupdf", "dpi": dpi, "pages": selected, "out_dir": out_dir.as_posix(), "files": rendered}
    except ImportError:
        pass

    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("Neither PyMuPDF (`fitz`) nor `pdftoppm` is installed to render PNGs.")

    # When PyMuPDF absent and pages == "auto", conservatively render 1..min(eff_limit, 6) or explicit pages
    if pages.strip().lower() == "auto":
        selected = list(range(1, min(eff_limit, 6) + 1))
    else:
        selected = _parse_page_spec(pages, 10_000, eff_limit)
    for p1 in selected:
        stem = out_dir / f"{prefix}_{p1:03d}"
        proc = subprocess.run(
            [pdftoppm, "-png", "-r", str(dpi), "-f", str(p1), "-l", str(p1), "-singlefile", "--", str(pdf), str(stem)],
            capture_output=True, text=True, timeout=60,
        )
        out_f = stem.with_suffix(".png")
        if proc.returncode == 0 and out_f.is_file():
            rendered.append(out_f.name)
    if not rendered:
        raise RuntimeError(f"pdftoppm rendered 0 PNG pages from `{pdf}`.")
    return {"method": "pdftoppm", "dpi": dpi, "pages": selected, "out_dir": out_dir.as_posix(), "files": rendered}

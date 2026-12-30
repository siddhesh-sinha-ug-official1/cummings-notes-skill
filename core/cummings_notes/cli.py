# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Unified CLI dispatcher (`cummings-notes` / `cummings_book.py`) with v2.0 JSON stdout."""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import tempfile
from typing import Any

from . import compiler, emitters, io_safe, parse_latex, parse_markup, quality


def _emit_json(
    command: str,
    status: str,
    exit_code: int,
    workspace: str | pathlib.Path | None,
    summary: dict[str, Any],
    artifacts: dict[str, Any] | None = None,
) -> int:
    ws_str = pathlib.Path(workspace).as_posix() if workspace else None
    payload = {
        "schema_version": "2.0",
        "command": command,
        "status": status,
        "exit_code": exit_code,
        "workspace": ws_str,
        "summary": summary,
        "artifacts": artifacts or {},
    }
    io_safe.safe_print(json.dumps(payload, indent=2, ensure_ascii=False))
    return exit_code


def _cmd_probe(_args: argparse.Namespace) -> int:
    info = compiler.probe_toolchain()
    ok = bool(info["ready_tex"] or info["ready_typst"])
    return _emit_json("probe", "OK" if ok else "BUILD_FAILED", 0 if ok else 1, None, info)


def _cmd_init(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        target = args.target or args.format or "tex"
        if target not in ("tex", "typst"):
            return _emit_json("init", "BUILD_FAILED", 1, ws, {"error": f"Invalid target: {target}"})
        if ws.exists() and not ws.is_dir():
            return _emit_json("init", "BUILD_FAILED", 1, ws, {"error": f"Workspace path is not a directory: {ws}"})
        if ws.exists() and any(ws.iterdir()) and not args.force:
            if (ws / "main.tex").exists() or (ws / "main.typ").exists():
                return _emit_json("init", "BUILD_FAILED", 1, ws, {"error": "Workspace already initialized (pass --force to overwrite)."})

        from . import ir
        doc = ir.Document(
            metadata=ir.DocMetadata(
                title=args.title,
                headtitle=args.headtitle or "",
                subtitle=args.subtitle,
                author=args.author,
                docclass=args.docclass,
                theme=args.theme,
                margins=args.margins,
                paper=args.paper,
                openany=args.openany,
                colorlinks=args.colorlinks,
            ),
            sections=[
                ir.SectionUnit(
                    id="ch01",
                    kind="chapter",
                    number="1",
                    title="First Chapter",
                    rel_slug="ch01",
                    blocks=[
                        ir.Box(
                            kind="definition",
                            number="1.1",
                            name="Starter Definition",
                            blocks=[ir.Paragraph(inlines=[ir.Text("Replace with source notes.")])],
                        ),
                    ],
                )
            ],
            source_format="latex" if target == "tex" else "typst",
        )
        res = emitters.emit_document(
            doc, ws, to=target, docclass=args.docclass, theme=args.theme,
            margins=args.margins, paper=args.paper, openany=args.openany, colorlinks=args.colorlinks,
        )
        return _emit_json("init", "OK", 0, ws, {"target": target, "theme": args.theme, "docclass": args.docclass}, {"ir_summary": res["ir_summary_path"]})
    except Exception as err:
        return _emit_json("init", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_convert(args: argparse.Namespace) -> int:
    in_path = pathlib.Path(args.input).resolve()
    ws = pathlib.Path(args.workspace).resolve()

    if not in_path.exists():
        return _emit_json("convert", "BUILD_FAILED", 1, ws, {"error": f"Input path not found: {in_path}"})
    if in_path.suffix.lower() == ".pdf":
        return _emit_json(
            "convert", "BUILD_FAILED", 1, ws,
            {"error": "Raw PDF conversion is unsupported. Convert PDF to LaTeX/Markdown via Mathpix/external OCR first, then pass the PDF via --ref-pdf for visual verification."},
        )
    if ws.exists() and any(ws.iterdir()) and not args.force:
        if (ws / "main.tex").exists() or (ws / "main.typ").exists() or (ws / "tex").exists() or (ws / "typst").exists():
            return _emit_json("convert", "BUILD_FAILED", 1, ws, {"error": "Workspace non-empty (pass --force to overwrite)."})

    tmp_ctx: tempfile.TemporaryDirectory[str] | None = None
    try:
        effective_input = in_path
        if in_path.suffix.lower() == ".zip":
            tmp_ctx = tempfile.TemporaryDirectory(prefix="cummings_zip_")
            tmp_dir = pathlib.Path(tmp_ctx.name)
            io_safe.safe_extract_zip(in_path, tmp_dir)
            effective_input = tmp_dir

        in_root = effective_input if effective_input.is_dir() else effective_input.parent
        fmt = args.input_format
        if fmt == "auto":
            fmt = parse_markup.detect_input_format(effective_input)

        if fmt == "latex":
            doc = parse_latex.parse_latex_project(
                effective_input, input_root=in_root, unicode_ok=args.unicode_ok,
                preclean=True, auto_number=args.auto_number,
            )
        elif fmt == "typst":
            doc = parse_markup.parse_typst_project(effective_input, input_root=in_root)
        elif fmt == "markdown":
            doc = parse_markup.parse_markdown_project(effective_input, input_root=in_root)
        elif fmt == "html":
            doc = parse_markup.parse_html_project(effective_input, input_root=in_root)
        else:
            return _emit_json("convert", "BUILD_FAILED", 1, ws, {"error": f"Unsupported input format: {fmt}"})

        eff_docclass = None if args.docclass == "auto" else args.docclass
        res = emitters.emit_document(
            doc, ws, input_root=in_root, to=args.to, docclass=eff_docclass,
            theme=args.theme, margins=args.margins, paper=args.paper,
            openany=args.openany, colorlinks=args.colorlinks,
        )

        # Post-emit deterministic lint across emitted sub-workspaces
        lint_reviews: list[Any] = []
        from . import ir
        for tgt in res["targets"]:
            sub_ws_s = res["resolved_workspaces"].get(tgt)
            if not sub_ws_s:
                continue
            sub_ws = pathlib.Path(sub_ws_s)
            l_res = quality.lint_workspace(sub_ws, unicode_ok=args.unicode_ok, strict_warnings=False)
            for err in l_res["lint"]["errors"]:
                lint_reviews.append(ir.ReviewItem(
                    category="lint_error", code=err["code"], message=err["message"],
                    action=f"Fix blocking error in {tgt} workspace.", file=err["file"], line=err["line"], snippet=err["snippet"],
                ))
            for wrn in l_res["lint"]["warnings"]:
                lint_reviews.append(ir.ReviewItem(
                    category="lint_warning", code=wrn["code"], message=wrn["message"],
                    action=f"Inspect {tgt} warning.", file=wrn["file"], line=wrn["line"], snippet=wrn["snippet"],
                ))

        if lint_reviews:
            # Rebuild review_queue.json preserving emitter items + post-emit lint items cleanly
            existing_items = list(res.get("raw_review_items") or doc.review_items) + lint_reviews
            queue = ir.build_review_queue(existing_items, mode="convert", word_retention=res["review_queue"]["word_retention"])
            io_safe.atomic_write_json(pathlib.Path(res["review_queue_path"]), queue)
            res["review_queue"] = queue

        cat_summaries: dict[str, Any] = {}
        cat_artifacts: dict[str, str] = {}
        for tgt in res["targets"]:
            sub_ws_s = res["resolved_workspaces"].get(tgt)
            if not sub_ws_s:
                continue
            sub_ws = pathlib.Path(sub_ws_s)
            cat_res = quality.scan_pedagogical_catalog(sub_ws, write_db=True)
            cat_summaries[tgt] = cat_res["summary"]
            if len(res["targets"]) == 1:
                cat_artifacts["pedagogical_catalog"] = (sub_ws / "db" / "pedagogical_catalog.json").as_posix()
                cat_artifacts["catalog_summary"] = (sub_ws / "db" / "catalog_summary.json").as_posix()
            else:
                cat_artifacts[f"pedagogical_catalog_{tgt}"] = (sub_ws / "db" / "pedagogical_catalog.json").as_posix()
                cat_artifacts[f"catalog_summary_{tgt}"] = (sub_ws / "db" / "catalog_summary.json").as_posix()
        if len(res["targets"]) > 1:
            comb_sum_p = ws / "db" / "catalog_summary.json"
            io_safe.atomic_write_json(comb_sum_p, {"schema_version": "2.0", "targets": cat_summaries})
            cat_artifacts["catalog_summary"] = comb_sum_p.as_posix()

        ref_rendered: dict[str, Any] | None = None
        if args.ref_pdf:
            ref_rendered = compiler.render_pdf_to_pngs(
                pathlib.Path(args.ref_pdf), ws / "previews" / "ref", pages="auto", dpi=150, prefix="ref",
            )

        q_status = res["review_queue"]["status"]
        exit_c = 2 if q_status == "FIX_REQUIRED" else 0
        artifacts: dict[str, Any] = {
            "ir_summary": res["ir_summary_path"],
            "review_queue": res["review_queue_path"],
        }
        artifacts.update(cat_artifacts)
        if ref_rendered:
            artifacts["ref_previews"] = ref_rendered
        return _emit_json(
            "convert", q_status, exit_c, ws,
            {
                "ir_summary": res["ir_summary"],
                "review_queue": {k: v for k, v in res["review_queue"].items() if k != "items"},
                "item_count": len(res["review_queue"]["items"]),
                "catalog_summary": cat_summaries if len(res["targets"]) > 1 else next(iter(cat_summaries.values()), None),
            },
            artifacts,
        )
    except Exception as err:
        return _emit_json("convert", "BUILD_FAILED", 1, ws, {"error": str(err)})
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()


def _cmd_polish(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        apply_flag = bool(args.apply)
        if args.compile and not apply_flag:
            return _emit_json("polish", "BUILD_FAILED", 1, ws, {"error": "`--compile` requires `--apply`."})
        report_p = pathlib.Path(args.report).resolve() if args.report else None
        res = quality.polish_workspace(
            ws, apply=apply_flag, upgrade_styles=args.upgrade_styles,
            tighten_stretch=args.tighten_stretch,
            unicode_ok=(args.engine in ("lualatex", "xelatex")),
            report_path=report_p,
        )
        queue = res["review_queue"]
        status = queue["status"]
        rc = 2 if status == "FIX_REQUIRED" else 0
        artifacts: dict[str, Any] = {}
        if res.get("applied"):
            artifacts["review_queue"] = (ws / "db" / "review_queue.json").as_posix()
        if report_p:
            artifacts["report"] = report_p.as_posix()

        if args.compile and res.get("applied"):
            c_res = compiler.compile_workspace(
                ws, engine=args.engine, passes=args.passes, makeindex=args.makeindex,
            )
            artifacts["audit"] = (ws / "db" / "audit.json").as_posix()
            if c_res["status"] == "BUILD_FAILED":
                return _emit_json("polish", "BUILD_FAILED", 1, ws, {"polish": res, "compile": c_res}, artifacts)
            if c_res["status"] == "FIX_REQUIRED":
                return _emit_json("polish", "FIX_REQUIRED", 2, ws, {"polish": res, "compile": c_res}, artifacts)

        return _emit_json("polish", status, rc, ws, res, artifacts)
    except Exception as err:
        return _emit_json("polish", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_lint(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        explicit = [pathlib.Path(f) for f in args.files] if args.files else None
        log_p = pathlib.Path(args.log) if args.log else None
        pdf_p = pathlib.Path(args.pdf) if args.pdf else None
        res = quality.lint_workspace(
            ws, files=explicit, log_path=log_p, pdf_path=pdf_p,
            unicode_ok=args.unicode_ok, strict_warnings=args.strict_warnings,
            require_pdf_audit=args.require_pdf_audit,
        )
        status = res["lint"]["status"]
        if res["tex_log"].get("status") == "FIX_REQUIRED":
            status = "FIX_REQUIRED"
        rc = 2 if status == "FIX_REQUIRED" else 0
        return _emit_json("lint", status, rc, ws, res)
    except Exception as err:
        return _emit_json("lint", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_compile(args: argparse.Namespace) -> int:
    if args.smoke:
        try:
            ws_opt = pathlib.Path(args.workspace).resolve() if args.workspace else None
            res = compiler.run_smoke(
                engine=args.engine, reproducible=args.reproducible,
                allow_miktex_install=args.allow_miktex_install,
                workspace=ws_opt,
            )
            st = res["status"]
            rc = 0 if st == "OK" else (2 if st == "FIX_REQUIRED" else 1)
            return _emit_json("compile", st, rc, None, res)
        except Exception as err:
            return _emit_json("compile", "BUILD_FAILED", 1, None, {"error": str(err)})

    if not args.workspace:
        return _emit_json("compile", "BUILD_FAILED", 1, None, {"error": "`--workspace` is required unless `--smoke` is set."})

    ws = pathlib.Path(args.workspace).resolve()
    try:
        res = compiler.compile_workspace(
            ws,
            engine=args.engine,
            passes=args.passes,
            max_passes=args.max_passes,
            makeindex=args.makeindex,
            bib=args.bib,
            strict_warnings=args.strict_warnings,
            require_pdf_audit=args.require_pdf_audit,
            reproducible=args.reproducible,
            timeout=args.timeout,
            allow_miktex_install=args.allow_miktex_install,
        )
        st = res["status"]
        rc = 0 if st == "OK" else (2 if st == "FIX_REQUIRED" else 1)
        return _emit_json("compile", st, rc, ws, res, {"audit": (ws / "db" / "audit.json").as_posix()})
    except Exception as err:
        return _emit_json("compile", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_render_pages(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    pdf_p = ws / "main.pdf"
    out_dir = pathlib.Path(args.out_dir).resolve() if args.out_dir else (ws / "previews")
    try:
        res = compiler.render_pdf_to_pngs(
            pdf_p, out_dir, pages=args.pages, dpi=args.dpi, max_pages=args.max_pages, allow_large=args.allow_large,
        )
        return _emit_json("render-pages", "OK", 0, ws, res, {"out_dir": res["out_dir"]})
    except Exception as err:
        return _emit_json("render-pages", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_render_ref(args: argparse.Namespace) -> int:
    pdf_arg = args.pdf or args.ref_pdf
    if not pdf_arg:
        return _emit_json("render-ref", "BUILD_FAILED", 1, None, {"error": "`--pdf` (or `--ref-pdf`) is required."})
    pdf_p = pathlib.Path(pdf_arg).resolve()
    out_dir = pathlib.Path(args.out_dir).resolve()
    try:
        res = compiler.render_pdf_to_pngs(
            pdf_p, out_dir, pages=args.pages, dpi=args.dpi, max_pages=args.max_pages, allow_large=args.allow_large, prefix="ref",
        )
        return _emit_json("render-ref", "OK", 0, pdf_p.parent, res, {"out_dir": res["out_dir"]})
    except Exception as err:
        return _emit_json("render-ref", "BUILD_FAILED", 1, None, {"error": str(err)})


def _cmd_remap_index(args: argparse.Namespace) -> int:
    in_p = pathlib.Path(args.input).resolve()
    pdf_p = pathlib.Path(args.pdf).resolve()
    try:
        raw = io_safe.read_text_safe(in_p)
        remapped, stats = quality.remap_subject_index_text(raw, pdf_p, main_start_page=args.main_start_page)
        out_p = in_p if args.in_place else (pathlib.Path(args.output).resolve() if args.output else None)
        if out_p:
            io_safe.atomic_write_text(out_p, remapped)
        return _emit_json("remap-index", "OK", 0, in_p.parent, stats, {"output": out_p.as_posix() if out_p else None})
    except Exception as err:
        return _emit_json("remap-index", "BUILD_FAILED", 1, None, {"error": str(err)})


def _cmd_build_named_index(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        res = quality.build_named_index(ws, apply=args.apply)
        return _emit_json("build-named-index", "OK", 0, ws, res)
    except Exception as err:
        return _emit_json("build-named-index", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_catalog(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        if args.verify:
            res = quality.verify_pedagogical_catalog(ws, semantic_only=args.semantic_only)
            rc = 0 if res["status"] == "OK" else 2
            return _emit_json("catalog", res["status"], rc, ws, res, {"catalog_verification": (ws / "db" / "catalog_verification.json").as_posix()})

        if args.merge_proposals:
            res = quality.merge_pedagogical_proposals(ws)
            rc = 0 if res["status"] == "OK" else 2
            return _emit_json("catalog", res["status"], rc, ws, res, {"pedagogical_proposals": (ws / "db" / "pedagogical_proposals.json").as_posix()})

        if args.stdout_items or args.file:
            cat_p = ws / "db" / "pedagogical_catalog.json"
            if cat_p.is_file():
                cat_data = json.loads(io_safe.read_text_safe(cat_p))
            else:
                cat_data = quality.scan_pedagogical_catalog(ws, write_db=True, semantic_only=args.semantic_only)["catalog"]
            rel_filter = args.file.replace("\\", "/").lstrip("./") if args.file else None
            if rel_filter:
                items = cat_data.get("by_file", {}).get(rel_filter)
                if items is None:
                    items = [it for it in cat_data.get("items", []) if it.get("file") == rel_filter]
            else:
                items = cat_data.get("items", [])
            if args.semantic_only:
                items = [it for it in items if it.get("code") in quality.SEMANTIC_CATALOG_CODES]
            return _emit_json("catalog", "OK", 0, ws, {"file": rel_filter, "semantic_only": bool(args.semantic_only), "count": len(items), "items": items})

        res = quality.scan_pedagogical_catalog(ws, write_db=True, semantic_only=args.semantic_only)
        return _emit_json(
            "catalog", "OK", 0, ws, res["summary"],
            {
                "pedagogical_catalog": (ws / "db" / "pedagogical_catalog.json").as_posix(),
                "catalog_summary": (ws / "db" / "catalog_summary.json").as_posix(),
            },
        )
    except Exception as err:
        return _emit_json("catalog", "BUILD_FAILED", 1, ws, {"error": str(err)})


def _cmd_verify_audit(args: argparse.Namespace) -> int:
    ws = pathlib.Path(args.workspace).resolve()
    try:
        res = quality.verify_audit(ws, require_pdf_audit=args.require_pdf_audit)
        st = res["status"]
        rc = 0 if st == "OK" else (2 if st == "FIX_REQUIRED" else 1)
        return _emit_json("verify-audit", st, rc, ws, res)
    except Exception as err:
        return _emit_json("verify-audit", "BUILD_FAILED", 1, ws, {"error": str(err)})


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cummings-notes", description="Convert & compile mathematics notes into Jay Cummings textbook style.")
    sub = p.add_subparsers(dest="command", required=True)

    sp_probe = sub.add_parser("probe", help="Inspect available TeX/Typst engines and PDF renderers.")
    sp_probe.set_defaults(func=_cmd_probe)

    sp_init = sub.add_parser("init", help="Initialize a clean starter Cummings LaTeX or Typst workspace.")
    sp_init.add_argument("--workspace", required=True)
    sp_init.add_argument("--target", choices=("tex", "typst"), default=None)
    sp_init.add_argument("--format", choices=("tex", "typst"), default=None, help="Deprecated alias for --target.")
    sp_init.add_argument("--title", default="Lecture Notes and Textbook")
    sp_init.add_argument("--headtitle", default="")
    sp_init.add_argument("--subtitle", default="A Long-Form Mathematics Textbook")
    sp_init.add_argument("--author", default="Author Name")
    sp_init.add_argument("--theme", choices=("playful", "grayscale", "cobalt", "forest", "burgundy"), default="playful")
    sp_init.add_argument("--margins", choices=("exact", "balanced", "compact"), default="exact")
    sp_init.add_argument("--paper", choices=("letter", "a4"), default="letter")
    sp_init.add_argument("--docclass", choices=("book", "article"), default="book")
    sp_init.add_argument("--openany", action="store_true")
    sp_init.add_argument("--colorlinks", action="store_true")
    sp_init.add_argument("--force", action="store_true")
    sp_init.set_defaults(func=_cmd_init)

    sp_conv = sub.add_parser("convert", help="Convert .tex/.typ/.md/.html or .zip directory to Cummings workspace.")
    sp_conv.add_argument("--input", required=True)
    sp_conv.add_argument("--workspace", required=True)
    sp_conv.add_argument("--to", choices=("tex", "typst", "both"), default="tex")
    sp_conv.add_argument("--input-format", choices=("auto", "latex", "typst", "markdown", "html"), default="auto")
    sp_conv.add_argument("--theme", choices=("playful", "grayscale", "cobalt", "forest", "burgundy"), default="playful")
    sp_conv.add_argument("--margins", choices=("exact", "balanced", "compact"), default="exact")
    sp_conv.add_argument("--paper", choices=("letter", "a4"), default="letter")
    sp_conv.add_argument("--docclass", choices=("auto", "book", "article"), default="auto")
    sp_conv.add_argument("--openany", action="store_true")
    sp_conv.add_argument("--colorlinks", action="store_true")
    sp_conv.add_argument("--ref-pdf", default=None)
    sp_conv.add_argument("--auto-number", action="store_true")
    sp_conv.add_argument("--unicode-ok", action="store_true")
    sp_conv.add_argument("--force", action="store_true")
    sp_conv.set_defaults(func=_cmd_convert)

    sp_pol = sub.add_parser("polish", help="Audit & deterministically repair existing Cummings LaTeX workspace.")
    sp_pol.add_argument("--workspace", required=True)
    grp_pol = sp_pol.add_mutually_exclusive_group()
    grp_pol.add_argument("--dry-run", action="store_true", default=True)
    grp_pol.add_argument("--apply", action="store_true")
    sp_pol.add_argument("--upgrade-styles", action="store_true")
    sp_pol.add_argument("--tighten-stretch", action="store_true")
    sp_pol.add_argument("--compile", action="store_true")
    sp_pol.add_argument("--engine", choices=("pdflatex", "lualatex", "xelatex"), default="pdflatex")
    sp_pol.add_argument("--makeindex", action="store_true")
    sp_pol.add_argument("--passes", type=int, default=2)
    sp_pol.add_argument("--report", default=None)
    sp_pol.set_defaults(func=_cmd_polish)

    sp_lint = sub.add_parser("lint", help="Lint LaTeX/Typst workspace, log file, and compiled PDF.")
    sp_lint.add_argument("--workspace", required=True)
    sp_lint.add_argument("--files", nargs="*")
    sp_lint.add_argument("--log", default=None)
    sp_lint.add_argument("--pdf", default=None)
    sp_lint.add_argument("--unicode-ok", action="store_true")
    sp_lint.add_argument("--strict-warnings", action=argparse.BooleanOptionalAction, default=True)
    sp_lint.add_argument("--require-pdf-audit", action="store_true")
    sp_lint.set_defaults(func=_cmd_lint)

    sp_comp = sub.add_parser("compile", help="Compile workspace and write verified db/audit.json.")
    sp_comp.add_argument("--workspace", default=None)
    sp_comp.add_argument("--smoke", action="store_true")
    sp_comp.add_argument("--engine", choices=("auto", "pdflatex", "lualatex", "xelatex", "typst"), default="auto")
    sp_comp.add_argument("--passes", type=int, default=2)
    sp_comp.add_argument("--max-passes", type=int, default=5)
    sp_comp.add_argument("--makeindex", action="store_true")
    sp_comp.add_argument("--bib", choices=("auto", "bibtex", "biber", "none"), default="auto")
    sp_comp.add_argument("--strict-warnings", action=argparse.BooleanOptionalAction, default=True)
    sp_comp.add_argument("--require-pdf-audit", action="store_true")
    sp_comp.add_argument("--reproducible", action="store_true")
    sp_comp.add_argument("--timeout", type=int, default=180)
    sp_comp.add_argument("--allow-miktex-install", action="store_true")
    sp_comp.set_defaults(func=_cmd_compile)

    sp_rp = sub.add_parser("render-pages", help="Render compiled main.pdf pages to PNGs.")
    sp_rp.add_argument("--workspace", required=True)
    sp_rp.add_argument("--pages", default="auto")
    sp_rp.add_argument("--out-dir", default=None)
    sp_rp.add_argument("--dpi", type=int, default=150)
    sp_rp.add_argument("--max-pages", type=int, default=12)
    sp_rp.add_argument("--allow-large", action="store_true")
    sp_rp.set_defaults(func=_cmd_render_pages)

    sp_rr = sub.add_parser("render-ref", help="Render reference PDF pages to PNGs cleanly.")
    sp_rr.add_argument("--pdf", default=None)
    sp_rr.add_argument("--ref-pdf", default=None, help="Alias for --pdf.")
    sp_rr.add_argument("--out-dir", required=True)
    sp_rr.add_argument("--pages", default="auto")
    sp_rr.add_argument("--dpi", type=int, default=150)
    sp_rr.add_argument("--max-pages", type=int, default=12)
    sp_rr.add_argument("--allow-large", action="store_true")
    sp_rr.set_defaults(func=_cmd_render_ref)

    sp_ri = sub.add_parser("remap-index", help="Remap static index page hyperlinks against compiled PDF.")
    sp_ri.add_argument("--input", required=True)
    sp_ri.add_argument("--pdf", required=True)
    sp_ri.add_argument("--output", default=None)
    sp_ri.add_argument("--in-place", action="store_true")
    sp_ri.add_argument("--main-start-page", type=int, default=None)
    sp_ri.set_defaults(func=_cmd_remap_index)

    sp_bni = sub.add_parser("build-named-index", help="Extract/label named theorems into frontmatter table.")
    sp_bni.add_argument("--workspace", required=True)
    sp_bni.add_argument("--apply", action="store_true")
    sp_bni.set_defaults(func=_cmd_build_named_index)

    sp_cat = sub.add_parser("catalog", help="Exhaustively mark, merge proposals, and verify 3-round pedagogical catalog.")
    sp_cat.add_argument("--workspace", required=True)
    sp_cat.add_argument("--file", default=None, help="Filter `--stdout-items` to a single workspace-relative file.")
    sp_cat.add_argument("--stdout-items", action="store_true", help="Emit matching catalog items to stdout JSON.")
    sp_cat.add_argument("--merge-proposals", action="store_true", help="Merge & validate db/proposals/*.json -> db/pedagogical_proposals.json.")
    sp_cat.add_argument("--verify", action="store_true", help="Verify all reviewed apply items are resolved against a fresh scan.")
    sp_cat.add_argument("--semantic-only", action="store_true", help="Scope catalog scan/stdout to semantic pedagogical items only.")
    sp_cat.set_defaults(func=_cmd_catalog)

    sp_va = sub.add_parser("verify-audit", help="Verify db/audit.json cryptographic parity against PDF & inputs.")
    sp_va.add_argument("--workspace", required=True)
    sp_va.add_argument("--require-pdf-audit", action="store_true")
    sp_va.set_defaults(func=_cmd_verify_audit)

    return p


def main(argv: list[str] | None = None) -> int:
    io_safe.configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))

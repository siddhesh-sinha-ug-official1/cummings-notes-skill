#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Deterministic POSIX/LF release archive builder and RELEASE_CHECKSUMS.json verifier."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import sys
import time
import zipfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "tools"))
import sync_skills  # type: ignore

VERSION = "2.0.0"
MAX_FILE_BYTES = 5 * 1024 * 1024
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
TEXT_EXTS = {
    ".py", ".md", ".sty", ".typ", ".ist", ".json", ".txt", ".bib",
    ".tex", ".html", ".htm", ".yml", ".yaml", ".toml", ".cff",
}
TEXT_NAMES = {"LICENSE", "NOTICE", "GEMINI.md", "CHANGELOG.md"}


def _is_exec_entry(arcname: str) -> bool:
    return arcname.endswith("scripts/cummings_book.py") or arcname.startswith("tools/") and arcname.endswith(".py")


def _normalize_bytes(src_path: pathlib.Path) -> bytes:
    raw = src_path.read_bytes()
    if src_path.suffix.lower() in TEXT_EXTS or src_path.name in TEXT_NAMES:
        txt = raw.decode("utf-8").replace("\r\n", "\n")
        return txt.encode("utf-8")
    return raw


def _collect_entries_for_async_sync(skill_name: str) -> list[tuple[str, pathlib.Path]]:
    skill_dir = REPO_ROOT / "skills" / skill_name
    entries: list[tuple[str, pathlib.Path]] = []
    for p in sorted(skill_dir.rglob("*")):
        if not p.is_file():
            continue
        if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
            continue
        rel = p.relative_to(skill_dir).as_posix()
        # Single-skill zips MUST have zero dotfiles/dot-dirs for strict platform uploads
        if any(seg.startswith(".") for seg in rel.split("/")):
            raise ValueError(f"Dotfile not permitted in single-skill release zip `{skill_name}`: {rel}")
        entries.append((f"{skill_name}/{rel}", p))
    for legal_name in ("LICENSE", "LICENSE-EXCEPTIONS.md", "NOTICE"):
        legal_fp = REPO_ROOT / legal_name
        if not legal_fp.is_file():
            raise FileNotFoundError(f"Required legal file missing for single-skill release zip: {legal_fp}")
        entries.append((f"{skill_name}/{legal_name}", legal_fp))
    return sorted(entries, key=lambda kv: kv[0])


def _collect_entries_for_cowork() -> list[tuple[str, pathlib.Path]]:
    entries: list[tuple[str, pathlib.Path]] = []
    for fixed_rel in (".claude-plugin/plugin.json", "LICENSE", "LICENSE-EXCEPTIONS.md", "NOTICE"):
        fp = REPO_ROOT / pathlib.Path(*fixed_rel.split("/"))
        if not fp.is_file():
            raise FileNotFoundError(f"Required Cowork bundle file missing: {fp}")
        entries.append((fixed_rel, fp))

    for skill_name in ("cummings-notes-asynchronous", "cummings-notes-synchronous"):
        skill_dir = REPO_ROOT / "skills" / skill_name
        for p in sorted(skill_dir.rglob("*")):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            if any(seg.startswith(".") for seg in p.relative_to(skill_dir).parts):
                continue
            rel = p.relative_to(REPO_ROOT).as_posix()
            entries.append((rel, p))

    return sorted(entries, key=lambda kv: kv[0])


def _write_deterministic_zip(zip_path: pathlib.Path, entries: list[tuple[str, pathlib.Path]]) -> dict[str, Any]:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = zip_path.parent / f".tmp_{os.getpid()}_{zip_path.name}"
    try:
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for arcname, src_path in entries:
                data = _normalize_bytes(src_path)
                if len(data) >= MAX_FILE_BYTES:
                    raise ValueError(f"Archive entry `{arcname}` exceeds 5 MB limit ({len(data)} bytes).")
                zi = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
                zi.create_system = 3
                zi.compress_type = zipfile.ZIP_DEFLATED
                mode = 0o100755 if _is_exec_entry(arcname) else 0o100644
                zi.external_attr = (mode & 0xFFFF) << 16
                zf.writestr(zi, data)
            zf.fp.flush()
            os.fsync(zf.fp.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, zip_path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if tmp.exists():
            tmp.unlink()

    raw = zip_path.read_bytes()
    return {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "size_bytes": len(raw),
    }


def build_all(out_dir: pathlib.Path) -> dict[str, Any]:
    sync_res = sync_skills.sync_all(check_only=True)
    if sync_res["status"] != "OK":
        raise RuntimeError(f"Skills are out of sync with core (`tools/sync_skills.py`): {sync_res['drifts'][:5]}")

    specs = {
        f"cummings-notes-asynchronous-v{VERSION}.zip": _collect_entries_for_async_sync("cummings-notes-asynchronous"),
        f"cummings-notes-synchronous-v{VERSION}.zip": _collect_entries_for_async_sync("cummings-notes-synchronous"),
        f"cummings-notes-suite-cowork-v{VERSION}.zip": _collect_entries_for_cowork(),
    }

    artifacts: dict[str, dict[str, Any]] = {}
    sum_lines: list[str] = []
    for name in sorted(specs):
        info = _write_deterministic_zip(out_dir / name, specs[name])
        artifacts[name] = info
        sum_lines.append(f"{info['sha256']}  {name}\n")

    sums_path = out_dir / "SHA256SUMS.txt"
    sums_path.write_bytes("".join(sum_lines).encode("utf-8"))
    return {
        "schema_version": "2.0",
        "version": VERSION,
        "artifacts": artifacts,
        "sha256sums": str(sums_path),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build deterministic release zips & manage RELEASE_CHECKSUMS.json.")
    parser.add_argument("--out-dir", default=str(REPO_ROOT / "dist"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write-manifest", action="store_true", help="Write repo-root RELEASE_CHECKSUMS.json.")
    group.add_argument("--verify-manifest", action="store_true", help="Verify built zips byte-match RELEASE_CHECKSUMS.json.")
    args = parser.parse_args(argv)

    out_dir = pathlib.Path(args.out_dir).resolve()
    built = build_all(out_dir)

    manifest_path = REPO_ROOT / "RELEASE_CHECKSUMS.json"
    if args.write_manifest:
        manifest_payload = {
            "schema_version": "2.0",
            "version": built["version"],
            "artifacts": built["artifacts"],
        }
        manifest_path.write_bytes((json.dumps(manifest_payload, indent=2) + "\n").encode("utf-8"))

    if args.verify_manifest:
        if not manifest_path.is_file():
            print(json.dumps({"status": "FAILED", "error": "RELEASE_CHECKSUMS.json missing."}, indent=2))
            return 1
        expected = json.loads(manifest_path.read_text("utf-8"))
        if expected.get("artifacts") != built["artifacts"]:
            print(json.dumps({
                "status": "FAILED",
                "error": "Release checksum mismatch against RELEASE_CHECKSUMS.json.",
                "expected": expected.get("artifacts"),
                "actual": built["artifacts"],
            }, indent=2))
            return 1

    print(json.dumps({
        "schema_version": "2.0",
        "command": "build_release",
        "status": "OK",
        "out_dir": str(out_dir),
        "artifacts": built["artifacts"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

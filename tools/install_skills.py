#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Multi-platform installer for the Cummings Notes Suite (local-first & SHA-256 verified remote)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import shutil
import stat
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from typing import Any

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_REPO_SLUG = "siddhesh-sinha-ug-official1/cummings-notes-skill"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_VER_TAG_RE = re.compile(r"^v?[0-9A-Za-z._-]+$")
_WIN_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

try:
    sys.path.insert(0, str(REPO_ROOT / "core"))
    from cummings_notes import io_safe as _io_safe  # type: ignore
except ImportError:
    _io_safe = None


def _configure_stdio() -> None:
    if _io_safe is not None:
        _io_safe.configure_stdio()
        return
    for sname in ("stdout", "stderr"):
        st = getattr(sys, sname, None)
        if st is not None and hasattr(st, "reconfigure"):
            try:
                st.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _safe_print(text: str) -> None:
    if _io_safe is not None:
        _io_safe.safe_print(text)
        return
    try:
        print(text, flush=True)
    except BrokenPipeError:
        pass


def _safe_extract_zip_standalone(zip_path: pathlib.Path, dest_dir: pathlib.Path, *, max_bytes: int = 250 * 1024 * 1024, max_files: int = 5000) -> None:
    if _io_safe is not None:
        _io_safe.safe_extract_zip(zip_path, dest_dir, max_bytes=max_bytes, max_files=max_files)
        return
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    seen_lower: set[str] = set()
    total = 0
    count = 0
    with zipfile.ZipFile(zip_path, mode="r") as zf:
        infolist = zf.infolist()
        if len(infolist) > max_files * 2:
            raise ValueError("Archive exceeds entry count cap.")
        for info in infolist:
            umode = (info.external_attr >> 16) & 0o170000
            if info.is_dir():
                if umode not in (0, stat.S_IFDIR):
                    raise ValueError(f"Unsafe directory mode in archive: {info.filename}")
                continue
            if umode != 0 and umode != stat.S_IFREG:
                raise ValueError(f"Unsafe non-regular file in archive: {info.filename}")
            count += 1
            if count > max_files:
                raise ValueError("Archive exceeds file count cap.")
            raw = info.filename
            if not raw or "\x00" in raw or "\\" in raw or ":" in raw or raw.startswith("/"):
                raise ValueError(f"Unsafe archive entry path: {raw}")
            rel = pathlib.PurePosixPath(raw)
            if rel.is_absolute() or ".." in rel.parts or not rel.parts:
                raise ValueError(f"Zip-Slip blocked: {raw}")
            for seg in rel.parts:
                if seg.endswith((".", " ")) or seg.split(".", 1)[0].upper() in _WIN_RESERVED:
                    raise ValueError(f"Unsafe archive path segment: {raw}")
            folded = rel.as_posix().lower()
            if folded in seen_lower:
                raise ValueError(f"Case-insensitive collision in archive: {raw}")
            seen_lower.add(folded)
            out_p = (dest_root / pathlib.Path(*rel.parts)).resolve()
            if not out_p.is_relative_to(dest_root):
                raise ValueError(f"Zip-Slip target escape blocked: {raw}")
            out_p.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as sf, out_p.open("wb") as df:
                while True:
                    chunk = sf.read(65536)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise ValueError("Archive exceeds max decompressed size.")
                    df.write(chunk)


class _HttpsOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        parsed = urllib.parse.urlparse(newurl)
        if parsed.scheme.lower() != "https":
            raise RuntimeError(f"Blocked non-HTTPS redirect target: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _target_dirs(home: pathlib.Path) -> dict[str, pathlib.Path]:
    return {
        "agy": home / ".gemini" / "antigravity" / "skills",
        "agy-plugin": home / ".gemini" / "antigravity" / "plugins" / "cummings-notes-suite",
        "claude": home / ".claude" / "skills",
        "codex": home / ".codex" / "skills",
        "cursor": home / ".cursor" / "skills",
        "gemini-cli": home / ".gemini" / "skills",
        "windsurf": home / ".codeium" / "windsurf" / "skills",
        "opencode": home / ".config" / "opencode" / "skills",
    }


def _detect_auto_targets(home: pathlib.Path) -> list[str]:
    probes = {
        "agy": home / ".gemini" / "antigravity",
        "claude": home / ".claude",
        "codex": home / ".codex",
        "cursor": home / ".cursor",
        "gemini-cli": home / ".gemini",
        "windsurf": home / ".codeium" / "windsurf",
        "opencode": home / ".config" / "opencode",
    }
    found = [name for name, path in probes.items() if path.exists()]
    return found or ["agy"]


def _selected_skill_names(skills_opt: str) -> list[str]:
    if skills_opt == "async":
        return ["cummings-notes-asynchronous"]
    if skills_opt == "sync":
        return ["cummings-notes-synchronous"]
    return ["cummings-notes-asynchronous", "cummings-notes-synchronous"]


def _replace_with_ntfs_retry(src: pathlib.Path, dst: pathlib.Path) -> None:
    max_attempts = 8 if os.name == "nt" else 1
    for attempt in range(max_attempts):
        try:
            os.replace(str(src), str(dst))
            return
        except PermissionError:
            if attempt + 1 >= max_attempts:
                raise
            import time as _time
            _time.sleep(0.02 * (attempt + 1))


def _atomic_swap_tree(src: pathlib.Path, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    stage = dst.parent / f".stage_{os.getpid()}_{dst.name}"
    bak = dst.parent / f".bak_{os.getpid()}_{dst.name}"
    if stage.exists():
        shutil.rmtree(stage)
    if bak.exists():
        shutil.rmtree(bak)
    shutil.copytree(src, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
    moved_old = False
    try:
        if dst.exists():
            _replace_with_ntfs_retry(dst, bak)
            moved_old = True
        _replace_with_ntfs_retry(stage, dst)
    except Exception:
        if moved_old and bak.exists() and not dst.exists():
            _replace_with_ntfs_retry(bak, dst)
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    else:
        if bak.exists():
            shutil.rmtree(bak, ignore_errors=True)


def _install_local(
    target: str,
    dest_root: pathlib.Path,
    skill_names: list[str],
    *,
    check_only: bool,
) -> dict[str, Any]:
    local_skills = REPO_ROOT / "skills"
    if not local_skills.is_dir():
        raise FileNotFoundError(f"Local skills directory missing: {local_skills}")

    if target == "agy-plugin":
        needed_files = ["plugin.json", "LICENSE", "LICENSE-EXCEPTIONS.md", "NOTICE"]
        installed_paths = [str(dest_root / f) for f in needed_files] + [str(dest_root / "skills" / s) for s in skill_names]
        if not check_only:
            with tempfile.TemporaryDirectory(prefix="cummings_inst_") as td:
                stage = pathlib.Path(td) / "plugin"
                stage.mkdir(parents=True)
                for fn in needed_files:
                    fp = REPO_ROOT / fn
                    if fp.is_file():
                        shutil.copy2(fp, stage / fn)
                (stage / "skills").mkdir(parents=True)
                for s in skill_names:
                    shutil.copytree(local_skills / s, stage / "skills" / s, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
                _atomic_swap_tree(stage, dest_root)
        return {"target": target, "source": "local", "dest": str(dest_root), "skills": skill_names, "paths": installed_paths}

    if not check_only:
        dest_root.mkdir(parents=True, exist_ok=True)
        for s in skill_names:
            _atomic_swap_tree(local_skills / s, dest_root / s)
    return {
        "target": target,
        "source": "local",
        "dest": str(dest_root),
        "skills": skill_names,
        "paths": [str(dest_root / s) for s in skill_names],
    }


def _load_expected_checksums(checksum_file: pathlib.Path | None) -> dict[str, str]:
    manifest_p = checksum_file or (REPO_ROOT / "RELEASE_CHECKSUMS.json")
    if not manifest_p.is_file():
        return {}
    raw = manifest_p.read_text("utf-8").strip()
    if manifest_p.suffix.lower() == ".json":
        data = json.loads(raw)
        arts = data.get("artifacts", {})
        return {k: str(v.get("sha256", "")).lower() for k, v in arts.items() if isinstance(v, dict) and v.get("sha256")}
    out: dict[str, str] = {}
    for ln in raw.splitlines():
        parts = ln.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            out[pathlib.Path(parts[1]).name] = parts[0].lower()
    return out


def _download_verified_zip(url: str, expected_sha256: str, dest_zip: pathlib.Path) -> None:
    if not url.lower().startswith("https://"):
        raise RuntimeError(f"Refusing non-HTTPS download URL: {url}")
    opener = urllib.request.build_opener(_HttpsOnlyRedirectHandler)
    req = urllib.request.Request(url, headers={"User-Agent": "cummings-notes-installer/2.0"})
    total = 0
    hasher = hashlib.sha256()
    with opener.open(req, timeout=60) as resp, open(dest_zip, "wb") as fh:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise RuntimeError(f"Download exceeds {MAX_DOWNLOAD_BYTES // (1024 * 1024)} MB safety cap.")
            hasher.update(chunk)
            fh.write(chunk)
    actual = hasher.hexdigest().lower()
    if actual != expected_sha256.lower():
        raise RuntimeError(f"SHA-256 verification failed for `{url}`: expected {expected_sha256}, got {actual}.")


def _install_remote(
    target: str,
    dest_root: pathlib.Path,
    skill_names: list[str],
    *,
    version: str,
    repo_slug: str,
    checksums: dict[str, str],
    check_only: bool,
) -> dict[str, Any]:
    if target == "agy-plugin":
        raise RuntimeError(
            "Remote `--target agy-plugin` is unsupported because release zips omit `plugin.json`. "
            "Clone the repo and run local `--target agy-plugin`, or use `--remote --target agy` for skills."
        )
    if not _REPO_SLUG_RE.match(repo_slug) or ".." in repo_slug:
        raise ValueError(f"Invalid --repo slug format (expected owner/repo): {repo_slug}")
    if not _VER_TAG_RE.match(version) or ".." in version:
        raise ValueError(f"Invalid --version tag format: {version}")
    ver_tag = version if version.startswith("v") else f"v{version}"
    ver_clean = ver_tag.lstrip("v")

    if not checksums:
        raise RuntimeError(
            "Fail-closed remote install: no checksum manifest provided. Pass `--checksum-file PATH` "
            "or run from a repo checkout containing `RELEASE_CHECKSUMS.json`."
        )

    installed_paths: list[str] = []
    with tempfile.TemporaryDirectory(prefix="cummings_remote_") as td:
        td_p = pathlib.Path(td)
        for s in skill_names:
            zip_name = f"{s}-v{ver_clean}.zip"
            exp_sha = checksums.get(zip_name)
            if not exp_sha:
                raise RuntimeError(f"Fail-closed remote install: missing SHA-256 entry for `{zip_name}`.")
            url = f"https://github.com/{repo_slug}/releases/download/{ver_tag}/{zip_name}"
            final_dst = dest_root / s
            if check_only:
                installed_paths.append(str(final_dst))
                continue
            zip_p = td_p / zip_name
            _download_verified_zip(url, exp_sha, zip_p)
            extract_dir = td_p / f"ext_{s}"
            _safe_extract_zip_standalone(zip_p, extract_dir)
            src_sub = extract_dir / s
            if not src_sub.is_dir():
                src_sub = extract_dir
            _atomic_swap_tree(src_sub, final_dst)
            installed_paths.append(str(final_dst))

    return {"target": target, "source": "remote", "dest": str(dest_root), "skills": skill_names, "paths": installed_paths}


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Install Cummings Notes Suite skills/plugins.")
    parser.add_argument(
        "--target",
        choices=("auto", "agy", "agy-plugin", "claude", "claude-plugin", "codex", "cursor", "gemini-cli", "windsurf", "opencode"),
        default="auto",
    )
    parser.add_argument("--dir", default=None, help="Explicit install directory override.")
    parser.add_argument("--skills", choices=("both", "async", "sync"), default="both")
    parser.add_argument("--version", default="v2.0.0")
    parser.add_argument("--repo", default=DEFAULT_REPO_SLUG)
    parser.add_argument("--checksum-file", default=None)
    parser.add_argument("--remote", action="store_true", help="Force remote release download instead of local repo copy.")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)

    if args.target == "claude-plugin":
        _safe_print(json.dumps({
            "schema_version": "2.0",
            "command": "install_skills",
            "target": "claude-plugin",
            "mode": "instructions_only",
            "status": "OK",
            "files_written": 0,
            "commands": [
                f"/plugin marketplace add {args.repo}",
                "/plugin install cummings-notes-suite@cummings-notes-marketplace",
                "claude --plugin-dir <path-to-repo>",
            ],
            "note": "Claude Code plugins install natively via the Claude commands above; no local files were modified.",
        }, indent=2))
        return 0

    home = pathlib.Path(os.environ.get("HOME") or pathlib.Path.home()).resolve()
    target_map = _target_dirs(home)
    skill_names = _selected_skill_names(args.skills)

    if args.dir:
        targets_to_run = [("custom", pathlib.Path(args.dir).resolve())]
    elif args.target == "auto":
        targets_to_run = [(t, target_map[t]) for t in _detect_auto_targets(home)]
    else:
        targets_to_run = [(args.target, target_map[args.target])]

    use_local = (REPO_ROOT / "skills").is_dir() and not args.remote
    checksum_p = pathlib.Path(args.checksum_file).resolve() if args.checksum_file else None
    checksums = _load_expected_checksums(checksum_p)

    results: list[dict[str, Any]] = []
    try:
        for tgt_name, dest in targets_to_run:
            if use_local:
                results.append(_install_local(tgt_name, dest, skill_names, check_only=args.check_only))
            else:
                results.append(_install_remote(
                    tgt_name, dest, skill_names,
                    version=args.version, repo_slug=args.repo, checksums=checksums, check_only=args.check_only,
                ))
    except Exception as err:
        _safe_print(json.dumps({
            "schema_version": "2.0",
            "command": "install_skills",
            "status": "FAILED",
            "error": str(err),
        }, indent=2))
        return 1

    _safe_print(json.dumps({
        "schema_version": "2.0",
        "command": "install_skills",
        "status": "OK",
        "check_only": args.check_only,
        "installations": results,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

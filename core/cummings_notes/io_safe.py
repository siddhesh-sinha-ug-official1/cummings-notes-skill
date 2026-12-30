# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (c) 2026 Siddhesh Sinha (@siddhesh-sinha-ug-official1).
"""Safe I/O, Zip-Slip/bomb guards, path containment, streaming media inspection,
atomic NTFS writes, hashing, escaping, and UTF-8 + UTF-16LE PII scanning."""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import pathlib
import random
import re
import signal
import stat
import struct
import sys
import threading
import time
import uuid
import zipfile
from typing import Any, Sequence

_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.Lock] = {}


def _lock_for_path(path: pathlib.Path) -> threading.Lock:
    key = os.path.normcase(os.path.abspath(str(path)))
    with _PATH_LOCKS_GUARD:
        lk = _PATH_LOCKS.get(key)
        if lk is None:
            if len(_PATH_LOCKS) > 4096:
                _PATH_LOCKS.clear()
            lk = threading.Lock()
            _PATH_LOCKS[key] = lk
        return lk

ALLOWED_ASSET_ROOT_NAMES = ("_assets", "assets")

WINDOWS_RESERVED_STEMS = {
    "CON", "PRN", "AUX", "NUL",
    "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
    "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
}

WORKSPACE_INPUT_EXTS = {
    ".tex", ".typ", ".sty", ".ist", ".bib", ".cls",
    ".png", ".jpg", ".jpeg", ".pdf", ".svg", ".eps",
}
WORKSPACE_SKIP_DIRS = {"build", "db", "work", "previews", "__pycache__", ".git"}

GENERIC_OS_USERS = {
    "runner", "runneradmin", "ubuntu", "root", "admin",
    "administrator", "user", "default", "containeradministrator",
}

HOME_PATH_TEXT_PATTERNS = (
    ("Windows home path", re.compile(r"(?i)(?<![A-Za-z0-9_])[a-z]:[\\/]+users[\\/]+[^\\/\s\"'<>|\[]+")),
    ("macOS home path", re.compile(r"(?<![A-Za-z0-9_])/Users/[^/\s\"'<>|\[]+")),
    ("Linux home path", re.compile(r"(?<![A-Za-z0-9_])/home/[^/\s\"'<>|\[]+")),
)

HOME_PATH_RAW_STRINGS = (
    r"(?i)(?<![A-Za-z0-9_])[a-z]:[\\/]+users[\\/]+[^\\/\s\"'<>|\[]+",
    r"(?<![A-Za-z0-9_])/Users/[^/\s\"'<>|\[]+",
    r"(?<![A-Za-z0-9_])/home/[^/\s\"'<>|\[]+",
)


def configure_stdio() -> None:
    """Force UTF-8 stdout/stderr replacement and safe POSIX SIGPIPE handling."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if hasattr(signal, "SIGPIPE"):
        try:
            signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        except Exception:
            pass


def safe_print(text: str) -> None:
    """Print to stdout handling broken pipes gracefully."""
    try:
        print(text, flush=True)
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass


def read_text_safe(path: pathlib.Path) -> str:
    """Read UTF-8 text stripping any leading UTF-8 BOM cleanly."""
    return path.read_text(encoding="utf-8-sig", errors="replace")


def atomic_write_text(path: pathlib.Path, content: str) -> None:
    """Normalize LF endings and atomically replace target file with fsync + NTFS backoff."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    tmp = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
            fh.flush()
            os.fsync(fh.fileno())
        max_attempts = 12 if os.name == "nt" else 1
        with _lock_for_path(path):
            for attempt in range(max_attempts):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:
                    if attempt + 1 >= max_attempts:
                        raise
                    time.sleep(min(0.25, 0.008 * (1.6 ** attempt)) + random.uniform(0.0, 0.015))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def atomic_write_json(path: pathlib.Path, data: Any) -> None:
    """Serialize compact indented JSON atomically with LF endings."""
    atomic_write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def find_assets_dir() -> pathlib.Path:
    """Locate bundled `_assets` (styles & typst) uniformly across core, wheels, and skills."""
    here = pathlib.Path(__file__).resolve()
    cands = (
        here.parent / "_assets",
        here.parent.parent / "assets",
        here.parent.parent.parent / "assets",
    )
    for c in cands:
        if c.is_dir():
            return c
    raise FileNotFoundError(f"Unable to locate Cummings `_assets` directory near {here}")


def _assert_no_symlinks(target: pathlib.Path, root: pathlib.Path) -> None:
    """Walk components from resolved root toward target ensuring zero symlinks."""
    cur = root
    try:
        rel_parts = target.relative_to(root).parts
    except ValueError as exc:
        raise ValueError(f"Path {target} escapes root {root}") from exc
    for part in rel_parts:
        cur = cur / part
        if cur.exists() and cur.is_symlink():
            raise ValueError(f"Symlink traversal blocked: {cur}")


def resolve_contained_path(
    base_dir: pathlib.Path,
    rel_path: str | pathlib.Path,
    *,
    input_root: pathlib.Path,
) -> pathlib.Path:
    """Resolve `rel_path` strictly inside `input_root` without symlinks or drive escapes."""
    raw = str(rel_path).strip()
    if not raw or "\x00" in raw:
        raise ValueError("Empty or NUL-containing path blocked")
    if ":" in raw or raw.startswith(("/", "\\")):
        raise ValueError(f"Absolute, drive-prefixed, or alternate-data-stream path blocked: {raw}")

    norm_raw = raw.replace("\\", "/")
    parts = [p for p in norm_raw.split("/") if p not in ("", ".")]

    root_res = input_root.resolve()
    base_res = base_dir.resolve()
    if not base_res.is_relative_to(root_res):
        raise ValueError(f"Base directory {base_res} escapes input root {root_res}")

    # Check unresolved path components for symlinks BEFORE .resolve() dereferences them
    unresolved = base_res
    for seg in parts:
        unresolved = unresolved / seg
        if unresolved.is_symlink():
            raise ValueError(f"Symlink traversal blocked: {unresolved}")

    cand = unresolved.resolve() if parts else base_res
    if not cand.is_relative_to(root_res):
        raise ValueError(f"Path traversal outside input root blocked: {rel_path}")
    _assert_no_symlinks(cand, root_res)
    return cand


def _validate_zip_member_path(raw_name: str, seen_lower: set[str]) -> pathlib.PurePosixPath:
    if not raw_name or "\x00" in raw_name:
        raise ValueError("Unsafe empty or NUL zip entry name")
    if "\\" in raw_name or ":" in raw_name or raw_name.startswith("/"):
        raise ValueError(f"Unsafe archive path (backslash, drive prefix, or root): {raw_name}")
    if len(raw_name) > 180:
        raise ValueError(f"Archive path exceeds safe length limit (180 chars): {raw_name}")
    rel = pathlib.PurePosixPath(raw_name)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"Zip-Slip parent traversal blocked: {raw_name}")
    if not rel.parts or all(seg in ("", ".") for seg in rel.parts):
        raise ValueError(f"Unsafe empty or current-directory archive entry: {raw_name}")
    for seg in rel.parts:
        if not seg or seg == ".":
            continue
        if seg.endswith((".", " ")):
            raise ValueError(f"Unsafe trailing dot/space archive segment: {raw_name}")
        if len(seg) > 120:
            raise ValueError(f"Archive segment exceeds 120 chars: {raw_name}")
        stem = seg.split(".", 1)[0].upper()
        if stem in WINDOWS_RESERVED_STEMS:
            raise ValueError(f"Windows reserved device name blocked in archive: {raw_name}")
    folded = rel.as_posix().lower()
    if folded in seen_lower:
        raise ValueError(f"Case-insensitive collision detected in archive: {raw_name}")
    seen_lower.add(folded)
    return rel


def safe_extract_zip(
    zip_path: pathlib.Path,
    dest_dir: pathlib.Path,
    *,
    max_bytes: int = 250 * 1024 * 1024,
    max_files: int = 5000,
) -> list[pathlib.Path]:
    """Safely extract zip archive enforcing boundary, Unix file mode, case, and size caps."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted: list[pathlib.Path] = []
    seen_lower: set[str] = set()
    seen_dirs_lower: set[str] = set()
    seen_implicit_dirs_lower: set[str] = set()
    total_bytes = 0
    file_count = 0

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        infolist = zf.infolist()
        if len(infolist) > max_files * 2:
            raise ValueError(f"Archive exceeds maximum allowed entry count ({max_files * 2})")
        for info in infolist:
            unix_mode = (info.external_attr >> 16) & 0o170000
            if unix_mode != 0:
                if info.is_dir():
                    if unix_mode not in (0, stat.S_IFDIR):
                        raise ValueError(f"Non-directory Unix mode {oct(unix_mode)} on dir entry {info.filename}")
                elif unix_mode != stat.S_IFREG:
                    raise ValueError(f"Unsafe non-regular Unix file mode {oct(unix_mode)} blocked: {info.filename}")

            if info.is_dir():
                clean_dir = info.filename.rstrip("/")
                if not clean_dir or clean_dir == ".":
                    raise ValueError(f"Unsafe directory archive entry: {info.filename}")
                dir_rel = _validate_zip_member_path(clean_dir, seen_dirs_lower)
                if dir_rel.as_posix().lower() in seen_lower:
                    raise ValueError(f"Case-insensitive file/dir collision in archive: {info.filename}")
                for parent_p in dir_rel.parents:
                    ps = parent_p.as_posix().lower()
                    if ps != ".":
                        if ps in seen_lower:
                            raise ValueError(f"Case-insensitive file/parent collision in archive: {info.filename}")
                        seen_implicit_dirs_lower.add(ps)
                continue

            file_count += 1
            if file_count > max_files:
                raise ValueError(f"Archive exceeds maximum allowed file count ({max_files})")

            rel = _validate_zip_member_path(info.filename, seen_lower)
            folded_file = rel.as_posix().lower()
            if folded_file in seen_dirs_lower or folded_file in seen_implicit_dirs_lower:
                raise ValueError(f"Case-insensitive dir/file collision in archive: {info.filename}")
            for parent_p in rel.parents:
                ps = parent_p.as_posix().lower()
                if ps != ".":
                    if ps in seen_lower:
                        raise ValueError(f"Case-insensitive file/parent collision in archive: {info.filename}")
                    seen_implicit_dirs_lower.add(ps)
            out_path = (dest_root / pathlib.Path(*rel.parts)).resolve()
            if not out_path.is_relative_to(dest_root):
                raise ValueError(f"Zip-Slip canonical target escape blocked: {info.filename}")

            out_path.parent.mkdir(parents=True, exist_ok=True)
            chunk_size = 64 * 1024
            try:
                with zf.open(info, "r") as src_f, out_path.open("wb") as dst_f:
                    while True:
                        chunk = src_f.read(chunk_size)
                        if not chunk:
                            break
                        total_bytes += len(chunk)
                        if total_bytes > max_bytes:
                            raise ValueError(f"Archive exceeds decompressed size limit ({max_bytes} bytes)")
                        dst_f.write(chunk)
            except Exception:
                if out_path.exists():
                    try:
                        out_path.unlink()
                    except OSError:
                        pass
                raise
            extracted.append(out_path)

    return extracted


def read_image_size(path: pathlib.Path) -> tuple[int, int] | None:
    """Read pixel `(width, height)` via bounded streaming reads (<= 64 KB buffer per header)."""
    try:
        with path.open("rb") as fh:
            head = fh.read(65536)
            if len(head) < 10:
                return None

            # PNG
            if len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
                w, h = struct.unpack(">II", head[16:24])
                return (int(w), int(h))

            # GIF
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return (int(w), int(h))

            # WebP VP8X / VP8 / VP8L
            if len(head) >= 30 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                chunk = head[12:16]
                if chunk == b"VP8X":
                    w = 1 + int.from_bytes(head[24:27], "little")
                    h = 1 + int.from_bytes(head[27:30], "little")
                    return (w, h)
                if chunk == b"VP8 " and head[23:26] == b"\x9d\x01\x2a":
                    w, h = struct.unpack("<HH", head[26:30])
                    return (w & 0x3FFF, h & 0x3FFF)
                if chunk == b"VP8L" and len(head) >= 25:
                    b0, b1, b2, b3 = head[21:25]
                    w = 1 + (((b1 & 0x3F) << 8) | b0)
                    h = 1 + (((b3 & 0x0F) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
                    return (w, h)

            # JPEG streaming marker traversal (bounds memory & handles large EXIF blocks)
            if head[:2] == b"\xff\xd8":
                fh.seek(2)
                for _ in range(64):
                    b = fh.read(1)
                    while b == b"\xff":
                        m_b = fh.read(1)
                        if not m_b:
                            return None
                        marker = m_b[0]
                        if marker == 0xFF:
                            continue
                        break
                    else:
                        if not b:
                            return None
                        continue
                    if marker in (0xD8, 0xD9, 0x00) or (0xD0 <= marker <= 0xD7):
                        continue
                    len_bytes = fh.read(2)
                    if len(len_bytes) < 2:
                        return None
                    seg_len = struct.unpack(">H", len_bytes)[0]
                    if seg_len < 2:
                        return None
                    if marker in (
                        0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                        0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
                    ) and seg_len >= 7:
                        sof = fh.read(5)
                        if len(sof) < 5:
                            return None
                        h, w = struct.unpack(">HH", sof[1:5])
                        return (int(w), int(h))
                    fh.seek(seg_len - 2, os.SEEK_CUR)
                return None
    except OSError:
        return None
    return None


def sha256_file(path: pathlib.Path) -> str:
    """Compute hex SHA-256 of a file using streaming 64 KB chunks."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def sha256_workspace_inputs(
    workspace: pathlib.Path,
    *,
    exclude_files: Sequence[str] = ("main.pdf",),
) -> dict[str, str]:
    """Recursively hash all workspace input artifacts using POSIX-relative keys."""
    ws = workspace.resolve()
    excl = {e.lower() for e in exclude_files}
    out: dict[str, str] = {}
    for p in sorted(ws.rglob("*")):
        if not p.is_file():
            continue
        rel = p.resolve().relative_to(ws.resolve())
        if any(part in WORKSPACE_SKIP_DIRS for part in rel.parts):
            continue
        rel_posix = rel.as_posix()
        if rel_posix.lower() in excl:
            continue
        if p.suffix.lower() not in WORKSPACE_INPUT_EXTS:
            continue
        out[rel_posix] = sha256_file(p)
    return out


_LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "%": r"\%",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_latex_text(s: str) -> str:
    """Strictly escape untrusted text (titles, authors, captions) for LaTeX prose."""
    return "".join(_LATEX_ESCAPES.get(ch, ch) for ch in s)


def escape_typst_string(s: str) -> str:
    """Escape a string literal inside Typst quotes while keeping UTF-8 intact."""
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "").replace("\n", "\\n")


def _encode_utf16le_substrings(literal_strs: Sequence[str]) -> list[bytes]:
    out: list[bytes] = []
    for s in literal_strs:
        if s:
            out.append(s.encode("utf-16-le"))
            out.append(s.lower().encode("utf-16-le"))
            out.append(s.upper().encode("utf-16-le"))
    return out


def scan_pii_bytes(
    root: pathlib.Path,
    extra_patterns: Sequence[str] = (),
) -> list[dict[str, Any]]:
    """Scan workspace/repo files for home-directory paths and usernames in UTF-8 & UTF-16LE."""
    skip_dirs = {".git", "__pycache__", ".pytest_cache", "dist", "build", "work"}
    skip_exts = {".pyc"}

    cur_user = ""
    try:
        cur_user = getpass.getuser().strip()
    except Exception:
        cur_user = ""
    user_pat_str: str | None = None
    user_tokens_u16: list[bytes] = []
    if len(cur_user) >= 4 and cur_user.lower() not in GENERIC_OS_USERS:
        user_pat_str = rf"(?i)[/\\]{re.escape(cur_user)}[/\\]"
        user_tokens_u16 = _encode_utf16le_substrings([f"\\{cur_user}\\", f"/{cur_user}/"])

    utf8_pats: list[tuple[str, re.Pattern[bytes]]] = [
        (label, re.compile(pat.encode("utf-8")))
        for label, pat in zip(("Windows home path", "macOS home path", "Linux home path"), HOME_PATH_RAW_STRINGS)
    ]
    if user_pat_str:
        utf8_pats.append(("Current OS username path", re.compile(user_pat_str.encode("utf-8"))))
    for ep in extra_patterns:
        if ep:
            utf8_pats.append(("Custom pattern", re.compile(re.escape(ep).encode("utf-8"))))

    # UTF-16LE literal/marker byte patterns (detects Windows home prefixes & PowerShell logs)
    u16_markers = _encode_utf16le_substrings([":\\Users\\", ":/Users/", "/Users/", "/home/"]) + user_tokens_u16 + _encode_utf16le_substrings(extra_patterns)

    findings: list[dict[str, Any]] = []
    root_res = root.resolve()

    def _scan_blob(label_prefix: str, blob: bytes) -> None:
        for label, pat in utf8_pats:
            m = pat.search(blob)
            if m:
                findings.append({"location": label_prefix, "encoding": "utf-8", "kind": label, "sample": m.group(0).decode("utf-8", "replace")[:80]})
        for marker in u16_markers:
            idx = blob.find(marker)
            if idx != -1:
                snippet = blob[max(0, idx - 8) : idx + 64].decode("utf-16-le", "replace")
                if not re.match(r"^[\\/]?home[/\\](?:runner|ubuntu|user)[\\/]", snippet, re.IGNORECASE):
                    findings.append({"location": label_prefix, "encoding": "utf-16-le", "kind": "UTF-16LE path/user marker", "sample": snippet[:80]})

    for p in sorted(root_res.rglob("*")):
        if not p.is_file():
            continue
        rel = p.resolve().relative_to(root_res)
        if any(part in skip_dirs for part in rel.parts) or p.suffix.lower() in skip_exts:
            continue
        rel_s = rel.as_posix()
        max_scan_bytes = 25 * 1024 * 1024
        if p.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(p, "r") as zf:
                    for info in zf.infolist():
                        if info.is_dir() or info.file_size > max_scan_bytes:
                            continue
                        with zf.open(info, "r") as zfh:
                            blob = zfh.read(max_scan_bytes + 1)
                        if len(blob) <= max_scan_bytes:
                            _scan_blob(f"{rel_s}:{info.filename}", blob)
            except Exception:
                continue
        else:
            try:
                if p.stat().st_size <= max_scan_bytes:
                    _scan_blob(rel_s, p.read_bytes())
            except OSError:
                continue
    return findings

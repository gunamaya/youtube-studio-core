#!/usr/bin/env python3
"""Offline release builder, strict bundle verification, and fresh installation.

Checksums detect corruption, not authenticity; acquire a trusted pinned release.
A ZIP extraction is checked as an exact bundle. A Git checkout is checked against
its tracked-file inventory, so .git metadata and untracked local reports are not
mistaken for release payload.
"""
import argparse
import json
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import studio

LIMIT = 32 * 1024 * 1024
MANIFEST = "checksums.sha256"
REQUIRED_FILES = {"VERSION", "setup.sh", "AGENT.md", "tools/studio.py", "tools/release_tools.py"}
ALLOWED_ROOT = {
    ".gitignore", "VERSION", "AGENT.md", "README.md", "CHANGELOG.md",
    "ROADMAP.md", "SECURITY.md", "SETUP_PROMPT.md", "SOURCE_MAP.md",
    "TEST_REPORT.md", "setup.sh", MANIFEST,
}
ALLOWED_DIR = {
    "config", "dashboard", "docs", "packs", "profiles", "schemas",
    "skills", "templates", "tests", "tools", "workflows", ".github",
}


def allowed(name):
    p = PurePosixPath(name)
    studio.require(
        name == p.as_posix()
        and not p.is_absolute()
        and ".." not in p.parts
        and "\\" not in name
        and ":" not in name
        and all(re.fullmatch(r"[A-Za-z0-9_.-]+", part) for part in p.parts),
        "unsafe release path",
    )
    studio.require(
        (len(p.parts) == 1 and name in ALLOWED_ROOT)
        or (len(p.parts) > 1 and p.parts[0] in ALLOWED_DIR),
        "unapproved release path: " + name,
    )
    studio.require(
        not any(
            part.startswith(".env")
            or part in ("__pycache__", "node_modules", ".git")
            for part in p.parts
        )
        and p.suffix.lower() not in {".pyc", ".pem", ".key", ".p12", ".mp4", ".wav", ".zip"},
        "excluded release content",
    )
    if p.parts[0] == "config":
        studio.require(
            name in ("config/channel.example.json", "config/capabilities.example.json"),
            "live config excluded",
        )
    return p


def entries(root):
    root = Path(root)
    raw = studio.safe(root, MANIFEST).read_text(encoding="utf-8")
    found = {}
    for line in raw.splitlines():
        m = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        studio.require(m, "invalid checksum record")
        digest, name = m.groups()
        allowed(name)
        studio.require(
            name != MANIFEST and name.casefold() not in {k.casefold() for k in found},
            "duplicate or recursive checksum entry",
        )
        f = studio.safe(root, name)
        studio.require(f.is_file() and not f.is_symlink() and studio.digest(f) == digest,
                       "checksum mismatch: " + name)
        found[name] = digest
    studio.require(
        REQUIRED_FILES <= set(found),
        "required release files missing",
    )
    return found


def verify_directory(root):
    """Verify an extracted release bundle: every file must be in the manifest."""
    root = Path(root)
    listed = entries(root)
    actual = set()
    for f in root.rglob("*"):
        studio.require(not f.is_symlink(), "symlink in extracted bundle")
        if f.is_file():
            actual.add(f.relative_to(root).as_posix())
    studio.require(
        actual == set(listed) | {MANIFEST},
        "unexpected or missing files in extracted bundle",
    )
    return {
        "mode": "release-bundle",
        "version": (root / "VERSION").read_text(encoding="utf-8").strip(),
        "files": len(actual),
        "manifest_sha256": studio.digest(root / MANIFEST),
    }


WORKSPACE_EXCLUDED_DIRS = {"episodes", "state", "logs", "node_modules", "__pycache__"}
WORKSPACE_EXCLUDED_CONFIG = {"config/channel.json", "config/capabilities.json"}


def is_workspace_artifact(name):
    """Recognise only documented local runtime files that must never enter a release."""
    path = PurePosixPath(name)
    return (
        any(part in WORKSPACE_EXCLUDED_DIRS for part in path.parts)
        or name in WORKSPACE_EXCLUDED_CONFIG
        or any(part == ".env" or part.startswith(".env.") for part in path.parts)
        or path.suffix.lower() in {".pyc", ".mp4", ".wav"}
    )


def verify_build_source(root):
    """Verify manifest content and reject unknown extras, while excluding known workspace state."""
    root = Path(root)
    studio.require(root.is_dir() and not root.is_symlink(), "build source must be a regular directory")
    listed = entries(root)
    expected = set(listed) | {MANIFEST}
    for item in root.rglob("*"):
        studio.require(not item.is_symlink(), "symlink in build source")
        if item.is_dir():
            continue
        name = item.relative_to(root).as_posix()
        if name in expected:
            continue
        studio.require(item.is_file(), "unsupported build source entry: " + name)
        studio.require(is_workspace_artifact(name), "unexpected source file: " + name)
    return {
        "mode": "build-source",
        "version": (root / "VERSION").read_text(encoding="utf-8").strip(),
        "files": len(listed),
        "workspace_artifacts_excluded": True,
    }


def tracked_files(root):
    """Return Git's tracked paths; untracked workspace artefacts are not release files."""
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        check=False,
        capture_output=True,
    )
    studio.require(result.returncode == 0, "cannot read Git tracked-file inventory")
    return {item.decode("utf-8") for item in result.stdout.split(b"\0") if item}


def regenerate_checksums(root):
    """Regenerate a Git release manifest from the tracked working-tree files."""
    root = Path(root)
    git_meta = root / ".git"
    studio.require(git_meta.exists() and not git_meta.is_symlink(), "Git checkout required")
    tracked = tracked_files(root)
    studio.require((REQUIRED_FILES | {MANIFEST}) <= tracked, "required release files missing")
    names = sorted(tracked - {MANIFEST})
    studio.require(len({name.casefold() for name in names}) == len(names),
                   "duplicate checksum entry")
    rows = []
    for name in names:
        allowed(name)
        path = studio.safe(root, name)
        studio.require(path.is_file(), "tracked path is not a regular file: " + name)
        rows.append(f"{studio.digest(path)}  {name}\n")
    manifest = studio.safe(root, MANIFEST)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        candidate = Path(temp) / MANIFEST
        candidate.write_text("".join(rows), encoding="utf-8")
        candidate.replace(manifest)
    return {"checksummed_files": len(rows)}


def verify_checkout(root):
    """Verify manifest hashes and exact tracked-file parity in a Git checkout."""
    root = Path(root)
    git_meta = root / ".git"
    studio.require(not git_meta.is_symlink(), "symlinked .git metadata is not allowed")
    studio.require(git_meta.exists(), "Git metadata not found")
    listed = entries(root)
    tracked = tracked_files(root)
    expected = set(listed) | {MANIFEST}
    missing = sorted(expected - tracked)
    extra = sorted(tracked - expected)
    studio.require(
        not missing and not extra,
        "tracked files differ from release manifest; missing="
        + repr(missing[:10]) + "; unlisted=" + repr(extra[:10]),
    )
    for name in tracked:
        f = studio.safe(root, name)
        studio.require(f.is_file() and not f.is_symlink(), "tracked path is not a regular file: " + name)
    return {
        "mode": "git-checkout",
        "version": (root / "VERSION").read_text(encoding="utf-8").strip(),
        "files": len(tracked),
        "manifest_sha256": studio.digest(root / MANIFEST),
        "untracked_files_excluded": True,
    }


def verify(root):
    """Auto-detect a Git checkout; otherwise require an exact extracted bundle."""
    root = Path(root)
    git_meta = root / ".git"
    if git_meta.exists() or git_meta.is_symlink():
        return verify_checkout(root)
    return verify_directory(root)


def build(root, output):
    root = Path(root)
    output = Path(output)
    if (root / ".git").exists() or (root / ".git").is_symlink():
        verify_checkout(root)
    else:
        verify_build_source(root)
    listed = entries(root)
    studio.require(not output.exists() and not output.is_symlink(), "output exists")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        archive = Path(temp) / "release.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for name in sorted(set(listed) | {MANIFEST}):
                src = studio.safe(root, name)
                info = zipfile.ZipInfo(name, date_time=(2026, 12, 8, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | (0o755 if name == "setup.sh" else 0o644)) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(info, src.read_bytes())
        extract(archive, Path(temp) / "verify")
        with output.open("xb") as out_file, archive.open("rb") as in_file:
            shutil.copyfileobj(in_file, out_file)
    return {
        "archive_sha256": studio.digest(output),
        "files": len(listed) + 1,
        "version": (root / "VERSION").read_text(encoding="utf-8").strip(),
    }


def extract(archive, dest, expected=None):
    archive = Path(archive)
    dest = Path(dest)
    studio.require(not dest.exists() and not dest.is_symlink(), "destination already exists")
    studio.require(
        dest.parent.is_dir() and not dest.parent.is_symlink(),
        "destination parent must be an existing directory",
    )
    if expected is not None:
        studio.require(
            re.fullmatch(r"[0-9a-f]{64}", expected) and studio.digest(archive) == expected,
            "archive digest mismatch",
        )
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".studio-install-") as temp:
        root = Path(temp) / "bundle"
        root.mkdir()
        with zipfile.ZipFile(archive) as z:
            seen = set()
            total = 0
            for info in z.infolist():
                name = info.filename
                allowed(name)
                mode = info.external_attr >> 16
                studio.require(
                    not info.is_dir() and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                    and not info.flag_bits & 1,
                    "unsupported ZIP member",
                )
                studio.require(name.casefold() not in seen, "duplicate ZIP member")
                seen.add(name.casefold())
                total += info.file_size
                studio.require(total <= LIMIT and len(seen) <= 1000, "archive size/member limit exceeded")
                target = studio.safe(root, name)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                target.chmod(0o755 if name == "setup.sh" else 0o644)
        report = verify_directory(root)
        studio.require(not dest.exists() and not dest.is_symlink(), "destination appeared during extraction")
        root.rename(dest)
    return dict(report, archive_sha256=studio.digest(archive), installed_path=str(dest), external_actions=False)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    check = sub.add_parser("verify")
    check.add_argument("root")
    sub.add_parser("regenerate-checksums", help="regenerate the manifest from Git-tracked files")
    builder = sub.add_parser("build")
    builder.add_argument("output")
    installer = sub.add_parser("install")
    installer.add_argument("archive")
    installer.add_argument("destination")
    installer.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        if args.cmd == "verify":
            result = verify(args.root)
        elif args.cmd == "regenerate-checksums":
            result = regenerate_checksums(studio.ROOT)
        elif args.cmd == "build":
            result = build(studio.ROOT, args.output)
        else:
            result = extract(args.archive, args.destination, args.sha256)
        studio.out(result)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        raise SystemExit("BLOCKED: " + str(exc))


if __name__ == "__main__":
    main()

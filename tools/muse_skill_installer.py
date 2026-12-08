#!/usr/bin/env python3
"""Install the four Studio Core skills into Muse's native custom-skills layout.

This is a local filesystem adapter only. It does not call Muse APIs or claim that
muse.skill_search has indexed the installed folders.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

SKILL_NAMES = ("studio-growth", "studio-creative", "studio-production", "studio-operations")
SKILL_TITLES = {
    "studio-growth": "Studio Growth",
    "studio-creative": "Studio Creative",
    "studio-production": "Studio Production",
    "studio-operations": "Studio Operations",
}
CATEGORY = "Work and knowledge"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _within(path, root):
    return Path(path).resolve().is_relative_to(Path(root).resolve())


def _reject_symlink(path, label):
    require(not Path(path).is_symlink(), f"symlink not allowed: {label}")


def _source_revision(repo_root):
    version_file = Path(repo_root) / "VERSION"
    version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "unknown"
    try:
        revision = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        return version, "archive"
    if revision.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", revision.stdout.strip()):
        return version, "archive"
    try:
        status = subprocess.run(
            ["git", "-C", str(repo_root), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True, text=True, check=False,
        )
    except OSError:
        return version, "working-tree-state-unknown"
    if status.returncode != 0 or status.stdout.strip():
        return version, "working-tree-dirty"
    return version, revision.stdout.strip()


def _parse_source(skill_dir, studio_root, version, commit):
    name = skill_dir.name
    title = SKILL_TITLES[name]
    skill_file = skill_dir / "SKILL.md"
    _reject_symlink(skill_dir, name)
    require(skill_file.is_file() and not skill_file.is_symlink(), f"missing regular SKILL.md: {name}")
    raw = skill_file.read_text(encoding="utf-8")
    match = re.fullmatch(r"\ufeff?---\r?\n(.*?)\r?\n---\r?\n?(.*)", raw, re.DOTALL)
    require(match is not None, f"SKILL.md frontmatter missing or malformed: {name}")
    metadata = {}
    for line in match.group(1).splitlines():
        if not line.strip():
            continue
        require(":" in line, f"invalid frontmatter line in {name}: {line}")
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip().strip("\"'")
    require(metadata.get("name") == name, f"skill name mismatch: {name}")
    description = metadata.get("description", "")
    require(description, f"skill description missing: {name}")
    body = match.group(2).lstrip()
    lines = body.splitlines()
    if lines and re.fullmatch(r"#\s+" + re.escape(name), lines[0].strip(), re.IGNORECASE):
        body = "\n".join(lines[1:]).lstrip()
    require(body, f"skill body is empty: {name}")
    modules = skill_dir / "modules"
    require(modules.is_dir() and not modules.is_symlink(), f"modules directory missing: {name}")
    payload = {
        "SKILL.md": (
            f"# {title}\n"
            f"Studio root: {studio_root}\n"
            f"Studio version: {version}\n"
            f"Studio commit: {commit}\n\n{body}"
        ),
        "skill.yaml": (
            f"name: {json.dumps(name, ensure_ascii=False)}\n"
            f"title: {json.dumps(title, ensure_ascii=False)}\n"
            f"description: {json.dumps(description, ensure_ascii=False)}\n"
            f"category: {json.dumps(CATEGORY, ensure_ascii=False)}\n"
            "include_in_prompt: true\n"
        ),
    }
    module_count = 0
    for item in sorted(modules.rglob("*")):
        _reject_symlink(item, str(item))
        if item.is_dir():
            continue
        require(item.is_file() and item.suffix.lower() == ".md", f"unsupported module file: {item}")
        try:
            content = item.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"non-UTF-8 file in installed skill: {item}") from exc
        payload[item.relative_to(skill_dir).as_posix()] = content
        module_count += 1
    require(module_count > 0, f"no Markdown modules found: {name}")
    return payload

def _payload_for_repo(repo_root):
    repo_root = Path(repo_root).resolve()
    source_root = repo_root / "skills"
    require(source_root.is_dir() and not source_root.is_symlink(), "repository skills directory missing")
    version, commit = _source_revision(repo_root)
    payloads = {}
    for name in SKILL_NAMES:
        source = source_root / name
        require(_within(source, source_root), "skill source escaped repository")
        payloads[name] = _parse_source(source, repo_root, version, commit)
    return payloads

def _digest_payload(payload):
    digest = hashlib.sha256()
    for relative, content in sorted(payload.items()):
        data = content.encode("utf-8")
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(len(data).to_bytes(8, "big"))
        digest.update(data)
    return digest.hexdigest()


def _digest_directory(directory):
    directory = Path(directory)
    require(directory.is_dir() and not directory.is_symlink(), f"not a regular skill directory: {directory}")
    payload = {}
    for item in sorted(directory.rglob("*")):
        _reject_symlink(item, str(item))
        if item.is_dir():
            continue
        require(item.is_file(), f"unsupported skill entry: {item}")
        try:
            content = item.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError(f"non-UTF-8 file in installed skill: {item}") from exc
        payload[item.relative_to(directory).as_posix()] = content
    return _digest_payload(payload)


def _write_payload(directory, payload):
    directory.mkdir(parents=True, exist_ok=False)
    for relative, content in payload.items():
        target = directory / relative
        require(_within(target, directory), "generated skill path escaped staging directory")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def install(repo_root, workspace, replace=False, dry_run=False):
    repo_root = Path(repo_root).resolve()
    workspace = Path(workspace).expanduser().resolve()
    require(workspace.is_dir() and not workspace.is_symlink(), "workspace must be an existing non-symlink directory")
    payloads = _payload_for_repo(repo_root)
    target_root = workspace / "custom-skills"
    _reject_symlink(target_root, "custom-skills")
    if target_root.exists():
        require(target_root.is_dir(), "custom-skills is not a directory")
    plans = []
    for name, payload in payloads.items():
        target = target_root / name
        _reject_symlink(target, name)
        expected = _digest_payload(payload)
        if target.exists():
            current = _digest_directory(target)
            if current == expected:
                action = "unchanged"
            elif replace:
                action = "replace"
            elif dry_run:
                action = "replace_requires_approval"
            else:
                raise ValueError(f"skill already exists with different content: {name}; use --replace to back up and replace")
        else:
            current = None
            action = "install"
        plans.append({
            "name": name, "action": action, "target": target, "payload": payload,
            "installed_sha256": expected, "previous_sha256": current,
        })
    summary = [
        {
            "name": item["name"], "action": item["action"],
            "sha256": item["installed_sha256"],
            "requires_owner_approval": item["action"] in ("replace", "replace_requires_approval"),
        }
        for item in plans
    ]
    if dry_run:
        return {"dry_run": True, "skills": summary, "writes_performed": False}
    changes = [item for item in plans if item["action"] != "unchanged"]
    if not changes:
        return {"dry_run": False, "skills": summary, "idempotent": True, "transaction": None}
    target_root.mkdir(parents=True, exist_ok=True)
    backup_root = workspace / ".studio-skill-backups"
    _reject_symlink(backup_root, "backup root")
    backup_root.mkdir(parents=True, exist_ok=True)
    transaction_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    transaction_dir = backup_root / transaction_id
    transaction_dir.mkdir()
    manifest_path = transaction_dir / "transaction.json"
    records = []
    for item in changes:
        backup = transaction_dir / item["name"] if item["action"] == "replace" else None
        records.append({
            "name": item["name"], "action": item["action"],
            "backup": str(backup.relative_to(workspace)) if backup else None,
            "previous_exists": item["action"] == "replace",
            "previous_sha256": item["previous_sha256"],
            "installed_sha256": item["installed_sha256"], "state": "planned",
        })
    manifest = {
        "schema_version": 1, "transaction_id": transaction_id, "status": "applying",
        "repo_root": str(repo_root), "skills_root": str(target_root), "records": records,
    }
    _write_json(manifest_path, manifest)
    staged = {}
    try:
        for item in changes:
            stage = target_root / f".stage-{transaction_id}-{item['name']}"
            _write_payload(stage, item["payload"])
            staged[item["name"]] = stage
        for item, record in zip(changes, records):
            target = item["target"]
            if item["action"] == "replace":
                record["state"] = "backing_up"
                _write_json(manifest_path, manifest)
                os.replace(target, workspace / record["backup"])
                record["state"] = "backed_up"
                _write_json(manifest_path, manifest)
            record["state"] = "installing"
            _write_json(manifest_path, manifest)
            os.replace(staged[item["name"]], target)
            record["state"] = "applied"
            _write_json(manifest_path, manifest)
        manifest["status"] = "applied"
        _write_json(manifest_path, manifest)
    except Exception:
        for item, record in reversed(list(zip(changes, records))):
            target = item["target"]
            backup = workspace / record["backup"] if record["backup"] else None
            if target.exists() and not target.is_symlink():
                if _digest_directory(target) == record["installed_sha256"]:
                    shutil.rmtree(target)
            if backup and backup.exists() and not target.exists():
                os.replace(backup, target)
        manifest["status"] = "rolled_back_after_error"
        _write_json(manifest_path, manifest)
        raise
    finally:
        for stage in staged.values():
            if stage.exists() and not stage.is_symlink():
                shutil.rmtree(stage)
    return {
        "dry_run": False, "skills": summary, "idempotent": False,
        "transaction": str(manifest_path), "backup_root": str(transaction_dir),
    }


def verify(repo_root, workspace):
    repo_root = Path(repo_root).resolve()
    workspace = Path(workspace).expanduser().resolve()
    target_root = workspace / "custom-skills"
    payloads = _payload_for_repo(repo_root)
    results = []
    for name, payload in payloads.items():
        target = target_root / name
        _reject_symlink(target, name)
        require(target.is_dir(), f"skill not installed: {name}")
        expected = _digest_payload(payload)
        actual = _digest_directory(target)
        require(actual == expected, f"installed skill differs from source: {name}")
        results.append({"name": name, "path": str(target), "sha256": actual})
    return {
        "filesystem_verified": True,
        "native_discoverability": "must be checked with muse.skill_search in Muse",
        "skills": results,
    }


def rollback(transaction, workspace):
    workspace = Path(workspace).expanduser().resolve()
    backup_root = workspace / ".studio-skill-backups"
    _reject_symlink(backup_root, "backup root")
    transaction_path = Path(transaction)
    if not transaction_path.is_absolute():
        transaction_path = workspace / transaction_path
    _reject_symlink(transaction_path, "transaction manifest")
    require(_within(transaction_path, backup_root), "transaction manifest must be inside backup root")
    require(transaction_path.is_file(), "transaction manifest not found")
    manifest = json.loads(transaction_path.read_text(encoding="utf-8"))
    require(manifest.get("schema_version") == 1, "unsupported transaction manifest")
    if manifest.get("status") == "rolled_back":
        return {"rolled_back": True, "already_rolled_back": True, "transaction": str(transaction_path)}
    target_root = workspace / "custom-skills"
    recoverable = {"backing_up", "backed_up", "installing", "applied"}
    for record in reversed(manifest.get("records", [])):
        if record.get("state") not in recoverable:
            continue
        name = record["name"]
        require(name in SKILL_NAMES, "unknown skill in transaction")
        target = target_root / name
        _reject_symlink(target, name)
        backup = None
        if record.get("backup"):
            backup_rel = Path(record["backup"])
            require(not backup_rel.is_absolute() and ".." not in backup_rel.parts, "unsafe backup path in transaction")
            backup = workspace / backup_rel
            require(_within(backup, backup_root), "backup path escaped backup root")
            _reject_symlink(backup, f"backup for {name}")
        if target.exists():
            current = _digest_directory(target)
            if current == record["installed_sha256"]:
                shutil.rmtree(target)
            elif record.get("previous_exists") and current == record.get("previous_sha256"):
                # Crash happened before the old directory was moved to backup.
                pass
            else:
                raise ValueError(f"refusing rollback; installed skill changed after transaction: {name}")
        if record.get("previous_exists"):
            if backup is not None and backup.is_dir() and not backup.is_symlink():
                require(not target.exists(), f"rollback target unexpectedly exists: {name}")
                os.replace(backup, target)
            else:
                require(
                    target.is_dir() and _digest_directory(target) == record.get("previous_sha256"),
                    f"previous skill backup missing: {name}",
                )
        record["state"] = "rolled_back"
    manifest["status"] = "rolled_back"
    _write_json(transaction_path, manifest)
    return {"rolled_back": True, "transaction": str(transaction_path)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Install YouTube Studio Core skills into Muse's custom-skills directory.")
    sub = parser.add_subparsers(dest="command", required=True)
    install_parser = sub.add_parser("install")
    install_parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[1]))
    install_parser.add_argument("--workspace", default=str(Path.home() / "workspace"))
    install_parser.add_argument("--replace", action="store_true")
    install_parser.add_argument("--dry-run", action="store_true")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[1]))
    verify_parser.add_argument("--workspace", default=str(Path.home() / "workspace"))
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("transaction")
    rollback_parser.add_argument("--workspace", default=str(Path.home() / "workspace"))
    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            result = install(args.repo_root, args.workspace, args.replace, args.dry_run)
        elif args.command == "verify":
            result = verify(args.repo_root, args.workspace)
        else:
            result = rollback(args.transaction, args.workspace)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, UnicodeError, ValueError) as exc:
        raise SystemExit("BLOCKED: " + str(exc))


if __name__ == "__main__":
    main()

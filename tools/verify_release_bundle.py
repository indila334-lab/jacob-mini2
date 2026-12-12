#!/usr/bin/env python3
"""Offline, read-only release bundle integrity gate (no device access or secrets)."""

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path


class BundleError(ValueError):
    """Manifest or payload failed validation."""


def _safe_parts(name):
    if not isinstance(name, str) or not name or "\\" in name or "\x00" in name:
        raise BundleError("invalid relative path")
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise BundleError("invalid relative path component")
    if name.startswith("/"):
        raise BundleError("absolute paths are forbidden")
    return parts


def verify_bundle(root, manifest, budget_bytes):
    """Validate a local artifact set without writing, executing or disclosing contents.

    Expected manifest: {"schema": 1,
      "files": [{"path": "bin/program", "size": 123, "sha256": "<64 hex>"}]}
    Returns (count, total_bytes). Does not contact a column or install files.
    """
    root = Path(root)
    manifest = Path(manifest)
    if not isinstance(budget_bytes, int) or isinstance(budget_bytes, bool) or budget_bytes <= 0:
        raise BundleError("positive byte budget required")
    if root.is_symlink() or not root.is_dir():
        raise BundleError("bundle root must be a real directory")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BundleError("manifest is missing or invalid JSON") from exc
    if not isinstance(data, dict) or set(data) != {"schema", "files"} or data["schema"] != 1:
        raise BundleError("unsupported manifest schema")
    records = data["files"]
    if not isinstance(records, list) or not records:
        raise BundleError("manifest must list at least one file")

    seen = set()
    total = 0
    for record in records:
        if not isinstance(record, dict) or set(record) != {"path", "size", "sha256"}:
            raise BundleError("invalid manifest record")
        parts = _safe_parts(record["path"])
        if record["path"] in seen:
            raise BundleError("duplicate manifest path")
        seen.add(record["path"])
        size = record["size"]
        digest = record["sha256"]
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise BundleError("invalid declared size")
        if not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest):
            raise BundleError("invalid SHA256")
        total += size
        if total > budget_bytes:
            raise BundleError("bundle exceeds explicit size budget")

        candidate = root
        for part in parts:
            candidate = candidate / part
            try:
                info = os.lstat(candidate)
            except OSError as exc:
                raise BundleError("listed payload missing or inaccessible") from exc
            if stat.S_ISLNK(info.st_mode):
                raise BundleError("symlink is not allowed in release")
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            raise BundleError("payload type or size mismatch")
        h = hashlib.sha256()
        try:
            with candidate.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(chunk)
        except OSError as exc:
            raise BundleError("payload cannot be read") from exc
        if h.hexdigest() != digest:
            raise BundleError("payload SHA256 mismatch")
    return len(records), total


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--budget-bytes", type=int, required=True)
    args = parser.parse_args()
    try:
        count, size = verify_bundle(args.root, args.manifest, args.budget_bytes)
    except BundleError as exc:
        parser.exit(1, f"RELEASE_GATE=FAIL: {exc}\n")
    print(f"RELEASE_GATE=PASS FILES={count} BYTES={size} (OFFLINE_ONLY)")


if __name__ == "__main__":
    main()

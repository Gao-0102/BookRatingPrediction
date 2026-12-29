#!/usr/bin/env python
"""Download and verify the E1 MiniLM model without installing dependencies.

Uses direct HTTPS downloads (no Hugging Face lock/cache cleanup), tries the
official endpoint first and falls back to hf-mirror.com. Existing model files
are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def file_manifest(root: Path) -> list[dict]:
    rows = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".cache/"):
            continue
        rows.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return rows


def commit_from_metadata(root: Path) -> str | None:
    cache_dir = root / ".cache" / "huggingface" / "download"
    if not cache_dir.exists():
        return None
    for meta in cache_dir.rglob("*.metadata"):
        try:
            first = meta.read_text(encoding="utf-8").splitlines()[0].strip()
            if re.fullmatch(r"[0-9a-f]{40}", first):
                return first
        except (OSError, IndexError):
            continue
    return None


def probe_endpoint(endpoint: str, repo_id: str) -> tuple[bool, str | None, str | None]:
    url = f"{endpoint}/{repo_id}/resolve/main/config.json"
    try:
        r = requests.get(url, allow_redirects=False, timeout=20, stream=True)
        try:
            commit = r.headers.get("x-repo-commit")
            if not commit:
                loc = r.headers.get("location", "")
                m = re.search(r"/models/[^/]+/[^/]+/([0-9a-f]{40})/", loc)
                commit = m.group(1) if m else None
            return r.status_code in (200, 302, 307), commit, f"HTTP {r.status_code}"
        finally:
            r.close()
    except Exception as exc:  # noqa: BLE001
        return False, None, f"{type(exc).__name__}: {str(exc)[:300]}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--output-dir", required=True)
    ap.add_argument("--manifest", required=True)
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    out_dir = Path(args.output_dir).resolve()
    manifest_path = Path(args.manifest).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        print("MANIFEST_EXISTS", manifest_path, "files", len(existing.get("files", [])))
        return 0

    attempts = []
    selected_endpoint = None
    resolved_commit = commit_from_metadata(out_dir)
    missing_before = [f for f in cfg["allow_patterns"] if not (out_dir / f).is_file()]
    used_existing = not missing_before

    for endpoint in ["https://huggingface.co", "https://hf-mirror.com"]:
        ok, commit, detail = probe_endpoint(endpoint, cfg["repo_id"])
        attempts.append({"endpoint": endpoint, "probe_ok": ok, "detail": detail, "commit": commit})
        if ok:
            selected_endpoint = endpoint
            resolved_commit = resolved_commit or commit
            break
    if selected_endpoint is None:
        print("ALL_ENDPOINTS_UNREACHABLE", json.dumps(attempts, ensure_ascii=False), file=sys.stderr)
        return 1

    for rel in cfg["allow_patterns"]:
        target = out_dir / rel
        if target.is_file() and target.stat().st_size > 0:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        url = f"{selected_endpoint}/{cfg['repo_id']}/resolve/main/{rel}"
        tmp = target.with_name(target.name + ".part")
        if tmp.exists():
            print("PARTIAL_FILE_EXISTS", tmp, file=sys.stderr)
            return 1
        print("DOWNLOADING", rel, flush=True)
        with requests.get(url, stream=True, timeout=(20, 120)) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_content(1024 * 1024):
                    if chunk:
                        f.write(chunk)
        tmp.replace(target)

    missing = [f for f in cfg["allow_patterns"] if not (out_dir / f).is_file()]
    if missing:
        print("MISSING_REQUIRED_FILES", missing, file=sys.stderr)
        return 1

    files = file_manifest(out_dir)
    manifest = {
        "repo_id": cfg["repo_id"],
        "requested_revision": "main",
        "resolved_commit": resolved_commit,
        "source_endpoint": selected_endpoint,
        "used_existing_files": used_existing,
        "probe_attempts": attempts,
        "local_model_dir": str(out_dir),
        "manifest_created_at_utc": datetime.now(timezone.utc).isoformat(),
        "requests_version": requests.__version__,
        "total_size_bytes": sum(r["size_bytes"] for r in files),
        "files": files,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("DOWNLOAD_OK", selected_endpoint, "commit", resolved_commit, "files", len(files),
          "total_bytes", manifest["total_size_bytes"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python
"""Build SHA256 manifest for all P1 artifacts in stage_semantic."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def category(rel: str) -> str:
    return rel.split("/", 1)[0] if "/" in rel else "root"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    out = Path(args.output).resolve()
    if out.exists():
        print("OUTPUT_EXISTS", out)
        return 2
    rows = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".cache/") or "/.cache/" in rel:
            continue
        if p == out:
            continue
        rows.append({
            "path": rel,
            "category": category(rel),
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "excluded": [".cache/**", "results/file_manifest.json (self)"],
        "file_count": len(rows),
        "total_size_bytes": sum(r["size_bytes"] for r in rows),
        "files": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("MANIFEST_OK", len(rows), "files", manifest["total_size_bytes"], "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python
"""Build p2_manifest.json listing new P2 files (excluding P1 files and self)."""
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--p1-manifest", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    out = Path(args.output).resolve()
    if out.exists():
        print("OUTPUT_EXISTS", out)
        return 2
    p1 = json.loads(Path(args.p1_manifest).read_text(encoding="utf-8"))
    p1_paths = {x["path"] for x in p1["files"]}
    p1_paths.add("results/file_manifest.json")
    rows = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(".cache/") or "/.cache/" in rel:
            continue
        if rel in p1_paths or p == out:
            continue
        rows.append({
            "path": rel,
            "category": rel.split("/", 1)[0] if "/" in rel else "root",
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })
    deps = {}
    for x in p1["files"]:
        if x["path"] in (
            "embeddings/book_embeddings.npy",
            "mappings/book_embedding_mapping.csv",
            "results/embedding_metadata.json",
            "results/file_manifest.json",
        ):
            deps[x["path"]] = {"size_bytes": x["size_bytes"], "sha256": x["sha256"]}
    deps["results/file_manifest.json"] = {
        "size_bytes": Path(args.p1_manifest).stat().st_size,
        "sha256": sha256_file(Path(args.p1_manifest)),
    }
    manifest = {
        "experiment": "stage_semantic_p2_e1_minilm",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "root": str(root),
        "excluded": ["all P1 manifest paths", "results/file_manifest.json", "results/p2_manifest.json (self)", ".cache/**"],
        "p1_dependencies": deps,
        "file_count": len(rows),
        "total_size_bytes": sum(r["size_bytes"] for r in rows),
        "files": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print("P2_MANIFEST_OK", len(rows), "files", manifest["total_size_bytes"], "bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

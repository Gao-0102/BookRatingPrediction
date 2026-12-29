# -*- coding: utf-8 -*-
"""P4-1 审计工具：仓库全量文件快照（sha256+size+mtime），原子写输出。

规则与 P4-0 验收报告一致：排除 .git/、node_modules/、__pycache__/、.idea/。
输出文件自身不参与哈希（写入前先收集清单）。
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

REPO = r"C:\Users\高静雯\Desktop\工程项目实习"
EXCLUDE_DIRS = {".git", "node_modules", "__pycache__", ".idea"}


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for name in filenames:
            yield os.path.join(dirpath, name)


def sha256_of(path, buf_size=1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(buf_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def snapshot(out_path):
    entries = []
    for path in iter_files(REPO):
        rel = os.path.relpath(path, REPO).replace("\\", "/")
        if rel == os.path.relpath(out_path, REPO).replace("\\", "/"):
            continue  # 输出文件自身不参与
        try:
            st = os.stat(path)
        except OSError as e:
            entries.append({"path": rel, "error": str(e)})
            continue
        try:
            digest = sha256_of(path)
        except OSError as e:
            entries.append({"path": rel, "size": st.st_size,
                            "mtime": st.st_mtime, "error": str(e)})
            continue
        entries.append({
            "path": rel,
            "size": st.st_size,
            "mtime": st.st_mtime,
            "sha256": digest,
        })
    payload = {
        "schema_version": "p4.snapshot.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repo_root": REPO,
        "exclude_dirs": sorted(EXCLUDE_DIRS),
        "file_count": len(entries),
        "files": entries,
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)
    return len(entries)


def compare(before_path, after_path, out_path):
    with open(before_path, "r", encoding="utf-8") as f:
        before = {e["path"]: e for e in json.load(f)["files"] if "sha256" in e}
    with open(after_path, "r", encoding="utf-8") as f:
        after = {e["path"]: e for e in json.load(f)["files"] if "sha256" in e}
    modified, deleted, added = [], [], []
    for p, e in after.items():
        b = before.get(p)
        if b is None:
            added.append(p)
        elif b["sha256"] != e["sha256"] or b["size"] != e["size"]:
            modified.append({"path": p, "before": b["sha256"], "after": e["sha256"]})
    for p in before:
        if p not in after:
            deleted.append(p)
    payload = {
        "schema_version": "p4.snapshot_compare.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "before_count": len(before),
        "after_count": len(after),
        "modified": modified,
        "deleted": deleted,
        "added": added,
    }
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)
    return payload


if __name__ == "__main__":
    mode = sys.argv[1]
    out = sys.argv[2]
    if mode == "snapshot":
        n = snapshot(out)
        print(f"snapshot files={n} -> {out}")
    elif mode == "compare":
        result = compare(sys.argv[2], sys.argv[3], sys.argv[4])
        print(f"before={result['before_count']} after={result['after_count']} "
              f"modified={len(result['modified'])} deleted={len(result['deleted'])} "
              f"added={len(result['added'])}")

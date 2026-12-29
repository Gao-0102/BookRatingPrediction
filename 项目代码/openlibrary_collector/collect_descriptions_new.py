# -*- coding: utf-8 -*-
"""新增图书简介补采（仅标准库）——数据源为 expanded_dataset/processed/new_books_dedup.jsonl
结构与 collect_descriptions.py 相同：串行 1.1s、429 退避、断点续采（ok/no_description 不重试）。
"""
import json, os, time, urllib.request, urllib.error, datetime, sys

BASE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(BASE, "expanded_dataset")
SRC = os.path.join(EXP, "processed", "new_books_dedup.jsonl")
RAW_OUT = os.path.join(EXP, "raw", "description_new_raw.jsonl")
DESC_OUT = os.path.join(EXP, "processed", "descriptions_new.jsonl")
LOG = os.path.join(EXP, "logs", "collection_new.log")
ERR = os.path.join(EXP, "logs", "errors_new.jsonl")
for p in (RAW_OUT, DESC_OUT, LOG):
    os.makedirs(os.path.dirname(p), exist_ok=True)

PROXY = os.environ.get("OL_PROXY", "http://127.0.0.1:7897")
UA = os.environ.get("OL_UA", "BigDataPracticum-Education/1.0 (serial low-rate fetching for coursework)")
SLEEP = 1.1

sys.path.insert(0, BASE)
from collect_descriptions import extract_description, fetch, log  # noqa: E402

def load_done():
    done = {}
    if os.path.exists(DESC_OUT):
        with open(DESC_OUT, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        r = json.loads(line)
                        done[r["work_key"]] = r["fetch_status"]
                    except Exception:
                        continue
    return done

def main():
    records = []
    with open(SRC, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    done = load_done()
    log(f"NEW source_records={len(records)} done={len(done)}")
    ok = no_desc = err_cnt = skipped = 0
    for idx, r in enumerate(records, 1):
        wk = r.get("work_key")
        if not wk or not wk.startswith("/works/"):
            continue
        if done.get(wk) in ("ok", "no_description"):
            skipped += 1
            continue
        url = f"https://openlibrary.org{wk}.json"
        status, raw_body = None, None
        for attempt in (1, 2, 3):
            try:
                status, raw_body = fetch(url)
                break
            except urllib.error.HTTPError as e:
                status = e.code
                if status == 429:
                    wait = int(e.headers.get("Retry-After", "30") or 30)
                    log(f"429 at {idx}, waiting {wait}s")
                    time.sleep(wait)
                    continue
                if status in (500, 502, 503, 504) and attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                break
            except Exception:
                if attempt < 3:
                    time.sleep(3 * attempt)
                    continue
                status = "exception"
                break
        now = datetime.datetime.now().isoformat(timespec="seconds")
        if status == 200 and raw_body:
            try:
                work_json = json.loads(raw_body)
            except Exception:
                work_json = None
            desc = extract_description(work_json) if work_json else None
            rec = {"isbn": r.get("isbn"), "work_key": wk,
                   "fetch_status": "ok" if desc else "no_description",
                   "http_code": 200, "source_url": url, "collected_at": now,
                   "description": desc}
            with open(DESC_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            with open(RAW_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps({"work_key": wk, "isbn": r.get("isbn"), "http_code": 200,
                                    "fetched_at": now, "response": work_json}, ensure_ascii=False) + "\n")
            ok += desc is not None
            no_desc += desc is None
            done[wk] = rec["fetch_status"]
        else:
            rec = {"work_key": wk, "isbn": r.get("isbn"), "fetch_status": "http_error",
                   "http_code": status, "source_url": url, "collected_at": now}
            with open(DESC_OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            with open(ERR, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            err_cnt += 1
            done[wk] = "http_error"
        if idx % 100 == 0:
            log(f"NEW progress {idx}/{len(records)} ok={ok} no_desc={no_desc} err={err_cnt}")
        time.sleep(SLEEP)
    log(f"NEW FINISHED ok={ok} no_desc={no_desc} err={err_cnt} skipped={skipped}")

if __name__ == "__main__":
    main()

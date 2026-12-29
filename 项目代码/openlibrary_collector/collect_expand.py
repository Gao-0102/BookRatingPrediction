# -*- coding: utf-8 -*-
"""Open Library 图书扩量采集（仅标准库）
- 在现有 2,443 条基础上，按扩展题材查询 search.json 分页采集新书目元数据
- 与已有数据按 ISBN(规范化含 ISBN-13 形态) 与 work_key 双重去重
- 串行 1.1 秒/请求；429 按 Retry-After 等待；每页及时落盘、可断点续采
- 输出写入 expanded_dataset/，不覆盖原有文件
"""
import json, os, re, time, urllib.request, urllib.error, datetime, sys

BASE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.join(BASE, "expanded_dataset")
OLD_JSONL = os.path.join(BASE, "output", "openlibrary_books.jsonl")
RAW_OUT = os.path.join(EXP, "raw", "new_books_raw.jsonl")
PROC_OUT = os.path.join(EXP, "processed", "new_books_dedup.jsonl")
LOG = os.path.join(EXP, "logs", "expand.log")
os.makedirs(os.path.dirname(RAW_OUT), exist_ok=True)
os.makedirs(os.path.dirname(PROC_OUT), exist_ok=True)
os.makedirs(os.path.dirname(LOG), exist_ok=True)

PROXY = os.environ.get("OL_PROXY", "http://127.0.0.1:7897")
UA = os.environ.get("OL_UA", "BigDataPracticum-Education/1.0 (serial low-rate fetching for coursework)")
SLEEP = 1.1
TOTAL_TARGET = int(os.environ.get("OL_TARGET", "5000"))

FIELDS = ("key,title,author_name,first_publish_year,publisher,subject,language,"
          "isbn,edition_key,number_of_pages_median,ratings_count,average_rating")
SEARCH_URL = "https://openlibrary.org/search.json?q=subject%3A%22{q}%22&page={page}&limit=100&fields={fields}"

# 扩展题材（原采集用过的 12 个之外的补充，兼顾学科与文学类别）
SUBJECTS = [
    "art", "music", "science", "medicine", "law", "travel", "cooking",
    "sports", "mathematics", "physics", "biology", "chemistry",
    "astronomy", "geology", "psychology", "sociology", "anthropology",
    "economics", "politics", "religion", "philosophy of mind", "architecture",
    "photography", "technology", "business", "education", "linguistics",
    "drama", "humor", "essays", "short stories", "historical fiction",
    "adventure stories", "horror", "thriller", "natural history",
    "environment", "archaeology", "engineering", "astronautics",
]

ISBN_RE = re.compile(r"^(97[89]\d{10}|\d{9}[\dXx])$")

def norm_isbn(s):
    if not s:
        return None
    s = re.sub(r"[-\s]", "", str(s)).upper()
    return s if ISBN_RE.match(s) else None

def isbn10_to_13(s):
    if not s or len(s) != 10:
        return None
    core = "978" + s[:9]
    chk = (10 - sum((1 if i % 2 == 0 else 3) * int(d) for i, d in enumerate(core)) % 10) % 10
    return core + str(chk)

def log(msg):
    line = f"[{datetime.datetime.now().isoformat(timespec='seconds')}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")

def fetch(url):
    handler = urllib.request.ProxyHandler({"http": PROXY, "https": PROXY})
    opener = urllib.request.build_opener(handler)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with opener.open(req, timeout=30) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")

def load_existing_keys():
    isbns, works = set(), set()
    with open(OLD_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            for s in [r.get("isbn")] + re.split(r";", str(r.get("isbn_all") or "")):
                ni = norm_isbn(s)
                if ni:
                    isbns.add(ni)
                    i13 = isbn10_to_13(ni)
                    if i13:
                        isbns.add(i13)
            if r.get("work_key"):
                works.add(r["work_key"])
    return isbns, works

def load_progress():
    """已处理页: (subject,page) -> True；以及已入库主键集合"""
    pages_done = set()
    if os.path.exists(LOG):
        with open(LOG, "r", encoding="utf-8") as f:
            for line in f:
                m = re.search(r"PAGE_DONE (\S+) (\d+)", line)
                if m:
                    pages_done.add((m.group(1), int(m.group(2))))
    seen_isbn, seen_work = set(), set()
    if os.path.exists(PROC_OUT):
        with open(PROC_OUT, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                if r.get("isbn"):
                    seen_isbn.add(r["isbn"])
                if r.get("work_key"):
                    seen_work.add(r["work_key"])
    return pages_done, seen_isbn, seen_work

def doc_to_record(doc, now):
    isbn = None
    for s in (doc.get("isbn") or []):
        ni = norm_isbn(s)
        if ni:
            isbn = ni
            break
    work_key = doc.get("key")
    edition_keys = doc.get("edition_key") or []
    subjects = doc.get("subject") or []
    authors = doc.get("author_name") or []
    return {
        "isbn": isbn,
        "work_key": work_key,
        "edition_key": edition_keys[0] if edition_keys else None,
        "title": (doc.get("title") or "").strip(),
        "author": "; ".join(authors[:3]),
        "description": None,
        "subjects": "; ".join(list(dict.fromkeys(subjects))[:8]),
        "publisher": "; ".join((doc.get("publisher") or [])[:2]),
        "publish_year": doc.get("first_publish_year"),
        "language": "; ".join((doc.get("language") or [])[:3]),
        "page_count": doc.get("number_of_pages_median"),
        "cover_url": f"https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg" if isbn else None,
        "source": "openlibrary_search_api",
        "source_url": "https://openlibrary.org/search.json",
        "collected_at": now,
        "fetch_status": "metadata_ok" if (isbn and work_key) else "incomplete",
        "error_message": None if (isbn and work_key) else "missing isbn or work_key",
    }

def main():
    known_isbn, known_work = load_existing_keys()
    pages_done, seen_isbn, seen_work = load_progress()
    log(f"existing OL isbn-variants={len(known_isbn)} works={len(known_work)}; "
        f"new_saved={len(seen_isbn)} pages_done={len(pages_done)} target_total={TOTAL_TARGET}")
    current_total = 2443 + len(seen_isbn)
    log(f"current dedup total estimate = {current_total}")
    if current_total >= TOTAL_TARGET:
        log("target already reached, nothing to do")
        return

    pages_fetched = new_added = dup_skipped = no_isbn = 0
    for subj in SUBJECTS:
        if current_total + new_added >= TOTAL_TARGET:
            break
        for page in (1, 2):
            if (subj, page) in pages_done:
                continue
            if current_total + new_added >= TOTAL_TARGET:
                break
            url = SEARCH_URL.format(q=urllib.request.quote(subj), page=page,
                                    fields=urllib.request.quote(FIELDS, safe=","))
            status, body = None, None
            for attempt in (1, 2, 3):
                try:
                    status, body = fetch(url)
                    break
                except urllib.error.HTTPError as e:
                    status = e.code
                    if status == 429:
                        wait = int(e.headers.get("Retry-After", "30") or 30)
                        log(f"429 on {subj} p{page}, wait {wait}s")
                        time.sleep(wait)
                        continue
                    if status in (500, 502, 503, 504) and attempt < 3:
                        time.sleep(3 * attempt)
                        continue
                    break
                except Exception as e:
                    if attempt < 3:
                        time.sleep(3 * attempt)
                        continue
                    status = f"exception:{type(e).__name__}"
                    break
            pages_fetched += 1
            if status != 200 or not body:
                with open(os.path.join(EXP, "logs", "errors.jsonl"), "a", encoding="utf-8") as f:
                    f.write(json.dumps({"url": url, "http_code": status, "at": datetime.datetime.now().isoformat(timespec='seconds')}) + "\n")
                log(f"FAIL {subj} p{page} status={status}")
                time.sleep(SLEEP)
                continue
            docs = json.loads(body).get("docs", [])
            now = datetime.datetime.now().isoformat(timespec="seconds")
            added_this_page = 0
            with open(RAW_OUT, "a", encoding="utf-8") as fraw, open(PROC_OUT, "a", encoding="utf-8") as fproc:
                for doc in docs:
                    isbn = None
                    for s in (doc.get("isbn") or []):
                        ni = norm_isbn(s)
                        if ni:
                            isbn = ni
                            break
                    wk = doc.get("key")
                    # 去重：ISBN 的两种形态 + work_key
                    ni13 = isbn10_to_13(isbn) if isbn else None
                    if (isbn and (isbn in known_isbn or isbn in seen_isbn or (ni13 and ni13 in known_isbn))) or (wk and wk in known_work) or (wk and wk in seen_work):
                        dup_skipped += 1
                        continue
                    if not isbn:
                        no_isbn += 1
                        continue
                    rec = doc_to_record(doc, now)
                    fraw.write(json.dumps({"query": subj, "page": page, "doc": doc, "fetched_at": now}, ensure_ascii=False) + "\n")
                    fproc.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    seen_isbn.add(isbn)
                    if wk:
                        seen_work.add(wk)
                    added_this_page += 1
                    new_added += 1
            log(f"PAGE_DONE {subj} {page} docs={len(docs)} added={added_this_page} new_total={2443 + len(seen_isbn)}")
            time.sleep(SLEEP)
    log(f"FINISHED pages_fetched={pages_fetched} new_added={new_added} dup_skipped={dup_skipped} no_isbn={no_isbn} "
        f"new_dedup_total={len(seen_isbn)} grand_total={2443 + len(seen_isbn)}")

if __name__ == "__main__":
    main()

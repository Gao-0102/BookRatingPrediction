#!/usr/bin/env python
"""GPU semantic encoding for the E1 MiniLM book experiment.

Implements masked mean pooling + L2 normalization with transformers 5.8.0
(no sentence-transformers dependency). Streams the prepared JSONL corpus so
only one batch of tokenized text is resident in memory at a time.
"""
from __future__ import annotations

import argparse
import csv
import gc
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import psutil
import torch
import torch.nn.functional as F
import transformers
from transformers import AutoModel, AutoTokenizer


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gpu_state() -> dict:
    free, total = torch.cuda.mem_get_info()
    return {
        "free_bytes": int(free),
        "total_bytes": int(total),
        "free_gb": round(free / 1024**3, 3),
        "total_gb": round(total / 1024**3, 3),
        "allocated_bytes": int(torch.cuda.memory_allocated()),
        "reserved_bytes": int(torch.cuda.memory_reserved()),
        "allocated_gb": round(torch.cuda.memory_allocated() / 1024**3, 3),
        "reserved_gb": round(torch.cuda.memory_reserved() / 1024**3, 3),
    }


def host_ram() -> dict:
    vm = psutil.virtual_memory()
    proc = psutil.Process(os.getpid())
    return {
        "total_gb": round(vm.total / 1024**3, 3),
        "available_gb": round(vm.available / 1024**3, 3),
        "used_gb": round((vm.total - vm.available) / 1024**3, 3),
        "process_rss_gb": round(proc.memory_info().rss / 1024**3, 3),
    }


def count_lines(path: Path) -> int:
    n = 0
    with path.open("r", encoding="utf-8") as f:
        for _ in f:
            n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--model-manifest", required=True)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--embeddings-out", required=True)
    ap.add_argument("--mapping-out", required=True)
    ap.add_argument("--metadata-out", required=True)
    ap.add_argument("--smoke-out", default=None)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--limit", type=int, default=32)
    ap.add_argument("--batch-size", type=int, default=16)
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    model_dir = Path(args.model_dir).resolve()
    corpus = Path(args.corpus).resolve()
    max_len = int(cfg["max_seq_length"])
    expected_dim = int(cfg["embedding_dim"])
    batch_size = int(args.batch_size)
    if batch_size not in (8, 16, 32):
        print("UNEXPECTED_BATCH_SIZE", batch_size, "allowed smoke/full: 8, 16, 32", file=sys.stderr)
        return 2
    if not torch.cuda.is_available():
        print("CUDA_NOT_AVAILABLE", file=sys.stderr)
        return 1
    if not corpus.is_file():
        print("CORPUS_MISSING", corpus, file=sys.stderr)
        return 1

    if args.smoke:
        if not args.smoke_out:
            print("SMOKE_OUT_REQUIRED", file=sys.stderr)
            return 2
        smoke_out = Path(args.smoke_out).resolve()
        if smoke_out.exists():
            print("SMOKE_OUTPUT_EXISTS", smoke_out, file=sys.stderr)
            return 2
    else:
        emb_out = Path(args.embeddings_out).resolve()
        map_out = Path(args.mapping_out).resolve()
        meta_out = Path(args.metadata_out).resolve()
        for p in (emb_out, map_out, meta_out):
            if p.exists():
                print("OUTPUT_EXISTS", p, file=sys.stderr)
                return 2
        tmp_emb = emb_out.with_name(emb_out.name + ".tmp")
        tmp_map = map_out.with_name(map_out.name + ".tmp")
        for p in (tmp_emb, tmp_map):
            if p.exists():
                print("TEMP_OUTPUT_EXISTS", p, file=sys.stderr)
                return 2
        emb_out.parent.mkdir(parents=True, exist_ok=True)
        map_out.parent.mkdir(parents=True, exist_ok=True)
        meta_out.parent.mkdir(parents=True, exist_ok=True)

    total_corpus = count_lines(corpus)
    target_n = min(args.limit, total_corpus) if args.smoke else total_corpus
    if not args.smoke and total_corpus != int(cfg["expected_books"]):
        print("UNEXPECTED_CORPUS_SIZE", total_corpus, "expected", cfg["expected_books"], file=sys.stderr)
        return 1

    run_start = time.perf_counter()
    gpu_before_load = gpu_state()
    ram_before_load = host_ram()

    tokenizer = AutoTokenizer.from_pretrained(str(model_dir), local_files_only=True)
    model = AutoModel.from_pretrained(str(model_dir), local_files_only=True)
    tokenizer.model_max_length = max_len
    hidden_size = int(model.config.hidden_size)
    if hidden_size != expected_dim:
        print("HIDDEN_SIZE_MISMATCH", hidden_size, expected_dim, file=sys.stderr)
        return 1
    model.to("cuda")
    model.eval()
    torch.cuda.synchronize()
    model_load_sec = time.perf_counter() - run_start
    gpu_after_load = gpu_state()
    ram_after_load = host_ram()

    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()

    if args.smoke:
        smoke_embs = np.empty((target_n, expected_dim), dtype=np.float32)
        mm = None
        map_f = None
        map_writer = None
    else:
        mm = np.lib.format.open_memmap(tmp_emb, mode="w+", dtype=np.float32, shape=(target_n, expected_dim))
        smoke_embs = None
        map_f = tmp_map.open("x", encoding="utf-8", newline="")
        map_writer = csv.writer(map_f, lineterminator="\n")
        map_writer.writerow([
            "embedding_index", "bx_book_id", "title_chars", "author_chars",
            "cleaned_text_chars", "has_title", "has_author", "description_sha256",
        ])

    encoded = 0
    truncated_count = 0
    raw_len_min = None
    raw_len_max = 0
    raw_len_sum = 0
    norm_min = float("inf")
    norm_max = 0.0
    norm_sum = 0.0
    finite_all = True
    batches = 0
    ram_min = ram_after_load["available_gb"]
    proc_rss_peak = ram_after_load["process_rss_gb"]
    first_ids: list[str] = []
    last_ids: list[str] = []

    batch_rows: list[dict] = []
    enc_start = time.perf_counter()
    with corpus.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            batch_rows.append(row)
            if len(batch_rows) < batch_size:
                continue
            # Process batch.
            texts = []
            for r in batch_rows:
                title = r.get("title") or ""
                author = r.get("author") or ""
                desc = r.get("cleaned_text") or ""
                text = "\n".join([title, author, desc]).strip()
                if not text:
                    raise RuntimeError(f"Empty text for bx_book_id={r['bx_book_id']}")
                texts.append(text)

            raw = tokenizer(texts, truncation=False, padding=False, return_length=True)
            raw_lengths = [int(x) for x in raw["length"]]
            del raw
            truncated_count += sum(1 for x in raw_lengths if x > max_len)
            raw_len_min = min(raw_lengths) if raw_len_min is None else min(raw_len_min, min(raw_lengths))
            raw_len_max = max(raw_len_max, max(raw_lengths))
            raw_len_sum += sum(raw_lengths)

            enc = tokenizer(
                texts,
                padding=True,
                truncation=True,
                max_length=max_len,
                return_tensors="pt",
            )
            inputs = {k: v.to("cuda", non_blocking=True) for k, v in enc.items()}
            with torch.inference_mode():
                outputs = model(**inputs)
                token_embeddings = outputs.last_hidden_state
                mask = inputs["attention_mask"].unsqueeze(-1).to(dtype=token_embeddings.dtype)
                summed = (token_embeddings * mask).sum(dim=1)
                counts = mask.sum(dim=1).clamp(min=1e-9)
                pooled = summed / counts
                pooled = F.normalize(pooled, p=2, dim=1)
            emb = pooled.to(dtype=torch.float32).detach().cpu().numpy()
            emb = np.ascontiguousarray(emb, dtype=np.float32)
            if emb.shape != (len(batch_rows), expected_dim):
                raise RuntimeError(f"Unexpected embedding shape {emb.shape}")
            if not np.isfinite(emb).all():
                finite_all = False
                raise RuntimeError("Non-finite embedding encountered")
            norms = np.linalg.norm(emb, axis=1)
            norm_min = min(norm_min, float(norms.min()))
            norm_max = max(norm_max, float(norms.max()))
            norm_sum += float(norms.sum())

            if args.smoke:
                smoke_embs[encoded:encoded + len(batch_rows)] = emb
            else:
                mm[encoded:encoded + len(batch_rows)] = emb
                for offset, r in enumerate(batch_rows):
                    map_writer.writerow([
                        r["embedding_index"], r["bx_book_id"], r["title_chars"],
                        r["author_chars"], r["cleaned_text_chars"],
                        int(r["has_title"]), int(r["has_author"]), r["description_sha256"],
                    ])
            if len(first_ids) < 5:
                first_ids.extend(str(r["bx_book_id"]) for r in batch_rows[:5 - len(first_ids)])
            last_ids.extend(str(r["bx_book_id"]) for r in batch_rows[-5:])
            last_ids = last_ids[-5:]
            encoded += len(batch_rows)
            batches += 1
            del enc, inputs, outputs, token_embeddings, mask, summed, counts, pooled, emb, norms, texts, raw_lengths

            if batches % 20 == 0:
                torch.cuda.synchronize()
                ram_now = host_ram()
                ram_min = min(ram_min, ram_now["available_gb"])
                proc_rss_peak = max(proc_rss_peak, ram_now["process_rss_gb"])
                print(
                    f"PROGRESS batches={batches} books={encoded}/{target_n} "
                    f"elapsed={time.perf_counter()-enc_start:.1f}s "
                    f"gpu_alloc={torch.cuda.memory_allocated()/1024**3:.3f}GB "
                    f"gpu_reserved={torch.cuda.memory_reserved()/1024**3:.3f}GB "
                    f"ram_avail={ram_now['available_gb']:.3f}GB",
                    flush=True,
                )
                if ram_now["available_gb"] < 0.10:
                    print("LOW_HOST_RAM_ABORT", ram_now, file=sys.stderr)
                    raise RuntimeError("Host available memory below 0.10 GB")
            batch_rows = []

            if args.smoke and encoded >= target_n:
                break

    # Flush a final partial batch.
    if batch_rows and (not args.smoke or encoded < target_n):
        # This path is only reachable if corpus size is not a multiple of batch_size.
        texts = []
        for r in batch_rows:
            text = "\n".join([r.get("title") or "", r.get("author") or "", r.get("cleaned_text") or ""]).strip()
            texts.append(text)
        raw = tokenizer(texts, truncation=False, padding=False, return_length=True)
        raw_lengths = [int(x) for x in raw["length"]]
        del raw
        truncated_count += sum(1 for x in raw_lengths if x > max_len)
        raw_len_min = min(raw_lengths) if raw_len_min is None else min(raw_len_min, min(raw_lengths))
        raw_len_max = max(raw_len_max, max(raw_lengths))
        raw_len_sum += sum(raw_lengths)
        enc = tokenizer(texts, padding=True, truncation=True, max_length=max_len, return_tensors="pt")
        inputs = {k: v.to("cuda", non_blocking=True) for k, v in enc.items()}
        with torch.inference_mode():
            outputs = model(**inputs)
            token_embeddings = outputs.last_hidden_state
            mask = inputs["attention_mask"].unsqueeze(-1).to(dtype=token_embeddings.dtype)
            summed = (token_embeddings * mask).sum(dim=1)
            counts = mask.sum(dim=1).clamp(min=1e-9)
            pooled = summed / counts
            pooled = F.normalize(pooled, p=2, dim=1)
        emb = np.ascontiguousarray(pooled.to(dtype=torch.float32).detach().cpu().numpy(), dtype=np.float32)
        if not np.isfinite(emb).all():
            finite_all = False
            raise RuntimeError("Non-finite embedding encountered")
        norms = np.linalg.norm(emb, axis=1)
        norm_min = min(norm_min, float(norms.min()))
        norm_max = max(norm_max, float(norms.max()))
        norm_sum += float(norms.sum())
        if args.smoke:
            smoke_embs[encoded:encoded + len(batch_rows)] = emb
        else:
            mm[encoded:encoded + len(batch_rows)] = emb
            for r in batch_rows:
                map_writer.writerow([
                    r["embedding_index"], r["bx_book_id"], r["title_chars"],
                    r["author_chars"], r["cleaned_text_chars"],
                    int(r["has_title"]), int(r["has_author"]), r["description_sha256"],
                ])
        if len(first_ids) < 5:
            first_ids.extend(str(r["bx_book_id"]) for r in batch_rows[:5 - len(first_ids)])
        last_ids.extend(str(r["bx_book_id"]) for r in batch_rows[-5:])
        last_ids = last_ids[-5:]
        encoded += len(batch_rows)
        batches += 1
        del enc, inputs, outputs, token_embeddings, mask, summed, counts, pooled, emb, norms, texts, raw_lengths
        batch_rows = []

    torch.cuda.synchronize()
    enc_sec = time.perf_counter() - enc_start
    gpu_peak_alloc = int(torch.cuda.max_memory_allocated())
    gpu_peak_reserved = int(torch.cuda.max_memory_reserved())
    gpu_after = gpu_state()
    ram_after = host_ram()
    ram_min = min(ram_min, ram_after["available_gb"])
    proc_rss_peak = max(proc_rss_peak, ram_after["process_rss_gb"])

    if encoded != target_n:
        print("ENCODED_COUNT_MISMATCH", encoded, target_n, file=sys.stderr)
        return 1

    base_meta = {
        "experiment": cfg["experiment"],
        "run_mode": "smoke" if args.smoke else "full",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "model": {
            "repo_id": cfg["repo_id"],
            "resolved_commit": None,
            "model_dir": str(model_dir),
            "model_class": type(model).__name__,
            "tokenizer_class": type(tokenizer).__name__,
            "tokenizer_is_fast": bool(getattr(tokenizer, "is_fast", False)),
            "hidden_size": hidden_size,
            "output_dim": expected_dim,
        },
        "environment": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "torch_cuda_version": torch.version.cuda,
            "transformers": transformers.__version__,
            "numpy": np.__version__,
            "cuda_available": bool(torch.cuda.is_available()),
            "gpu_name": torch.cuda.get_device_name(0),
            "cuda_device_count": torch.cuda.device_count(),
            "dataloader_workers": 0,
            "batching": "streaming JSONL, manual batches, no DataLoader multiprocessing",
        },
        "encoding": {
            "text_template": "title + '\\n' + author + '\\n' + cleaned_text",
            "missing_field_policy": cfg["missing_field_policy"],
            "pooling": cfg["pooling"],
            "normalization": cfg["normalization"],
            "max_seq_length": max_len,
            "output_dtype": cfg["output_dtype"],
            "device": "cuda",
            "batch_size": batch_size,
            "model_eval": True,
            "torch_inference_mode": True,
            "description_source": cfg["description_source"],
            "book_metadata_source": cfg["book_metadata_source"],
        },
        "dataset": {
            "corpus_path": str(corpus),
            "corpus_sha256": sha256_file(corpus),
            "corpus_total_rows": total_corpus,
            "target_books": target_n,
            "encoded_books": encoded,
            "batches": batches,
            "first_bx_book_ids": first_ids,
            "last_bx_book_ids": last_ids,
        },
        "truncation": {
            "max_seq_length": max_len,
            "truncated_books": truncated_count,
            "truncation_rate": round(truncated_count / encoded, 6) if encoded else 0.0,
            "raw_tokens_min": raw_len_min,
            "raw_tokens_max": raw_len_max,
            "raw_tokens_mean": round(raw_len_sum / encoded, 2) if encoded else None,
        },
        "norms": {
            "min": round(norm_min, 8),
            "max": round(norm_max, 8),
            "mean": round(norm_sum / encoded, 8) if encoded else None,
            "max_abs_deviation_from_1": round(max(abs(norm_min - 1.0), abs(norm_max - 1.0)), 8),
        },
        "checks": {
            "finite_all": finite_all,
            "shape": [encoded, expected_dim],
            "encoded_equals_target": encoded == target_n,
        },
        "memory": {
            "gpu_before_model_load": gpu_before_load,
            "gpu_after_model_load": gpu_after_load,
            "gpu_peak_allocated_bytes": gpu_peak_alloc,
            "gpu_peak_reserved_bytes": gpu_peak_reserved,
            "gpu_peak_allocated_gb": round(gpu_peak_alloc / 1024**3, 3),
            "gpu_peak_reserved_gb": round(gpu_peak_reserved / 1024**3, 3),
            "gpu_after_encoding": gpu_after,
            "host_ram_before_model_load": ram_before_load,
            "host_ram_after_model_load": ram_after_load,
            "host_ram_after_encoding": ram_after,
            "host_ram_available_min_sampled_gb": round(ram_min, 3),
            "process_rss_peak_sampled_gb": round(proc_rss_peak, 3),
        },
        "timing": {
            "model_load_sec": round(model_load_sec, 3),
            "encoding_sec": round(enc_sec, 3),
            "total_run_sec": round(time.perf_counter() - run_start, 3),
            "avg_ms_per_book": round(enc_sec * 1000.0 / encoded, 3) if encoded else None,
        },
    }

    # Read model commit from the download manifest.
    mp = Path(args.model_manifest)
    if mp.is_file():
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        base_meta["model"]["resolved_commit"] = manifest.get("resolved_commit")
        base_meta["model"]["source_endpoint"] = manifest.get("source_endpoint")
        base_meta["model"]["model_manifest"] = str(mp.resolve())

    if args.smoke:
        base_meta["smoke"] = {
            "limit_requested": args.limit,
            "batch_size": batch_size,
            "encoded_books": encoded,
            "first_bx_book_ids": first_ids,
            "last_bx_book_ids": last_ids,
            "gpu_peak_allocated_gb": base_meta["memory"]["gpu_peak_allocated_gb"],
            "host_ram_available_min_sampled_gb": base_meta["memory"]["host_ram_available_min_sampled_gb"],
            "elapsed_sec": base_meta["timing"]["encoding_sec"],
        }
        smoke_out.parent.mkdir(parents=True, exist_ok=True)
        with smoke_out.open("x", encoding="utf-8") as f:
            json.dump(base_meta, f, ensure_ascii=False, indent=2)
        print("SMOKE_OK", encoded, "books", "batch", batch_size,
              "gpu_peak_alloc_gb", base_meta["memory"]["gpu_peak_allocated_gb"],
              "host_ram_min_gb", base_meta["memory"]["host_ram_available_min_sampled_gb"],
              "elapsed_sec", base_meta["timing"]["encoding_sec"])
        return 0

    # Full run: flush and finalize files.
    mm.flush()
    del mm
    map_f.flush()
    map_f.close()
    gc.collect()
    torch.cuda.empty_cache()

    emb_size = tmp_emb.stat().st_size
    map_size = tmp_map.stat().st_size
    tmp_emb.replace(emb_out)
    tmp_map.replace(map_out)
    base_meta["outputs"] = {
        "embeddings": {
            "path": str(emb_out),
            "size_bytes": emb_size,
            "sha256": sha256_file(emb_out),
            "shape": [encoded, expected_dim],
            "dtype": "float32",
        },
        "mapping": {
            "path": str(map_out),
            "size_bytes": map_size,
            "sha256": sha256_file(map_out),
        },
    }
    meta_tmp = meta_out.with_name(meta_out.name + ".tmp")
    if meta_tmp.exists():
        print("META_TEMP_EXISTS", meta_tmp, file=sys.stderr)
        return 2
    with meta_tmp.open("x", encoding="utf-8") as f:
        json.dump(base_meta, f, ensure_ascii=False, indent=2)
    meta_tmp.replace(meta_out)
    print("ENCODE_OK", encoded, "books", "batch", batch_size,
          "shape", [encoded, expected_dim],
          "truncated", truncated_count,
          "gpu_peak_alloc_gb", base_meta["memory"]["gpu_peak_allocated_gb"],
          "gpu_peak_reserved_gb", base_meta["memory"]["gpu_peak_reserved_gb"],
          "host_ram_min_gb", base_meta["memory"]["host_ram_available_min_sampled_gb"],
          "encoding_sec", base_meta["timing"]["encoding_sec"],
          "emb_bytes", emb_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

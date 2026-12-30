#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
本地开源大模型（Qwen2.5-1.5B-Instruct, GGUF Q4_K_M, llama.cpp CPU 推理）信息抽取。

设计要点：
- 词表封闭 + JSON 语法约束（response_format=json_object），把生成空间压到合法 JSON 上；
- few-shot 2 例（网安/网工各一），覆盖两类岗位的表达差异；
- 输出逐条落盘，支持断点续跑（--resume）；
- 记录 prompt/completion token、耗时与原始输出，供第 4 章误差分析使用。

用法:
    python src/extract_llm.py --model qwen1.5b-q4km.gguf --in data/processed/jd_clean.jsonl \
        --out data/processed/jd_llm.jsonl --limit 240 --resume
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema import (JOB_FAMILY, LEVEL, EDU, WORK_MODE, DOMAIN, DUTY_CANON,
                    SKILL_CANON, SOFT_CANON, CERT_CANON)
from prompts import build_messages, REPAIR_HINT

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = ["job_family", "level", "edu_min", "exp_years", "skills_hard",
        "skills_soft", "certificates", "duties", "work_mode", "domain"]


def _pick(value, allowed, default=None):
    if isinstance(value, list):
        value = value[0] if value else default
    if not isinstance(value, str):
        return default
    v = value.strip()
    if v in allowed:
        return v
    # 宽松匹配：包含关系
    for a in allowed:
        if a in v or v in a:
            return a
    return default


def _pick_list(value):
    if isinstance(value, str):
        value = re.split(r"[、,，;；/]", value)
    if not isinstance(value, list):
        return []
    return [str(x).strip() for x in value if str(x).strip()]


def normalize(raw: dict) -> dict:
    out = {}
    out["job_family"] = _pick(raw.get("job_family"), JOB_FAMILY, "其他")
    out["level"] = _pick(raw.get("level"), LEVEL, "未明确")
    out["edu_min"] = _pick(raw.get("edu_min"), EDU, "不限")
    ey = raw.get("exp_years")
    try:
        ey = int(str(ey).strip()) if ey not in (None, "", "null") else None
    except Exception:
        m = re.search(r"\d+", str(ey))
        ey = int(m.group()) if m else None
    out["exp_years"] = ey
    out["skills_hard"] = [s for s in (_pick_list(raw.get("skills_hard"))) if s in SKILL_CANON]
    out["skills_soft"] = [s for s in (_pick_list(raw.get("skills_soft"))) if s in SOFT_CANON]
    out["certificates"] = [s for s in (_pick_list(raw.get("certificates"))) if s in CERT_CANON]
    out["duties"] = [s for s in (_pick_list(raw.get("duties"))) if s in DUTY_CANON]
    out["work_mode"] = [s for s in (_pick_list(raw.get("work_mode"))) if s in WORK_MODE] or ["未明确"]
    out["domain"] = [s for s in (_pick_list(raw.get("domain"))) if s in DOMAIN] or ["未明确"]
    return out


def parse_json(txt: str):
    txt = txt.strip()
    txt = re.sub(r"^```(?:json)?", "", txt).strip().rstrip("`").strip()
    m = re.search(r"\{[\s\S]*\}", txt)
    if not m:
        return None
    try:
        return json.loads(m.group())
    except Exception:
        # 常见修复：单引号、尾逗号、中文引号
        s = m.group().replace("“", '"').replace("”", '"').replace("'", '"')
        s = re.sub(r",\s*}", "}", s)
        try:
            return json.loads(s)
        except Exception:
            return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.path.join(ROOT, "..", "qwen1.5b-q4km.gguf"))
    ap.add_argument("--in", dest="inp", default=os.path.join(ROOT, "data", "processed", "jd_clean.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "processed", "jd_llm.jsonl"))
    ap.add_argument("--limit", type=int, default=240)
    ap.add_argument("--max-chars", type=int, default=900)
    ap.add_argument("--max-tokens", type=int, default=180)
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--ids-file", default=None,
                    help="只抽取该 jsonl 文件中出现的 doc_id（用于标注集优先抽取）")
    args = ap.parse_args()

    from llama_cpp import Llama, LlamaRAMCache
    print("[load] model:", args.model)
    llm = Llama(model_path=args.model, n_ctx=2048, n_threads=args.threads,
                n_batch=256, verbose=False, seed=42)
    llm.set_cache(LlamaRAMCache(capacity_bytes=int(64 * 1024 * 1024)))
    print("[load] done")

    docs = [json.loads(l) for l in open(args.inp, encoding="utf-8") if l.strip()]
    docs = docs[:args.limit]
    if args.ids_file and os.path.exists(args.ids_file):
        ids = set()
        for l in open(args.ids_file, encoding="utf-8"):
            try:
                ids.add(json.loads(l)["doc_id"])
            except Exception:
                pass
        docs = [d for d in docs if d["doc_id"] in ids]
        print(f"[ids] 限定 {len(docs)} 条")

    done = set()
    if args.resume and os.path.exists(args.out):
        for l in open(args.out, encoding="utf-8"):
            try:
                done.add(json.loads(l)["doc_id"])
            except Exception:
                pass
    mode = "a" if args.resume else "w"
    fo = open(args.out, mode, encoding="utf-8")

    t_all = time.time()
    n_ok = 0
    for i, d in enumerate(docs, 1):
        if d["doc_id"] in done:
            continue
        msgs = build_messages(d["title"], d["jd_text"], args.max_chars)
        t0 = time.time()
        try:
            resp = llm.create_chat_completion(
                messages=msgs, temperature=0.0, max_tokens=args.max_tokens,
                response_format={"type": "json_object"},
            )
            txt = resp["choices"][0]["message"]["content"]
            usage = resp.get("usage", {})
        except Exception as e:
            txt, usage = "", {"error": str(e)}
        parsed = parse_json(txt)
        retried = 0
        if parsed is None:
            retried = 1
            try:
                msgs2 = msgs + [{"role": "user", "content": REPAIR_HINT}]
                resp2 = llm.create_chat_completion(
                    messages=msgs2, temperature=0.0, max_tokens=args.max_tokens,
                    response_format={"type": "json_object"})
                txt = resp2["choices"][0]["message"]["content"]
                parsed = parse_json(txt)
            except Exception:
                parsed = None

        rec = {
            "doc_id": d["doc_id"],
            "title": d["title"],
            "model": os.path.basename(args.model),
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "latency_s": round(time.time() - t0, 2),
            "json_valid": parsed is not None,
            "retried": retried,
            "raw_output": txt,
            "fields": normalize(parsed) if parsed else None,
            "prompt_chars": sum(len(m["content"]) for m in msgs),
        }
        fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
        fo.flush()
        if parsed:
            n_ok += 1
        if i % 10 == 0:
            el = time.time() - t_all
            print(f"[{i}/{len(docs)}] ok={n_ok} elapsed={el/60:.1f}min "
                  f"eta={(el/max(1,n_ok))*(len(docs)-i)/60:.1f}min", flush=True)

    print(f"[done] {n_ok} docs, total {(time.time()-t_all)/60:.1f} min")


if __name__ == "__main__":
    main()

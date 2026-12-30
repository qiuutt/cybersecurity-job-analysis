#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
评估：LLM 抽取 vs 正则 baseline，逐字段计算 P/R/F1。

标注集 data/annotations/gold.jsonl 由人工构建（见 docs/annotation_guide.md），
字段口径与 schema.py 完全一致。

指标定义：
- 集合字段（skills_hard / skills_soft / certificates / duties）：
  * 单文档视为一次"集合预测"，在整个标注集上汇总 TP/FP/FN 后计算 micro-P/R/F1
  * 另给出"文档级完全一致率"(document-level exact match)
- 单值字段（job_family / edu_min / level）：accuracy + macro-F1
- 数值字段（exp_years）：精确命中率 + 允许 ±1 年的命中率

输出：data/processed/eval_report.json + 控制台表格
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SET_FIELDS = ["skills_hard", "skills_soft", "certificates", "duties"]
SCALAR_FIELDS = ["job_family", "edu_min", "level"]


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def set_prf(gold_list, pred_list):
    tp = fp = fn = 0
    per_doc_exact = 0
    for g, p in zip(gold_list, pred_list):
        gs, ps = set(g or []), set(p or [])
        tp += len(gs & ps)
        fp += len(ps - gs)
        fn += len(gs - ps)
        per_doc_exact += int(gs == ps)
    prec = tp / (tp + fp) if tp + fp else 0.0
    rec = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(prec, 4),
            "recall": round(rec, 4), "f1": round(f1, 4),
            "doc_exact_match": round(per_doc_exact / max(1, len(gold_list)), 4)}


def scalar_metrics(gold_list, pred_list):
    labels = sorted(set(gold_list) | set(pred_list))
    acc = sum(1 for g, p in zip(gold_list, pred_list) if g == p) / max(1, len(gold_list))
    f1s = []
    for lb in labels:
        tp = sum(1 for g, p in zip(gold_list, pred_list) if g == lb and p == lb)
        fp = sum(1 for g, p in zip(gold_list, pred_list) if g != lb and p == lb)
        fn = sum(1 for g, p in zip(gold_list, pred_list) if g == lb and p != lb)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1s.append(2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    confusion = Counter(zip(gold_list, pred_list))
    return {"accuracy": round(acc, 4), "macro_f1": round(sum(f1s) / max(1, len(f1s)), 4),
            "labels": labels,
            "confusion": [{"gold": g, "pred": p, "n": n} for (g, p), n in confusion.items()],
            "support": Counter(gold_list)}


def numeric_metrics(gold_list, pred_list):
    exact = tolerant = n_valid = 0
    for g, p in zip(gold_list, pred_list):
        if g is None:
            n_valid += int(p is None)
            exact += int(p is None)
            tolerant += int(p is None)
            continue
        if isinstance(p, int):
            exact += int(p == g)
            tolerant += int(abs(p - g) <= 1)
    n = max(1, len(gold_list))
    return {"exact_match": round(exact / n, 4), "within_1_year": round(tolerant / n, 4),
            "null_agreement": round(n_valid / n, 4)}


def evaluate(gold, pred_by_id, method_name):
    rows = []
    for doc_id, g in gold.items():
        p = pred_by_id.get(doc_id)
        if p is None:
            continue
        rows.append((g, p))
    if not rows:
        return {"error": "no overlap"}
    out = {"method": method_name, "n_docs": len(rows), "fields": {}}
    for f in SET_FIELDS:
        out["fields"][f] = set_prf([r[0].get(f) for r in rows], [r[1].get(f) for r in rows])
    for f in SCALAR_FIELDS:
        m = scalar_metrics([str(r[0].get(f)) for r in rows], [str(r[1].get(f)) for r in rows])
        m["support"] = dict(m["support"])
        out["fields"][f] = m
    out["fields"]["exp_years"] = numeric_metrics([r[0].get("exp_years") for r in rows],
                                                 [r[1].get("exp_years") for r in rows])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", default=os.path.join(ROOT, "data", "annotations", "gold.jsonl"))
    ap.add_argument("--llm", default=os.path.join(ROOT, "data", "processed", "jd_llm.jsonl"))
    ap.add_argument("--regex", default=os.path.join(ROOT, "data", "processed", "jd_regex.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "processed", "eval_report.json"))
    args = ap.parse_args()

    gold_raw = load_jsonl(args.gold)
    gold = {g["doc_id"]: g["fields"] for g in gold_raw}

    llm_rows = load_jsonl(args.llm)
    llm = {r["doc_id"]: r["fields"] for r in llm_rows if r.get("fields")}
    reg = {r["doc_id"]: r["fields"] for r in load_jsonl(args.regex)}

    report = {
        "n_gold": len(gold),
        "n_llm_valid_json": sum(1 for r in llm_rows if r["json_valid"]),
        "n_llm": len(llm_rows),
        "json_valid_rate": round(sum(1 for r in llm_rows if r["json_valid"]) / max(1, len(llm_rows)), 4),
        "llm": evaluate(gold, llm, "Qwen2.5-1.5B-Instruct (local, GGUF Q4_K_M)"),
        "regex": evaluate(gold, reg, "regex/keyword baseline"),
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # 控制台摘要
    print(f"{'field':<14}{'method':<10}{'P':>7}{'R':>7}{'F1':>7}")
    for m in ["regex", "llm"]:
        for f in SET_FIELDS:
            d = report[m]["fields"][f]
            print(f"{f:<14}{m:<10}{d['precision']:>7.3f}{d['recall']:>7.3f}{d['f1']:>7.3f}")
        for f in SCALAR_FIELDS:
            d = report[m]["fields"][f]
            print(f"{f:<14}{m:<10}{'-':>7}{'-':>7}{d['accuracy']:>7.3f}  (acc/macroF1={d['macro_f1']:.3f})")
        d = report[m]["fields"]["exp_years"]
        print(f"{'exp_years':<14}{m:<10}{'-':>7}{'-':>7}{d['exact_match']:>7.3f}  (±1={d['within_1_year']:.3f})")
    print("saved ->", args.out)


if __name__ == "__main__":
    main()

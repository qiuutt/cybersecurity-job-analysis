#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""构造标注集抽样：按岗位族分层，固定种子，输出待标注文件。

用法:
    python scripts/make_gold_sample.py --n 50
输出:
    data/annotations/sample_for_annotation.jsonl  (doc_id/title/city/jd_text)
    data/annotations/sample_view.md               (人工阅读用的排版稿)
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC = os.path.join(ROOT, "data", "processed")
ANN = os.path.join(ROOT, "data", "annotations")

STRATA = [
    ("渗透测试", ["渗透", "红队", "攻防", "漏洞"]),
    ("等保测评", ["等保", "测评", "合规"]),
    ("安全服务", ["安全服务", "安服", "驻场", "售前"]),
    ("安全运营", ["安全运营", "SOC", "监测", "研判"]),
    ("网络安全", ["网络安全", "信息安全", "安全工程师", "安全运维"]),
    ("网络工程", ["网络工程师", "数通", "网络运维", "网络规划"]),
]


def stratum_of(title: str) -> str:
    for name, kws in STRATA:
        if any(k in title for k in kws):
            return name
    return "其他"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=20261209)
    args = ap.parse_args()

    docs = [json.loads(l) for l in open(os.path.join(PROC, "jd_clean.jsonl"), encoding="utf-8") if l.strip()]
    random.seed(args.seed)

    buckets: dict[str, list] = {}
    for d in docs:
        buckets.setdefault(stratum_of(d["title"]), []).append(d)

    # 按各层占比分配，至少 4 条
    total = len(docs)
    picked = []
    for name, items in buckets.items():
        quota = max(4, round(args.n * len(items) / total))
        picked.extend(random.sample(items, min(quota, len(items))))
    random.shuffle(picked)
    picked = picked[:args.n]

    os.makedirs(ANN, exist_ok=True)
    with open(os.path.join(ANN, "sample_for_annotation.jsonl"), "w", encoding="utf-8") as f:
        for d in picked:
            f.write(json.dumps({"doc_id": d["doc_id"], "title": d["title"], "city": d["city"],
                                "company_type": d["company_type"], "jd_text": d["jd_text"]},
                               ensure_ascii=False) + "\n")

    with open(os.path.join(ANN, "sample_view.md"), "w", encoding="utf-8") as f:
        f.write(f"# 待标注样本（{len(picked)} 条，seed={args.seed}）\n\n")
        for i, d in enumerate(picked, 1):
            f.write(f"## [{i}] doc_id={d['doc_id']} ｜ {d['title']} ｜ {d['city']} ｜ {d['company_type']}\n\n")
            f.write(d["jd_text"].replace("\n", "\n") + "\n\n")

    print(f"sampled {len(picked)} docs from {total}")
    for name, items in buckets.items():
        print(f"  {name}: {len(items)}")


if __name__ == "__main__":
    main()

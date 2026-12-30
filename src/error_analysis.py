#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
误差归因：把 LLM 与人工标注的差异自动分类，输出数量分布 + 典型样例。

归因规则（启发式，报告中说明其局限）：
A 强度误判：预测了某技能，原文虽有提及但出现在"优先/了解/加分"等弱要求语境
B 漏抽（词表内）：该技能的同义词在原文出现，但模型没抽出来
C 表述分歧：该技能的同义词在原文不出现（标注依据的是隐含语义/上位概念）
D 过度推断：预测了原文完全没出现的技能（幻觉）
E 单值字段错误：岗位族/学历/经验判错
F 格式错误：JSON 不合法
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema import SKILL_CANON, DUTY_CANON

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC = os.path.join(ROOT, "data", "processed")

WEAK_CUES = ["优先", "了解", "熟悉者优先", "加分", "可选", "了解即可", "有则更好"]


def load(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def main():
    gold = {g["doc_id"]: g for g in load(os.path.join(ROOT, "data", "annotations", "gold.jsonl"))}
    llm = {r["doc_id"]: r for r in load(os.path.join(PROC, "jd_llm.jsonl"))}
    clean = {r["doc_id"]: r for r in load(os.path.join(PROC, "jd_clean.jsonl"))}

    types = Counter()
    examples = []

    for doc_id, g in gold.items():
        r = llm.get(doc_id)
        text = clean.get(doc_id, {}).get("jd_text", "")
        if not r:
            types["G 未覆盖（抽取缺失）"] += 1
            continue
        if not r.get("json_valid") or not r.get("fields"):
            types["F 格式错误"] += 1
            continue
        pred = r["fields"]
        gs = set(g["fields"]["skills_hard"])
        ps = set(pred["skills_hard"])

        for s in ps - gs:  # 误抽
            variants = SKILL_CANON.get(s, [])
            if any(v in text for v in variants):
                ctx = ""
                for v in variants:
                    i = text.find(v)
                    if i >= 0:
                        ctx = text[max(0, i - 20):i + len(v) + 20]
                        break
                if any(c in ctx for c in WEAK_CUES):
                    types["A 强度误判（弱要求当必备）"] += 1
                else:
                    types["A1 原文有提及但标注未采信"] += 1
                if len(examples) < 12:
                    examples.append({"doc_id": doc_id, "type": "A", "skill": s, "ctx": ctx})
            else:
                types["D 过度推断（原文无该技能）"] += 1
                if len(examples) < 12:
                    examples.append({"doc_id": doc_id, "type": "D", "skill": s})

        for s in gs - ps:  # 漏抽
            variants = SKILL_CANON.get(s, [])
            if any(v in text for v in variants):
                types["B 漏抽（词表内表述存在）"] += 1
            else:
                types["C 表述分歧（隐含/上位概念）"] += 1

        # 单值字段
        for f in ["job_family", "edu_min", "level"]:
            if pred.get(f) != g["fields"].get(f):
                types[f"E 单值错误:{f}"] += 1
        if pred.get("exp_years") is not None and g["fields"].get("exp_years") is not None:
            if abs(pred["exp_years"] - g["fields"]["exp_years"]) > 1:
                types["E 单值错误:exp_years"] += 1

    out = {"type_counts": types.most_common(), "examples": examples,
           "n_gold": len(gold), "n_llm_ok": sum(1 for r in llm.values() if r.get("json_valid"))}
    with open(os.path.join(PROC, "error_analysis.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out["type_counts"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

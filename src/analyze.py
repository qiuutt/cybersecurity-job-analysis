#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统计与聚类：把 LLM 抽取结果聚合成岗位市场画像。

输入:
    data/processed/jd_clean.jsonl   清洗后语料（结构化字段）
    data/processed/jd_llm.jsonl     大模型抽取结果（无则回退 regex）
输出:
    data/processed/stats.json       所有图表所需的统计数据
    data/processed/skill_clusters.csv
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from argparse import ArgumentParser
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema import SKILL_CANON, DUTY_CANON, CERT_CANON

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC = os.path.join(ROOT, "data", "processed")


def load(p):
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["auto", "llm", "regex"], default="auto")
    ap.add_argument("--out", default=os.path.join(PROC, "stats.json"))
    args = ap.parse_args()

    clean = pd.DataFrame(load(os.path.join(PROC, "jd_clean.jsonl")))
    llm = {r["doc_id"]: r for r in load(os.path.join(PROC, "jd_llm.jsonl")) if r.get("fields")}
    reg = {r["doc_id"]: r["fields"] for r in load(os.path.join(PROC, "jd_regex.jsonl"))}

    if args.source == "regex":
        fields = {k: v for k, v in reg.items()}
    elif args.source == "llm":
        fields = {k: v["fields"] for k, v in llm.items()}
    elif not llm:
        print("[warn] 无 LLM 抽取结果，使用 regex baseline")
        fields = {k: v for k, v in reg.items()}
    else:
        fields = {k: v["fields"] for k, v in llm.items()}

    rows = []
    for _, d in clean.iterrows():
        f = fields.get(d["doc_id"])
        if not f:
            continue
        rows.append({
            "doc_id": d["doc_id"], "title": d["title"], "city": d["city"],
            "company_type": d["company_type"], "salary_min": d["salary_min"],
            "salary_max": d["salary_max"], "exp_level": d["exp_level"],
            "exp_min": d["exp_min"], "edu_level": d["edu_level"], "text_len": d["text_len"],
            "job_family": f["job_family"], "level": f["level"],
            "exp_years": f["exp_years"],
            "skills_hard": f["skills_hard"], "skills_soft": f["skills_soft"],
            "certificates": f["certificates"], "duties": f["duties"],
            "work_mode": f["work_mode"], "domain": f["domain"],
        })
    df = pd.DataFrame(rows)
    df["salary_mid"] = (df["salary_min"] + df["salary_max"]) / 2
    print("analysis docs:", len(df))

    stats: dict = {}
    stats["n_docs"] = int(len(df))
    stats["n_company"] = int(clean["company_id"].nunique())
    stats["n_cities"] = int(df["city"].nunique())

    # ---- 岗位族 ----
    fam = Counter(df["job_family"])
    stats["job_family"] = fam.most_common()

    # ---- 技能 ----
    sk = Counter(s for lst in df["skills_hard"] for s in lst)
    stats["skills_top"] = sk.most_common(25)
    stats["skills_total_unique"] = len(sk)
    cert = Counter(s for lst in df["certificates"] for s in lst)
    stats["certs"] = cert.most_common()
    duties = Counter(s for lst in df["duties"] for s in lst)
    stats["duties"] = duties.most_common()
    soft = Counter(s for lst in df["skills_soft"] for s in lst)
    stats["soft_skills"] = soft.most_common()
    stats["avg_skills_per_jd"] = round(float(np.mean([len(x) for x in df["skills_hard"]])), 2)

    # ---- 技能共现 ----
    top15 = [s for s, _ in sk.most_common(15)]
    co = pd.DataFrame(0, index=top15, columns=top15)
    for lst in df["skills_hard"]:
        s = set(lst) & set(top15)
        for a in s:
            for b in s:
                co.loc[a, b] += 1
    stats["cooccurrence"] = {"labels": top15, "matrix": co.values.tolist()}

    # ---- 技能聚类（KMeans on 技能二值矩阵 + 职责动作）----
    from sklearn.feature_extraction.text import TfidfTransformer
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    vocab = list(SKILL_CANON.keys()) + list(DUTY_CANON)
    mat = np.zeros((len(df), len(vocab)))
    for i, (skl, dt) in enumerate(zip(df["skills_hard"], df["duties"])):
        for s in list(skl) + list(dt):
            if s in vocab:
                mat[i, vocab.index(s)] += 1
    tfidf = TfidfTransformer().fit_transform(mat)
    best = None
    for k in [3, 4, 5, 6]:
        km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(tfidf)
        if len(set(km.labels_)) < 2:
            continue
        try:
            sil = silhouette_score(tfidf, km.labels_, metric="cosine")
        except Exception:
            sil = -1
        if best is None or sil > best[1]:
            best = (k, sil, km)
    k, sil, km = best
    df["cluster"] = km.labels_
    clusters = []
    for c in range(k):
        sub = df[df["cluster"] == c]
        top_skills = Counter(s for lst in sub["skills_hard"] for s in lst).most_common(6)
        top_fam = Counter(sub["job_family"]).most_common(2)
        clusters.append({
            "cluster": c, "n": int(len(sub)),
            "share": round(len(sub) / len(df), 3),
            "top_skills": top_skills,
            "top_family": top_fam,
            "median_salary": float(sub["salary_mid"].median()) if sub["salary_mid"].notna().any() else None,
            "median_exp": float(sub["exp_min"].median()) if sub["exp_min"].notna().any() else None,
        })
    stats["clusters"] = {"k": int(k), "silhouette": round(float(sil), 4), "items": clusters}
    df[["doc_id", "job_family", "cluster", "salary_mid", "exp_min"]].to_csv(
        os.path.join(PROC, "skill_clusters.csv"), index=False, encoding="utf-8-sig")

    # ---- 薪资 ----
    sal = df.dropna(subset=["salary_mid"])
    sal = sal[(sal["salary_min"] >= 2000) & (sal["salary_max"] <= 200000)]  # 剔除异常/日薪
    stats["salary"] = {
        "n": int(len(sal)),
        "median": float(sal["salary_mid"].median()),
        "mean": float(sal["salary_mid"].mean()),
        "p25": float(sal["salary_mid"].quantile(.25)),
        "p75": float(sal["salary_mid"].quantile(.75)),
        "by_family": [
            {"family": f, "n": int(len(g)), "median": float(g["salary_mid"].median())}
            for f, g in sal.groupby("job_family") if len(g) >= 3
        ],
        "by_exp": [
            {"exp": e, "n": int(len(g)), "median": float(g["salary_mid"].median())}
            for e, g in sal.groupby("exp_level") if len(g) >= 3
        ],
        "by_city": [
            {"city": c, "n": int(len(g)), "median": float(g["salary_mid"].median())}
            for c, g in sal.groupby("city") if len(g) >= 5
        ],
        "box_by_family": {f: g["salary_mid"].tolist() for f, g in sal.groupby("job_family") if len(g) >= 3},
    }

    # ---- 学历 / 经验 / 城市 / 企业类型 ----
    stats["edu"] = Counter(df["edu_level"]).most_common()
    stats["exp"] = Counter(df["exp_level"]).most_common()
    stats["level"] = Counter(df["level"]).most_common()
    stats["city"] = Counter(df["city"]).most_common(12)
    stats["company_type"] = Counter(df["company_type"]).most_common()
    ct_fam = pd.crosstab(df["company_type"], df["job_family"])
    stats["company_type_family"] = {
        "index": ct_fam.index.tolist(), "columns": ct_fam.columns.tolist(),
        "values": ct_fam.values.tolist(),
    }
    stats["work_mode"] = Counter(w for lst in df["work_mode"] for w in lst).most_common()
    stats["domain"] = Counter(d for lst in df["domain"] for d in lst).most_common()

    # ---- 文本长度 ----
    stats["text_len"] = {
        "mean": float(df["text_len"].mean()), "median": float(df["text_len"].median()),
        "p90": float(df["text_len"].quantile(.9)), "max": int(df["text_len"].max()),
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(json.dumps({k: stats[k] for k in ["n_docs", "n_company", "n_cities"]}, ensure_ascii=False))
    print("family:", stats["job_family"][:6])
    print("top skills:", stats["skills_top"][:8])
    print("salary median:", stats["salary"]["median"], "n=", stats["salary"]["n"])
    print("clusters k=", stats["clusters"]["k"], "sil=", stats["clusters"]["silhouette"])


if __name__ == "__main__":
    main()

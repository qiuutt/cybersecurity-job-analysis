#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
清洗与脱敏：
1) 结构归一：空白/全半角/HTML 残留；剔除平台风险提示等模板噪声
2) 结构化解析：薪资、经验、学历、城市、招聘人数、发布时间
3) 脱敏：公司名 -> 匿名 ID + 企业类型；地址 -> 城市级；正文中的手机号/邮箱/微信/身份证
   一律掩码；岗位正文保留（研究必需），但去掉可定位到个人的信息
4) 去重：正文指纹 + 近似去重（SimHash 简化版：3-gram 集合 Jaccard）

输入:  data/raw/jd_raw.jsonl
输出:  data/processed/jd_clean.jsonl      (含原始公司名，仅本地研究使用，不公开)
       data/processed/publish/jd_public.jsonl (对外发布版，公司名已匿名)
       data/processed/jd_clean.csv
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import unicodedata
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw", "jd_raw.jsonl")
OUT = os.path.join(ROOT, "data", "processed")
PUB = os.path.join(OUT, "publish")

BOILERPLATE = [
    "以担保或任何理由索取财物", "扣押证照", "均涉嫌违法", "请提高警惕",
    "智联招聘", "举报", "投诉",
]

PII_PATTERNS = [
    (re.compile(r"1[3-9]\d{9}"), "[PHONE]"),
    (re.compile(r"0\d{2,3}-\d{7,8}"), "[TEL]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[EMAIL]"),
    (re.compile(r"(微信|wechat|WeChat|QQ|qq)[:：\s]*[A-Za-z0-9_-]{5,}"), r"\1[IM]"),
    (re.compile(r"\d{17}[\dXx]"), "[IDNO]"),
]


def norm_text(s: str) -> str:
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u200b", "").replace("\ufeff", "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    lines = [ln.strip() for ln in s.split("\n")]
    lines = [ln for ln in lines if ln and not any(b in ln for b in BOILERPLATE)]
    return "\n".join(lines).strip()


def mask_pii(s: str) -> str:
    for pat, rep in PII_PATTERNS:
        s = pat.sub(rep, s)
    return s


# ---------- 薪资 ----------
def parse_salary(raw: str) -> dict:
    raw = (raw or "").strip()
    res = {"salary_raw": raw, "salary_min": None, "salary_max": None, "salary_unit": None,
           "salary_months": 12, "salary_type": "unknown"}
    if not raw or "面议" in raw or "薪资面议" in raw:
        res["salary_type"] = "negotiable"
        return res
    # 月薪 x-y 元 / 万 / K
    m = re.search(r"(\d+(?:\.\d+)?)\s*[-~—]\s*(\d+(?:\.\d+)?)\s*(万|k|K|千|元)?", raw)
    if not m:
        m1 = re.search(r"(\d+(?:\.\d+)?)\s*(万|k|K|千|元)", raw)
        if m1:
            v = float(m1.group(1)) * {"万": 10000, "千": 1000, "k": 1000, "K": 1000, "元": 1}[m1.group(2)]
            res.update(salary_min=v, salary_max=v, salary_unit="元/月", salary_type="monthly")
        return res
    lo, hi, unit = float(m.group(1)), float(m.group(2)), m.group(3) or ""
    unit = unit or ("万" if "万" in raw else ("元" if "元" in raw else "k"))
    mult = {"万": 10000, "千": 1000, "k": 1000, "K": 1000, "元": 1}.get(unit, 1000)
    lo, hi = lo * mult, hi * mult
    res.update(salary_min=lo, salary_max=hi, salary_unit="元/月", salary_type="monthly")
    m13 = re.search(r"·?(\d{2})薪", raw)
    if m13:
        res["salary_months"] = int(m13.group(1))
    if "元/天" in raw or "元/时" in raw or "/天" in raw:
        res["salary_type"] = "daily"
        res["salary_unit"] = "元/天"
    return res


# ---------- 经验 / 学历 ----------
def parse_experience(raw: str) -> dict:
    raw = (raw or "").strip()
    out = {"exp_raw": raw, "exp_min": None, "exp_max": None, "exp_level": "unknown"}
    if not raw:
        return out
    if "不限" in raw or "无经验" in raw:
        out["exp_level"] = "不限"
        out["exp_min"], out["exp_max"] = 0, 0
        return out
    if "应届" in raw or "在校" in raw or "实习" in raw:
        out["exp_level"] = "应届/实习"
        out["exp_min"], out["exp_max"] = 0, 1
        return out
    m = re.search(r"(\d+)\s*[-~—]\s*(\d+)\s*年", raw)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
    else:
        m2 = re.search(r"(\d+)\s*年", raw)
        lo = hi = int(m2.group(1)) if m2 else None
        if lo is None:
            return out
    out["exp_min"], out["exp_max"] = lo, hi
    if hi <= 1:
        out["exp_level"] = "0-1年"
    elif hi <= 3:
        out["exp_level"] = "1-3年"
    elif hi <= 5:
        out["exp_level"] = "3-5年"
    elif hi <= 10:
        out["exp_level"] = "5-10年"
    else:
        out["exp_level"] = "10年以上"
    return out


EDU_ORDER = {"不限": 0, "中专": 1, "高中": 1, "大专": 2, "本科": 3, "硕士": 4, "博士": 5}


def parse_education(raw: str) -> dict:
    raw = (raw or "").strip()
    out = {"edu_raw": raw, "edu_level": "unknown", "edu_rank": None}
    if not raw:
        return out
    for k in ["博士", "硕士", "本科", "大专", "中专", "高中"]:
        if k in raw:
            out["edu_level"], out["edu_rank"] = k, EDU_ORDER[k]
            return out
    if "不限" in raw or "学历不限" in raw:
        out["edu_level"], out["edu_rank"] = "不限", 0
    return out


COMPANY_TYPE_RULES = [
    (["银行", "证券", "保险", "基金", "信托", "金融"], "金融"),
    (["中国移动", "中国联通", "中国电信", "移动通信", "通信集团"], "运营商"),
    (["国家电网", "南方电网", "电网", "能源", "电力", "石油", "石化", "烟草", "铁路", "地铁", "航空"], "能源交通国企"),
    (["大学", "学院", "学校", "中学", "小学", "研究院", "研究所", "实验室", "医院", "疾控"], "高校/科研/医疗"),
    (["中心", "管理局", "委员会", "信息中心", "事业单位", "政务", "大数据局"], "事业单位/政府"),
    (["安全", "网安", "信息安全", "科技", "网络", "信息", "数据", "软件", "系统集成", "集成"],
     "科技/安全厂商/集成商"),
]


def infer_company_type(name: str) -> str:
    for kws, label in COMPANY_TYPE_RULES:
        if any(k in name for k in kws):
            return label
    return "其他企业"


def simhash_shingles(text: str, k: int = 3, n: int = 4) -> set:
    t = re.sub(r"\s+", "", text)
    return {t[i:i + n] for i in range(0, max(1, len(t) - n + 1), 1)} if len(t) > n else {t}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(PUB, exist_ok=True)
    rows = [json.loads(l) for l in open(RAW, encoding="utf-8") if l.strip()]
    print("raw docs:", len(rows))

    seen_company: dict[str, str] = {}
    out = []
    shingles_cache = []

    for r in rows:
        jd = norm_text(r.get("jd_text", ""))
        if len(jd) < 80:
            continue

        # 近似去重
        sh = simhash_shingles(jd)
        dup = False
        for prev_sh, prev_id in shingles_cache:
            if jaccard(sh, prev_sh) > 0.85:
                dup = True
                break
        if dup:
            continue

        company_raw = norm_text(r.get("company_raw", ""))
        cid = seen_company.setdefault(company_raw, f"C{len(seen_company)+1:04d}")
        ctype = infer_company_type(company_raw)

        rec = {
            "doc_id": r["doc_id"],
            "source": r["source"],
            "source_url": r["source_url"],
            "fetched_at": r["fetched_at"],
            "title": norm_text(r.get("title", "")),
            "company_id": cid,
            "company_type": ctype,
            "city": norm_text(r.get("city_raw", "")),
            "district": "",
            "headcount": norm_text(r.get("headcount_raw", "")),
            "publish_date": norm_text(r.get("publish_raw", "")),
            "jd_text": mask_pii(jd),
            "text_len": len(jd),
            "robots_allowed": r.get("robots_allowed", True),
            "robots_snapshot_sha256": r.get("robots_snapshot_sha256", ""),
        }
        rec.update(parse_salary(r.get("salary_raw", "")))
        rec.update(parse_experience(r.get("exp_raw", "")))
        rec.update(parse_education(r.get("edu_raw", "")))

        # 地址脱敏：仅保留城市级
        addr = norm_text(r.get("address_raw", ""))
        rec["address_level"] = "city" if addr else "none"

        out.append(rec)
        shingles_cache.append((sh, rec["doc_id"]))

    print("after dedupe:", len(out))

    with open(os.path.join(OUT, "jd_clean.jsonl"), "w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # 对外发布版：去掉原始公司名/URL，仅保留匿名 ID 与来源站点
    with open(os.path.join(PUB, "jd_public.jsonl"), "w", encoding="utf-8") as f:
        for r in out:
            pub = {k: v for k, v in r.items() if k not in ("source_url",)}
            pub["source_site"] = "zhaopin_mobile"
            f.write(json.dumps(pub, ensure_ascii=False) + "\n")

    # CSV（便于用 Excel/表格工具查看；不含公司名）
    fields = ["doc_id", "source", "title", "company_id", "company_type", "city",
              "headcount", "publish_date", "salary_raw", "salary_min", "salary_max",
              "exp_raw", "exp_level", "edu_raw", "edu_level", "text_len"]
    with open(os.path.join(OUT, "jd_clean.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in out:
            w.writerow(r)

    stats = {
        "docs_raw": len(rows),
        "docs_clean": len(out),
        "avg_text_len": round(sum(r["text_len"] for r in out) / max(1, len(out)), 1),
        "median_text_len": sorted(r["text_len"] for r in out)[len(out) // 2] if out else 0,
        "company_count": len(seen_company),
        "city_counts": Counter(r["city"] for r in out).most_common(15),
        "company_type_counts": Counter(r["company_type"] for r in out),
        "edu_counts": Counter(r["edu_level"] for r in out),
        "exp_counts": Counter(r["exp_level"] for r in out),
        "salary_parsed": sum(1 for r in out if r["salary_min"]),
    }
    with open(os.path.join(OUT, "clean_stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

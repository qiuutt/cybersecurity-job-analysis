#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
正则 / 词典 baseline：不依赖任何模型，用词表命中 + 标题规则做抽取。
作用：给大模型结果提供下限参照，并量化"规则法在隐含表达上的召回缺口"。

用法:
    python src/baseline_regex.py --in data/processed/jd_clean.jsonl \
        --out data/processed/jd_regex.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from schema import SKILL_CANON, SOFT_CANON, CERT_CANON, JOB_FAMILY, EDU

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TITLE_RULES = [
    (["渗透", "红队", "攻防", "漏洞挖掘"], "渗透测试工程师"),
    (["等保", "测评", "合规", "风险评估"], "等保测评/合规"),
    (["安全运营", "SOC", "监测", "研判"], "安全运营/SOC"),
    (["安全服务", "安服", "驻场", "安全售前", "安全交付"], "安全服务工程师"),
    (["信息安全", "网络安全", "安全工程师", "安全运维", "安全建设"], "网络安全工程师"),
    (["网络工程师", "数通", "网络规划", "网络实施", "网络运维", "网络管理"], "网络工程师"),
    (["运维", "机房", "IDC", "弱电", "系统运维"], "网络运维/IDC"),
]

DUTY_RULES = [
    (["部署", "实施", "上线", "安装调试", "割接"], "部署实施"),
    (["运维", "维护", "日常管理", "巡检"], "日常运维"),
    (["监控", "告警", "研判", "值守"], "监控告警"),
    (["应急", "响应", "处置", "溯源"], "应急处置"),
    (["漏洞", "补丁", "扫描", "基线"], "漏洞管理"),
    (["渗透", "攻击测试", "红队", "攻防"], "渗透测试"),
    (["评估", "测评", "风险"], "安全评估"),
    (["等保", "合规", "审计", "检查"], "合规审计"),
    (["策略", "配置", "规则"], "策略配置"),
    (["日志", "流量分析", "数据分析"], "日志分析"),
    (["巡检", "值班", "7*24", "7×24"], "巡检值守"),
    (["方案", "文档", "标书", "报告"], "方案编写"),
    (["客户", "甲方", "用户", "支撑", "服务交付"], "客户支持"),
    (["培训", "宣贯", "意识"], "培训赋能"),
    (["项目管理", "进度", "交付管理", "统筹"], "项目管理"),
    (["规划", "设计", "架构", "方案设计"], "规划建设"),
]


def match_title(title: str) -> str:
    for kws, fam in TITLE_RULES:
        if any(k in title for k in kws):
            return fam
    return "其他"


def match_edu(text: str) -> str:
    for k in ["博士", "硕士", "本科", "大专"]:
        if k in text:
            return k
    if "学历不限" in text or "不限学历" in text:
        return "不限"
    return "不限"


def match_exp(text: str) -> int | None:
    m = re.search(r"(\d+)\s*年以上", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*[-~—]\s*(\d+)\s*年", text)
    if m:
        return int(m.group(1))
    m = re.search(r"(\d+)\s*年(?:以上)?(?:工作)?经验", text)
    if m:
        return int(m.group(1))
    return None


def build_regexes(vocab: dict) -> list[tuple[str, re.Pattern]]:
    out = []
    for canon, variants in vocab.items():
        pats = [re.escape(v) for v in sorted(variants, key=len, reverse=True)]
        out.append((canon, re.compile("|".join(pats), re.IGNORECASE)))
    return out


SKILL_RE = build_regexes(SKILL_CANON)
SOFT_RE = build_regexes(SOFT_CANON)
CERT_RE = build_regexes(CERT_CANON)


def extract(doc: dict) -> dict:
    text = doc["jd_text"]
    title = doc["title"]
    skills = [c for c, p in SKILL_RE if p.search(text)]
    soft = [c for c, p in SOFT_RE if p.search(text)]
    certs = [c for c, p in CERT_RE if p.search(text)]
    duties = []
    for kws, canon in DUTY_RULES:
        if any(k in text for k in kws) and canon not in duties:
            duties.append(canon)
    mode = []
    if "驻场" in text or "驻点" in text:
        mode.append("驻场")
    if re.search(r"7\s*[×x*]\s*24|值班|倒班", text):
        mode.append("7×24值班")
    if "出差" in text:
        mode.append("出差")
    if not mode:
        mode = ["未明确"]
    domain = []
    if re.search(r"数据安全|数据分类分级|DLP|脱敏", text):
        domain.append("数据安全")
    if "云" in text and "安全" in text:
        domain.append("云安全")
    if re.search(r"工控|工业控制|OT", text):
        domain.append("工控安全")
    if re.search(r"等保|等级保护|合规|审计", text):
        domain.append("安全管理/合规")
    if re.search(r"渗透|攻防|红队|红蓝", text):
        domain.append("攻防对抗")
    if not domain:
        domain = ["网络安全"]
    return {
        "doc_id": doc["doc_id"],
        "method": "regex_baseline",
        "fields": {
            "job_family": match_title(title),
            "level": "未明确",
            "edu_min": match_edu(text) if match_edu(text) in EDU else "不限",
            "exp_years": match_exp(text),
            "skills_hard": skills,
            "skills_soft": soft,
            "certificates": certs,
            "duties": duties,
            "work_mode": mode,
            "domain": domain,
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", default=os.path.join(ROOT, "data", "processed", "jd_clean.jsonl"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "processed", "jd_regex.jsonl"))
    args = ap.parse_args()
    docs = [json.loads(l) for l in open(args.inp, encoding="utf-8") if l.strip()]
    with open(args.out, "w", encoding="utf-8") as f:
        for d in docs:
            f.write(json.dumps(extract(d), ensure_ascii=False) + "\n")
    print("done", len(docs))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Prompt 模板：受约束的 JSON 抽取（词表封闭，便于与正则 baseline 对齐评估）。"""
from __future__ import annotations

import json
from schema import (JOB_FAMILY, LEVEL, EDU, SKILL_CANON, SOFT_CANON, CERT_CANON,
                    DUTY_CANON, WORK_MODE, DOMAIN)

_VOCAB = "技能词表：" + "、".join(SKILL_CANON.keys())
_SOFT = "软技能词表：" + "、".join(SOFT_CANON.keys())
_CERT = "证书词表：" + "、".join(CERT_CANON.keys())
_DUTY = "职责动作词表：" + "、".join(DUTY_CANON)

SYSTEM = f"""你是招聘岗位(JD)信息抽取器。阅读岗位原文，只输出一个 JSON 对象，不要解释、不要代码块。
规则：
1) 原文没有的信息填 null 或 []；不要推测。
2) 只能从下列词表中挑选取值，词表外一律不要输出。
3) 数组字段必须列全：原文每出现一个词表内的词就收进对应数组，通常 3–10 个，不要只写 1–2 个。
4) 字段顺序固定，必须按此顺序输出：skills_hard, certificates, duties, skills_soft, job_family, level, edu_min, exp_years, work_mode, domain
5) 岗位族单选：{'、'.join(JOB_FAMILY)}
6) 层级单选：{'、'.join(LEVEL)}；最低学历单选：{'、'.join(EDU)}；安全域单选：{'、'.join(DOMAIN)}
7) 工作形态可多选：{'、'.join(WORK_MODE)}
8) {_VOCAB}
9) {_SOFT}
10) {_CERT}
11) {_DUTY}
12) 输出结构：{{"skills_hard":[],"certificates":[],"duties":[],"skills_soft":[],"job_family":"","level":"","edu_min":"","exp_years":null,"work_mode":[],"domain":[]}}"""

FEWSHOT = [
    {
        "role": "user",
        "content": "岗位名称：网络安全工程师\n正文：负责防火墙、WAF、态势感知等安全设备的部署与策略配置；日常监控安全告警并进行日志分析，处置安全事件；配合完成等保2.0测评整改。要求本科及以上，3年以上经验，熟悉TCP/IP与Linux，持有CISP证书优先，需驻场。",
    },
    {
        "role": "assistant",
        "content": json.dumps({
            "skills_hard": ["防火墙", "WAF", "态势感知", "日志分析", "等保2.0", "TCP/IP", "Linux"],
            "certificates": ["CISP"],
            "duties": ["部署实施", "策略配置", "监控告警", "应急处置"],
            "skills_soft": [],
            "job_family": "网络安全工程师", "level": "未明确", "edu_min": "本科", "exp_years": 3,
            "work_mode": ["驻场"], "domain": ["网络安全"],
        }, ensure_ascii=False),
    },
    {
        "role": "user",
        "content": "岗位名称：网络工程师\n正文：负责园区网路由交换设备运维，VLAN划分与网络故障排查；负责华为交换机配置与机房巡检。熟悉OSPF、BGP，大专以上学历，2年经验。",
    },
    {
        "role": "assistant",
        "content": json.dumps({
            "skills_hard": ["路由交换", "华为/华三设备", "TCP/IP"],
            "certificates": [],
            "duties": ["日常运维", "巡检值守", "策略配置"],
            "skills_soft": [],
            "job_family": "网络工程师", "level": "未明确", "edu_min": "大专", "exp_years": 2,
            "work_mode": ["未明确"], "domain": ["未明确"],
        }, ensure_ascii=False),
    },
]


def build_messages(title: str, text: str, max_chars: int = 900) -> list[dict]:
    body = text[:max_chars]
    return [{"role": "system", "content": SYSTEM}] + FEWSHOT + [
        {"role": "user", "content": f"岗位名称：{title}\n正文：{body}"}
    ]


REPAIR_HINT = "上次输出不是合法 JSON。请只输出一个 JSON 对象，键必须为 job_family/level/edu_min/exp_years/skills_hard/skills_soft/certificates/duties/work_mode/domain。"

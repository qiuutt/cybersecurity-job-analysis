#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抽取任务的目标结构与词表（LLM 与正则 baseline 共用，保证可比性）。"""
from __future__ import annotations

JOB_FAMILY = [
    "网络工程师",        # 网络规划/实施/运维，数通为主
    "网络安全工程师",    # 安全建设、设备运维、安全运维
    "渗透测试工程师",    # 攻防、漏洞挖掘、红队
    "安全服务工程师",    # 安服、驻场、售前售后、应急
    "等保测评/合规",     # 等级保护、风险评估、咨询
    "安全运营/SOC",      # 监测、告警、研判
    "网络运维/IDC",      # 机房、弱电、运维值守
    "其他",
]

LEVEL = ["实习", "初级", "中级", "高级", "未明确"]

EDU = ["不限", "大专", "本科", "硕士", "博士"]

# 硬技能规范化词表（同义归一）
SKILL_CANON = {
    "防火墙": ["防火墙", "FW", "下一代防火墙", "NGFW"],
    "WAF": ["WAF", "web应用防火墙", "Web应用防火墙"],
    "IDS/IPS": ["IDS", "IPS", "入侵检测", "入侵防御", "入侵检测系统", "入侵防御系统"],
    "堡垒机": ["堡垒机", "运维审计"],
    "态势感知": ["态势感知", "安全态势"],
    "SIEM/SOC": ["SIEM", "SOC", "安全运营中心", "日志审计平台"],
    "漏洞扫描": ["漏洞扫描", "漏扫", "基线扫描", "扫描器"],
    "渗透测试": ["渗透测试", "渗透", "penetration test", "护网", "红队", "红蓝对抗"],
    "代码审计": ["代码审计", "源码审计", "白盒"],
    "应急响应": ["应急响应", "应急处突", "事件响应", "溯源"],
    "等保2.0": ["等保", "等级保护", "等保2.0", "等保测评", "分级保护"],
    "风险评估": ["风险评估", "风险分析", "安全评估"],
    "安全加固": ["安全加固", "基线加固", "漏洞修复", "整改"],
    "日志分析": ["日志分析", "日志审计", "日志研判"],
    "流量分析": ["流量分析", "流量监测", "全流量", "NTA"],
    "威胁情报": ["威胁情报", "情报"],
    "蜜罐": ["蜜罐", "欺骗防御"],
    "零信任": ["零信任", "SDP"],
    "VPN": ["VPN", "专线加密"],
    "终端安全": ["终端安全", "EDR", "杀毒", "防病毒", "主机安全"],
    "数据安全": ["数据安全", "数据分类分级", "DLP", "数据防泄漏", "脱敏"],
    "云安全": ["云安全", "云平台安全", "阿里云", "腾讯云", "华为云"],
    "容器安全": ["容器安全", "K8s安全"],
    "工控安全": ["工控安全", "工业控制", "OT安全"],
    "密码应用": ["密码", "国密", "商用密码", "加密", "PKI", "CA"],
    "身份认证": ["身份认证", "IAM", "4A", "统一认证"],
    "安全运营": ["安全运营", "安全值守", "监控运营"],
    "Linux": ["Linux", "linux", "centos", "ubuntu", "麒麟", "统信"],
    "Windows": ["Windows", "windows", "AD域", "域控"],
    "TCP/IP": ["TCP/IP", "TCP IP", "网络协议", "IP协议", "HTTP协议", "DNS"],
    "路由交换": ["路由", "交换", "OSPF", "BGP", "VLAN", "STP", "组网", "数通"],
    "华为/华三设备": ["华为", "H3C", "华三", "CE", "NE", "S系列交换机"],
    "负载均衡": ["负载均衡", "F5", "LB"],
    "虚拟化": ["虚拟化", "VMware", "KVM", "超融合"],
    "Python": ["Python", "python"],
    "Shell": ["Shell", "shell", "bash", "脚本"],
    "数据库": ["MySQL", "Oracle", "SQL Server", "数据库", "Redis", "MongoDB"],
    "中间件": ["中间件", "Tomcat", "Nginx", "Apache", "Weblogic", "IIS"],
    "Docker/K8s": ["Docker", "K8s", "Kubernetes", "容器"],
}

SOFT_CANON = {
    "沟通协调": ["沟通", "协调", "跨部门"],
    "文档编写": ["文档", "方案编写", "报告编写", "标书"],
    "团队协作": ["团队", "协作", "配合"],
    "抗压能力": ["抗压", "压力"],
    "学习能力": ["学习能力", "自学"],
    "责任心": ["责任心", "敬业"],
    "项目管理": ["项目管理", "进度管理", "交付管理"],
}

CERT_CANON = {
    "CISP": ["CISP", "注册信息安全专业人员"],
    "CISSP": ["CISSP"],
    "CISAW": ["CISAW"],
    "NISP": ["NISP"],
    "OSCP": ["OSCP"],
    "CEH": ["CEH"],
    "CISP-PTE": ["CISP-PTE", "PTE"],
    "HCIP/HCIE": ["HCIP", "HCIE", "HCIA", "华为认证"],
    "CCNA/CCNP": ["CCNA", "CCNP", "思科认证"],
    "RHCE": ["RHCE", "红帽认证"],
    "软考": ["软考", "信息系统项目管理师", "网络工程师中级", "系统集成项目管理"],
    "注册安全工程师": ["注册安全工程师"],
    "等保测评师": ["测评师", "等级保护测评师"],
    "CISP-DSG": ["CISP-DSG", "DSG"],
}

DUTY_CANON = [
    "规划建设", "部署实施", "日常运维", "监控告警", "应急处置", "漏洞管理",
    "渗透测试", "安全评估", "合规审计", "策略配置", "日志分析", "巡检值守",
    "方案编写", "客户支持", "培训赋能", "项目管理",
]

WORK_MODE = ["驻场", "7×24值班", "出差", "未明确"]

DOMAIN = ["网络安全", "数据安全", "云安全", "工控安全", "密码应用", "安全管理/合规",
          "攻防对抗", "终端安全", "未明确"]

SCHEMA_FIELDS = ["job_family", "level", "edu_min", "exp_years", "skills_hard",
                 "skills_soft", "certificates", "duties", "work_mode", "domain"]

FIELD_ZH = {
    "job_family": "岗位族", "level": "层级", "edu_min": "最低学历", "exp_years": "经验年限",
    "skills_hard": "硬技能", "skills_soft": "软技能", "certificates": "证书",
    "duties": "职责动作", "work_mode": "工作形态", "domain": "安全域",
}


def canon_skill(text: str) -> str | None:
    """把一个技能提及映射到规范词（用于规则 baseline 与结果归一）。"""
    low = text.lower()
    for canon, variants in SKILL_CANON.items():
        for v in variants:
            if v.lower() in low:
                return canon
    return None


def canon_cert(text: str) -> str | None:
    low = text.lower()
    for canon, variants in CERT_CANON.items():
        for v in variants:
            if v.lower() in low:
                return canon
    return None

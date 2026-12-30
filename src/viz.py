#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""可视化：把 stats.json / eval_report.json 画成报告用图（中文标注）。"""
from __future__ import annotations

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROC = os.path.join(ROOT, "data", "processed")
FIG = os.path.join(ROOT, "figures")

FONT_CANDIDATES = [
    os.path.join(os.path.dirname(ROOT), "NotoSansCJKsc.otf"),
    os.path.join(ROOT, "assets", "NotoSansCJKsc.otf"),
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
]
FONT_PATH = next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
if FONT_PATH:
    try:
        fm.fontManager.addfont(FONT_PATH)
        plt.rcParams["font.family"] = fm.FontProperties(fname=FONT_PATH).get_name()
    except Exception:
        plt.rcParams["font.family"] = "Microsoft YaHei" if os.name == "nt" else "sans-serif"
else:
    plt.rcParams["font.family"] = ["Microsoft YaHei", "SimHei", "sans-serif"]
plt.rcParams["axes.unicode_minus"] = False
plt.rcParams["figure.dpi"] = 150

C_MAIN = "#2f4f6f"
C_ACC = "#d9822b"
C_L = "#8aa7bd"


def save(fig, name):
    os.makedirs(FIG, exist_ok=True)
    p = os.path.join(FIG, name)
    fig.tight_layout()
    fig.savefig(p, bbox_inches="tight")
    plt.close(fig)
    print("saved", name)


def fig_family(stats):
    data = stats["job_family"]
    labels = [d[0] for d in data][::-1]
    vals = [d[1] for d in data][::-1]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    bars = ax.barh(labels, vals, color=C_MAIN)
    for b, v in zip(bars, vals):
        ax.text(v + max(vals) * 0.01, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=9)
    ax.set_xlabel("岗位数")
    ax.set_title("图1  样本岗位族分布（n=%d）" % stats["n_docs"])
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig01_job_family.png")


def fig_skills(stats):
    data = stats["skills_top"][:20][::-1]
    labels = [d[0] for d in data]
    vals = [d[1] for d in data]
    fig, ax = plt.subplots(figsize=(8, 6))
    bars = ax.barh(labels, vals, color=C_ACC)
    for b, v in zip(bars, vals):
        ax.text(v + 0.5, b.get_y() + b.get_height() / 2, str(v), va="center", fontsize=9)
    ax.set_xlabel("提及岗位数（LLM 抽取）")
    ax.set_title("图2  JD 中出现频率最高的 20 项硬技能")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig02_top_skills.png")


def fig_cooccurrence(stats):
    co = stats["cooccurrence"]
    labels = co["labels"]
    m = np.array(co["matrix"], dtype=float)
    fig, ax = plt.subplots(figsize=(8.2, 7))
    im = ax.imshow(m, cmap="YlGnBu")
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=8)
    for i in range(len(labels)):
        for j in range(len(labels)):
            if m[i, j] >= 3:
                ax.text(j, i, int(m[i, j]), ha="center", va="center", fontsize=6.5,
                        color="white" if m[i, j] > m.max() * 0.55 else "#213")
    fig.colorbar(im, ax=ax, shrink=.8, label="同现岗位数")
    ax.set_title("图3  Top15 技能共现矩阵")
    save(fig, "fig03_skill_cooccurrence.png")


def fig_clusters(stats):
    items = stats["clusters"]["items"]
    k = stats["clusters"]["k"]
    skills = sorted({s for it in items for s, _ in it["top_skills"]})
    mat = np.zeros((k, len(skills)))
    for it in items:
        for s, n in it["top_skills"]:
            mat[it["cluster"], skills.index(s)] = n
    fig, ax = plt.subplots(figsize=(9, 4.6))
    im = ax.imshow(mat, cmap="OrRd", aspect="auto")
    ax.set_xticks(range(len(skills)))
    ax.set_xticklabels(skills, rotation=60, ha="right", fontsize=8)
    ax.set_yticks(range(k))
    ax.set_yticklabels([f"簇{c} (n={items[c]['n']}, 占比{items[c]['share']:.0%})" for c in range(k)], fontsize=9)
    for i in range(k):
        for j in range(len(skills)):
            if mat[i, j] > 0:
                ax.text(j, i, int(mat[i, j]), ha="center", va="center", fontsize=7)
    fig.colorbar(im, ax=ax, shrink=.75, label="簇内提及岗位数")
    ax.set_title(f"图4  基于技能二值矩阵的 KMeans 聚类（k={k}, silhouette={stats['clusters']['silhouette']}）")
    save(fig, "fig04_skill_clusters.png")


def fig_salary(stats):
    box = stats["salary"]["box_by_family"]
    labels = sorted(box, key=lambda f: np.median(box[f]))
    data = [box[f] for f in labels]
    fig, ax = plt.subplots(figsize=(8.4, 4.6))
    try:
        bp = ax.boxplot(data, tick_labels=labels, patch_artist=True, showfliers=False)
    except TypeError:
        bp = ax.boxplot(data, labels=labels, patch_artist=True, showfliers=False)
    for patch in bp["boxes"]:
        patch.set_facecolor(C_L)
    ax.set_ylabel("月薪中位值（元）")
    ax.set_title("图3  各岗位族月薪分布（剔除日薪与异常值）")
    ax.tick_params(axis="x", rotation=20)
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig03_salary_by_family.png")


def fig_salary_exp(stats):
    d = stats["salary"]["by_exp"]
    order = ["不限", "0-1年", "1-3年", "3-5年", "5-10年", "10年以上", "应届/实习"]
    d = [x for x in d if x["exp"] in order]
    d.sort(key=lambda x: order.index(x["exp"]))
    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    ax.plot([x["exp"] for x in d], [x["median"] for x in d], marker="o", color=C_MAIN, lw=2)
    for x in d:
        ax.annotate(f'{int(x["median"]):,}\n(n={x["n"]})', (x["exp"], x["median"]),
                    textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8)
    ax.set_ylabel("月薪中位值（元）")
    ax.set_xlabel("经验要求")
    ax.set_title("图6  经验要求与月薪中位值")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig06_salary_by_experience.png")


def fig_city(stats):
    d = sorted(stats["salary"]["by_city"], key=lambda x: -x["n"])[:10]
    fig, ax1 = plt.subplots(figsize=(8.4, 4.4))
    x = np.arange(len(d))
    ax1.bar(x, [i["n"] for i in d], color=C_L, label="岗位数")
    ax1.set_ylabel("岗位数")
    ax1.set_xticks(x)
    ax1.set_xticklabels([i["city"] for i in d], rotation=20)
    ax2 = ax1.twinx()
    ax2.plot(x, [i["median"] for i in d], color=C_ACC, marker="s", lw=2, label="月薪中位值")
    ax2.set_ylabel("月薪中位值（元）")
    h1, l1 = ax1.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax1.legend(h1 + h2, l1 + l2, loc="upper right", fontsize=8)
    ax1.set_title("图7  城市岗位数量与薪资水平（Top10）")
    save(fig, "fig07_city.png")


def fig_edu_exp(stats):
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 3.8))
    edu = stats["edu"]
    axes[0].bar([e[0] for e in edu], [e[1] for e in edu], color=C_MAIN)
    axes[0].set_title("学历要求分布")
    axes[0].spines[["top", "right"]].set_visible(False)
    for i, e in enumerate(edu):
        axes[0].text(i, e[1] + 0.5, str(e[1]), ha="center", fontsize=8)
    ex = stats["exp"]
    axes[1].bar([e[0] for e in ex], [e[1] for e in ex], color=C_ACC)
    axes[1].set_title("经验要求分布")
    axes[1].tick_params(axis="x", rotation=20)
    axes[1].spines[["top", "right"]].set_visible(False)
    for i, e in enumerate(ex):
        axes[1].text(i, e[1] + 0.5, str(e[1]), ha="center", fontsize=8)
    fig.suptitle("图4  学历与经验门槛", fontsize=11)
    save(fig, "fig04_edu_exp.png")


def fig_cert(stats):
    d = stats["certs"][:10][::-1]
    if not d:
        return
    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    ax.barh([x[0] for x in d], [x[1] for x in d], color="#5c8a4a")
    for i, x in enumerate(d):
        ax.text(x[1] + 0.3, i, str(x[1]), va="center", fontsize=9)
    ax.set_xlabel("岗位数")
    ax.set_title("图9  证书要求的提及频次")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig09_certificates.png")


def fig_eval(rep):
    fields = ["skills_hard", "skills_soft", "certificates", "duties"]
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    x = np.arange(len(fields))
    w = 0.35
    for i, (m, c, lb) in enumerate([("regex", C_L, "正则/词典 baseline"), ("llm", C_ACC, "Qwen2.5-1.5B (本地)")]):
        vals = [rep[m]["fields"][f]["f1"] for f in fields]
        bars = ax.bar(x + (i - 0.5) * w, vals, w, color=c, label=lb)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.01, f"{v:.2f}", ha="center", fontsize=8)
    ax.set_xticks(x)
    ax.set_xticklabels(["硬技能", "软技能", "证书", "职责动作"])
    ax.set_ylabel("F1（集合字段 micro）")
    ax.set_ylim(0, 1.05)
    ax.legend(fontsize=8)
    ax.set_title("图3  大模型抽取与正则 baseline 的字段级 F1 对比")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig03_model_eval.png")


def fig_error(err):
    d = err["type_counts"]
    fig, ax = plt.subplots(figsize=(8, 3.8))
    labels = [x[0] for x in d][::-1]
    vals = [x[1] for x in d][::-1]
    ax.barh(labels, vals, color="#a05a2c")
    for i, v in enumerate(vals):
        ax.text(v + 0.3, i, str(v), va="center", fontsize=9)
    ax.set_xlabel("错误数")
    ax.set_title("图4  大模型抽取错误类型分布（基于标注集逐条比对）")
    ax.spines[["top", "right"]].set_visible(False)
    save(fig, "fig04_error_types.png")


def fig_path(path):
    stages = path["stages"]
    fig, ax = plt.subplots(figsize=(9.6, 4.4))
    for i, s in enumerate(stages):
        ax.barh(i, s["months"], left=s["start_month"] - 1, color=[C_MAIN, C_ACC, "#5c8a4a", "#7a5c9e"][i % 4],
                height=0.5)
        ax.text(s["start_month"] - 1 + s["months"] / 2, i, f'{s["name"]}\n{s["months"]}个月',
                ha="center", va="center", color="white", fontsize=9)
    ax.set_yticks([])
    ax.set_xlabel("月份（从入职准备起点计）")
    ax.set_xticks(range(0, int(sum(s["months"] for s in stages)) + 1, 2))
    ax.set_title("图12  分阶段学习路径与时间安排")
    ax.spines[["top", "right", "left"]].set_visible(False)
    save(fig, "fig12_learning_path.png")


def main():
    stats = json.load(open(os.path.join(PROC, "stats.json"), encoding="utf-8"))
    fig_family(stats)
    fig_skills(stats)

    ev_p = os.path.join(PROC, "eval_report.json")
    if os.path.exists(ev_p):
        fig_eval(json.load(open(ev_p, encoding="utf-8")))

    err_p = os.path.join(PROC, "error_analysis.json")
    if os.path.exists(err_p):
        fig_error(json.load(open(err_p, encoding="utf-8")))


if __name__ == "__main__":
    main()

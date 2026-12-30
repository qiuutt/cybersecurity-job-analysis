# 大模型时代网络工程 / 网络安全岗位分析、岗位画像与学习路径设计

> 课程作业：从公开 JD 采集 → 清洗脱敏 → 本地开源大模型抽取 → 标注评估 → 岗位画像 → 学习路径。
> 数据集仅用于课程研究，禁止商用。

开源仓库地址：https://github.com/qiuutt/cybersecurity-job-analysis

## 1. 做了什么

1. **合规采集** 240 条网络工程/网络安全岗位 JD（智联招聘移动端公开详情页，robots.txt 允许路径，1.5s 限速、单线程、UA 明示）；
2. **清洗脱敏** 得到 237 条可用语料（202 家企业、10 个城市），公司名替换为匿名 ID，正文中的手机号/邮箱/微信/身份证明文一律掩码；
3. **本地大模型抽取** Qwen2.5-1.5B-Instruct（GGUF Q4_K_M，llama.cpp CPU 推理，JSON 语法约束 + 词表封闭 + 2 例 few-shot），抽取岗位族、学历、经验、硬/软技能、证书、职责动作、工作形态、安全域 10 个字段（本次完成 72 条，JSON 合法率 90.3%，单条 25–30 s）；
4. **构建标注集 + 评估** 分层抽样 35 条按 `docs/annotation_guide.md` 逐字段标注（已人工复核），计算集合字段 micro-P/R/F1、单值字段准确率与宏 F1，并与正则/词典 baseline 对比，做误差归因；
5. **岗位画像** 结合网络空间安全专业课程基础、CTF 参赛、计算机设计等竞赛获奖及团队开发经历，选定"网络安全工程师（安全运营/SOC 方向）"，给出岗位定位、硬性门槛、能力矩阵，并对标 NIST NICE/SP 800-181、OWASP LLM Top10 (2025)、等保 2.0；
6. **学习路径** 12 个月四阶段，每阶段配"可验证产出"与验收 rubric，并规划项目与求职作品集。

## 2. 目录结构

```
.
├── .gitignore                # 排除原始缓存、本地模型与虚拟环境
├── LICENSE                   # MIT 许可
├── README.md
├── config.yaml               # 采集配置（限速/UA/目标站/关键词）
├── requirements.txt          # Python 依赖
├── qwen1.5b-q4km.gguf        # 本地 Qwen2.5-1.5B-Instruct 权重（约 1.06GB，.gitignore 已排除）
├── src/                      # 10 个核心脚本
│   ├── crawl.py              # 合规爬虫（robots 校验 + 限速 + 缓存 + 日志）
│   ├── clean.py              # 清洗、结构化解析、脱敏、去重
│   ├── schema.py             # 抽取目标结构与封闭词表
│   ├── prompts.py            # Prompt 模板（few-shot + JSON 约束）
│   ├── extract_llm.py        # 本地 Qwen 批量抽取（断点续跑）
│   ├── baseline_regex.py     # 正则/词典 baseline
│   ├── evaluate.py           # P/R/F1、准确率、混淆
│   ├── error_analysis.py     # 误差自动归因
│   ├── analyze.py            # 技能频次、共现、KMeans 聚类、薪资
│   └── viz.py                # 全部图表
├── scripts/
│   ├── make_gold_sample.py   # 分层抽样标注样本
│   └── run_all.ps1           # Windows 一键复现
├── data/
│   ├── raw/                  # 原始 JD 240 条、采集清单、robots 快照（原始缓存默认不入库）
│   ├── processed/            # 清洗语料、抽取结果、评估/统计 JSON、publish/ 脱敏发布版
│   └── annotations/          # gold.jsonl（35 条标注）
├── figures/                  # 报告图表（4 张）
├── docs/
│   ├── compliance_matrix.md  # 站点合规审查矩阵
│   └── annotation_guide.md   # 标注规范
└── report/
    └── 分析报告.docx          # 最终分析报告（唯一报告格式）
```

## 3. 快速复现

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 0) 下载模型（约 1.0GB），并将文件重命名为 qwen1.5b-q4km.gguf 放在项目根目录
huggingface-cli download Qwen/Qwen2.5-1.5B-Instruct-GGUF \
  qwen2.5-1.5b-instruct-q4_k_m.gguf --local-dir .

# 1) 采集（需联网，约 10 分钟，遵守 1.5s 限速）
python src/crawl.py --config config.yaml

# 2) 清洗与脱敏
python src/clean.py

# 3) 本地大模型抽取（CPU 约 60–90 分钟，可断点续跑）
python src/extract_llm.py --model qwen1.5b-q4km.gguf --limit 240 --resume

# 4) baseline + 评估 + 误差分析（需先有 data/annotations/gold.jsonl）
python src/baseline_regex.py
python src/evaluate.py
python src/error_analysis.py

# 5) 统计与图表
python src/analyze.py
python src/viz.py

```

也可以直接运行 `scripts/run_all.ps1` 一键跑完上述流程。

## 4. 结果速览

| 指标 | 数值 |
|---|---|
| 采集 JD | 240 条（370 次请求，0 次 robots 拒绝、0 次失败） |
| 清洗后 | 237 条，平均正文 556 字，中位 495 字 |
| 企业 / 城市 | 202 家 / 10 城（前九城占 97.0%） |
| 标注集 | 35 条 × 10 字段（分层抽样，seed=20261209），平均 6.5 个硬技能/条 |
| LLM 抽取 | 72 条完成，JSON 合法率 **90.3%**，平均 3.6 个硬技能/条 |
| 硬技能 F1 | 正则 **0.912**（P 0.855 / R 0.978） vs Qwen1.5B **0.377**（P 0.483 / R 0.309） |
| 证书 F1 | 正则 0.845 vs LLM 0.121 |
| 误差构成（216 处） | 漏抽 119、过度推断 58、单值错误 27、格式错误 7、表述分歧 4、标注未采信 1 |
| 岗位族 | 网络工程师 102、网络安全工程师 81、其他 24、安服 10、网络运维 7、等保 6、安全运营 6 |
| 薪资中位 | 11 000 元/月（P25 9 000、P75 15 000，n=223） |
| 聚类 | k=3（轮廓系数 0.156）：网络运维型 52% / 安全运营型 24% / 合规攻防型 24% |

**一句话结论**：本任务的技能抽取是"封闭词表 + 模板化文本"，强规则 baseline 反超 1.5B 模型 0.53 F1；模型的漏抽 60% 来自输出截断。因此统计采用规则口径（在 gold 上 F1 0.912、覆盖全量），LLM 口径（65 条）作为稳健性对照，两者头部技能排序一致。完整分析见 `report/分析报告.docx` 第三、四部分。

> 具体数字以 `data/processed/stats.json`、`stats_llm.json`、`eval_report.json`、`error_analysis.json` 为准，报告中的统计数字均来自这些脚本结果；报告参考文献 8 条均已核验。

## 5. 合规与伦理

- 仅采集 robots.txt 允许的公开页面，遇登录/验证码/人机校验即停止，**不逆向私有接口、不使用代理池**（详见 `docs/compliance_matrix.md`）；
- 单线程 1.5s 间隔，未对目标站造成压力；保存 robots 快照与 sha256，可审计；
- 发布版数据已匿名化，原始缓存不入库；数据仅用于课程研究，禁止商用（`data/LICENSE-DATA`）。

## 6. 许可

- 代码：MIT（`LICENSE`）
- 数据与图表：CC BY-NC 4.0（`data/LICENSE-DATA`）

## 7. 已知局限

- 单站点来源（智联），岗位分布受平台用户结构影响，不能代表全国全量市场；
- 单人标注、封闭词表，长尾技能被系统性低估（对模型与 baseline 同时生效，相对比较仍成立）；
- 1.5B 模型在隐含表达与多值冲突上仍明显弱于 7B 级模型，误差分析见报告“二（三）误差分析”。

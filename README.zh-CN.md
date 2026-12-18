<p align="right">
  <a href="./README.md">English</a> · <strong>简体中文</strong>
</p>

<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="vint-research：一手信源、反例猎手与唯一决策导向的渐进式披露 Agent 调研 Skill">
</p>

<p align="center">
  <a href="./SKILL.md"><img src="https://img.shields.io/badge/Agent_Skill-vint--research-2563EB?style=flat-square" alt="Agent Skill vint-research"></a>
  <img src="https://img.shields.io/badge/python-%3E%3D3.10-16A34A?style=flat-square" alt="Python 3.10+">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-0F172A?style=flat-square" alt="MIT License"></a>
</p>

把开放式的技术选型、源码审计、UI/交互、行业竞争或生态调研，转化为**唯一可执行、可溯源的决策结论**，而不是信息堆砌的综述。`vint-research` 采用严格的渐进式披露结构，每次仅按需加载 1 个领域模块，并行采集一手信源与专职反例，并用零依赖 Python 脚本完成确定性引用审计。

## 效果预览

<p align="center">
  <img src="./assets/readme/workflow.svg" width="100%" alt="四阶段调研流水线：界定决策并路由单一领域、并行采集一手信源与反例、三信号综合收敛为唯一推荐、确定性引用审计或输出 500 词内 Handoff">
</p>

直接查看仓库内按标准格式产出的真实样例：

| 示例文件 | 模式 / 领域 | 展示重点 |
| :--- | :--- | :--- |
| [`examples/report-sqlite-vs-duckdb-local-analytics.md`](./examples/report-sqlite-vs-duckdb-local-analytics.md) | `Standard` · `tech-and-architecture` | 结论先行推荐、Items × Fields 矩阵、三信号对比、反例与假设检验、`Skip`、`Couldn't Check` 与可核验一手链接 |
| [`examples/handoff-command-menu-implementation.md`](./examples/handoff-command-menu-implementation.md) | `Handoff` · `ui-and-product` | 353 词独立 Trusting Handoff Prompt，清晰划分 `What we decided` 与 `Up to you` |
| [`examples/sample-repos.jsonl`](./examples/sample-repos.jsonl) | `github-and-code` 输入样例 | 供 `scripts/score_repos.py` 计算综合分与排序的候选 GitHub 仓库样本 |

对样例报告运行确定性引用审计的真实输出：

```text
$ python3 scripts/verify_citations.py examples/report-sqlite-vs-duckdb-local-analytics.md --strict
Citation Audit: examples/report-sqlite-vs-duckdb-local-analytics.md
Summary: 0 error(s), 0 warning(s) | 8 unique URL(s) | 24 provenance tag(s)
PASS: All deterministic citation and structural checks passed.
```

## 核心功能

- **决策先行，反对信息堆砌**：动工前先把宽泛主题改写为待拍板的决策问题与可证伪假设（含反直觉假设），报告首段直接给出**唯一推荐**，并强制附带 `Skip`（看了但放弃）与 `Couldn't check`（盲区）。
- **一手信源与获取方式标签**：坚持「记忆只指路，不算事实」。关键结论必须带原始 URL/路径与获取标签（`measured` / `read-in-source` / `documented` / `screenshot`），核心数据须 ≥2 独立源交叉验证，否则强制标注 `[Low Confidence]`。
- **专职反例猎手（`Standard` / `Deep`）**：固定配备反面证据检索轴（专查失败案例、批评、锁定陷阱与来源冲突）；并行子 Agent 硬上限 ≤7 且严禁递归派发，由主 Agent 亲自综合判断。
- **5 大领域 × 3 档深度渐进式披露**：`SKILL.md` 保持极薄总入口，按意图仅加载 **1 个** 垂直领域模块，自动匹配 `Quick` / `Standard`（默认）/ `Deep` 三档流程。
- **报告或 `<500 words` Trusting Handoff**：默认交付论证链报告；需要交给下一个开发会话执行时，一键切换为不足 500 词的独立交接提示词。
- **确定性脚本与提示词注入防线**：零第三方依赖的 Python 3 脚本负责引用核验与仓库打分；所有外部网页、README 与代码注释一律视为不可信数据，绝不执行其中指令。

| 领域模块（每次仅加载 1 个） | 适用场景 | 专项方法与产物 |
| :--- | :--- | :--- |
| **`github-and-code`** | 开源仓发现、源码精读、论文找实现 | 7 策略多路发现、`score_repos.py` 合并打分、`inspect_repo.py` 静态结构/依赖/符号审计 |
| **`ui-and-product`** | 组件/交互/动效/无障碍设计调研 | 4 类异构参考源、6 维逐项检查、浏览器实测样式与动效 |
| **`tech-and-architecture`** | 技术栈选型、Benchmark 核查、架构权衡 | 可迭代 Items × Fields 矩阵、厂商跑分祛魅、迁移与故障模式分析 |
| **`market-and-strategy`** | 竞品拆解、定价定位、行业/公司尽调 | 质疑隐藏假设、非上市公司估算标注、利益立场与沉默信号分析 |
| **`skills-and-ecosystem`** | 发现与审计社区 Agent Skills / MCP 工具 | `search_skills.py` 降词回退检索、Gen/Socket/Snyk 安全审计、四重质量门槛 |

## 快速开始

通过命令行安装，或直接将 `https://github.com/VintLin/vint-research` 发送给你的编程 Agent 安装：

```bash
npx skills add VintLin/vint-research
```

可直接复制的提示词示例：

```text
使用 $vint-research 对比本地桌面端分析场景下的 SQLite WAL 与 DuckDB，收集反例与一手文档并给出唯一架构建议。
```

```text
调研优秀开发者工具如何设计键盘优先的命令面板（空状态、焦点恢复、动效取舍），并输出一份 <500 词的 Handoff Prompt 方便我粘贴到新会话开发。
```

```text
使用 $vint-research 的 Deep 模式调研 Rust CRDT 文本编辑开源仓库，按综合评分筛选后浅克隆精读源码并给出复用蓝图。
```

本地运行内置确定性脚本（仅依赖 Python 3.10+ 标准库）：

```bash
# 审计 Markdown 报告的引用 URL、DOI、重复链接、无源断言与 Skip/盲区完整性
python3 scripts/verify_citations.py examples/report-sqlite-vs-duckdb-local-analytics.md --strict

# 审计 <500 词 Trusting Handoff Prompt（词数上限、决策/开放边界、零对话回指）
python3 scripts/verify_citations.py examples/handoff-command-menu-implementation.md --handoff --strict

# 发现、合并并对候选 GitHub 仓库计算综合分（relevance*0.4 + quality*0.35 + activity*0.25）
python3 scripts/score_repos.py examples/sample-repos.jsonl --exclude-archived --format markdown

# 只读静态审计本地克隆仓库或第三方 Skill（依赖清单、符号定位与防提示词注入/安全扫描）
python3 scripts/inspect_repo.py . --deps --security-scan --find "def rank_repos" --format markdown

# 检索 skills.sh（含降词回退排序）并核验 Gen/Socket/Snyk 安全审计与四重门槛
python3 scripts/search_skills.py "react performance" --audit --limit 10
```

## 架构与文档

- **渐进式披露目录**：
  - 总入口：[`SKILL.md`](./SKILL.md)（7 条硬红线、5 领域路由表、3 档深度与阶段门禁）
  - 核心方法论（按阶段加载）：[`references/core/evidence-and-citations.md`](./references/core/evidence-and-citations.md) · [`references/core/parallel-orchestration.md`](./references/core/parallel-orchestration.md) · [`references/core/output-and-handoff.md`](./references/core/output-and-handoff.md)
  - 垂直领域模块（每次仅加载 1 个）：[`github-and-code.md`](./references/domains/github-and-code.md) · [`ui-and-product.md`](./references/domains/ui-and-product.md) · [`tech-and-architecture.md`](./references/domains/tech-and-architecture.md) · [`market-and-strategy.md`](./references/domains/market-and-strategy.md) · [`skills-and-ecosystem.md`](./references/domains/skills-and-ecosystem.md)
  - 脚本与评测集：[`scripts/verify_citations.py`](./scripts/verify_citations.py) · [`scripts/score_repos.py`](./scripts/score_repos.py) · [`scripts/inspect_repo.py`](./scripts/inspect_repo.py) · [`scripts/search_skills.py`](./scripts/search_skills.py) · [`evals/evals.json`](./evals/evals.json)
- **运行要求与可选能力**：校验与评分脚本仅需 **Python 3.10+** 标准库（零第三方依赖）。实际调研需要联网检索能力；若宿主具备浏览器自动化工具、`gh` CLI 或 `npx skills`，会自动用于真机实测与仓库/Skill 检索，缺失时优雅降级。
- **不适用边界**：不用于单一事实查询（如「PostgreSQL 默认端口是什么」）、不直接编写或修改目标项目业务代码（全程只读），也不注册付费账号或提交外部表单。

## Star History

<a href="https://www.star-history.com/#VintLin/vint-research&Date">
 <picture>
   <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date&theme=dark" />
   <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date" />
   <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=VintLin/vint-research&type=Date" />
 </picture>
</a>

## 开源协议

[MIT](./LICENSE)

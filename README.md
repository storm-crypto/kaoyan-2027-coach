# Kaoyan 2027 Coach

**把题讲明白，把短板记清楚，把每天要干什么排出来。**

一个围绕 **Obsidian 本地学习库** 与 **11408 全科刷题网站** 协同工作的考研 AI Coach Skill：

- **对话负责教学与决策**：错因诊断、真题母题溯源、Python/Mermaid 配图、英语作文改写、政治材料采分、计划取舍与套卷深复盘。
- **脚本负责确定性读写**：所有建卡、排期、日志、复盘、同步和统计都由 Python 脚本完成，数据留在本地 Markdown/JSON，不锁死在聊天记录里。
- **网站与工作台负责执行与可视**：前台刷题网站做高频刷题、无感计时与待讲入队，本地工作台 `/desk` 汇总任务、复习队列、知识地图与元技能树。

[快速开始](#快速开始) · [完整使用手册](docs/USAGE.md) · [刷题网站联动规范](references/web-suite-bridge.md) · [开发维护](docs/MAINTAINING.md) · [演示图复现](docs/demo/README.md)

---

## 核心亮点

- **全科专项覆盖（11408）**：数学一（89 叶子章节 + 40 年真题溯源 + 81 黄金题型直链）、408（《老汤讲408》147 节大纲 + V3 五模块自适应复盘 + Python/Mermaid 分步图）、英语一（阅读/翻译/完形/新题型 + 大小作文改写闭环 + 外刊精读联动）、政治（选择题红线拆解 + 材料分析题采分框架）。
- **与 11408 刷题网站深度打通**：自动读取 `学习数据/wall_store/*.json` 刷题流水与时间账本（含「做对但超时」信号），支持网站一键送入 `/wrong queue` 批量精讲建卡、Obsidian 错题卡索引回显与三连绿状态同步。
- **精简模块化 Skill 架构**：入口 `SKILL.md` 仅百余行，按指令与科目渐进加载 `references/`，大幅降低上下文开销；内置 **850+ 项自动化回归测试**守住数据契约与一致性。

---

## 先看实际效果

以下配图均由虚构演示数据生成，不包含任何个人学习记录。

### 1. 11408 刷题网站联动与时间账本

![11408 总导航看板：Obsidian 教练联动条、待讲错题队列、时间账本与全科热力图](docs/images/web-suite-bridge.png)

前台刷题自动落盘到 Obsidian `学习数据/`，总导航实时展示错题本总量、进行中突破单、待讲队列与耗时统计；在任意站点点「复制 `/wrong`」会自动入队，回到对话发 `/wrong queue` 即可免复制粘贴批量精讲。

### 2. 本地工作台 · 今天：打开就知道先做哪件事

![今日工作台：首个未完成任务、后续安排、本周主线和今日收尾](docs/images/workbench-today.png)

左侧突出首个未完成任务与后续安排，右侧集中本周主线、到期复习和今日收尾入口。完成状态直接读取 Obsidian 原计划中的勾选。

### 3. 复习队列：先处理反复失分，再看超期

![复习队列：科目筛选、排序依据和指定题卡的出题指令](docs/images/workbench-review.png)

按科目筛选到期题，展开查看推荐依据并复制指定题卡的复习指令；标签与原卡默认折叠，避免提前泄题。

### 4. 元技能目录：把多道错题串成一个可复用的动作

![元技能浏览：章节与方法族、触发条件、操作步骤、关联题卡及红绿灯轨迹](docs/images/workbench-metaskills.png)

用「看到什么 → 怎么做 → 适用边界」组织解题方法，关联同类错题。🔴 不会 / 🟡 半会 / 🟢 会；历史末尾连续 3 次绿灯表示**本题已过关**，知识点整体掌握仍需独立变式验收。

---

## 系统如何协同工作

```mermaid
flowchart LR
    W[11408 刷题网站<br/>高频刷题 · 无感计时 · 盲测 · 入队] -->|自动落盘 wall_store / wrong_queue| B[Obsidian 学习库<br/>题卡 · 知识地图 · 日志 · 档案 · 学习数据]
    B -->|实时索引 /api/obsidian/cards| W
    A[教练对话 Skill<br/>讲题 · 配图 · 溯源 · 计划 · 套卷复盘] -->|脚本原子写入| B
    B -->|读取上下文与网页流水| A
    B -->|/desk 生成快照| C[本地学习工作台<br/>今天 · 复习 · 地图 · 元技能 · 进展]
    C -->|复制指令执行| A
```

---

## 常用指令一览

| 场景 | 指令 | 产出与动作 |
| :--- | :--- | :--- |
| **恢复上下文** | `/load` | 档案摘要、优先问题、风险提醒，以及网站到期与待讲错题提醒 |
| **错题精讲与入库** | `/wrong [科目] [题面]` | 完整解析、错因、按需配图、真题溯源、建卡、元技能联动与知识地图回写 |
| **批量处理网页错题** | `/wrong queue` | 自动读取网站送入的 `学习数据/wrong_queue.json`，逐题精讲建卡并核销队列 |
| **间隔复习与同步** | `/review [qid]` | 无泄题逐题作答、刷新红绿灯与排期；支持 `sync_site_state.py` 双向同步 |
| **套卷记分与深复盘** | `/score`、`/paper` | 卷子级成绩与错题关联；`/paper` 自动切换「失分账本+口诀清单」与「本卷错题二刷」双模式 |
| **今日与本周计划** | `/plan_today 6h`、`/plan_week 35h` | 聚合到期错题、网站待办、突破单与昨日完成率，由 AI 排定可执行清单 |
| **每日极简收尾** | `/progress 时长 8h` | 自动扫描今日笔记 + 错题 + **11 站网页刷题与耗时账本**，生成结构化日志 |
| **周 / 月复盘** | `/recap week`、`/recap month` | 章节聚类产出、教材进度区间、笔记×错题交叉预警与网页刷题汇总 |
| **章节抽测与拷打** | `/test [章节]`、`/grill latest` | 知识地图可判分小测留证；导入 Gemini Voyager 408 章节拷打报告 |
| **模考校准与工作台** | `/recalibrate ...`、`/desk` | 四科完整模考趋势校准；生成并打开本地 HTML 工作台快照 |

忘记某条命令怎么填时，直接发送 `/help`、`/help wrong`、`/help progress` 或 `/help score`。

---

## 全科能力矩阵

| 科目 | 专项参考 | 章节 / 分类体系 | 本地语料与特色能力 |
| :--- | :--- | :--- | :--- |
| **数学一** | [math-coaching.md](references/math-coaching.md) | 89 个规范叶子章节 + 元技能簇 + 81 黄金题型直链 | 1987–2026 数一/二/三真题溯源与改编对比、Python 分步图、选填专项记分 |
| **408** | [408-coaching.md](references/408-coaching.md) | 《老汤讲408》4 模块 / 32 章 / 147 节大纲 | V3 五模块自适应复盘、大题采分模板、Python/Mermaid 图、历年真题与老汤索引检索、Voyager 拷打导入 |
| **英语一** | [english-coaching.md](references/english-coaching.md) | 阅读 / 新题型 / 翻译 / 完形 / 小作文 / 大作文 | 2005–2026 真题检索、大小作文「审题→限时成文→三维诊断→改写」闭环、外刊精读联动 |
| **政治** | [politics-coaching.md](references/politics-coaching.md) | 马原 / 毛中特与习思想 / 史纲 / 思法 / 时政 | 2010–2026 真题检索、选择题陷阱排雷 + 材料分析题采分框架、97 张高频挖空卡联动 |

---

## 快速开始

### 1. 安装与自检（macOS / Linux）

准备 **Python 3.9+**、Obsidian 以及支持 `SKILL.md` 的 AI 工具（Claude Code / Codex / Antigravity 等）：

```bash
git clone https://github.com/storm-crypto/kaoyan-2027-coach.git
cd kaoyan-2027-coach
bash setup.sh
bash setup.sh --check
```

若需要自动生成数学与 408 的 Python 讲解图（可选，核心功能仅依赖 Python 标准库）：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install matplotlib numpy
```

### 2. 配置 Obsidian 学习库路径

在 `~/.zshrc` 或 `~/.bashrc` 中加入：

```bash
export KAOYAN_OBSIDIAN_ROOT="/path/to/your/obsidian/vault/Kaoyan_2027_Prep"
```

执行 `source ~/.zshrc` 使环境变量生效（也可在对话中直接提供绝对路径覆盖）。

### 3. 开启你的日常闭环

**首次建档：**

```text
/load 我准备考计算机，目标总分 380，考试日期 2026-12-20，每天可投入 8 小时，目前在一轮巩固阶段。
/plan_today 8h
/desk
```

**日常推荐节奏（配合 11408 刷题网站）：**

```text
# 1. 白天在 11408 网站刷题（http://127.0.0.1:8790），卡壳题点「📋 复制 /wrong」自动入队
# 2. 回到教练对话集中消化错题：
/wrong queue

# 3. 做完一整套真题或模拟卷后记分并深复盘：
/score 数学一 卷型=真题 卷子=2024真题 总分=124 选填=64 大题=60 主要问题=级数收敛、曲线积分
/paper 数学一 2024真题

# 4. 晚上极简收尾（自动汇总今日笔记 + 错题 + 11 站网页刷题与耗时）：
/progress 时长 8h，明天主攻线代特征值与 OS 内存管理
```

---

## 仓库结构与维护

```text
kaoyan-2027-coach/
├── SKILL.md            # 精简主入口（角色、全局红线、指令路由表）
├── references/         # 按需加载的专项辅导、工作流、配图与网站联动参考
├── scripts/            # 确定性 Python 脚本（读写、SRS、复盘、网站桥接、配图、语料检索）
├── templates/          # Obsidian Markdown 卡片、日志、计划与复盘模板
├── tests/              # 850+ 项自动化回归测试（使用隔离临时库，不碰个人数据）
└── docs/               # USAGE.md、MAINTAINING.md、评审记录与演示图生成器
```

| 文档 | 用途 |
| :--- | :--- |
| [完整使用手册](docs/USAGE.md) | 全部指令详解、文件落点、工作流与常见问题 |
| [刷题网站联动规范](references/web-suite-bridge.md) | `wall_store`、`/wrong queue`、统一三连绿与 81 题型直链契约 |
| [开发维护说明](docs/MAINTAINING.md) | 数据真源、变更契约与提交前自查清单 |
| [工作台规则](references/workbench.md) | 快照机制、复习入口与掌握度证据边界 |
| [演示图复现](docs/demo/README.md) | 用虚构数据重建工作台演示截图 |

运行完整回归测试：

```bash
.venv/bin/python -m pip install pytest matplotlib numpy
.venv/bin/python -m pytest tests/ -q
```

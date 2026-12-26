# `/wrong` 错题解析、配图与归档完整流程

## 1. 入口与信息确认

统一入口：`/wrong [科目] [题目及错解]` 或 `/wrong queue`（拉取 11408 刷题网站送入的待讲错题队列）。
- 科目支持：数学/数学一、408、政治、英语/英语一；省略时从题目内容自动判断。
- 来源 + 错误思路完整时直接解析归档，不追问；只在必填项缺失时追问缺失项。「卡在哪一步」永远不追问。
- 普通发题与原理追问只教学；`/wrong` 或用户明确要求入库时才建卡。

### `/wrong queue` 批处理模式
1. 运行 `python3 scripts/wrong_queue_ops.py [$OBSIDIAN_ROOT] list --status pending` 读取网站一键送入 `学习数据/wrong_queue.json` 的待讲错题（包含完整题干、选项、标准答案、来源、章节、`site_key`、`site_qid`、错选与笔记）。
2. 先列出待讲队列清单（序号、科目、来源、简短题干），默认从第 1 题或用户指定序号开始逐题深度讲解并按下方流程建卡；建卡时若存在 `site_key` 与 `site_qid`，通过 `--site-ref "site_key:site_qid"` 写入 frontmatter，打通网站与 Obsidian 双向追踪。若用户在网页端已粘贴过 AI 解析（已带入 `error_hint`），直接核验并吸收其有效推演，重点补全配图、真题溯源、错因定位与元技能串联，避免重复劳动。
3. 每道题归档完成后，调用 `python3 scripts/wrong_queue_ops.py [$OBSIDIAN_ROOT] done --id [queue_id] --qid [qid] --card-path [rel_path]` 标记为已入库。

---

## 2. 错题归档标准 6 步闭环

1. **生成 `question_id`**：调用 `generate_question_id.py [来源] [题号/摘要...]`。
2. **跨科查重**：调用 `find_card.py [$OBSIDIAN_ROOT] [科目] --question-id [qid] [关键词...]`：
   - `question_id` 精确匹配时跨科全库检索，避免判错科目重复建卡；未命中默认按 `new` 处理，仅迁移旧库时允许 `--legacy-fallback`。
   - `new` → `create_wrong_card.py`；数学一和 408 必须能解析到具体叶子章节（408 以《老汤讲408》大纲 `references/408-laotang-outline.md` 为准）。若脚本返回 `{"error": true, ...}` 并列出 `候选: A；B；C`，直接挑选匹配项重试，**禁止**新建浅层目录或泛化章节名绕过校验。
   - `found` → `update_card.py` 更新已有卡片。
   - `ambiguous` → 向用户确认是哪张卡。
3. **过配图决策门**（在调用建卡/更新卡之前）：详见第 4 节。
4. **建卡并同步元技能簇与兄弟题**：
   - 调用 `create_wrong_card.py` 一次性传入完整详解参数与真实初始 `--status`（做错=`不会`，提示后/不完整=`半会`，独立讲清=`会`；禁止先按 `不会` 建卡再立刻 `update_card.py` 产生重复历史）。
   - 立即调用 `find_related_cards.py [$OBSIDIAN_ROOT] --question-id [qid] --write` 写入 `### 相关题目` wikilink。
   - 新卡 `predict` 返回 `suggest_cluster` 后，把新卡 `qid` 追加进 `错题本/_元技能索引.json` 对应簇的 `qids` 数组（若不匹配则新开 `mNN-XX` 簇），再执行 `sync_metaskill_links.py [$OBSIDIAN_ROOT]` 同步 `错题本/元技能目录.md` 与所有题卡的「所属元技能」入口。
   - 数学一错题额外运行 `sync_site_state.py [$OBSIDIAN_ROOT] hub-link --topic [考点] --chapter [章节]` 获取对应的「数学一全库专题中枢」81 黄金题型直链，在对话中给出连刷入口。
5. **回写知识地图（结构化卡点）**：
   - 调用 `update_knowledge_map.py [$OBSIDIAN_ROOT] [科目] [关键词] [掌握度] --finding-add "qid|YYYY-MM-DD|一句话卡点"`（描述 ≤40 字符，禁止再用 free-form NOTE 位置参数）。
   - 卡点解决仅由题卡历史末尾连续 3 次 `会` 触发；复发时自动重新激活；已掌握 ≥3 条自动折叠。
6. **当场自检与刷新工作台**：
   - 检查卡片中不得残留「待补充」占位符；若 CLI 参数长度受限导致未写完，立即用文件编辑工具补齐。
   - 调用 `open_in_obsidian.py --path [card_path]`（若环境不支持桌面唤起则给出可点击文件链接），检查 LaTeX、排版与配图渲染。
   - 本轮所有写入结束后运行一次 `build_dashboard.py --if-exists`。

---

## 3. 题面、排版与红绿灯硬约束

- **题面保留**：新建卡必须保留 `### 题目`，选择题选项直接并入 `### 题目`；`--question` 传完整题面（含选项）或仅传题干 + `--option/--options` **二选一**，禁止两边重复传选项。截图题尽量转文字落盘。
- **字段式列表**：`考点判断`（数学一）/`考点定位`（408）逐行写 `字段名：内容`（中文全角冒号），禁止两字段同行。
- **防双重标记**：脚本自动补圆点与编号并去重已有前导标记；`--formal-solution` 保留步骤小标题（如 `#### 步骤 N：动作名`），不压平成散文。
- **单行长度红线**：`--formal-solution` 单行散文 ≤80 字、禁止单行连排 ≥3 段行内 `$...$`、单行 raw ≤140 字；其他详解单行散文 ≤120 字；关键变形与结论单独成行用 `$$...$$`。
- **错题红绿灯**：从 `### 历史记录` 派生（🔴不会 / 🟡半会 / 🟢会，末尾三连绿显示 `✅ 已过关`），禁止手工修改展示区或从 interval 补造历史；正文整理/补解析/复述答案不算新作答。
- **元技能正文格式**：按「看到什么：」「怎么做：」（显式编号，每步一个动作）「适用边界：」「补充例子：」组织，公式全部用 `$...$` / `$$...$$`。

---

## 4. 配图决策门与图源选型

**一句话判据**：如果删掉这张图，解释力没有损失，就不画。

- **该画（数学一）**：二重/三重积分区域与换序、极坐标扇形、积分体（仅 2D 投影讲不清时）、曲线曲面积分路径方向与法向量、格林补线、函数作图（极值/拐点/渐近线/凹凸）、方程根的个数、微元与旋转体、空间平面直线位置、级数收敛域数轴、二维分布区域与几何概型。
- **该画（408）**：CPU 局部数据流向链、树/图/B+树分裂/哈希冲突、KMP next 表、排序快照、Cache 地址位段与映射、流水线时空图、浮点位域、存储器扩展连线、进程状态转移、多级页表翻译、磁盘调度、文件多级索引、分层封装、子网划分、TCP 握手与滑动窗口时序、跨网段拓扑、CSMA/CD 时间轴。
- **禁止画**：纯代数计算、纯概念辨析、题面已有图且无新增信息、纯装饰图、与本题无关的全景电路图。

| 图源 | 用途 | 骨架参考 | `--kind` |
|---|---|---|---|
| Python（数学） | 数学一新图（优先，输出 SVG + `.py` + `.preview.png`） | [python-figure-guide.md](python-figure-guide.md) | `python` |
| Python（408） | 树/链表、数组对齐、Cache 位段、流水线/甘特图、内存/网络分步 | [408-python-figure-guide.md](408-python-figure-guide.md) | `python` |
| Mermaid | 简单关系、状态转移、数据流向链、地址翻译、普通协议报文（≤15 节点；二叉树边上必标 L/R） | [mermaid-figure-guide.md](mermaid-figure-guide.md) | `mermaid` |
| SVG / TikZ | 维护已有手写图或明确需要时（TikZ 图内禁中文） | [svg-figure-guide.md](svg-figure-guide.md) / [tikz-figure-guide.md](tikz-figure-guide.md) | `svg` / `tikz` |
| Markdown 表格 | 精确核对（位宽/节拍/周转时间/逐跳封装/子网范围） | `mermaid-figure-guide.md` 第 3 节 | 直接写正文 |

**落盘链路**：先读对应骨架参考 → `create_figure.py --kind ...` → Python 图必看 `preview_path` 质检 → 把 `figure_arg` 传入 `create_wrong_card.py --figure`（或 `update_card.py --figure`）。`--question-figure` 仅用于原题自带图，解题辅助图放 `### 图示` 防止 `/review` 泄题。caption 统一 `图N：一句话`，并在 `规范解法` 中以「见图1」引用。

---

## 5. 各科 `/wrong` 专项要点

- **数学一**（先读 [math-coaching.md](math-coaching.md)）：
  0. 定稿与建卡前必跑 `match_math_zhenti.py --question [题面] --topic [考点] --chapter [章节]`，逐字核对 `stem_preview`，向用户讲清：① 真题溯源与改编点；② 本地同簇错题；③ 推荐联练的 3–5 道对应真题（写入 `--zhenti-origin`）。
  1. 按「高 ROI 数学思维与解题决策」结构讲解并落盘：先独立成行给最终答案 → **① 审题与题眼**（写入 `--point-judgment`：题型定位/章节/考点/难度/考频/关键题眼/核心障碍）→ **② 思维推演**（写入 `--first-step`：未知答案视角，按需用 `#### A. 条件正推` / `#### B. 目标逆推` / `#### C. 方法决策`，讲清构造来源）→ **配图**（命中 16 题型白名单必画 Python/Mermaid 图，传 `--figure`）→ **③ 规范解法**（写入 `--formal-solution`：分步/分类 + 独立块公式 + 关键转折 + 按需受阻破局）→ **错因定位**（`--mistake-analysis`）→ **④ 思维沉淀**（适用边界与易混方法判据写 `--pitfall`；典型题六维思维反应表 + 思维口令或特殊题单题吸收写 `--next-time`）→ 按卡点追问（`--check-question`）。
  2. 支持用户主动触发三种数学专项训练模式：**「题卡」**（极简四点复习卡）、**「思维训练」**（不提示方法的结构迁移题与思维断点纠偏）、**「节总结」**（7 问章节题型识别与解题决策网络）。
- **408**（先读 [408-coaching.md](408-coaching.md)）：
  - 严格走 V3 五模块自适应复盘与老汤大纲节名；新题可先跑 `match_subject_zhenti.py 408 --query [关键词]` 关联历年 408 同源真题与老汤教材页码。
  - 原题先归档、变式判卷后再用 `update_408_reflection.py` 补反馈和四字段记忆卡（仅补正文不触发 SRS 计数）；出完单条件无提示变式立即停下等作答。
- **英语一**：先读 [english-coaching.md](english-coaching.md)，可跑 `match_subject_zhenti.py 英语一 --query ...` 定位历年真题原文。
- **政治**：先读 [politics-coaching.md](politics-coaching.md)，可跑 `match_subject_zhenti.py 政治 --query ...` 追溯历年同源考点真题。

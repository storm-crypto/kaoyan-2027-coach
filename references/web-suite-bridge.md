# 11408 刷题网站全家桶联动规范

本参考描述 `kaoyan-2027-coach` 与本地 11408 刷题网站（`~/Documents/考研做题网站/`，`http://127.0.0.1:8790`）的共享数据契约与协作流程。

## 1. 前后台分工

- **刷题网站（前台执行层）**：负责高频刷题、计时、盲测、打印 PDF、整卷打分、红绿灯轨迹、日常三连绿 SRS 到期队列、AI 笔记快速回看与全科热力图。
- **考研教练 Skill（后台大脑层）**：负责深度答疑与错因诊断、Python 配图、真题母题溯源、408 五模块与变式追问、英语作文批改/政治材料题精讲、套卷深复盘（`/paper`）以及计划/突破单决策。

## 2. 共享交换区（`OBSIDIAN_ROOT/学习数据/`）

| 路径 | 写入方 | 消费方 | 用途 |
|---|---|---|---|
| `学习数据/wall_store/<key>.json` | 网站 `server.py` | `wall_store_bridge.py`、`log_progress.py`、`get_plan_context.py`、`build_recap.py`、`sync_site_state.py` | 11 站实时刷题状态、历史轨迹、AI 笔记、外刊精读进度 |
| `学习数据/wrong_queue.json` | 网站「📥 送进教练队列」按钮（`POST /api/queue/wrong`） | `wrong_queue_ops.py`、`/wrong queue`、`/load` | 免复制粘贴的待讲错题收件箱 |
| `学习数据/paper_attempts/*.json` | 网站交卷接口（`POST /api/paper/submit`） | `wall_store_bridge.py`、`/score`、`/paper` | 网站整卷模拟/真题提交记录 |
| `学习数据/daily_summary/YYYY-MM-DD.{json,md}` | 网站总导航看板 | 参考快照 | 当日 11 站聚合快照 |

## 3. 网站侧本地 API（`http://127.0.0.1:8790`）

- `GET /api/obsidian/cards`：实时扫描 `错题本/`（带 mtime 缓存），为全部 11 站提供已入 Obsidian 错题本的徽标、红绿灯状态、`obsidian://open` 直达链接与元技能口诀。
- `GET/POST /api/queue/wrong` & `POST /api/queue/wrong/remove`：管理待讲错题收件箱。
- `GET /api/coach/overview`：向 11408 总导航看板提供实时教练状态（错题卡总数、待讲队列数、进行中突破单、今日计划未完成项）。
- `POST /api/paper/submit`：将网站交卷结果落盘至 `学习数据/paper_attempts/`。

## 4. 统一口径与同步策略

1. **三连绿 SRS 口径**：
   - `wall_store_bridge.py` 与 `kaoyan-suite.js` 共用同一判定：`红(1天) → 黄(3天) → 绿1(7天) → 绿2(15天) → 末尾连续 3 次绿即稳固通关 ✓`（稳固后不再进网站到期队列）。
2. **Obsidian 错题卡 ↔ 网站双向同步**：
   - 运行 `python3 scripts/sync_site_state.py [$OBSIDIAN_ROOT] sync`（默认 `--dry-run` 预览，加 `--apply` 落盘）：
     - 自动匹配错题卡（支持 `site_ref` frontmatter 以及 数学一/408/政治/英语 真题年份题号自动匹配）。
     - 将网站上新增的跨日作答历史幂等补入对应 Obsidian 错题卡，并同步刷新红绿灯与知识地图卡点；不重复写同日同结果记录。
3. **数学一 81 黄金题型直链**：
   - `sync_site_state.py [$OBSIDIAN_ROOT] hub-link --topic [考点] --chapter [章节]` 自动匹配 `数学一全库专题中枢/data/taxonomy.json` 的 81 个黄金题型，输出可点击的本地刷题链接（如 `http://127.0.0.1:8790/数学一全库专题中枢/index.html#topic=gs-1.1`），方便错题讲解后直接去专题中枢阶梯连刷。

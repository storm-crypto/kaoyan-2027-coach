# 计划、收尾、复盘、测试与模考流程参考

## 1. `/plan_today [可用时长]` — 今日计划

采用「算 / 想 / 记」三层：脚本只算与读写，AI 负责排序、取舍、预算与正文，vault 是唯一事实源。

1. 运行 `get_plan_context.py [$OBSIDIAN_ROOT] [--today YYYY-MM-DD] [--available-hours 时长]`：
   - 先自动归档昨日计划（`周计划/_今日计划-YYYY-MM-DD.md`，保留 30 天快照），再返回候选池 + `archive_summary`；若存在 `学习数据/wall_store` 或 `wrong_queue.json`，同步附带 `web_suite`（11 站到期数、近期活跃、待讲错题队列数、未复盘套卷数）。
   - `due_clusters` 保留未归簇卡片 `unclustered`，不得把未归簇当成无复习任务。
2. 运行 `check_breakthrough_triggers.py [$OBSIDIAN_ROOT] --days 3 [--today YYYY-MM-DD]`：
   - 捕获同考点 3 天 ≥3 错 `triggered`、模块得分率 <60% 或单卡连续 3 次「不会」的 `strong_signals`，以及网站近期高频翻车的 `web_weak_signals`（如有）。
   - 是否立项突破单由 AI 结合当前进行中突破单数量（上限 3 个）判断；通过 `manage_breakthrough.py create|update-status|close` 管理。
3. AI 按 `templates/今日计划模板.md` 写计划正文（任务放在 `## 任务清单` 下用 `- [ ]`），说明取舍依据；写入临时文件后调用 `plan_ops.py [$OBSIDIAN_ROOT] [--today YYYY-MM-DD] --content-file [文件]` 原子落盘到 `周计划/_今日计划.md`（同日重排保留已勾选任务和备注）。
4. 落盘后按需调用 `build_fragment_cards.py [$OBSIDIAN_ROOT] --date YYYY-MM-DD --count 5` 生成碎片题单，唤起 Obsidian 预览并刷新已有工作台，结尾提醒 `/progress`。

### 突破单规则
- 字段：`id / goal / source / plan / criteria / status / day / total_days / created_date / note / topic_ids / events`。
- `update-status --day N` 只推进进行中单；`close --result 延期` 追加两天（可用 `--note "Day4：...;Day5：..."` 指定）；`已攻克 / 未通过 / 长期关注 / 放弃 / 取消` 关闭并写时间戳事件。

---

## 2. `/plan_week [本周总时长]` — 周计划

1. 运行 `get_weekly_context.py [$OBSIDIAN_ROOT] --week-start YYYY-MM-DD`（显式传入周一日期），口径详见 [weekly-context.md](weekly-context.md)。
2. AI 基于真实完成率、单科成绩、分科时长、突破单变化与新增/复习卡数生成 `周计划/YYYY-Www.md`，保留用户已填教材进度；数据缺口如实说明，不补猜。
3. 结尾提醒 `/recap week`。（注：`build_weekly_plan.py` 已废弃，不再调用。）

---

## 3. `/progress [补充信息]` — 今日收尾

**核心理念**：主动从 Obsidian 沉淀和 11408 刷题网站数据派生收获与卡点，只向用户追问系统看不到的信息（总学习时长、纸书教材页码、线下训练成绩、明日计划、一句话状态）。

1. **自动扫描 4 个数据源**：
   - `知识笔记/**/*.md`（`created: 今日`）→ 派生 `--learned "学习::笔记标题 (科目·子科目·chN)"`
   - `错题本/**/*.md`（今日新建或今日复习历史）→ 派生 `--learned "总结::..."`、`--blocker "卡点::..."`；仅从今日真实复习升级（不会/半会 → 会）派生 `--mastered "topic|高"`（绝不从笔记数量推断掌握）
   - `学习数据/wall_store/*.json`（通过 `wall_store_bridge.py [$OBSIDIAN_ROOT] --date 今日` 或 `log_progress.py` 自动扫描）→ 自动汇总 11 站今日刷题量、红黄绿分布、网页计时、外刊精读与新增 AI 笔记
   - 今日已有日志（若存在）→ 合并而非覆盖
2. **结构化 bullet 规范**：统一写 `类型::内容 (科目·子科目·chN)`，类型保留集为 `教材 / 学习 / 卡点 / 总结 / 试错`；408 章号严格按老汤大纲；教材进度统一写 `推进到 pXX` 或 `pXX → pYY`。
3. **只追问一句缺失项** → 合并调用 `log_progress.py`（若提教材进度，同时调 `update_textbook_progress.py`；若达稳定短板阈值，传 `--weakness` 回写档案；不重写知识地图）。
4. 输出 2–3 句今日质量简评并刷新已有工作台。

---

## 4. `/recap [week|month]` — 周 / 月复盘

1. 运行 `build_recap.py [$OBSIDIAN_ROOT] [--period week|month]`。
2. 自动汇总周期内学习日志、成绩记录、错题复习历史、知识笔记覆盖、章节拷打报告，以及 `学习数据/wall_store/` 周期内网页刷题统计（如有）。
3. 写入 `复盘报告/{YYYY-Www-MMDD-MMDD}-周复盘.md` 或 `复盘报告/YYYY-MM-月复盘.md`，给出基于真实数据派生的下周/月动作（`only-drilling`、`only-theory`、顽固卡、章节积压）。

---

## 5. `/grill [voyager_json_path|latest]` — 408 Gemini 章节拷打导入

- 仅支持 `408` 的 `gemini-voyager.chat.v1` JSON，默认收件箱 `资料库/408/gemini_kaoda/`（配套提示词见 `references/gemini-prompts/408-chapter-grill.md`）。
- 调用 `import_chapter_grill.py [$OBSIDIAN_ROOT] [json_path] [--today YYYY-MM-DD]`，写入 `章节掌握报告/408/[模块]/YYYY-MM-DD-[章节].md`，按 `【可映射考点】` 精确回写 `知识地图/408.md`，并并入当日学习日志。

---

## 6. `/test [章节]` — 知识地图小测与复验

1. 运行 `build_knowledge_test.py [$OBSIDIAN_ROOT] [科目] [--chapter 关键词] [--count 3|4|5] [--breakthrough-id ID] [--topic-id ID]`：
   - `--topic-id` 用于精确复验单个叶子（允许已标 `会`）；`--breakthrough-id` 优先测疗程考点；普通 `--chapter` 优先抽空白/不会再补半会。
2. 教练根据蓝图构造条件完整、可判分的具体题目，先自解并备好判定依据，再逐题发问。方法复述与无提示完成变式分开判断。
3. 每题作答后用原 `topic_id/test_id` 调 `record_knowledge_test.py` 原子保存证据与掌握度（提示后最多记 `半会`；不创建题卡、不传 `--finding-add`）。完成后刷新已有工作台。

---

## 7. `/recalibrate`、`/mock` 与 `/reset`

- **`/recalibrate 政治=62 数学一=118 英语一=80 408=95`**：仅处理四科完整模考；运行 `analyze_mock_exam.py`，更新档案模考表并写入 `复盘报告/YYYY-MM-DD-模考分析.md`。
- **`/mock [科目] [题量]`**：启发式限时训练（默认 5 题），错题卡 ≥5 张时以错题变式为主、短板/网站薄弱题为辅；批改后由用户决定是否转 `/wrong` 或 `/progress`。
- **`/reset [hard]`**：破坏性操作，执行前必须二次确认。默认 `reset_vault.py --yes`（保留基础建档信息），加 `--hard` 彻底清空；默认不删 `知识笔记/`（需显式 `--include-notes`）。

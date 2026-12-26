"""自包含工作台 HTML。只渲染 payload，不修改学习记录。"""
import html
from metaskill_view import render_metaskills, CSS as METASKILL_CSS, JS as METASKILL_JS
from math_assets import math_assets


SUBJECT_ORDER = ('数学一', '408', '英语一', '政治')
SUBJECT_TONE = {'数学一': 'math', '408': 'cs', '英语一': 'eng', '政治': 'pol'}


def esc(value):
    return html.escape(str(value), quote=True)


def link(item, label, extra_cls=''):
    if not item:
        return ''
    cls = f'button {extra_cls}'.strip()
    return f'<a class="{cls}" href="{esc(item["uri"])}">{esc(label)}</a>'


def command(value, label="复制指令", primary=False):
    return (
        f'<div class="command"><button type="button" class="{"primary" if primary else ""}" '
        f'data-copy="{esc(value)}">{esc(label)}</button><code>{esc(value)}</code></div>'
    )


def muted(value):
    return f'<p class="muted">{esc(value)}</p>'


def minutes(hours):
    return f"预计 {round(hours * 60)} 分钟" if hours is not None else "用时未填写"


def _fmt_num(val):
    if val is None:
        return '—'
    num = float(val)
    return str(int(num)) if num.is_integer() else f"{num:.1f}"


def _fmt_dur_short(sec):
    s = max(0, int(sec or 0))
    if not s:
        return "0分"
    if s < 60:
        return f"{s}秒"
    m = round(s / 60)
    if m < 60:
        return f"{m}分"
    h, rm = divmod(m, 60)
    return f"{h}h{rm}m" if rm else f"{h}h"


def _fmt_avg_sec(sec):
    s = max(0, int(sec or 0))
    if not s:
        return "—"
    m, r = divmod(s, 60)
    return f"{m}分{r:02d}秒" if m else f"{r}秒"


def _stacked_bar(counts, order=('会', '半会', '不会', '待测'), cls_extra=''):
    total = sum(int(counts.get(k, 0)) for k in order)
    if total <= 0:
        return f'<div class="stack-bar {cls_extra}" aria-hidden="true"><span class="seg-待测" style="width:100%"></span></div>'
    segs = []
    for k in order:
        n = int(counts.get(k, 0))
        if n > 0:
            pct = n / total * 100.0
            segs.append(f'<span class="seg-{k}" style="width:{pct:.2f}%" title="{k} {n}"></span>')
    return f'<div class="stack-bar {cls_extra}" aria-hidden="true">{"".join(segs)}</div>'


def _subject_chip(subject):
    tone = SUBJECT_TONE.get(subject, 'default')
    return f'<span class="sub-chip sub-{tone}">{esc(subject)}</span>'


def _knowledge_totals(knowledge):
    totals = {'会': 0, '半会': 0, '不会': 0, '待测': 0}
    for sub in knowledge or []:
        for ch in sub.get('chapters', []):
            for k in totals:
                totals[k] += int(ch.get('counts', {}).get(k, 0))
    marked = totals['会'] + totals['半会'] + totals['不会']
    total = marked + totals['待测']
    return totals, marked, total


def _render_hero_kpis(payload):
    data = payload['workbench']
    progress_rows = (payload.get('subjects') or {}).get('progress') or []
    results = payload.get('results') or {}
    card_counts = data.get('card_status_counts') or {}
    web_ov = data.get('web_overview') or {}

    cur_sum = sum(float(r['current']) for r in progress_rows if r.get('current') is not None)
    tgt_sum = sum(float(r['target']) for r in progress_rows if r.get('target') is not None)
    has_scores = any(r.get('current') is not None and r.get('target') is not None for r in progress_rows)
    score_pct = min(100, round(cur_sum / tgt_sum * 100)) if (has_scores and tgt_sum > 0) else 0
    top_gaps = sorted(
        [r for r in progress_rows if r.get('gap') is not None and float(r['gap']) > 0],
        key=lambda r: float(r['gap']),
        reverse=True,
    )
    gap_note = ' · '.join(f"{r['subject']} 差 {_fmt_num(r['gap'])}" for r in top_gaps[:2]) if top_gaps else '各科目标分尚未完整录入'

    total_cards = int(results.get('total_cards') or sum(card_counts.values()))
    mastered_cards = int(results.get('mastered_cards') or 0)
    due_total = sum(g['count'] for g in data.get('reviews') or [])

    km_counts, km_marked, km_total = _knowledge_totals(data.get('knowledge'))
    km_pct = round(km_marked / km_total * 100) if km_total else 0

    if web_ov.get('available'):
        w_att = int(web_ov.get('recent_7d_attempts') or 0)
        w_dur = _fmt_dur_short(web_ov.get('recent_7d_duration_sec'))
        w_due = int(web_ov.get('overall_due') or 0)
        w_q = int(web_ov.get('pending_wrong_queue_count') or 0)
        web_val = f"近7天 {w_att} 题"
        web_sub = f"计时 {w_dur} · 网站到期 {w_due} · 待讲队列 {w_q}"
    else:
        web_val = "等待同步"
        web_sub = "启动 127.0.0.1:8790 刷题后自动汇总"

    return f'''<section class="hero-kpis" aria-label="全局态势">
      <button type="button" class="kpi-tile" data-go="progress">
        <div class="kpi-top"><span class="kpi-lbl">总分目标进度</span><span class="kpi-pill">{score_pct}%</span></div>
        <div class="kpi-val">{_fmt_num(cur_sum) if has_scores else '—'} <small>/ {_fmt_num(tgt_sum) if has_scores else '—'}</small></div>
        <div class="mini-track"><div class="mini-fill" style="width:{score_pct}%"></div></div>
        <div class="kpi-foot">{esc(gap_note)}</div>
      </button>
      <button type="button" class="kpi-tile" data-go="review">
        <div class="kpi-top"><span class="kpi-lbl">错题本与复习</span><span class="kpi-pill {'pill-warn' if due_total else 'pill-ok'}">到期 {due_total}</span></div>
        <div class="kpi-val">{total_cards} <small>张 · 3绿稳固 {mastered_cards}</small></div>
        {_stacked_bar(card_counts, ('会', '半会', '不会', '未标注'))}
        <div class="kpi-foot">🟢 会 {card_counts.get('会', 0)} · 🟡 半会 {card_counts.get('半会', 0)} · 🔴 不会 {card_counts.get('不会', 0)}</div>
      </button>
      <button type="button" class="kpi-tile" data-go="knowledge">
        <div class="kpi-top"><span class="kpi-lbl">知识地图已测覆盖</span><span class="kpi-pill">{km_pct}%</span></div>
        <div class="kpi-val">{km_marked} <small>/ {km_total} 考点</small></div>
        {_stacked_bar(km_counts)}
        <div class="kpi-foot">🟢 会 {km_counts['会']} · 🟡 半会 {km_counts['半会']} · 🔴 不会 {km_counts['不会']} · ⚪ 待测 {km_counts['待测']}</div>
      </button>
      <div class="kpi-tile kpi-static">
        <div class="kpi-top"><span class="kpi-lbl">11408 刷题网站联动</span><a class="kpi-ext" href="{esc(web_ov.get('site_url', 'http://127.0.0.1:8790/index.html'))}" target="_blank" rel="noopener">去刷题 ↗</a></div>
        <div class="kpi-val">{esc(web_val)}</div>
        <div class="kpi-foot" style="margin-top:6px">{esc(web_sub)}</div>
        <div class="kpi-actions"><button type="button" class="mini-btn" data-go="progress">看章节耗时</button>{'<button type="button" class="mini-btn" data-copy="/wrong queue">复制 /wrong queue</button>' if int(web_ov.get('pending_wrong_queue_count') or 0) > 0 else ''}</div>
      </div>
    </section>'''


def _render_subject_gap_cards(payload):
    rows = (payload.get('subjects') or {}).get('progress') or []
    if not rows:
        return ''
    by_sub = {r['subject']: r for r in rows}
    ordered = [by_sub[s] for s in SUBJECT_ORDER if s in by_sub] + [r for r in rows if r['subject'] not in SUBJECT_ORDER]
    cards = []
    for r in ordered:
        sub = r['subject']
        cur = r.get('current')
        tgt = r.get('target')
        gap = r.get('gap')
        pct = min(100, round(float(cur) / float(tgt) * 100)) if (cur is not None and tgt) else 0
        gap_cls = 'gap-high' if (gap is not None and float(gap) >= 30) else ('gap-mid' if (gap is not None and float(gap) >= 15) else 'gap-low')
        gap_badge = f'<span class="gap-pill {gap_cls}">差 {_fmt_num(gap)} 分</span>' if (gap is not None and float(gap) > 0) else '<span class="gap-pill gap-low">已达标/待定</span>'
        km_m = int(r.get('knowledge_marked') or 0)
        km_t = int(r.get('knowledge_total') or 0)
        cards.append(
            f'<div class="sub-gap-card">'
            f'<div class="sg-head">{_subject_chip(sub)}<span class="sg-score"><strong>{_fmt_num(cur)}</strong> <small>/ {_fmt_num(tgt)}</small></span>{gap_badge}</div>'
            f'<div class="mini-track"><div class="mini-fill sub-fill-{SUBJECT_TONE.get(sub, "default")}" style="width:{pct}%"></div></div>'
            f'<div class="sg-meta"><span>错题卡 {int(r.get("cards") or 0)}（到期 {int(r.get("due_cards") or 0)}）</span><span>地图已测 {km_m}/{km_t}</span></div>'
            f'</div>'
        )
    return f'<section class="card-block"><h3>四科提分缺口一览</h3><div class="sub-gap-grid">{"".join(cards)}</div></section>'


def render_today(payload):
    data = payload['workbench']
    plan, week, closing = data['plan'], data['week'], data['closing']
    tasks = plan['pending']
    if not plan['current']:
        main = '<article class="focus"><div class="eyebrow">从今天开始</div><h2>先安排今天的可用时间</h2>'
        main += muted('今天还没有有效计划。告诉教练可用时长，再开始第一项任务。')
        main += command('/plan_today', '复制计划指令', True) + '</article>'
    elif tasks:
        task = tasks[0]
        main = f'<article class="focus"><div class="eyebrow">先完成这一件事 · {esc(task["subject"])}</div><h2>{esc(task["title"])}</h2>'
        main += muted(minutes(task['hours']))
        main += '<details><summary>任务说明与完成标准</summary>'
        main += ''.join(f'<p>{esc(line)}</p>' for line in task['detail'])
        main += '</details><div class="actions">' + link(plan['link'], '打开计划 · 勾选完成', 'primary') + '</div></article>'
        if len(tasks) > 1:
            main += '<section class="card-block"><h3>接下来</h3>'
            for task in tasks[1:5]:
                main += f'<div class="task-row"><div>{_subject_chip(task["subject"])} {esc(task["title"])}</div><span class="muted nowrap">{esc(minutes(task["hours"]))}</span></div>'
            if len(tasks) > 5:
                main += muted(f'还有 {len(tasks)-5} 项，打开完整计划查看。')
            main += f'<p class="muted">原计划已勾选 {plan["done"]} 项 · 剩余 {len(tasks)} 项</p></section>'
    else:
        main = '<article class="focus"><h2>今天的计划已完成</h2>' if plan['tasks'] else '<article class="focus"><h2>今日计划还没有任务</h2>'
        main += command('/progress' if plan['tasks'] else '/plan_today', '复制收尾指令' if plan['tasks'] else '复制计划指令', True) + '</article>'

    main += _render_subject_gap_cards(payload)

    focus_list = data.get('focus_problems') or []
    if focus_list:
        items_html = ''.join(f'<li>{esc(item)}</li>' for item in focus_list)
        main += f'<section class="card-block"><h3>当前聚焦问题（学习者档案）</h3><ul class="focus-bullets">{items_html}</ul></section>'

    aside = '<aside><section><h3>本周主线</h3>'
    for goal in week['goals']:
        aside += f'<p class="aside-goal">{_subject_chip(goal["subject"])} <span>{esc(goal["goal"])}</span></p>'
    if not week['goals']:
        aside += muted('本周主目标尚未记录。')
    aside += link(week['link'], '打开本周计划') if week['link'] else command('/plan_week', '复制周计划指令')
    aside += '</section><section><h3>优先复习队列</h3>'
    if data['reviews']:
        for grp in data['reviews'][:3]:
            sc = grp.get('status_counts') or {}
            pills = ''.join(
                f'<span class="state state-{k}">{k} {sc[k]}</span>'
                for k in ('不会', '半会', '会') if sc.get(k)
            )
            aside += (
                f'<div class="aside-rev-item">'
                f'<div class="aside-rev-top">{_subject_chip(grp["subject"])} <strong>{esc(grp["chapter"])}</strong></div>'
                f'<div class="status-counts">{pills}<span class="badge">共 {grp["count"]} 道</span></div>'
                f'</div>'
            )
        aside += '<button type="button" class="full-btn" data-go="review">打开全部复习队列 →</button>'
    else:
        aside += muted('目前没有到期题。按今日计划推进即可。')
    aside += '</section><section><h3>今日收尾与快捷指令</h3>'
    aside += muted(f'今日新增 {closing["new_cards"]} 张错题卡 · 复习过 {closing["reviewed_cards"]} 张旧卡')
    aside += muted(f'已记录 {closing["hours"]:g} 小时' if closing['hours'] is not None else '学习时长尚未记录')
    aside += link(closing['log_link'], '打开今日日志') + command('/progress', '复制收尾指令') + command('/load', '复制状态恢复指令')
    aside += '</section></aside>'

    warnings = ''.join(f'<p class="notice">{esc(warning)}</p>' for warning in data['warnings'])
    return _render_hero_kpis(payload) + warnings + '<div class="today-grid"><div>' + main + '</div>' + aside + '</div>'


def render_reviews(data):
    reviews = data.get('reviews') or []
    due_counts = data.get('due_status_counts') or {}
    total_due = sum(g['count'] for g in reviews)
    failed_groups = sum(1 for g in reviews if g.get('has_failed'))
    weak_groups = sum(1 for g in reviews if g.get('has_weak'))

    out = '<div class="page-intro"><div><h2>复习队列</h2>'
    out += muted('优先消化反复答错与薄弱章节，每次只取可用时间内能完成的一组。')
    out += '</div></div>'

    if total_due > 0:
        out += (
            f'<section class="summary-strip">'
            f'<div class="strip-meta"><span>到期总计 <strong>{total_due}</strong> 道（{len(reviews)} 组）</span>'
            f'<span>🔴 不会 <strong>{due_counts.get("不会", 0)}</strong></span>'
            f'<span>🟡 半会 <strong>{due_counts.get("半会", 0)}</strong></span>'
            f'<span>🟢 巩固复刷 <strong>{due_counts.get("会", 0)}</strong></span>'
            f'<span>🔥 反复错分组 <strong>{failed_groups}</strong> 组</span></div>'
            f'{_stacked_bar(due_counts, ("会", "半会", "不会", "未标注"), "bar-lg")}'
            f'</section>'
        )

    out += (
        '<div class="toolbar">'
        '<label class="filter-inline">科目 <select id="rev-subject">'
        '<option value="">全部科目</option>' + ''.join(f'<option>{s}</option>' for s in SUBJECT_ORDER) +
        '</select></label>'
        '<div class="seg-group" role="group" aria-label="复习状态筛选">'
        '<button type="button" data-rev-mode="all" aria-pressed="true">全部</button>'
        f'<button type="button" data-rev-mode="weak" aria-pressed="false">🔴+🟡 薄弱 ({weak_groups})</button>'
        f'<button type="button" data-rev-mode="failed" aria-pressed="false">🔥 反复错 ({failed_groups})</button>'
        '<button type="button" data-rev-mode="bad" aria-pressed="false">🔴 含不会</button>'
        '</div>'
        '<input type="search" id="rev-search" class="search-box" placeholder="搜索章节或题目关键词..." autocomplete="off">'
        '<span id="rev-count-pill" class="muted nowrap"></span>'
        '</div>'
    )

    out += '<div id="review-list">'
    if not reviews:
        out += '<div class="empty">没有到期复习。可以去知识地图挑一个待测考点。</div>'
    for index, group in enumerate(reviews):
        sc = group.get('status_counts') or {}
        has_bad = int(sc.get('不会', 0)) > 0
        search_blob = (group['subject'] + ' ' + group['chapter'] + ' ' + ' '.join(c['topic'] for c in group['cards'])).lower()
        pills = ''.join(f'<span class="state state-{k}">{k} {sc[k]}</span>' for k in ('不会', '半会', '会') if sc.get(k))
        overdue = int(group.get('max_overdue') or 0)
        overdue_tag = f'<span class="badge">超期 {overdue}天</span>' if overdue > 0 else '<span class="badge">今日到期</span>'
        out += (
            f'<details class="review-group" data-subject="{esc(group["subject"])}" '
            f'data-has-failed="{1 if group.get("has_failed") else 0}" '
            f'data-has-weak="{1 if group.get("has_weak") else 0}" '
            f'data-has-bad="{1 if has_bad else 0}" '
            f'data-search="{esc(search_blob)}" {"hidden" if index >= 12 else ""}>'
            f'<summary><span>{_subject_chip(group["subject"])} <strong>{esc(group["chapter"])}</strong><br>'
            f'<small class="muted">{" · ".join(esc(r) for r in group["reasons"])}</small></span>'
            f'<span class="status-counts">{pills}{overdue_tag}<span class="badge">{group["count"]} 道</span></span></summary>'
        )
        for number, card in enumerate(group['cards'], start=1):
            out += f'<article class="review-card"><div class="section-heading"><h3>第 {number} 题 · {esc(card["topic"])}</h3><span class="state state-{esc(card["status"])}">{esc(card["status"])}</span></div>'
            out += muted(f'最近记录 {card["last_review"]} · 到期 {card["next_review"]}')
            out += command(card['command'], '复制出题指令')
            out += '<details><summary>查看标签与原卡（可能含解题提示）</summary><p>' + esc(card['topic']) + '</p>' + link(card['link'], '在 Obsidian 打开') + '</details></article>'
        out += '</details>'
    return out + '<p class="filter-empty muted" hidden>当前筛选下没有匹配的到期题。</p></div><button type="button" id="more-reviews" class="full-btn" hidden>再看 12 组</button>'


def render_knowledge(data):
    knowledge = data.get('knowledge') or []
    out = '<div class="page-intro"><div><h2>知识地图 · 掌握与证据</h2>'
    out += muted('空白显示为待测。“会”沿用原记录，不代表已经通过无提示验收；点击上方学科卡可一键筛选。')
    out += '</div></div>'

    # 4-subject overview cards with stacked mastery bars
    sub_cards = []
    for subject in knowledge:
        counts = {s: sum(c['counts'].get(s, 0) for c in subject['chapters']) for s in ('待测', '不会', '半会', '会')}
        total = sum(counts.values())
        marked = counts['会'] + counts['半会'] + counts['不会']
        pct = round(marked / total * 100) if total else 0
        weak = counts['不会'] + counts['半会']
        sub_cards.append(
            f'<button type="button" class="km-sub-card" data-km-pick="{esc(subject["subject"])}">'
            f'<div class="km-sub-top">{_subject_chip(subject["subject"])}<span class="km-sub-pct">已测 {pct}%</span></div>'
            f'<div class="km-sub-num"><strong>{marked}</strong> <small>/ {total} 考点 · 薄弱 {weak}</small></div>'
            f'{_stacked_bar(counts)}'
            f'<div class="km-sub-leg"><span>🟢{counts["会"]}</span><span>🟡{counts["半会"]}</span><span>🔴{counts["不会"]}</span><span>⚪{counts["待测"]}</span></div>'
            f'</button>'
        )
    out += f'<div class="km-sub-grid">{"".join(sub_cards)}</div>'

    out += (
        '<div class="toolbar">'
        '<label class="filter-inline">科目 <select id="km-subject">'
        '<option value="">全部科目</option>' + ''.join(f'<option>{s}</option>' for s in SUBJECT_ORDER) +
        '</select></label>'
        '<div class="seg-group" role="group" aria-label="掌握度筛选">'
        '<button type="button" data-km-state="all" aria-pressed="true">全部</button>'
        '<button type="button" data-km-state="weak" aria-pressed="false">🔴+🟡 薄弱待攻</button>'
        '<button type="button" data-km-state="不会" aria-pressed="false">🔴 不会</button>'
        '<button type="button" data-km-state="半会" aria-pressed="false">🟡 半会</button>'
        '<button type="button" data-km-state="会" aria-pressed="false">🟢 会</button>'
        '<button type="button" data-km-state="待测" aria-pressed="false">⚪ 待测</button>'
        '</div>'
        '<input type="search" id="km-search" class="search-box" placeholder="搜索章节或考点名称..." autocomplete="off">'
        '<button type="button" id="km-toggle-open">全部展开</button>'
        '</div>'
    )

    out += '<div id="knowledge-list">'
    for subject in knowledge:
        counts = {status: sum(c['counts'].get(status, 0) for c in subject['chapters']) for status in ('待测', '不会', '半会', '会')}
        badges = ''.join(f'<span class="state state-{status}">{status} {count}</span>' for status, count in counts.items() if count)
        out += (
            f'<details class="knowledge-subject chapter" data-subject="{esc(subject["subject"])}">'
            f'<summary><span>{_subject_chip(subject["subject"])}</span>'
            f'<span class="ch-summary-right">{_stacked_bar(counts, cls_extra="bar-mini")}<span class="status-counts">{badges}</span></span></summary>'
            f'<div class="actions">{link(subject["link"], "在 Obsidian 打开知识地图")}</div>'
        )
        out += ''.join(f'<p class="notice">{esc(warning)}</p>' for warning in subject.get('warnings', []))
        if not subject['chapters']:
            out += '<p class="muted">尚无知识地图数据。</p>'
        for chapter in subject['chapters']:
            ch_counts = {s: int(chapter['counts'].get(s, 0)) for s in ('待测', '不会', '半会', '会')}
            out += (
                f'<details class="chapter km-chapter" data-ch-name="{esc((chapter["module"] + " " + chapter["name"]).lower())}">'
                f'<summary><span><strong>{esc(chapter["module"])}</strong> · {esc(chapter["name"])}</span>'
                f'<span class="ch-summary-right">{_stacked_bar(ch_counts, cls_extra="bar-mini")}<span class="status-counts">'
            )
            for status in ('不会', '半会', '会', '待测'):
                if ch_counts.get(status):
                    out += f'<span class="state state-{status}">{status} {ch_counts[status]}</span>'
            out += '</span></span></summary>'
            for topic in chapter['topics']:
                st = topic['status']
                out += (
                    f'<div class="topic km-topic" data-status="{esc(st)}" data-topic-search="{esc((chapter["module"] + " " + chapter["name"] + " " + topic["name"]).lower())}">'
                    f'<div class="section-heading"><span><span class="dot dot-{esc(st)}" aria-hidden="true"></span>{esc(topic["name"])}</span>'
                    f'<span class="state state-{esc(st)}">{esc(st)}</span></div>'
                )
                out += '<details><summary>证据与复验指令</summary>'
                for test in topic.get('tests', []):
                    condition = '提示后作答' if test['hinted'] else '无提示作答'
                    out += f'<details><summary>知识测试 · {esc(test["date"])} · {condition} · {esc(test["result"])}</summary>'
                    for key, title in [('question', '题目'), ('answer', '作答'), ('judgment', '判定依据')]:
                        out += f'<p><strong>{title}</strong></p><p class="note-text">{esc(test[key])}</p>'
                    out += link(subject['link'], '查看测试记录') + '</details>'
                for item in topic['evidence']:
                    out += f'<p>{esc(item["description"])}<span class="muted"> · 暴露于 {esc(item["date"])}</span></p>'
                    out += muted('关联卡最近记录：' + item['last_review'] if item['last_review'] else '未找到关联题卡的验证日期')
                    if item['resolved']:
                        out += muted('备注标记解决于：' + item['resolved'])
                    out += link(item['link'], '查看证据原卡')
                if topic['note']:
                    # 备注先转义，公式由本地 KaTeX 渲染；不执行用户 HTML。
                    out += f'<p class="note-text">{esc(topic["note"])}</p>'
                if not topic['evidence'] and not topic.get('tests'):
                    out += muted('缺少可关联的测试记录与题卡；可通过复验补充证据。')
                out += command(topic['command'], '复制考点复验指令') + '</details></div>'
            out += '</details>'
        out += '</details>'
    return out + '<p class="filter-empty muted" hidden>当前筛选条件下没有匹配的考点。</p></div>'


def _render_web_time_ledger(tl):
    out = '<section class="card-block"><div class="section-heading"><h3>⏱ 11408 网站章节 / 专题耗时账本</h3><a class="button" href="http://127.0.0.1:8790/index.html" target="_blank" rel="noopener">打开 11408 实时网站 ↗</a></div>'
    if not tl or not tl.get("available"):
        return out + muted("尚未检测到 11408 网站同步数据（请通过 启动做题网站.command 在 127.0.0.1:8790 刷题，再运行 /desk 刷新）。") + '</section>'
    overall_sec = int(tl.get("overall_duration_sec") or 0)
    period_sec = int(tl.get("period_duration_sec") or 0)
    overall_avg = int(tl.get("overall_avg_sec") or 0)
    overall_ot_ok = int(tl.get("overall_overtime_ok_count") or 0)
    out += (
        f'<div class="tl-kpis">'
        f'<div class="tl-kpi"><span class="muted">全量累计计时</span><strong>{esc(_fmt_dur_short(overall_sec))}</strong></div>'
        f'<div class="tl-kpi"><span class="muted">近 30 天计时</span><strong>{esc(_fmt_dur_short(period_sec))}</strong></div>'
        f'<div class="tl-kpi"><span class="muted">整体单题均时</span><strong>{esc(_fmt_avg_sec(overall_avg))}</strong></div>'
        f'<div class="tl-kpi"><span class="muted">做对但超时</span><strong>{overall_ot_ok} 题</strong></div>'
        f'</div>'
    )
    datasets = {
        ("overall", "chapter"): [r for r in (tl.get("overall_by_chapter") or []) if int(r.get("duration_sec") or 0) > 0 or int(r.get("attempts") or 0) > 0],
        ("overall", "topic"): [r for r in (tl.get("overall_by_topic") or []) if int(r.get("duration_sec") or 0) > 0 or int(r.get("attempts") or 0) > 0],
        ("period", "chapter"): [r for r in (tl.get("period_by_chapter") or []) if int(r.get("duration_sec") or 0) > 0 or int(r.get("attempts") or 0) > 0],
        ("period", "topic"): [r for r in (tl.get("period_by_topic") or []) if int(r.get("duration_sec") or 0) > 0 or int(r.get("attempts") or 0) > 0],
    }
    if not datasets[("overall", "chapter")]:
        return out + muted("目前尚无带计时的刷题流水。通过 127.0.0.1:8790 刷题并提交状态后，运行 /desk 或 /recap week 即可按章节/专题查看投入时长、均时与超时率。") + '</section>'

    out += (
        '<div class="tl-bar-ctrl">'
        '<label class="filter-inline">科目 <select id="wtl-sub">'
        '<option value="">全部科目</option><option>数学一</option><option>408</option><option>政治</option><option>英语一</option>'
        '</select></label>'
        '<div class="seg-group">'
        '<button type="button" data-wtl-range="overall" aria-pressed="true">全部累计</button>'
        '<button type="button" data-wtl-range="period" aria-pressed="false">近 30 天</button>'
        '</div>'
        '<div class="seg-group">'
        '<button type="button" data-wtl-gran="chapter" aria-pressed="true">按章节</button>'
        '<button type="button" data-wtl-gran="topic" aria-pressed="false">按专题</button>'
        '</div>'
        '</div>'
    )
    for (rng, gran), rows in datasets.items():
        hidden_attr = '' if (rng == 'overall' and gran == 'chapter') else ' hidden'
        max_sec = max([int(r.get("duration_sec") or 0) for r in rows] + [1])
        total_sec = sum(int(r.get("duration_sec") or 0) for r in rows)
        out += f'<div class="wtl-panel" data-wtl-panel="{rng}-{gran}"{hidden_attr}>'
        if not rows:
            out += muted("当前时间范围暂无带计时的刷题记录。")
        else:
            out += '<div class="tl-wrap"><table class="tl-table"><thead><tr><th>科目 / 模块</th><th>' + ('章节' if gran == 'chapter' else '专题 / 考点') + '</th><th>累计耗时</th><th>计时题次</th><th>单题均时</th><th>正确率</th><th>超时</th></tr></thead><tbody>'
            for r in rows:
                sec = int(r.get("duration_sec") or 0)
                bar_w = max(4, round(sec / max_sec * 100)) if sec else 0
                pct = round(sec / total_sec * 100) if total_sec else 0
                label = r.get("chapter") if gran == "chapter" else (r.get("topic") or r.get("chapter"))
                ot_cnt = int(r.get("overtime_count") or 0)
                ot_ok = int(r.get("overtime_ok_count") or 0)
                ot_rate = float(r.get("overtime_rate_pct") or 0)
                ot_cls = "state-不会" if ot_rate >= 35 else ("state-半会" if ot_cnt > 0 else "state-会")
                ot_txt = f"{ot_rate:.0f}% · {ot_cnt}次" + (f" (对但慢{ot_ok})" if ot_ok else "") if int(r.get("timed_attempts") or 0) else "—"
                out += (
                    f'<tr data-wtl-sub="{esc(r.get("subject", ""))}">'
                    f'<td>{_subject_chip(r.get("subject", ""))} {esc(r.get("module", ""))}</td>'
                    f'<td>{esc(label)}</td>'
                    f'<td><div class="tl-mini-bar"><span><strong>{esc(_fmt_dur_short(sec))}</strong> ({pct}%)</span><div class="tl-track"><div class="tl-fill" style="width:{bar_w}%"></div></div></div></td>'
                    f'<td>{int(r.get("timed_attempts") or 0)}</td>'
                    f'<td><strong>{esc(_fmt_avg_sec(r.get("avg_sec")))}</strong></td>'
                    f'<td>{float(r.get("accuracy_pct") or 0):.0f}% ({int(r.get("ok") or 0)}/{int(r.get("attempts") or 0)})</td>'
                    f'<td><span class="state {ot_cls}">{esc(ot_txt)}</span></td>'
                    f'</tr>'
                )
            out += '</tbody></table></div><p class="muted wtl-empty" hidden>该科目暂无耗时记录。</p>'
        out += '</div>'
    return out + '</section>'


def render_progress(payload, statistics_href):
    data = payload['workbench']
    results = payload.get('results') or {}
    out = '<h2>本周进展与复盘</h2>'

    out += (
        '<div class="tl-kpis">'
        f'<div class="tl-kpi"><span class="muted">错题卡沉淀</span><strong>{int(results.get("total_cards") or 0)} 张</strong></div>'
        f'<div class="tl-kpi"><span class="muted">3绿稳固通关</span><strong>{int(results.get("mastered_cards") or 0)} 张</strong></div>'
        f'<div class="tl-kpi"><span class="muted">复刷有进步</span><strong>{int(results.get("promoted_cards") or 0)} 张</strong></div>'
        f'<div class="tl-kpi"><span class="muted">覆盖章节数</span><strong>{int(results.get("covered_chapters") or 0)} 章</strong></div>'
        '</div>'
    )

    out += _render_subject_gap_cards(payload)

    web_scores = data.get('web_scores') or []
    if web_scores:
        sc_rows = []
        for s in web_scores[:8]:
            secs = s.get('sections') or []
            sec_pills = ''.join(
                f'<span class="badge" style="margin:2px 4px 2px 0">{esc(x.get("name", ""))} {int(x.get("correct") or 0)}/{int(x.get("total") or 0)}题 · {_fmt_num(x.get("score"))}/{_fmt_num(x.get("maxScore") if x.get("maxScore") is not None else x.get("max_score"))}分</span>'
                for x in secs
            )
            sc_rows.append(
                f'<div class="task-row" style="flex-direction:column;align-items:stretch;gap:6px">'
                f'<div class="sg-head"><span>{_subject_chip(s.get("subject", ""))} <strong>{esc(s.get("paper") or "未命名套卷")}</strong> <small class="muted">第{int(s.get("round") or 1)}刷 · {esc(s.get("date", ""))}</small></span>'
                f'<span class="sg-score"><strong>{_fmt_num(s.get("score"))}</strong> <small>/ {_fmt_num(s.get("max_score"))} 分（对 {int(s.get("correct") or 0)}/{int(s.get("total") or 0)} 题）</small></span></div>'
                f'{f"<div>{sec_pills}</div>" if sec_pills else ""}'
                f'</div>'
            )
        out += (
            '<section class="card-block"><div class="section-heading"><h3>🏆 11408 网站套卷成绩登记明细</h3>'
            '<a class="button" href="http://127.0.0.1:8790/index.html#scoreCenter" target="_blank" rel="noopener">查看完整成绩册 ↗</a></div>'
            + ''.join(sc_rows)
            + '<div class="actions">' + command('/score sync', '复制 /score sync 同步指令') + '</div></section>'
        )

    out += _render_web_time_ledger(data.get('web_time_ledger'))

    out += '<section class="card-block"><h3>教材推进</h3>'
    if not data['week']['textbooks']:
        out += muted('本周尚未填写教材进度目标。')
    for row in data['week']['textbooks']:
        cur_p = row.get("current") or 0
        end_p = row.get("end") or 0
        pct = min(100, round(float(cur_p) / float(end_p) * 100)) if (isinstance(cur_p, (int, float)) and isinstance(end_p, (int, float)) and end_p > 0) else (100 if row['done'] else 0)
        out += f'<div class="task-row"><span><strong>{esc(row["name"])}</strong></span><span class="mono">当前 {esc(row["current"])} / 目标 {esc(row["end"])}</span></div>'
        out += f'<div class="mini-track" style="margin:6px 0 4px"><div class="mini-fill" style="width:{pct}%"></div></div>'
        out += muted(row['note'] or ('页码目标已达到，掌握情况仍需验收。' if row['done'] else f'按剩余天数折算约 {row["today_pages"]} 页/天；不代表实际耗时。'))
    out += '<div class="actions">' + link(data['week']['link'], '更新教材进度') + '</div></section>'

    out += '<section class="card-block"><h3>最近单科成绩</h3><div class="score-grid">'
    for key, title in [('math1', '数学一'), ('408', '408'), ('english1', '英语一'), ('politics', '政治')]:
        latest = payload['score_trends'][key]['latest']
        if latest:
            out += (
                f'<div class="score-card"><div class="sg-head">{_subject_chip(title)}<span class="muted">{esc(latest["exam_date"])}</span></div>'
                f'<div class="score-val">{esc(latest["total_score"])} <small>分</small></div>'
                f'<div class="muted">{esc(latest.get("paper_label") or latest.get("paper") or "卷子未注明")}</div></div>'
            )
        else:
            out += f'<div class="score-card"><div class="sg-head">{_subject_chip(title)}</div><div class="score-val muted">—</div><div class="muted">尚无整卷成绩</div></div>'
    out += '</div>'
    out += muted('比较成绩前，核对卷型、首刷/复刷和限时条件。当前不自动推断这些条件。')
    out += f'<div class="actions"><a class="button primary" href="{esc(statistics_href)}#score-trends">查看成绩趋势与历史统计 ↗</a>'
    out += command('/recap week', '复制周复盘指令') + command('/score', '复制成绩记录指令') + '</div></section>'
    return out


CSS = r'''
:root{color-scheme:light dark;--bg:light-dark(#f3f5f9,#141820);--paper:light-dark(#ffffff,#1d232e);--soft:light-dark(#eef2f7,#262e3d);--ink:light-dark(#172235,#e8eef8);--muted:light-dark(#5f6d82,#9ca9bd);--line:light-dark(#dde3ee,#313c4e);--accent:light-dark(#2563eb,#7aa7ff);--tint:light-dark(#edf3ff,#23324d);--shadow:0 1px 3px rgba(15,23,42,.06),0 4px 14px rgba(15,23,42,.04);--ok:light-dark(#15803d,#4ade80);--ok-bg:light-dark(#eaf8ef,#1e3629);--warn:light-dark(#b45309,#fbbf24);--warn-bg:light-dark(#fef6e4,#3d311a);--bad:light-dark(#b91c1c,#f87171);--bad-bg:light-dark(#feeceb,#3f2326);--math:light-dark(#1d4ed8,#60a5fa);--cs:light-dark(#7c3aed,#a78bfa);--eng:light-dark(#0f766e,#2dd4bf);--pol:light-dark(#c2410c,#fb923c)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Segoe UI",sans-serif;font-variant-numeric:tabular-nums}a{color:var(--accent);text-decoration:none}button,a.button,select,input[type=search]{font:inherit;color:var(--ink);background:var(--paper);border:1px solid var(--line);border-radius:9px;padding:7px 13px;cursor:pointer;transition:.14s ease}input[type=search]{cursor:text}button:hover,a.button:hover{background:var(--tint);border-color:var(--accent)}a.button{display:inline-flex;align-items:center;gap:5px}.primary{background:var(--ink);color:var(--paper);border-color:var(--ink)}.primary:hover{background:var(--accent);color:#fff;border-color:var(--accent)}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace}.shell{max-width:1200px;margin:auto;padding:24px 24px 60px}
.top{display:flex;justify-content:space-between;gap:18px;align-items:center;flex-wrap:wrap}.brand-row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}.brand{font-weight:700;font-size:22px;letter-spacing:-.4px}.stage-pill{font-size:12px;padding:3px 10px;border-radius:999px;background:var(--tint);color:var(--accent);font-weight:600}.muted,.subject{color:var(--muted)}.muted{font-size:13px}.meta{font-size:13px;color:var(--muted);margin-top:4px}.top-right{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.nav{display:flex;flex-wrap:wrap;gap:6px;background:var(--soft);padding:5px;border-radius:12px;margin:18px 0 22px}.nav button{background:transparent;border-color:transparent;border-radius:9px;display:inline-flex;align-items:center;gap:6px;font-weight:500;padding:8px 14px}.nav button[aria-pressed=true]{background:var(--paper);border-color:var(--line);font-weight:700;box-shadow:var(--shadow)}.nav-cnt{font-size:11.5px;padding:1px 7px;border-radius:999px;background:var(--soft);color:var(--muted);font-weight:600}.nav button[aria-pressed=true] .nav-cnt{background:var(--tint);color:var(--accent)}
h2{font-size:22px;line-height:1.35;letter-spacing:-.3px;margin:0 0 8px}h3{font-size:16px;line-height:1.45;margin:0 0 10px}p{margin:7px 0}section[hidden],[hidden]{display:none!important}
.hero-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:20px}.kpi-tile{text-align:left;background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:15px 16px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:6px}.kpi-tile:not(.kpi-static):hover{transform:translateY(-2px);border-color:var(--accent)}.kpi-top{display:flex;justify-content:space-between;align-items:center;gap:8px}.kpi-lbl{font-size:12.5px;color:var(--muted);font-weight:600}.kpi-pill{font-size:11.5px;font-weight:700;padding:2px 8px;border-radius:999px;background:var(--tint);color:var(--accent)}.pill-warn{background:var(--warn-bg);color:var(--warn)}.pill-ok{background:var(--ok-bg);color:var(--ok)}.kpi-ext{font-size:12px;font-weight:600;color:var(--accent)}.kpi-val{font-size:24px;font-weight:700;line-height:1.2;letter-spacing:-.4px}.kpi-val small{font-size:13px;font-weight:500;color:var(--muted)}.kpi-foot{font-size:12px;color:var(--muted);line-height:1.4}.kpi-actions{display:flex;gap:6px;flex-wrap:wrap;margin-top:4px}.mini-btn{padding:4px 9px;font-size:12px;border-radius:7px;background:var(--soft);border-color:transparent}.mini-btn:hover{background:var(--tint);border-color:var(--accent)}
.stack-bar{display:flex;height:7px;border-radius:999px;overflow:hidden;background:var(--soft);width:100%}.stack-bar.bar-lg{height:10px}.stack-bar.bar-mini{width:76px;height:6px;flex-shrink:0}.seg-会{background:var(--ok)}.seg-半会{background:var(--warn)}.seg-不会{background:var(--bad)}.seg-待测,.seg-未标注{background:var(--line)}
.mini-track{height:6px;border-radius:999px;background:var(--soft);overflow:hidden;width:100%}.mini-fill{height:100%;border-radius:999px;background:var(--accent)}.sub-fill-math{background:var(--math)}.sub-fill-cs{background:var(--cs)}.sub-fill-eng{background:var(--eng)}.sub-fill-pol{background:var(--pol)}
.sub-chip{display:inline-block;font-size:11.5px;font-weight:700;padding:2px 8px;border-radius:6px;background:var(--soft);color:var(--ink);white-space:nowrap}.sub-math{background:color-mix(in srgb,var(--math) 14%,transparent);color:var(--math)}.sub-cs{background:color-mix(in srgb,var(--cs) 14%,transparent);color:var(--cs)}.sub-eng{background:color-mix(in srgb,var(--eng) 14%,transparent);color:var(--eng)}.sub-pol{background:color-mix(in srgb,var(--pol) 14%,transparent);color:var(--pol)}
.today-grid{display:grid;grid-template-columns:minmax(0,1.75fr) minmax(270px,1fr);gap:24px}.today-grid>*{min-width:0}
.focus{border:1px solid var(--line);border-left:4px solid var(--accent);border-radius:14px;background:var(--paper);padding:22px 24px;box-shadow:var(--shadow)}.eyebrow{font-size:12.5px;font-weight:700;color:var(--accent);margin-bottom:8px}
.card-block{background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-top:16px;box-shadow:var(--shadow)}
.sub-gap-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.sub-gap-card{background:var(--bg);border:1px solid var(--line);border-radius:11px;padding:12px 14px;display:flex;flex-direction:column;gap:8px}.sg-head{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.sg-score{font-size:16px}.sg-score small{font-size:12px;color:var(--muted)}.gap-pill{font-size:11.5px;font-weight:700;padding:2px 8px;border-radius:999px}.gap-high{background:var(--bad-bg);color:var(--bad)}.gap-mid{background:var(--warn-bg);color:var(--warn)}.gap-low{background:var(--ok-bg);color:var(--ok)}.sg-meta{display:flex;justify-content:space-between;gap:8px;font-size:12px;color:var(--muted);flex-wrap:wrap}
.focus-bullets{margin:4px 0 0;padding-left:18px;font-size:13.5px;line-height:1.7}.focus-bullets li{margin-bottom:6px}
.task-row{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:11px 0;border-bottom:1px solid var(--line)}.task-row:last-of-type{border-bottom:0}.task-row>div,.task-row>span{min-width:0;overflow-wrap:anywhere}.nowrap{white-space:nowrap}
.actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:14px}.command{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0}.command code{color:var(--muted);font:12px/1.5 ui-monospace,monospace;overflow-wrap:anywhere;max-width:100%;user-select:all;background:var(--soft);padding:3px 7px;border-radius:6px}.command button{flex-shrink:0}
aside{display:flex;flex-direction:column;gap:14px}aside>section{background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:16px 18px;box-shadow:var(--shadow)}.aside-goal{display:flex;align-items:flex-start;gap:8px;font-size:13.5px;margin:8px 0}.aside-rev-item{padding:10px 0;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:6px}.aside-rev-item:last-of-type{border-bottom:0}.aside-rev-top{display:flex;align-items:center;gap:7px;font-size:13.5px;flex-wrap:wrap}.full-btn{width:100%;margin-top:10px;text-align:center;justify-content:center}
details{margin-top:10px}summary{cursor:pointer;overflow-wrap:anywhere}summary:focus-visible,button:focus-visible,a:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.notice{padding:11px 15px;border-left:3px solid var(--accent);border-radius:8px;background:var(--tint);font-size:13px;margin-bottom:16px}
.summary-strip{background:var(--paper);border:1px solid var(--line);border-radius:14px;padding:15px 18px;margin-bottom:14px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:10px}.strip-meta{display:flex;gap:16px;flex-wrap:wrap;font-size:13px;color:var(--muted)}.strip-meta strong{color:var(--ink)}
.toolbar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:14px 0 16px;padding:10px 12px;background:var(--paper);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}.filter-inline{display:inline-flex;align-items:center;gap:6px;font-size:13px;color:var(--muted)}.seg-group{display:inline-flex;gap:4px;flex-wrap:wrap}.seg-group button{padding:6px 10px;font-size:12.5px;background:var(--soft);border-color:transparent}.seg-group button[aria-pressed=true]{background:var(--ink);color:var(--paper);border-color:var(--ink);font-weight:600}.search-box{flex:1;min-width:170px;padding:7px 11px;font-size:13px}
.km-sub-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0 14px}.km-sub-card{text-align:left;background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:13px 14px;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:7px}.km-sub-card:hover,.km-sub-card.active{border-color:var(--accent);background:var(--tint)}.km-sub-top{display:flex;justify-content:space-between;align-items:center;gap:6px}.km-sub-pct{font-size:12px;font-weight:700;color:var(--accent)}.km-sub-num{font-size:18px}.km-sub-num small{font-size:12px;color:var(--muted)}.km-sub-leg{display:flex;gap:8px;font-size:11.5px;color:var(--muted);flex-wrap:wrap}
.review-group,.chapter{background:var(--paper);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin-bottom:10px;box-shadow:var(--shadow)}.review-group>summary,.chapter>summary{display:flex;justify-content:space-between;align-items:center;gap:12px;list-style:none}.review-group>summary:before,.chapter>summary:before{content:'▸';color:var(--muted);flex-shrink:0;transition:.14s}.review-group[open]>summary:before,.chapter[open]>summary:before{content:'▾'}.review-group>summary>span:first-of-type,.chapter>summary>span:first-of-type{flex:1;min-width:0}.ch-summary-right{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:flex-end}
.badge,.state{display:inline-block;background:var(--tint);color:var(--accent);border-radius:6px;padding:2px 8px;font-size:12px;font-weight:600;white-space:nowrap}.review-card,.topic{border-top:1px solid var(--line);padding:14px 0 4px;margin-top:12px}.review-card .command{margin-bottom:0}.section-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}.knowledge-subject+.knowledge-subject{margin-top:16px}.status-counts{display:flex;gap:5px;flex-wrap:wrap;align-items:center}
.state-待测,.state-未标注{background:var(--soft);color:var(--muted)}.state-不会{background:var(--bad-bg);color:var(--bad)}.state-半会{background:var(--warn-bg);color:var(--warn)}.state-会{background:var(--ok-bg);color:var(--ok)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:8px;vertical-align:middle}.dot-会{background:var(--ok)}.dot-半会{background:var(--warn)}.dot-不会{background:var(--bad)}.dot-待测{background:var(--line)}
.note-text{white-space:pre-line;overflow-wrap:anywhere;font-size:13px}.spaced{margin-top:24px}.empty{padding:30px 0;color:var(--muted);text-align:center}footer{margin-top:36px;border-top:1px solid var(--line);padding-top:16px;font-size:12.5px;color:var(--muted);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}#copy-status:empty{display:none}#copy-status{background:var(--tint);color:var(--accent);font-weight:600;padding:10px 14px;border-radius:10px;margin:0 0 16px}.refresh{font-size:13px}.refresh summary{color:var(--muted)}
.tl-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}.tl-kpi{background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:4px}.tl-kpi strong{font-size:20px;line-height:1.2}.tl-bar-ctrl{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:12px 0}.tl-wrap{overflow-x:auto;border:1px solid var(--line);border-radius:10px}.tl-table{width:100%;border-collapse:collapse;font-size:13px}.tl-table th,.tl-table td{padding:9px 11px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}.tl-table th{color:var(--muted);font-weight:600;background:var(--soft);white-space:nowrap}.tl-mini-bar{display:flex;flex-direction:column;gap:4px;min-width:110px}.tl-track{height:6px;border-radius:999px;background:var(--soft);overflow:hidden}.tl-fill{height:100%;background:var(--accent);border-radius:999px}
.score-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:10px 0 12px}.score-card{background:var(--bg);border:1px solid var(--line);border-radius:11px;padding:12px 14px;display:flex;flex-direction:column;gap:6px}.score-val{font-size:24px;font-weight:700;line-height:1.15}.score-val small{font-size:13px;font-weight:500;color:var(--muted)}
@media(max-width:960px){.hero-kpis,.km-sub-grid,.tl-kpis,.score-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.today-grid{grid-template-columns:1fr}}
@media(max-width:640px){.shell{padding:16px 14px 40px}.hero-kpis,.km-sub-grid,.sub-gap-grid,.tl-kpis,.score-grid{grid-template-columns:1fr}.focus{padding:18px}.chapter>summary,.review-group>summary{flex-wrap:wrap}.ch-summary-right{width:100%;justify-content:flex-start}}
@media(pointer:coarse){button,a.button,select,summary{min-height:42px}}
'''


JS = r'''
const pages=['today','review','knowledge','metaskills','progress'];
function navigate(name){if(!pages.includes(name))name='today';for(const page of pages){document.getElementById('page-'+page).hidden=page!==name;document.querySelector('[data-page="'+page+'"]').setAttribute('aria-pressed',String(page===name));}history.replaceState(null,'','#'+name);window.scrollTo(0,0);}
document.querySelectorAll('[data-page],[data-go]').forEach(button=>button.addEventListener('click',()=>navigate(button.dataset.page||button.dataset.go)));
window.addEventListener('hashchange',()=>navigate(location.hash.slice(1)));
navigate(location.hash.slice(1));
if(window.renderMathInElement)window.renderMathInElement(document.getElementById('page-knowledge'),{delimiters:[{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}],throwOnError:false,trust:false,strict:'ignore'});
document.querySelectorAll('[data-copy]').forEach(button=>button.addEventListener('click',async()=>{const status=document.getElementById('copy-status');try{await navigator.clipboard.writeText(button.dataset.copy);status.textContent='已复制：'+button.dataset.copy+'，请粘贴到教练对话中执行。';}catch(error){status.textContent='浏览器未允许复制。请选中按钮旁的指令，手动复制到教练对话。';}}));

// Review queue multi-filter & search
(function(){
  let limit=12,mode='all';
  const list=document.getElementById('review-list');
  const sel=document.getElementById('rev-subject');
  const search=document.getElementById('rev-search');
  const more=document.getElementById('more-reviews');
  const pill=document.getElementById('rev-count-pill');
  if(!list)return;
  function applyReview(){
    const sub=sel?sel.value:'';
    const kw=(search?search.value:'').trim().toLowerCase();
    let matched=0;
    list.querySelectorAll('.review-group').forEach(el=>{
      const okSub=!sub||el.dataset.subject===sub;
      const okMode=mode==='all'||(mode==='weak'&&el.dataset.hasWeak==='1')||(mode==='failed'&&el.dataset.hasFailed==='1')||(mode==='bad'&&el.dataset.hasBad==='1');
      const okKw=!kw||(el.dataset.search||'').includes(kw);
      const match=okSub&&okMode&&okKw;
      el.hidden=!match||matched>=limit;
      if(match)matched++;
    });
    const empty=list.querySelector('.filter-empty');
    if(empty)empty.hidden=matched>0;
    if(more)more.hidden=matched<=limit;
    if(pill)pill.textContent='命中 '+matched+' 组';
  }
  if(sel)sel.addEventListener('change',()=>{limit=12;applyReview();});
  if(search)search.addEventListener('input',()=>{limit=12;applyReview();});
  document.querySelectorAll('[data-rev-mode]').forEach(b=>b.addEventListener('click',()=>{
    mode=b.dataset.revMode;limit=12;
    document.querySelectorAll('[data-rev-mode]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    applyReview();
  }));
  if(more)more.addEventListener('click',()=>{limit+=12;applyReview();});
  applyReview();
})();

// Knowledge map subject + state + search + expand/collapse
(function(){
  let stMode='all',allOpen=false;
  const list=document.getElementById('knowledge-list');
  const sel=document.getElementById('km-subject');
  const search=document.getElementById('km-search');
  const toggleBtn=document.getElementById('km-toggle-open');
  if(!list)return;
  function matchStatus(st){
    if(stMode==='all')return true;
    if(stMode==='weak')return st==='不会'||st==='半会';
    return st===stMode;
  }
  function applyKm(){
    const sub=sel?sel.value:'';
    const kw=(search?search.value:'').trim().toLowerCase();
    document.querySelectorAll('[data-km-pick]').forEach(c=>c.classList.toggle('active',c.dataset.kmPick===sub));
    let anySub=0;
    list.querySelectorAll('.knowledge-subject').forEach(subEl=>{
      const subOk=!sub||subEl.dataset.subject===sub;
      let subVis=0;
      subEl.querySelectorAll('.km-chapter').forEach(chEl=>{
        let chVis=0;
        chEl.querySelectorAll('.km-topic').forEach(tpEl=>{
          const ok=subOk&&matchStatus(tpEl.dataset.status)&&(!kw||(tpEl.dataset.topicSearch||'').includes(kw));
          tpEl.hidden=!ok;
          if(ok)chVis++;
        });
        chEl.hidden=chVis===0;
        if(chVis>0&&(kw||stMode!=='all'))chEl.open=true;
        if(chVis>0)subVis++;
      });
      subEl.hidden=!subOk||(subVis===0&&(kw||stMode!=='all'));
      if(!subEl.hidden&&(sub||kw||stMode!=='all'))subEl.open=true;
      if(!subEl.hidden)anySub++;
    });
    const empty=list.querySelector('.filter-empty');
    if(empty)empty.hidden=anySub>0;
  }
  if(sel)sel.addEventListener('change',applyKm);
  if(search)search.addEventListener('input',applyKm);
  document.querySelectorAll('[data-km-state]').forEach(b=>b.addEventListener('click',()=>{
    stMode=b.dataset.kmState;
    document.querySelectorAll('[data-km-state]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));
    applyKm();
  }));
  document.querySelectorAll('[data-km-pick]').forEach(card=>card.addEventListener('click',()=>{
    if(!sel)return;
    sel.value=sel.value===card.dataset.kmPick?'':card.dataset.kmPick;
    applyKm();
  }));
  if(toggleBtn)toggleBtn.addEventListener('click',()=>{
    allOpen=!allOpen;
    list.querySelectorAll('details.knowledge-subject,details.km-chapter').forEach(d=>{if(!d.hidden)d.open=allOpen;});
    toggleBtn.textContent=allOpen?'全部收起':'全部展开';
  });
  applyKm();
})();

// Stale snapshot indicator
const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
const current=['year','month','day'].map(type=>parts.find(part=>part.type===type).value).join('-');
if(document.body.dataset.date!==current){const warning=document.getElementById('stale');warning.hidden=false;warning.textContent='这是 '+document.body.dataset.date+' 的快照。执行 /desk 重建后，再重新打开页面。';}

// 11408 web time ledger toggles
(function(){let rng='overall',gran='chapter';const sel=document.getElementById('wtl-sub');function syncWtl(){document.querySelectorAll('.wtl-panel').forEach(p=>{const active=p.dataset.wtlPanel===rng+'-'+gran;p.hidden=!active;if(!active)return;let vis=0;const sub=sel?sel.value:'';p.querySelectorAll('tbody tr').forEach(tr=>{const ok=!sub||tr.dataset.wtlSub===sub;tr.hidden=!ok;if(ok)vis++;});const em=p.querySelector('.wtl-empty');if(em)em.hidden=vis>0;});}document.querySelectorAll('[data-wtl-range]').forEach(b=>b.addEventListener('click',()=>{rng=b.dataset.wtlRange;document.querySelectorAll('[data-wtl-range]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));syncWtl();}));document.querySelectorAll('[data-wtl-gran]').forEach(b=>b.addEventListener('click',()=>{gran=b.dataset.wtlGran;document.querySelectorAll('[data-wtl-gran]').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));syncWtl();}));if(sel)sel.addEventListener('change',syncWtl);syncWtl();})();
'''


def render_workbench(payload, statistics_href):
    data = payload['workbench']
    due_total = sum(g['count'] for g in data.get('reviews') or [])
    _, km_marked, km_total = _knowledge_totals(data.get('knowledge'))
    ms_cnt = len((data.get('metaskills') or {}).get('clusters') or [])
    sections = [
        ('today', '今天', '', render_today(payload)),
        ('review', '复习', str(due_total) if due_total else '', render_reviews(data)),
        ('knowledge', '知识地图', f'{km_marked}/{km_total}' if km_total else '', render_knowledge(data)),
        ('metaskills', '元技能', str(ms_cnt) if ms_cnt else '', render_metaskills(data.get('metaskills'))),
        ('progress', '进展与复盘', '', render_progress(payload, statistics_href)),
    ]
    math_css, math_js = math_assets()
    nav = ''.join(
        f'<button type="button" data-page="{name}" aria-controls="page-{name}" aria-pressed="{str(name == "today").lower()}">'
        f'{label}{f"<span class=nav-cnt>{esc(cnt)}</span>" if cnt else ""}</button>'
        for name, label, cnt, _ in sections
    )
    panels = ''.join(
        f'<section id="page-{name}" aria-label="{label}" {"hidden" if name != "today" else ""}>{content}</section>'
        for name, label, _, content in sections
    )
    missing = '<p class="notice">还没有学习者档案。先执行 /load 建档，再安排今天。</p>' if not payload['archive']['exists'] else ''
    stage_txt = payload['overview'].get('stage') or '当前阶段未记录'
    return f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,"><title>考研 · 学习工作台</title><style>{math_css}\n{CSS}\n{METASKILL_CSS}</style></head>
<body data-date="{esc(payload['today'])}"><div class="shell">
<header class="top"><div><div class="brand-row"><div class="brand">考研 · 学习工作台</div><span class="stage-pill">{esc(payload['today'])}</span></div><div class="meta">{esc(stage_txt)}</div></div>
<div class="top-right"><a class="button" href="http://127.0.0.1:8790/index.html" target="_blank" rel="noopener">🎯 打开 11408 刷题站 ↗</a><details class="refresh"><summary>快照更新于 {esc(payload['generated_at'].replace('T',' '))}</summary><p>这是本地快照。学习记录更新后，由教练重新生成；浏览器刷新不会重新扫描学习库。</p>{command('/desk','复制刷新指令')}</details></div></header>
<nav class="nav" aria-label="工作台页面">{nav}</nav>
<div id="stale" class="notice" hidden></div><div id="copy-status" role="status" aria-live="polite"></div>{missing}<main>{panels}</main>
<footer><span>学习记录保存在 Obsidian；勾选任务请打开原计划。</span><span><a href="{esc(statistics_href)}">历史统计与成绩趋势 ↗</a> · {link(data['archive_link'],'学习者档案')}</span></footer>
</div><script>{math_js}</script><script>{JS}\n{METASKILL_JS}</script></body></html>'''

#!/usr/bin/env python3
"""写入学习日志，并按需回写学习者档案。"""
import argparse
import json
import re
from datetime import date
from pathlib import Path

from archive_ops import (
    extract_heading_block,
    format_number,
    load_archive_text,
    replace_heading_block,
    update_archive_date,
    upsert_subject_score_row,
)
from env_util import atomic_write, json_error, resolve_obsidian_root
from log_bullet import is_placeholder_bullet
from note_scan import (
    auto_fill_created_frontmatter,
    count_missing_created,
    render_today_notes_section,
    scan_notes_in_range,
)
from score_record_lib import build_summary_row_from_record, infer_paper_type
from today_wrong_ops import (
    render_review_effectiveness_section,
    render_today_wrong_section,
    scan_today_review_stats,
    scan_today_wrong_cards,
)
from wall_store_bridge import (
    render_today_web_practice_section,
    summarize_web_activity,
)


def parse_args():
    parser = argparse.ArgumentParser(description="记录今日学习进展")
    parser.add_argument("obsidian_root", nargs="?", default=None, help="Obsidian vault 根目录")
    parser.add_argument("--date", dest="log_date", help="日志日期 YYYY-MM-DD")
    parser.add_argument("--topic", required=True, help="今天学了什么的一句话概述")
    parser.add_argument("--hours", help="今日学习时长，如 3.5")
    parser.add_argument("--mode", default="综合学习", help="今日学习模式")
    parser.add_argument("--learned", action="append", default=[], help="今日掌握的知识点，可重复传入")
    parser.add_argument("--blocker", action="append", default=[], help="今日卡点，可重复传入")
    parser.add_argument("--mastered", action="append", default=[], help="已掌握知识点，格式：知识点|信心")
    parser.add_argument("--review", action="append", default=[], help="下次需要复习的内容，可重复传入")
    parser.add_argument(
        "--score",
        action="append",
        default=[],
        help="训练成绩，格式：科目|类型|来源|得分|满分|备注",
    )
    parser.add_argument(
        "--subject-score",
        action="append",
        default=[],
        help="单科模拟成绩；数学一格式：数学一|卷子|成绩|主要问题|备注；408 格式：408|卷子|DS|CO|OS|CN|总分|主要问题|备注",
    )
    parser.add_argument("--coach-note", default="", help="教练评语")
    parser.add_argument("--weakness", action="append", default=[], help="回写短板雷达，格式：短板|科目|严重度|证据|当前状态|下一步")
    parser.add_argument("--error-pattern", action="append", default=[], help="回写高频错误模式，格式：错误模式|科目|出现频率|最近一次出现|备注")
    parser.add_argument("--archive-next-step", action="append", default=[], help="回写档案的下一步建议，可重复传入")
    return parser.parse_args()


def parse_date(value):
    return date.fromisoformat(value) if value else date.today()


def parse_row(value, expected_parts, label):
    parts = [part.strip() for part in value.split("|")]
    if len(parts) != expected_parts or any(part == "" for part in parts):
        json_error(f"{label} 参数格式错误，应为 {'|'.join(['字段'] * expected_parts)}")
    return parts


def parse_mastered(value):
    parts = [part.strip() for part in value.split("|", 1)]
    if len(parts) == 1:
        return parts[0], "中"
    if not parts[0] or not parts[1]:
        json_error("mastered 参数格式错误，应为 知识点|信心")
    return parts[0], parts[1]


def parse_score(value):
    parts = [part.strip() for part in value.split("|")]
    if len(parts) != 6 or any(part == "" for part in parts[:5]):
        json_error("score 参数格式错误，应为 科目|类型|来源|得分|满分|备注")

    try:
        score = float(parts[3])
        total = float(parts[4])
    except ValueError:
        json_error("score 参数中的得分和满分必须是数字")

    if total <= 0:
        json_error("score 参数中的满分必须大于 0")
    if score < 0:
        json_error("score 参数中的得分不能小于 0")

    return {
        "subject": parts[0],
        "kind": parts[1],
        "source": parts[2],
        "score": score,
        "total": total,
        "note": parts[5],
    }


def bullet_list(items, fallback):
    """渲染 bullet 列表。无数据时输出非列表项的提示文案（前缀 `_`，斜体），
    避免下游 extract_log_bullets 把占位符误抓回来。"""
    if not items:
        return f"_（{fallback}）_"
    return "\n".join(f"- {item}" for item in items)


def render_mastered(items):
    if not items:
        return "_（暂无明确记录）_"
    lines = []
    for item in items:
        topic, confidence = parse_mastered(item)
        lines.append(f"- {topic} - 信心：{confidence}")
    return "\n".join(lines)


def render_scores(items):
    if not items:
        return "_（今天没有单独记录训练成绩。）_"

    rows = [
        "| 科目 | 类型 | 来源 | 得分 | 满分 | 完成率 | 备注 |",
        "|------|------|------|------|------|--------|------|",
    ]
    for raw_item in items:
        item = parse_score(raw_item)
        rate = item["score"] / item["total"] * 100
        rows.append(
            "| {subject} | {kind} | {source} | {score} | {total} | {rate:.1f}% | {note} |".format(
                subject=item["subject"],
                kind=item["kind"],
                source=item["source"],
                score=format_number(item["score"]),
                total=format_number(item["total"]),
                rate=rate,
                note=item["note"] or "-",
            )
        )
    return "\n".join(rows)


def render_log_content(
    log_day,
    args,
    today_wrong_section="",
    review_effectiveness_section="",
    today_notes_section="",
    web_practice_section="",
):
    coach_note = args.coach_note or "今天有沉淀，明天继续围绕最卡的那 1 个点做收口。"
    hours = args.hours or "未记录"
    sections = [
        f"# Session: {log_day.isoformat()}",
        "",
        "## 今日概览",
        f"- **主题**: {args.topic}",
        f"- **时长**: {hours}",
        f"- **模式**: {args.mode}",
        "",
        "## 学到了什么",
        bullet_list(args.learned, "今天的收获还比较散，建议明天补成更具体的知识点。"),
        "",
        "## 卡壳与挣扎",
        bullet_list(args.blocker, "今天没有显式记录卡点。"),
        "",
        "## 今日已掌握（含信心等级）",
        render_mastered(args.mastered),
        "",
    ]
    if today_notes_section:
        sections.append(today_notes_section)
        sections.append("")
    sections.extend([
        "## 训练成绩记录",
        render_scores(args.score),
        "",
    ])
    if web_practice_section:
        sections.append(web_practice_section)
        sections.append("")
    if review_effectiveness_section:
        sections.append(review_effectiveness_section)
        sections.append("")
    if today_wrong_section:
        sections.append(today_wrong_section)
        sections.append("")
    sections.extend([
        "## 下次需要复习",
        bullet_list(args.review, "暂未指定复习点，建议先回看今天最容易再次出错的内容。"),
        "",
        "## 教练评语",
        f"- {coach_note}",
        "",
    ])
    return "\n".join(sections)
def parse_table_rows(section_body, column_count):
    rows = []
    for line in section_body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.split("|")[1:-1]]
        if len(cells) != column_count:
            continue
        if set("".join(cells)) <= {"-", " "}:
            continue
        if any(cell in {"短板", "错误模式"} for cell in cells[:1]):
            continue
        rows.append(cells)
    return rows


def serialize_table(header, separator, rows, blank_columns):
    if not rows:
        rows = [[""] * blank_columns]
    return "\n".join([header, separator] + [f"| {' | '.join(row)} |" for row in rows])


def upsert_rows(existing_rows, new_rows, key_indexes):
    rows = [row for row in existing_rows if any(cell for cell in row)]
    for new_row in new_rows:
        replaced = False
        for index, row in enumerate(rows):
            if all(row[key] == new_row[key] for key in key_indexes):
                rows[index] = new_row
                replaced = True
                break
        if not replaced:
            rows.append(new_row)
    return rows


def update_archive(text, log_day, weaknesses, error_patterns, next_steps):
    updated_sections = []
    updated = update_archive_date(text, log_day.isoformat())

    if weaknesses:
        rows = [parse_row(item, 6, "weakness") for item in weaknesses]
        existing = parse_table_rows(extract_heading_block(updated, "短板雷达", level=2), 6)
        merged = upsert_rows(existing, rows, key_indexes=(0, 1))
        updated = replace_heading_block(
            updated,
            "短板雷达",
            serialize_table(
                "| 短板 | 科目 | 严重度 | 证据 | 当前状态 | 下一步 |",
                "|------|------|--------|------|----------|--------|",
                merged,
                6,
            ),
        )
        updated_sections.append("短板雷达")

    if error_patterns:
        rows = [parse_row(item, 5, "error-pattern") for item in error_patterns]
        existing = parse_table_rows(extract_heading_block(updated, "高频错误模式统计", level=2), 5)
        merged = upsert_rows(existing, rows, key_indexes=(0, 1))
        updated = replace_heading_block(
            updated,
            "高频错误模式统计",
            serialize_table(
                "| 错误模式 | 科目 | 出现频率 | 最近一次出现 | 备注 |",
                "|----------|------|----------|--------------|------|",
                merged,
                5,
            ),
        )
        updated_sections.append("高频错误模式统计")

    if next_steps:
        numbered = "\n".join(f"{index}. {item}" for index, item in enumerate(next_steps, start=1))
        updated = replace_heading_block(updated, "下一步建议", numbered, level=2)
        updated_sections.append("下一步建议")

    return updated, updated_sections


def parse_subject_score(value):
    parts = [part.strip() for part in value.split("|")]
    if not parts or not parts[0]:
        json_error("subject-score 参数格式错误")

    subject = parts[0]
    if subject in {"数学", "数学一"}:
        if len(parts) != 5 or any(part == "" for part in parts[:4]):
            json_error("数学一 subject-score 参数格式错误，应为 数学一|卷子|成绩|主要问题|备注")
        try:
            score = float(parts[2])
        except ValueError:
            json_error("数学一 subject-score 中的成绩必须是数字")
        if score < 0:
            json_error("数学一 subject-score 中的成绩不能小于 0")
        return {
            "subject": "数学一",
            "paper": parts[1],
            "score": score,
            "issues": parts[3],
            "note": parts[4],
        }

    if subject == "408":
        if len(parts) != 9 or any(part == "" for part in parts[:8]):
            json_error("408 subject-score 参数格式错误，应为 408|卷子|DS|CO|OS|CN|总分|主要问题|备注")
        try:
            ds, co, os_value, cn, total = (float(parts[index]) for index in range(2, 7))
        except ValueError:
            json_error("408 subject-score 中的 DS/CO/OS/CN/总分必须是数字")
        if min(ds, co, os_value, cn, total) < 0:
            json_error("408 subject-score 中的数值不能小于 0")
        return {
            "subject": "408",
            "paper": parts[1],
            "ds": ds,
            "co": co,
            "os": os_value,
            "cn": cn,
            "total": total,
            "issues": parts[7],
            "note": parts[8],
        }

    json_error(f"不支持的 subject-score 科目: {subject}")


def _extract_log_bullets(text, heading):
    """从已有日志中提取某区块的 bullet 列表项；自动过滤兜底占位符。"""
    pattern = rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, text, re.M | re.S)
    if not match:
        return []
    items = []
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if stripped.startswith("- "):
            value = stripped[2:].strip()
            if value and not is_placeholder_bullet(value):
                items.append(value)
    return items


def _extract_log_mastered(text):
    """从已有日志中提取"今日已掌握"条目，返回 '知识点|信心' 格式列表。"""
    pattern = r"^## 今日已掌握（含信心等级）\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, text, re.M | re.S)
    if not match:
        return []
    items = []
    for line in match.group(1).splitlines():
        stripped = line.strip()
        m = re.match(r"^- (.+?) - 信心：(.+)$", stripped)
        if m:
            items.append(f"{m.group(1)}|{m.group(2)}")
    return items


def _extract_log_scores(text):
    """从已有日志中提取训练成绩表行，返回 '科目|类型|来源|得分|满分|备注' 格式列表。"""
    pattern = r"^## 训练成绩记录\n(.*?)(?=^## |\Z)"
    match = re.search(pattern, text, re.M | re.S)
    if not match:
        return []
    items = []
    for line in match.group(1).splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.split("|")[1:-1]]
        if len(cells) != 7 or cells[0] in {"科目"} or set(cells[0]) == {"-"}:
            continue
        items.append(f"{cells[0]}|{cells[1]}|{cells[2]}|{cells[3]}|{cells[4]}|{cells[6]}")
    return items


def _merge_unique(existing, new):
    """合并两个列表，保持顺序，去除精确重复。"""
    seen = set(existing)
    merged = list(existing)
    for item in new:
        if item not in seen:
            seen.add(item)
            merged.append(item)
    return merged


def merge_with_existing(existing_text, args):
    """从已有日志中提取内容，与新输入合并，返回合并后的 args 副本。"""
    import copy
    merged = copy.copy(args)

    old_learned = _extract_log_bullets(existing_text, "学到了什么")
    merged.learned = _merge_unique(old_learned, args.learned)

    old_blockers = _extract_log_bullets(existing_text, "卡壳与挣扎")
    merged.blocker = _merge_unique(old_blockers, args.blocker)

    old_mastered = _extract_log_mastered(existing_text)
    merged.mastered = _merge_unique(old_mastered, args.mastered)

    old_scores = _extract_log_scores(existing_text)
    merged.score = _merge_unique(old_scores, args.score)

    old_review = _extract_log_bullets(existing_text, "下次需要复习")
    merged.review = _merge_unique(old_review, args.review)

    return merged


def main():
    args = parse_args()
    obsidian_root = resolve_obsidian_root(args.obsidian_root)
    log_day = parse_date(args.log_date)
    parsed_subject_scores = [parse_subject_score(item) for item in args.subject_score]

    from log_layout import find_existing_log_path, log_path_for, LOG_ROOT_NAME
    output_path = log_path_for(Path(obsidian_root), log_day)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 兼容期：如果老平铺路径有当天日志，把内容拉过来并删掉老文件，
    # 这样新结构里就只有这一份，下次重跑 /progress 也走新路径的 merge 逻辑。
    legacy_path = Path(obsidian_root) / LOG_ROOT_NAME / f"{log_day.isoformat()}.md"
    if legacy_path.exists() and not output_path.exists() and legacy_path != output_path:
        try:
            legacy_path.rename(output_path)
        except OSError:
            # rename 失败（跨设备/权限），退化为读+写+删
            try:
                output_path.write_text(legacy_path.read_text(encoding="utf-8"), encoding="utf-8")
                legacy_path.unlink()
            except OSError:
                pass

    merged_args = args
    merged = False
    if output_path.exists():
        try:
            existing_text = output_path.read_text(encoding="utf-8")
            merged_args = merge_with_existing(existing_text, args)
            merged = True
        except (OSError, UnicodeDecodeError) as exc:
            json_error(f"已有日志读取失败，已停止写入以避免覆盖: {output_path} ({exc})")

    today_wrong_cards = scan_today_wrong_cards(Path(obsidian_root), log_day)
    today_wrong_section = render_today_wrong_section(today_wrong_cards)
    review_stats = scan_today_review_stats(Path(obsidian_root), log_day)
    review_effectiveness_section = render_review_effectiveness_section(review_stats)

    notes_fill = auto_fill_created_frontmatter(Path(obsidian_root))
    today_notes = scan_notes_in_range(Path(obsidian_root), log_day, log_day)
    notes_missing = count_missing_created(Path(obsidian_root))
    today_notes_section = render_today_notes_section(today_notes, notes_missing)

    web_summary = summarize_web_activity(Path(obsidian_root), log_day, log_day, today=log_day)
    web_practice_section = render_today_web_practice_section(web_summary)

    atomic_write(
        output_path,
        render_log_content(
            log_day,
            merged_args,
            today_wrong_section,
            review_effectiveness_section,
            today_notes_section,
            web_practice_section,
        ),
    )

    updated_sections = []
    if args.weakness or args.error_pattern or args.archive_next_step or parsed_subject_scores:
        archive_path, archive_text = load_archive_text(obsidian_root)
        updated_archive, updated_sections = update_archive(
            archive_text,
            log_day,
            args.weakness,
            args.error_pattern,
            args.archive_next_step,
        )
        for item in parsed_subject_scores:
            total_score = item["score"] if item["subject"] == "数学一" else item["total"]
            row = build_summary_row_from_record({
                "subject": item["subject"],
                "exam_date": log_day.isoformat(),
                "paper_type": infer_paper_type(item["paper"]),
                "paper": item["paper"],
                "total_score": total_score,
                "issues": item["issues"],
                "note": item["note"] or "-",
                "score_choice_ds": item.get("ds"),
                "score_choice_co": item.get("co"),
                "score_choice_os": item.get("os"),
                "score_choice_cn": item.get("cn"),
            })
            updated_archive = upsert_subject_score_row(updated_archive, item["subject"], row)
            section_name = f"{item['subject']}模拟成绩追踪"
            if section_name not in updated_sections:
                updated_sections.append(section_name)
        atomic_write(archive_path, updated_archive)

    out_payload = {
        "path": str(output_path),
        "date": log_day.isoformat(),
        "merged": merged,
        "archive_updated": bool(updated_sections),
        "updated_sections": updated_sections,
        "score_count": len(merged_args.score),
        "subject_score_count": len(parsed_subject_scores),
        "today_wrong_count": len(today_wrong_cards),
        "today_wrong_new": sum(1 for card in today_wrong_cards if card.is_new),
        "review_effectiveness": {
            "reviewed_today": review_stats.reviewed_today,
            "mastered_today": review_stats.mastered_today,
            "partial_today": review_stats.partial_today,
            "failed_today": review_stats.failed_today,
            "new_today": review_stats.new_today,
            "due_remaining": review_stats.due_remaining,
            "mastery_rate": review_stats.mastery_rate,
            "coverage_rate": review_stats.coverage_rate,
        },
        "notes_today": {
            "count": len(today_notes),
            "frontmatter_filled": notes_fill["filled"],
            "missing_created": notes_missing,
            "entries": [
                {
                    "subject": n.subject,
                    "subgroup": n.subgroup,
                    "chapter_num": n.chapter_num,
                    "chapter_raw": n.chapter_raw,
                    "title": n.title,
                    "path": n.path_rel,
                }
                for n in today_notes
            ],
        },
    }
    if web_summary.get("available"):
        out_payload["web_practice"] = {
            "attempts": web_summary["period_totals"]["attempts"],
            "ok": web_summary["period_totals"]["ok"],
            "half": web_summary["period_totals"]["half"],
            "bad": web_summary["period_totals"]["bad"],
            "duration_sec": web_summary["period_totals"]["duration_sec"],
            "by_subject": web_summary["period_totals"]["by_subject"],
            "overall_due": web_summary["overall"]["due"],
            "pending_wrong_queue": web_summary["pending_wrong_queue"]["count"],
        }
    print(json.dumps(out_payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

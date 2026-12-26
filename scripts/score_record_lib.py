"""成绩记录共享工具：卷子级成绩记录的落盘、读取和字段校验。"""
from __future__ import annotations

import math
import re
from datetime import date
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

from archive_ops import format_number
from env_util import atomic_write, json_error
from frontmatter import Frontmatter, parse_frontmatter, serialize_frontmatter
from paper_wrong_questions import objective_max_score, parse_wrong_questions, render_wrong_questions

SUBJECT_ALIASES = {
    "数学": "数学一",
    "数学一": "数学一",
    "408": "408",
    "英语": "英语一",
    "英语一": "英语一",
    "政治": "政治",
}

SUBJECT_TOTALS = {
    "数学一": 150.0,
    "408": 150.0,
    "英语一": 100.0,
    "政治": 100.0,
}

SUBJECT_SCORE_FIELDS = {
    "数学一": ("score_objective", "score_big"),
    "408": (
        "score_choice_ds",
        "score_choice_co",
        "score_choice_os",
        "score_choice_cn",
        "score_big_ds",
        "score_big_co",
        "score_big_os",
        "score_big_cn",
    ),
    "英语一": (
        "score_cloze",
        "score_reading",
        "score_new_type",
        "score_translation",
        "score_short_essay",
        "score_long_essay",
    ),
    # 政治单卷只记录总分 + 主要问题 + 备注,不做 breakdown。
    "政治": (),
}

RECORD_KEY_ORDER = [
    "subject",
    "paper",
    "paper_type",
    "section",
    "exam_date",
    "total_score",
    "issues",
    "note",
    "score_objective",
    "score_big",
    "loss_objective",
    "loss_big",
    "score_choice_ds",
    "score_choice_co",
    "score_choice_os",
    "score_choice_cn",
    "score_big_ds",
    "score_big_co",
    "score_big_os",
    "score_big_cn",
    "loss_choice_ds",
    "loss_choice_co",
    "loss_choice_os",
    "loss_choice_cn",
    "loss_big_ds",
    "loss_big_co",
    "loss_big_os",
    "loss_big_cn",
    "score_cloze",
    "score_reading",
    "score_new_type",
    "score_translation",
    "score_short_essay",
    "score_long_essay",
    "site_score_id",
]

INVALID_PATH_CHARS_RE = re.compile(r'[\\/:*?"<>|]+')
WHITESPACE_RE = re.compile(r"\s+")

# 总分与细分之和允许的最大偏差。英语一阅读 2 分一题但部分模拟卷会出现
# 0.5 粒度的部分给分,且浮点累加也会有微误差,所以容忍到 0.6 分。
SCORE_TOTAL_TOLERANCE = 0.6


def normalize_subject(subject: str) -> str:
    normalized = SUBJECT_ALIASES.get(subject)
    if not normalized:
        legal = sorted(set(SUBJECT_ALIASES))
        json_error(f"不支持的科目: {subject},合法值: {legal}")
    return normalized


def parse_non_negative_number(value: Optional[str], label: str) -> Optional[float]:
    if value in {None, ""}:
        return None
    try:
        number = float(value)
    except ValueError:
        json_error(f"{label} 必须是数字")
    if number < 0:
        json_error(f"{label} 不能小于 0")
    return number


def infer_paper_type(paper: str) -> str:
    if "真题" in paper:
        return "真题"
    return "模拟"


def sanitize_filename_segment(text: str) -> str:
    value = INVALID_PATH_CHARS_RE.sub("-", text.strip())
    value = WHITESPACE_RE.sub("-", value)
    value = re.sub(r"-{2,}", "-", value).strip("-.")
    return value or "未命名"


def format_optional_number(value: Optional[float]) -> str:
    if value is None:
        return ""
    return format_number(value)


def build_record_path(obsidian_root: Path, subject: str, exam_day: str, paper_type: str, paper: str,
                      section: str = "整卷") -> Path:
    prefix = f"{exam_day}-选填" if section == "选填" else exam_day
    filename = f"{prefix}-{sanitize_filename_segment(paper_type)}-{sanitize_filename_segment(paper)}.md"
    return Path(obsidian_root) / "成绩记录" / subject / filename


def validate_score_breakdown(subject: str, total_score: float, fields: Mapping[str, Optional[float]]) -> None:
    score_fields = SUBJECT_SCORE_FIELDS.get(subject, ())
    provided = [fields.get(field) for field in score_fields]
    if not provided or any(value is None for value in provided):
        return

    breakdown_total = sum(value for value in provided if value is not None)
    if abs(breakdown_total - total_score) > SCORE_TOTAL_TOLERANCE:
        json_error(f"{subject} 细分得分之和 {format_number(breakdown_total)} 与总分 {format_number(total_score)} 不一致")


def build_record_body(subject: str, data: Mapping[str, str]) -> str:
    objective_only = data.get('section') == '选填'
    score_label = '选填得分' if objective_only else '总分'
    lines = [
        f"# 成绩记录：{subject} / {data['paper']}",
        "",
        "## 摘要",
        f"- **卷型**：{data['paper_type']}",
        f"- **日期**：{data['exam_date']}",
        f"- **{score_label}**：{data['total_score']}",
        f"- **主要问题**：{data['issues']}",
        f"- **备注**：{data['note'] or '-'}",
    ]
    if objective_only:
        lines.extend([f"- **范围**：选填", f"- **满分**：{data['max_score']}"])
        if data.get('loss_objective'):
            lines.append(f"- 选填失分：{data['loss_objective']}")
        return '\n'.join(lines) + '\n'

    detail_lines: List[str] = []
    if subject == "数学一":
        if data.get("score_objective") or data.get("score_big"):
            detail_lines.extend([
                "",
                "## 细分得分",
                f"- 选填：{data.get('score_objective') or '-'}",
                f"- 大题：{data.get('score_big') or '-'}",
            ])
        if data.get("loss_objective") or data.get("loss_big"):
            detail_lines.extend([
                "",
                "## 失分记录",
                f"- 选填失分：{data.get('loss_objective') or '-'}",
                f"- 大题失分：{data.get('loss_big') or '-'}",
            ])
    elif subject == "408":
        if any(data.get(field) for field in SUBJECT_SCORE_FIELDS["408"]):
            detail_lines.extend([
                "",
                "## 实际得分",
                f"- 选择题：DS {data.get('score_choice_ds') or '-'} / CO {data.get('score_choice_co') or '-'} / OS {data.get('score_choice_os') or '-'} / CN {data.get('score_choice_cn') or '-'}",
                f"- 大题：DS {data.get('score_big_ds') or '-'} / CO {data.get('score_big_co') or '-'} / OS {data.get('score_big_os') or '-'} / CN {data.get('score_big_cn') or '-'}",
            ])
        if any(data.get(field) for field in ("loss_choice_ds", "loss_choice_co", "loss_choice_os", "loss_choice_cn", "loss_big_ds", "loss_big_co", "loss_big_os", "loss_big_cn")):
            detail_lines.extend([
                "",
                "## 失分/错题数",
                f"- 选择题：DS {data.get('loss_choice_ds') or '-'} / CO {data.get('loss_choice_co') or '-'} / OS {data.get('loss_choice_os') or '-'} / CN {data.get('loss_choice_cn') or '-'}",
                f"- 大题：DS {data.get('loss_big_ds') or '-'} / CO {data.get('loss_big_co') or '-'} / OS {data.get('loss_big_os') or '-'} / CN {data.get('loss_big_cn') or '-'}",
            ])
    elif subject == "英语一":
        if any(data.get(field) for field in SUBJECT_SCORE_FIELDS["英语一"]):
            detail_lines.extend([
                "",
                "## 细分得分",
                f"- 完形：{data.get('score_cloze') or '-'}",
                f"- 阅读：{data.get('score_reading') or '-'}",
                f"- 新题型：{data.get('score_new_type') or '-'}",
                f"- 翻译：{data.get('score_translation') or '-'}",
                f"- 小作文：{data.get('score_short_essay') or '-'}",
                f"- 大作文：{data.get('score_long_essay') or '-'}",
            ])
    lines.extend(detail_lines)
    lines.append("")
    return "\n".join(lines)


def render_section_details_markdown(
    section_details: Optional[Sequence[Mapping[str, object]]],
    sub_section_details: Optional[Sequence[Mapping[str, object]]] = None,
) -> str:
    if not section_details:
        return ""
    lines = [
        "## 板块正确数与得分明细",
        "| 板块 | 正确数 / 总题数 | 得分 / 满分 | 得分率 |",
        "|---|---:|---:|---:|",
    ]
    tot_cor = 0
    tot_cnt = 0
    tot_sc = 0.0
    tot_mx = 0.0
    for s in section_details:
        name = str(s.get("name") or "板块")
        cor = int(s.get("correct") or 0)
        cnt = int(s.get("total") or 0)
        sc = float(s.get("score") or 0)
        mx = float(s.get("maxScore") if s.get("maxScore") is not None else (s.get("max_score") or 0))
        tot_cor += cor
        tot_cnt += cnt
        tot_sc += sc
        tot_mx += mx
        rate = f"{(sc / mx * 100):.1f}%" if mx > 0 else "—"
        lines.append(f"| {name} | {cor} / {cnt} | {format_number(sc)} / {format_number(mx)} | {rate} |")
    if tot_mx > 0:
        lines.append(
            f"| **合计** | **{tot_cor} / {tot_cnt}** | **{format_number(tot_sc)} / {format_number(tot_mx)}** | **{(tot_sc / tot_mx * 100):.1f}%** |"
        )
    if sub_section_details:
        sub_parts = []
        for s in sub_section_details:
            name = str(s.get("name") or "")
            cor = int(s.get("correct") or 0)
            cnt = int(s.get("total") or 0)
            sc = float(s.get("score") or 0)
            mx = float(s.get("maxScore") if s.get("maxScore") is not None else (s.get("max_score") or 0))
            if name:
                sub_parts.append(f"{name} {cor}/{cnt}题 · {format_number(sc)}/{format_number(mx)}分")
        if sub_parts:
            lines.extend(["", f"- **学科拆分**：{' ； '.join(sub_parts)}"])
    lines.append("")
    return "\n".join(lines) + "\n"


def write_score_record(
    obsidian_root: Path,
    subject: str,
    paper: str,
    paper_type: str,
    exam_day: str,
    total_score: float,
    issues: str,
    note: str,
    extra_fields: Mapping[str, Optional[float]],
    wrong_questions: Optional[Sequence[Mapping[str, object]]] = None,
    wrong_questions_mode: Optional[str] = None,
    section: str = "整卷",
    section_details: Optional[Sequence[Mapping[str, object]]] = None,
    sub_section_details: Optional[Sequence[Mapping[str, object]]] = None,
    site_score_id: Optional[str] = None,
) -> Path:
    if section not in {'整卷', '选填'} or (section == '选填' and subject != '数学一'):
        raise ValueError('选填模式目前只支持数学一；section 须为整卷 / 选填')
    if section == '选填':
        maximum = objective_max_score(paper, paper_type)
        if not math.isfinite(total_score) or not 0 <= total_score <= maximum:
            raise ValueError(f'选填得分必须在 0–{maximum} 之间')
        extra_fields = {'score_objective': total_score, 'loss_objective': extra_fields.get('loss_objective')}
    record_path = build_record_path(obsidian_root, subject, exam_day, paper_type, paper, section)
    if record_path.exists():
        previous = record_path.read_text(encoding="utf-8")
        if wrong_questions is None:
            wrong_questions = parse_wrong_questions(previous)
        if wrong_questions_mode is None:
            old_frontmatter, _, _ = parse_frontmatter(previous)
            wrong_questions_mode = str(old_frontmatter.get('wrong_questions_mode') or '')
    record_path.parent.mkdir(parents=True, exist_ok=True)

    fm: Frontmatter = {
        "subject": subject,
        "paper": paper,
        "paper_type": paper_type,
        "section": section,
        "exam_date": exam_day,
        "total_score": format_number(total_score),
        "issues": issues,
        "note": note or "",
    }
    if section == '选填':
        fm['max_score'] = str(objective_max_score(paper, paper_type))
    for field, value in extra_fields.items():
        if value is None:
            continue
        fm[field] = format_number(value)
    if wrong_questions_mode:
        fm['wrong_questions_mode'] = wrong_questions_mode
    if site_score_id:
        fm['site_score_id'] = str(site_score_id).strip()

    body = "\n" + build_record_body(subject, {key: str(value) for key, value in fm.items()}) + "\n"
    if section_details:
        body += render_section_details_markdown(section_details, sub_section_details)
    if wrong_questions:
        body += render_wrong_questions(list(wrong_questions))
    atomic_write(record_path, serialize_frontmatter(fm, RECORD_KEY_ORDER, body))
    return record_path


def parse_record_numeric(value: object) -> Optional[float]:
    if value in {None, ""}:
        return None
    try:
        return float(str(value))
    except ValueError:
        return None


def parse_score_record(path: Path) -> Optional[Dict[str, object]]:
    text = path.read_text(encoding="utf-8")
    fm, body, key_order = parse_frontmatter(text)
    raw_subject = str(fm.get("subject", "")).strip()
    subject = SUBJECT_ALIASES.get(raw_subject, "")
    if not subject:
        return None
    record = {
        "path": str(path),
        "subject": subject,
        "paper": str(fm.get("paper", "")).strip(),
        "paper_type": str(fm.get("paper_type", "")).strip() or infer_paper_type(str(fm.get("paper", ""))),
        "section": str(fm.get('section') or '整卷').strip(),
        "max_score": parse_record_numeric(fm.get('max_score')),
        "exam_date": str(fm.get("exam_date", "")).strip(),
        "total_score": parse_record_numeric(fm.get("total_score")),
        "issues": str(fm.get("issues", "")).strip(),
        "note": str(fm.get("note", "")).strip(),
        "site_score_id": str(fm.get("site_score_id", "")).strip(),
        "frontmatter": fm,
        "body": body,
        "key_order": key_order,
        "wrong_questions": parse_wrong_questions(body),
        "wrong_questions_mode": str(fm.get('wrong_questions_mode') or ''),
    }
    for field in RECORD_KEY_ORDER:
        if field.startswith("score_") or field.startswith("loss_"):
            record[field] = parse_record_numeric(fm.get(field))
    return record


def collect_score_records(obsidian_root: Path, subjects: Optional[Sequence[str]] = None,
                          section: Optional[str] = "整卷") -> List[Dict[str, object]]:
    """默认只读整卷，避免专项污染总分趋势；section=None 显式读取所有范围。"""
    root = Path(obsidian_root) / "成绩记录"
    if not root.exists():
        return []

    subject_set = set(subjects) if subjects else None
    records: List[Dict[str, object]] = []
    for record_path in sorted(root.rglob("*.md")):
        try:
            record = parse_score_record(record_path)
        except (OSError, UnicodeDecodeError):
            continue
        if not record:
            continue
        if subject_set and record["subject"] not in subject_set:
            continue
        if section is not None and record['section'] != section:
            continue
        records.append(record)

    records.sort(key=lambda item: (item.get("exam_date", ""), item.get("paper_type", ""), item.get("paper", "")))
    return records


def build_summary_row_from_record(record: Mapping[str, object]) -> Dict[str, str]:
    subject = str(record.get("subject", "")).strip()
    base = {
        "date": str(record["exam_date"]),
        "paper_type": str(record["paper_type"]),
        "paper": str(record["paper"]),
        "total": format_number(float(record["total_score"])),
        "issues": str(record["issues"]),
        "note": str(record["note"] or "-"),
    }
    if subject != "408":
        return base

    module_totals = {}
    for label, choice_field, big_field in (
        ("ds", "score_choice_ds", "score_big_ds"),
        ("co", "score_choice_co", "score_big_co"),
        ("os", "score_choice_os", "score_big_os"),
        ("cn", "score_choice_cn", "score_big_cn"),
    ):
        choice = record.get(choice_field)
        big = record.get(big_field)
        total = 0.0
        has_value = False
        if isinstance(choice, (int, float)):
            total += float(choice)
            has_value = True
        if isinstance(big, (int, float)):
            total += float(big)
            has_value = True
        module_totals[label] = format_number(total) if has_value else ""
    return {
        **base,
        "ds": module_totals["ds"],
        "co": module_totals["co"],
        "os": module_totals["os"],
        "cn": module_totals["cn"],
    }


def top_weakness_from_408_record(record: Mapping[str, object]) -> str:
    score_pairs = {
        "DS": sum(value for value in (record.get("score_choice_ds"), record.get("score_big_ds")) if isinstance(value, float)),
        "CO": sum(value for value in (record.get("score_choice_co"), record.get("score_big_co")) if isinstance(value, float)),
        "OS": sum(value for value in (record.get("score_choice_os"), record.get("score_big_os")) if isinstance(value, float)),
        "CN": sum(value for value in (record.get("score_choice_cn"), record.get("score_big_cn")) if isinstance(value, float)),
    }
    available_scores = {key: value for key, value in score_pairs.items() if value > 0}
    if available_scores:
        weakest = min(available_scores.items(), key=lambda item: item[1])[0]
        return weakest

    loss_pairs = {
        "DS": sum(value for value in (record.get("loss_choice_ds"), record.get("loss_big_ds")) if isinstance(value, float)),
        "CO": sum(value for value in (record.get("loss_choice_co"), record.get("loss_big_co")) if isinstance(value, float)),
        "OS": sum(value for value in (record.get("loss_choice_os"), record.get("loss_big_os")) if isinstance(value, float)),
        "CN": sum(value for value in (record.get("loss_choice_cn"), record.get("loss_big_cn")) if isinstance(value, float)),
    }
    available_losses = {key: value for key, value in loss_pairs.items() if value > 0}
    if available_losses:
        weakest = max(available_losses.items(), key=lambda item: item[1])[0]
        return weakest

    return ""

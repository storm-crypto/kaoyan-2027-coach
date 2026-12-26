#!/usr/bin/env python3
"""将 11408 刷题网站登记的套卷成绩自动幂等导入 Obsidian 成绩记录/ 与 我的学习者档案.md。

数据源：
  - 学习数据/wall_store/kaoyan_exam_scores_v1.json（五大考卷统一成绩登记册）
  - 学习数据/paper_attempts/*.json（单次交卷快照，按 id 去重）

用法：
  python3 scripts/sync_site_scores.py [OBSIDIAN_ROOT] [--apply] [--id <score_id>] [--rebuild-desk]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from archive_ops import (
    format_number,
    load_archive_text,
    update_archive_date,
    upsert_math_objective_score_row,
    upsert_subject_score_row,
)
from env_util import atomic_write, json_error, resolve_obsidian_root
from paper_card_links import associate_cards
from paper_wrong_questions import objective_max_score
from score_record_lib import (
    SUBJECT_ALIASES,
    build_summary_row_from_record,
    collect_score_records,
    validate_score_breakdown,
    write_score_record,
)
from wall_store_bridge import load_paper_attempts


def _sec_map(sections: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for s in sections or []:
        if isinstance(s, dict):
            k = str(s.get("key") or s.get("name") or "").strip()
            if k:
                out[k] = s
    return out


def map_web_score_to_obsidian(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """将一条网站套卷成绩映射为 Obsidian record_paper_score / write_score_record 参数。"""
    raw_sub = str(item.get("subject") or "").strip()
    subject = SUBJECT_ALIASES.get(raw_sub, "")
    if not subject:
        return None

    paper = str(item.get("paper") or item.get("paperTitle") or "").strip()
    if not paper:
        return None
    paper_type = str(item.get("paper_type") or item.get("paperType") or "").strip()
    if paper_type not in {"真题", "模拟"}:
        paper_type = "真题" if "真题" in paper else "模拟"
    exam_day = str(item.get("date") or date.today().isoformat())[:10]
    try:
        exam_day = date.fromisoformat(exam_day).isoformat()
    except ValueError:
        exam_day = date.today().isoformat()

    total_score = float(item.get("score") or 0)
    max_score = float(item.get("max_score") if item.get("max_score") is not None else (item.get("maxScore") or 0))
    sections = item.get("sections") if isinstance(item.get("sections"), list) else []
    sub_sections = item.get("sub_sections") if isinstance(item.get("sub_sections"), list) else (
        item.get("subSections") if isinstance(item.get("subSections"), list) else []
    )
    sm = _sec_map(sections)
    extra_fields: Dict[str, Optional[float]] = {}
    section_scope = "整卷"

    round_no = int(item.get("round") or 1)
    timed = item.get("timed", True)
    elapsed_min = int(item.get("elapsed_min") if item.get("elapsed_min") is not None else (item.get("elapsedMin") or 0))
    meta_bits = [f"第{round_no}刷", "限时" if timed else "非限时"]
    if elapsed_min > 0:
        meta_bits.append(f"{elapsed_min}分钟")
    if max_score > 0:
        meta_bits.append(f"满分{format_number(max_score)}")
    correct = int(item.get("correct") or 0)
    total_q = int(item.get("total") or 0)
    if total_q > 0:
        meta_bits.append(f"对{correct}/{total_q}题")

    if subject == "数学一":
        has_choice = "choice" in sm
        has_fill = "fill" in sm
        has_essay = "essay" in sm
        if (has_choice or has_fill) and not has_essay and max_score <= 80.5:
            section_scope = "选填"
            loss_obj = 0
            for k in ("choice", "fill"):
                if k in sm:
                    loss_obj += max(0, int(sm[k].get("total") or 0) - int(sm[k].get("correct") or 0))
            extra_fields = {
                "score_objective": total_score,
                "loss_objective": float(loss_obj) if (has_choice or has_fill) else None,
            }
        elif has_choice or has_fill or has_essay:
            sc_obj = sum(float(sm[k].get("score") or 0) for k in ("choice", "fill") if k in sm)
            sc_big = float(sm["essay"].get("score") or 0) if has_essay else None
            loss_obj = sum(max(0, int(sm[k].get("total") or 0) - int(sm[k].get("correct") or 0)) for k in ("choice", "fill") if k in sm)
            loss_big = max(0, int(sm["essay"].get("total") or 0) - int(sm["essay"].get("correct") or 0)) if has_essay else None
            if has_choice or has_fill:
                extra_fields["score_objective"] = sc_obj
                extra_fields["loss_objective"] = float(loss_obj)
            if sc_big is not None:
                extra_fields["score_big"] = sc_big
            if loss_big is not None:
                extra_fields["loss_big"] = float(loss_big)

    elif subject == "408":
        for code in ("ds", "co", "os", "cn"):
            ck = f"c_{code}"
            bk = f"b_{code}"
            if ck in sm:
                extra_fields[f"score_choice_{code}"] = float(sm[ck].get("score") or 0)
                extra_fields[f"loss_choice_{code}"] = float(max(0, int(sm[ck].get("total") or 0) - int(sm[ck].get("correct") or 0)))
            if bk in sm:
                extra_fields[f"score_big_{code}"] = float(sm[bk].get("score") or 0)
                extra_fields[f"loss_big_{code}"] = float(max(0, int(sm[bk].get("total") or 0) - int(sm[bk].get("correct") or 0)))

    elif subject == "英语一":
        eng_map = {
            "cl": "score_cloze",
            "rd": "score_reading",
            "nt": "score_new_type",
            "tr": "score_translation",
            "wa": "score_short_essay",
            "wb": "score_long_essay",
        }
        for k, field in eng_map.items():
            if k in sm:
                extra_fields[field] = float(sm[k].get("score") or 0)

    elif subject == "政治":
        pol_parts = []
        for s in sections:
            pol_parts.append(f"{s.get('name', '')}{int(s.get('correct') or 0)}/{int(s.get('total') or 0)}({format_number(float(s.get('score') or 0))}分)")
        if pol_parts:
            meta_bits.append("·".join(pol_parts))

    raw_note = str(item.get("note") or "").strip()
    issues = raw_note if raw_note else ""
    note_prefix = f"[11408网站 {' / '.join(meta_bits)}]"
    note = f"{note_prefix} {raw_note}".strip() if raw_note else note_prefix

    # Append round suffix only if round >= 2 and paper doesn't already mention it
    paper_name = paper if (round_no <= 1 or f"第{round_no}刷" in paper or f"{round_no}刷" in paper) else f"{paper} 第{round_no}刷"

    return {
        "site_score_id": str(item.get("id") or "").strip(),
        "subject": subject,
        "paper": paper_name,
        "paper_type": paper_type,
        "exam_day": exam_day,
        "total_score": total_score,
        "section": section_scope,
        "issues": issues,
        "note": note,
        "extra_fields": extra_fields,
        "section_details": sections,
        "sub_section_details": sub_sections,
    }


def existing_synced_score_ids(obsidian_root: Path) -> Dict[str, str]:
    """扫描 成绩记录/ 已存在的 site_score_id -> 文件路径。"""
    found: Dict[str, str] = {}
    for rec in collect_score_records(obsidian_root, section=None):
        sid = str(rec.get("site_score_id") or "").strip()
        if sid:
            found[sid] = str(rec.get("path") or "")
    return found


def sync_site_scores(
    obsidian_root: Path,
    apply: bool = False,
    target_id: Optional[str] = None,
) -> Dict[str, Any]:
    attempts = load_paper_attempts(obsidian_root)
    if target_id:
        attempts = [a for a in attempts if str(a.get("id") or "").strip() == target_id]

    synced_ids = existing_synced_score_ids(obsidian_root)
    planned: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    archive_path = obsidian_root / "我的学习者档案.md"
    archive_exists = archive_path.is_file()

    for raw in attempts:
        mapped = map_web_score_to_obsidian(raw)
        if not mapped:
            skipped.append({"id": raw.get("id", ""), "reason": "unrecognized_subject_or_paper"})
            continue
        sid = mapped["site_score_id"]
        already = bool(sid and sid in synced_ids)
        # If target_id is explicitly specified, allow updating/re-syncing even if already synced
        if already and not target_id:
            skipped.append({"id": sid, "paper": mapped["paper"], "reason": "already_synced", "path": synced_ids[sid]})
            continue

        entry_summary = {
            "site_score_id": sid,
            "subject": mapped["subject"],
            "paper": mapped["paper"],
            "paper_type": mapped["paper_type"],
            "exam_date": mapped["exam_day"],
            "section": mapped["section"],
            "total_score": mapped["total_score"],
            "action": "update" if already else "create",
        }
        if not apply:
            planned.append(entry_summary)
            continue

        try:
            if mapped["section"] != "选填":
                # Validate breakdown only when all fields are provided; if tolerance mismatch, drop partial extra_fields safely
                try:
                    validate_score_breakdown(mapped["subject"], mapped["total_score"], mapped["extra_fields"])
                except SystemExit:
                    mapped["extra_fields"] = {}

            linked, link_warnings = associate_cards(
                obsidian_root,
                mapped["subject"],
                mapped["paper"],
                mapped["exam_day"],
                mapped["paper_type"],
                mapped["section"],
            )
            record_path = write_score_record(
                obsidian_root=obsidian_root,
                subject=mapped["subject"],
                paper=mapped["paper"],
                paper_type=mapped["paper_type"],
                exam_day=mapped["exam_day"],
                total_score=mapped["total_score"],
                issues=mapped["issues"],
                note=mapped["note"],
                extra_fields=mapped["extra_fields"],
                wrong_questions=linked or None,
                wrong_questions_mode="auto",
                section=mapped["section"],
                section_details=mapped["section_details"],
                sub_section_details=mapped["sub_section_details"],
                site_score_id=sid or None,
            )

            if archive_exists:
                if mapped["section"] == "选填":
                    arch_text = archive_path.read_text(encoding="utf-8")
                    arch_p = archive_path
                else:
                    arch_p, arch_text = load_archive_text(obsidian_root)
                updated = update_archive_date(arch_text, mapped["exam_day"])
                summary_row = build_summary_row_from_record({
                    "subject": mapped["subject"],
                    "exam_date": mapped["exam_day"],
                    "paper_type": mapped["paper_type"],
                    "paper": mapped["paper"],
                    "total_score": mapped["total_score"],
                    "issues": mapped["issues"],
                    "note": mapped["note"] or "-",
                    **mapped["extra_fields"],
                })
                if mapped["section"] == "选填":
                    summary_row["max_score"] = str(objective_max_score(mapped["paper"], mapped["paper_type"]))
                    updated = upsert_math_objective_score_row(updated, summary_row)
                else:
                    updated = upsert_subject_score_row(updated, mapped["subject"], summary_row)
                atomic_write(arch_p, updated)

            entry_summary["record_path"] = str(record_path)
            entry_summary["linked_question_count"] = len(linked)
            entry_summary["link_warnings"] = link_warnings
            planned.append(entry_summary)
        except Exception as exc:
            errors.append({"id": sid, "paper": mapped["paper"], "error": str(exc)})

    return {
        "ok": len(errors) == 0,
        "apply": apply,
        "total_web_scores": len(attempts),
        "synced_count": len(planned),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "synced": planned,
        "skipped": skipped,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="将 11408 刷题网站成绩登记册同步至 Obsidian 成绩记录与档案")
    parser.add_argument("obsidian_root", nargs="?", default=None, help="Obsidian vault 根目录")
    parser.add_argument("--apply", action="store_true", help="真正写入 成绩记录/ 与 我的学习者档案.md（默认仅预览）")
    parser.add_argument("--id", dest="target_id", default=None, help="仅同步指定 site_score_id（允许覆盖更新）")
    parser.add_argument("--rebuild-desk", action="store_true", help="同步完成后刷新已有工作台快照")
    args = parser.parse_args()

    try:
        root = resolve_obsidian_root(args.obsidian_root)
        result = sync_site_scores(root, apply=args.apply, target_id=args.target_id)
        if args.apply and args.rebuild_desk and result["synced_count"] > 0:
            dash_script = Path(__file__).resolve().parent / "build_dashboard.py"
            if dash_script.is_file():
                subprocess.run([sys.executable, str(dash_script), str(root), "--if-exists"], check=False, capture_output=True)
    except (OSError, ValueError) as exc:
        json_error(str(exc))

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

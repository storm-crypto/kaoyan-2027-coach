#!/usr/bin/env python3
"""Obsidian 错题本 ↔ 11408 刷题网站双向索引、历史同步与数学一 81 黄金题型直链映射。"""
import argparse
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from card_history import append_history_entry, history_entries
from card_progress import card_progress, upsert_card_progress
from env_util import atomic_write, json_error, resolve_obsidian_root
from frontmatter import parse_frontmatter, serialize_frontmatter
from study_ops import iter_review_cards, parse_today
from wall_store_bridge import (
    SITE_META,
    _extract_site_events_and_mastery,
    compute_three_green_mastery,
    load_wall_store,
)


YEAR_RE = re.compile(r"(19\d{2}|20\d{2})")
QNUM_RE = re.compile(r"第\s*(\d{1,2})\s*题")
RES_TO_STATUS = {"ok": "会", "half": "半会", "bad": "不会"}
DEFAULT_SITE_ROOT = Path.home() / "Documents" / "考研做题网站"


def _find_vault_name(obsidian_root: Path) -> Tuple[str, Path]:
    cur = Path(obsidian_root).resolve()
    for p in [cur, *cur.parents]:
        if (p / ".obsidian").is_dir():
            return p.name, p
    return cur.name, cur


def _load_metaskill_lookup(obsidian_root: Path) -> Dict[str, Dict[str, str]]:
    idx_path = Path(obsidian_root) / "错题本" / "_元技能索引.json"
    if not idx_path.exists():
        return {}
    try:
        raw = json.loads(idx_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {}
    clusters = raw.get("clusters") if isinstance(raw, dict) else None
    lookup: Dict[str, Dict[str, str]] = {}
    if isinstance(clusters, list):
        for cl in clusters:
            if not isinstance(cl, dict):
                continue
            cid = str(cl.get("id") or "")
            cname = str(cl.get("name") or cl.get("ch") or cid)
            mantra = str(cl.get("mantra") or "")
            for qid in cl.get("qids") or []:
                lookup[str(qid)] = {"id": cid, "name": cname, "mantra": mantra}
    return lookup


def infer_site_refs(subject: str, fm: Dict[str, Any], filename: str) -> List[str]:
    """为错题卡推导出可用于和 11 站精准对齐的候选 site_ref 键。"""
    refs: List[str] = []
    explicit = str(fm.get("site_ref") or "").strip()
    if explicit:
        refs.append(explicit)

    source = f"{fm.get('source', '')} {filename}"
    qnum = str(fm.get("question_number") or "").strip()
    if not qnum:
        m_num = QNUM_RE.search(source)
        if m_num:
            qnum = m_num.group(1)
    m_year = YEAR_RE.search(source)
    year = m_year.group(1) if m_year else ""

    if year and qnum and qnum.isdigit():
        num_int = int(qnum)
        if subject == "408" and ("408" in source or "真题" in source):
            refs.append(f"cs408_wall_v2_state:{year}-{num_int:02d}")
            refs.append(f"cs408_wall_v2_state:{year}-{num_int}")
            refs.append(f"cs408:{year}-{num_int:02d}")
        elif subject == "数学一" and "真题" in source:
            refs.append(f"math1_wall_301_state_v1:{year}-{num_int}")
            refs.append(f"math1_wall_301_state_v1:{year}-q{num_int:02d}")
            refs.append(f"math_zhenti:{year}-{num_int}")
        elif subject == "政治" and "真题" in source:
            refs.append(f"politics_wall_101_state_v1:{year}-{num_int:02d}")
            refs.append(f"politics:{year}-{num_int:02d}")
        elif subject == "英语一" and "真题" in source:
            refs.append(f"english1_wall_201_state_v1:{year}-{num_int:02d}")
            refs.append(f"english1:{year}-{num_int:02d}")
    return list(dict.fromkeys(refs))


def build_obsidian_card_index(obsidian_root: Path) -> Dict[str, Any]:
    """扫描 错题本/，构建供网站 /api/obsidian/cards 和双向同步使用的索引。"""
    vault_name, vault_root = _find_vault_name(obsidian_root)
    ms_lookup = _load_metaskill_lookup(obsidian_root)
    cards_out: List[Dict[str, Any]] = []
    by_ref: Dict[str, Dict[str, Any]] = {}
    by_subject: Dict[str, int] = {}

    for card in iter_review_cards(obsidian_root):
        if card["icloud_placeholder"]:
            continue
        path = card["path"]
        if path.name == "元技能目录.md":
            continue
        fm = card["frontmatter"]
        qid = str(fm.get("question_id") or "").strip()
        subj = card["subject"]
        by_subject[subj] = by_subject.get(subj, 0) + 1
        prog = card_progress(card["body"])
        refs = infer_site_refs(subj, fm, path.stem)
        try:
            rel_to_vault = path.resolve().relative_to(vault_root).as_posix()
        except ValueError:
            rel_to_vault = path.name
        obs_uri = f"obsidian://open?vault={quote(vault_name)}&file={quote(rel_to_vault)}"
        ms = ms_lookup.get(qid, {})

        entry = {
            "qid": qid,
            "subject": subj,
            "topic": card["topic"],
            "source": str(fm.get("source") or ""),
            "question_number": str(fm.get("question_number") or ""),
            "status": str(fm.get("status") or ""),
            "green_streak": prog["green_streak"],
            "passed": prog["passed"],
            "history_count": prog["attempts"],
            "card_rel": rel_to_vault,
            "obsidian_uri": obs_uri,
            "metaskill_id": ms.get("id", ""),
            "metaskill_name": ms.get("name", ""),
            "mantra": ms.get("mantra", ""),
            "site_refs": refs,
        }
        cards_out.append(entry)
        for r in refs:
            by_ref[r] = entry

    return {
        "vault_name": vault_name,
        "total_cards": len(cards_out),
        "by_subject": by_subject,
        "matched_refs_count": len(by_ref),
        "by_ref": by_ref,
        "cards": cards_out,
    }


def _next_three_green_interval(status: str, green_streak: int) -> int:
    if status == "不会":
        return 1
    if status == "半会":
        return 3
    if green_streak >= 3:
        return 30
    if green_streak == 2:
        return 15
    return 7


def sync_web_to_obsidian(obsidian_root: Path, today: date, apply: bool = False) -> Dict[str, Any]:
    """将 11408 网站中已匹配错题卡的新作答历史幂等同步回 Obsidian 错题卡。"""
    store = load_wall_store(obsidian_root)
    if not store:
        return {"apply": apply, "matched_cards": 0, "updated_cards": 0, "changes": []}

    # Build lookup: (storage_key, site_qid) -> sorted events
    web_events: Dict[str, List[Dict[str, Any]]] = {}
    for storage_key, state in store.items():
        events, _, _ = _extract_site_events_and_mastery(storage_key, state, today)
        for ev in events:
            if not ev.get("date"):
                continue
            ref = f"{storage_key}:{ev['qid']}"
            web_events.setdefault(ref, []).append(ev)

    changes: List[Dict[str, Any]] = []
    matched_cards = 0

    for card in iter_review_cards(obsidian_root):
        if card["icloud_placeholder"] or card["path"].name == "元技能目录.md":
            continue
        fm = dict(card["frontmatter"])
        refs = infer_site_refs(card["subject"], fm, card["path"].stem)
        matched_events: List[Dict[str, Any]] = []
        matched_ref = ""
        for r in refs:
            if r in web_events:
                matched_events = web_events[r]
                matched_ref = r
                break
        if not matched_events:
            continue
        matched_cards += 1

        existing_hist = history_entries(card["body"])
        existing_pairs = {(e["date"].isoformat(), e["status"]) for e in existing_hist}

        to_add = []
        for ev in sorted(matched_events, key=lambda x: x["date"]):
            day_iso = ev["date"].isoformat()
            st_zh = RES_TO_STATUS.get(ev["res"], "")
            if not st_zh or (day_iso, st_zh) in existing_pairs:
                continue
            existing_pairs.add((day_iso, st_zh))
            to_add.append((day_iso, st_zh, ev.get("site_label", "刷题网站")))

        if not to_add:
            continue

        body = card["body"]
        key_order = list(card["key_order"])
        for day_iso, st_zh, site_label in to_add:
            body = append_history_entry(body, day_iso, st_zh, f"同步自 {site_label}")
        body = upsert_card_progress(body)

        last_day_iso, last_status, _ = to_add[-1]
        prog = card_progress(body)
        new_interval = _next_three_green_interval(last_status, prog["green_streak"])
        fm["status"] = last_status
        fm["last_review_at"] = last_day_iso
        fm["review_interval"] = str(new_interval)
        fm["next_review"] = (date.fromisoformat(last_day_iso) + timedelta(days=new_interval)).isoformat()
        if matched_ref and "site_ref" not in fm:
            fm["site_ref"] = matched_ref
            if "site_ref" not in key_order:
                key_order.append("site_ref")

        for old_s in ("不会", "半会", "会"):
            body = body.replace(f"#status/{old_s}", f"#status/{last_status}")

        if apply:
            serialized = serialize_frontmatter(fm, key_order, body)
            atomic_write(card["path"], serialized)

        changes.append({
            "card_path": str(card["path"]),
            "qid": str(fm.get("question_id") or ""),
            "site_ref": matched_ref,
            "added_entries": [{"date": d, "status": s} for d, s, _ in to_add],
            "new_status": last_status,
            "green_streak": prog["green_streak"],
            "passed": prog["passed"],
        })

    return {
        "apply": apply,
        "matched_cards": matched_cards,
        "updated_cards": len(changes),
        "changes": changes,
    }


def _tokenize_zh(text: str) -> List[str]:
    cleaned = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", text or "").lower()
    tokens: List[str] = []
    for part in cleaned.split():
        if re.match(r"^[a-z0-9]+$", part):
            if len(part) >= 2:
                tokens.append(part)
        else:
            tokens.append(part)
            for i in range(len(part) - 1):
                tokens.append(part[i:i + 2])
    return list(dict.fromkeys(tokens))


def resolve_math_hub_links(
    topic: str,
    chapter: str = "",
    site_root: Optional[Path] = None,
    port: int = 8790,
    limit: int = 3,
) -> Dict[str, Any]:
    """将数学考点/章节匹配到「数学一全库专题中枢」81 黄金题型并生成直链。"""
    base = site_root or Path(os.environ.get("KAOYAN_SITE_ROOT", str(DEFAULT_SITE_ROOT)))
    tax_path = base / "数学一全库专题中枢" / "data" / "taxonomy.json"
    if not tax_path.exists():
        return {"available": False, "taxonomy_path": str(tax_path), "matches": []}
    try:
        taxonomy = json.loads(tax_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {"available": False, "taxonomy_path": str(tax_path), "matches": []}
    if not isinstance(taxonomy, list):
        return {"available": False, "taxonomy_path": str(tax_path), "matches": []}

    q_tokens = set(_tokenize_zh(f"{topic} {chapter}"))
    scored = []
    for item in taxonomy:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        ch = str(item.get("ch") or "")
        name_toks = set(_tokenize_zh(name))
        ch_toks = set(_tokenize_zh(ch))
        score = len(q_tokens & name_toks) * 3 + len(q_tokens & ch_toks)
        if score <= 0:
            continue
        tid = str(item.get("id") or "")
        url = f"http://127.0.0.1:{port}/{quote('数学一全库专题中枢')}/index.html#topic={quote(tid)}"
        scored.append({
            "score": score,
            "id": tid,
            "code": str(item.get("code") or ""),
            "chapter": ch,
            "name": name,
            "url": url,
        })
    scored.sort(key=lambda x: (-x["score"], x["id"]))
    return {"available": True, "matches": scored[:limit]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Obsidian 错题本与 11408 刷题网站联动工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="生成 Obsidian 错题卡索引 JSON")
    p_idx.add_argument("obsidian_root", nargs="?", default=None)

    p_sync = sub.add_parser("sync", help="将网站新作答同步到匹配的 Obsidian 错题卡")
    p_sync.add_argument("obsidian_root", nargs="?", default=None)
    p_sync.add_argument("--apply", action="store_true", help="真正落盘（默认 dry-run）")
    p_sync.add_argument("--today", help="参考日期 YYYY-MM-DD")

    p_hub = sub.add_parser("hub-link", help="匹配数学一 81 黄金题型并生成专题中枢直链")
    p_hub.add_argument("--topic", required=True)
    p_hub.add_argument("--chapter", default="")
    p_hub.add_argument("--site-root", default=None)
    p_hub.add_argument("--port", type=int, default=8790)
    p_hub.add_argument("--limit", type=int, default=3)

    args = parser.parse_args()
    try:
        if args.cmd == "index":
            res = build_obsidian_card_index(resolve_obsidian_root(args.obsidian_root))
        elif args.cmd == "sync":
            root = resolve_obsidian_root(args.obsidian_root)
            res = sync_web_to_obsidian(root, parse_today(args.today), apply=args.apply)
        else:
            sr = Path(args.site_root) if args.site_root else None
            res = resolve_math_hub_links(args.topic, args.chapter, site_root=sr, port=args.port, limit=args.limit)
    except (OSError, ValueError) as exc:
        json_error(str(exc))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

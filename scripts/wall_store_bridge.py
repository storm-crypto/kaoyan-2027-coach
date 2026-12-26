#!/usr/bin/env python3
"""11408 刷题网站数据桥接模块：读取 学习数据/wall_store/*.json、wrong_queue.json 与 paper_attempts/。

与 ~/Documents/考研做题网站/shared/kaoyan-suite.js 保持完全一致的三连绿 SRS 口径：
  红(1天) → 黄(3天) → 绿1(7天) → 绿2(15天) → 末尾连续 3 次绿即稳固通关 ✓（退出到期队列）。
"""
import argparse
import json
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from env_util import json_error, resolve_obsidian_root
from study_ops import parse_today


SRS_INTERVALS = {"bad": 1, "half": 3, "g1": 7, "g2": 15}
MAX_VALID_QUESTION_SEC = 2100  # 35 分钟单题异常值上限

MATH_SUB_LABELS = {"gs": "高等数学", "xd": "线性代数", "gl": "概率统计"}
CS408_SUB_LABELS = {"ds": "数据结构", "co": "组成原理", "os": "操作系统", "cn": "计算机网络"}
MATH_SITE_TO_PREFIX = {
    "math_zhenti": "zhenti",
    "lilin": "lilin",
    "lzy24": "lzy24",
    "lyf900": "lyf900",
    "lilin880": "lilin880",
    "zy1000": "zy1000",
    "math_mocks": "mocks",
}
_TAXONOMY_CACHE: Dict[str, Dict[str, Any]] = {}


def resolve_site_root() -> Path:
    raw = os.environ.get("KAOYAN_SITE_ROOT", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.home() / "Documents" / "考研做题网站"


def _load_taxonomy_index(site_root: Optional[Path] = None) -> Dict[str, Any]:
    """加载数学一(81专题)与408(真题考点+老汤题单)的章节/专题映射索引（进程内缓存）。"""
    root = (site_root or resolve_site_root()).resolve()
    cache_key = str(root)
    if cache_key in _TAXONOMY_CACHE:
        return _TAXONOMY_CACHE[cache_key]

    math_topics: Dict[str, Dict[str, Any]] = {}
    math_tags: Dict[str, List[str]] = {}
    cs_zt_topics: Dict[str, Dict[str, Any]] = {}
    cs_zt_qmeta: Dict[str, Dict[str, Any]] = {}
    cs_lt_packs: Dict[str, Dict[str, Any]] = {}
    cs_lt_qmeta: Dict[str, Dict[str, Any]] = {}

    hub_data = root / "数学一全库专题中枢" / "data"
    tax_path = hub_data / "taxonomy.json"
    tags_path = hub_data / "unified_tags.json"
    if tax_path.is_file():
        try:
            for item in json.loads(tax_path.read_text(encoding="utf-8")):
                if isinstance(item, dict) and item.get("id"):
                    math_topics[str(item["id"])] = item
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass
    if tags_path.is_file():
        try:
            raw_tags = json.loads(tags_path.read_text(encoding="utf-8"))
            if isinstance(raw_tags, dict):
                math_tags = raw_tags
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass

    cs_root = root / "408真题墙"
    legacy_path = cs_root / "src" / "legacy_meta.json"
    if legacy_path.is_file():
        try:
            legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
            for item in legacy.get("topics") or []:
                if isinstance(item, dict) and item.get("id"):
                    cs_zt_topics[str(item["id"])] = item
            qm = legacy.get("questionMeta")
            if isinstance(qm, dict):
                cs_zt_qmeta = qm
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass

    lt_path = cs_root / "data" / "laotang-bank.js"
    if lt_path.is_file():
        try:
            lt_raw = lt_path.read_text(encoding="utf-8")
            eq_idx = lt_raw.find("=")
            if eq_idx != -1:
                lt_json = lt_raw[eq_idx + 1:].strip().rstrip(";")
                lt_obj = json.loads(lt_json)
                for pk in lt_obj.get("packs") or []:
                    if isinstance(pk, dict) and pk.get("id"):
                        cs_lt_packs[str(pk["id"])] = pk
                for q in lt_obj.get("questions") or []:
                    if isinstance(q, dict) and q.get("id"):
                        cs_lt_qmeta[str(q["id"])] = {
                            "p": str(q.get("p") or ""),
                            "sub": str(q.get("sub") or ""),
                            "t": str(q.get("t") or ""),
                            "z": str(q.get("z") or ""),
                        }
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass

    idx = {
        "math_topics": math_topics,
        "math_tags": math_tags,
        "cs_zt_topics": cs_zt_topics,
        "cs_zt_qmeta": cs_zt_qmeta,
        "cs_lt_packs": cs_lt_packs,
        "cs_lt_qmeta": cs_lt_qmeta,
    }
    _TAXONOMY_CACHE[cache_key] = idx
    return idx


def _resolve_event_taxonomy(ev: Dict[str, Any], tax_idx: Dict[str, Any]) -> Dict[str, str]:
    """将单条刷题事件解析为 (subject, module, chapter, topic_id, topic) 用于耗时账本汇总。"""
    subj = str(ev.get("subject") or "")
    site_id = str(ev.get("site_id") or "")
    site_label = str(ev.get("site_label") or subj or "未分类")
    qid = str(ev.get("qid") or "")

    if subj == "数学一":
        prefix = MATH_SITE_TO_PREFIX.get(site_id, "")
        tids = tax_idx["math_tags"].get(f"{prefix}::{qid}") if prefix else None
        if tids:
            t = tax_idx["math_topics"].get(tids[0])
            if t:
                mod = MATH_SUB_LABELS.get(str(t.get("sub") or ""), "数学一")
                ch_no = t.get("ch_no", "")
                ch_name = str(t.get("ch") or "")
                return {
                    "subject": subj,
                    "module": mod,
                    "chapter": f"第 {ch_no} 章 · {ch_name}" if ch_no != "" else ch_name,
                    "topic_id": str(t.get("id") or ""),
                    "topic": f"{t.get('code', '')} {t.get('name', '')}".strip(),
                }
        return {"subject": subj, "module": "数学一", "chapter": site_label, "topic_id": "", "topic": site_label}

    if subj == "408":
        qm = tax_idx["cs_zt_qmeta"].get(qid)
        lq = None if qm else tax_idx["cs_lt_qmeta"].get(qid)
        if not qm and lq and lq.get("z"):
            qm = tax_idx["cs_zt_qmeta"].get(lq["z"])
        if qm:
            tids = qm.get("topics") or []
            t = tax_idx["cs_zt_topics"].get(tids[0]) if tids else None
            if t:
                mod = CS408_SUB_LABELS.get(str(t.get("subject") or qm.get("subject") or ""), "408")
                return {
                    "subject": subj,
                    "module": mod,
                    "chapter": f"第 {t.get('chapter', '')} 章 · {t.get('chapterName', '')}",
                    "topic_id": str(t.get("id") or ""),
                    "topic": str(t.get("name") or ""),
                }
            mod = CS408_SUB_LABELS.get(str(qm.get("subject") or ""), "408")
            return {"subject": subj, "module": mod, "chapter": f"{mod}（未分章）", "topic_id": "", "topic": f"{mod}（未分考点）"}
        if lq:
            pk = tax_idx["cs_lt_packs"].get(lq.get("p") or "")
            mod = CS408_SUB_LABELS.get(str((pk or {}).get("sub") or lq.get("sub") or ""), "408")
            if pk:
                clean_t = re.sub(r"^(专项训练|专项练习)[：:]\s*", "", str(pk.get("t") or ""))
                return {
                    "subject": subj,
                    "module": mod,
                    "chapter": str(pk.get("ch") or f"{mod}·老汤专项"),
                    "topic_id": str(pk.get("id") or ""),
                    "topic": clean_t or str(pk.get("ch") or mod),
                }
        return {"subject": subj, "module": "408", "chapter": site_label, "topic_id": "", "topic": site_label}

    return {"subject": subj or site_label, "module": subj or site_label, "chapter": site_label, "topic_id": "", "topic": site_label}


def infer_time_budget_sec(subject: str, title: str = "", qid: str = "") -> int:
    """与 kaoyan-suite.js 一致的各科单题考场耗时红线（秒）。"""
    sub = (subject or "").lower()
    qt = f"{title} {qid}".lower()
    if "408" in sub:
        if any(k in qt for k in ("大题", "综合", "big")) or any(f"-{n}" in qt for n in range(41, 48)):
            return 1500
        if any(k in qt for k in ("单选", "选择", "choice")):
            return 150
        return 300
    if "政" in sub:
        if any(k in qt for k in ("分析", "大题", "analysis")) or any(f"-{n}" in qt for n in range(34, 39)):
            return 900
        return 60
    if "英" in sub:
        if any(k in qt for k in ("作文", "写作", "essay")):
            return 1800
        if any(k in qt for k in ("阅读", "外刊", "passage")):
            return 1080
        return 180
    # 默认数学一
    if any(k in qt for k in ("解答", "大题", "证明", "big", "calc")):
        return 900
    if any(k in qt for k in ("选", "填", "choice", "fill", "mc")):
        return 360
    return 600


def evaluate_overtime(subject: str, duration_sec: int, title: str = "", qid: str = "") -> Dict[str, Any]:
    sec = max(0, int(duration_sec or 0))
    budget = infer_time_budget_sec(subject, title, qid)
    valid = 0 < sec <= MAX_VALID_QUESTION_SEC
    return {"sec": sec, "budget_sec": budget, "valid": valid, "overtime": valid and sec > budget}

SITE_META = {
    "math1_wall_301_state_v1": {
        "site_id": "math_zhenti",
        "label": "数学一真题墙",
        "subject": "数学一",
        "kind": "math_zhenti",
    },
    "lilin_math1_wall_v1": {
        "site_id": "lilin",
        "label": "李林辅导讲义题墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "lzy24_math1_wall_v1": {
        "site_id": "lzy24",
        "label": "24李正元复习全书题墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "lyf900_math1_wall_v1": {
        "site_id": "lyf900",
        "label": "李艳芳900题墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "lilin880_27_math1_wall_v1": {
        "site_id": "lilin880",
        "label": "27李林880题墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "zy1000_27_math1_wall_v1": {
        "site_id": "zy1000",
        "label": "27张宇1000题墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "math1_mock_exams_23_27_wall_v1": {
        "site_id": "math_mocks",
        "label": "数学一历年模拟卷墙",
        "subject": "数学一",
        "kind": "practice_wall",
    },
    "cs408_wall_v2_state": {
        "site_id": "cs408",
        "label": "408真题墙与老汤题库",
        "subject": "408",
        "kind": "cs408",
    },
    "politics_wall_101_state_v1": {
        "site_id": "politics",
        "label": "101政治真题墙",
        "subject": "政治",
        "kind": "politics",
    },
    "english1_wall_201_state_v1": {
        "site_id": "english1",
        "label": "201英语一真题墙",
        "subject": "英语一",
        "kind": "english1",
    },
    "waikan_reader_2027_v1": {
        "site_id": "waikan",
        "label": "新英文外刊精读",
        "subject": "英语一",
        "kind": "waikan",
    },
}


def norm_result(raw: Any) -> str:
    if not raw:
        return ""
    val = str(raw).strip().lower()
    if val in {"ok", "pass", "great", "good", "mastered", "会"}:
        return "ok"
    if val in {"warn", "half", "mid", "stuck", "半会"}:
        return "half"
    if val in {"bad", "wrong", "fail", "不会"}:
        return "bad"
    return ""


def parse_event_date(raw: Any) -> Optional[date]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        ts = float(raw)
        if ts > 1e12:
            ts /= 1000.0
        if ts <= 0:
            return None
        try:
            return datetime.fromtimestamp(ts).date()
        except (OSError, OverflowError, ValueError):
            return None
    text = str(raw).strip()
    if len(text) >= 10:
        head = text[:10]
        try:
            return date.fromisoformat(head)
        except ValueError:
            pass
    return None


def compute_three_green_mastery(attempts: List[Dict[str, Any]], today: date) -> Dict[str, Any]:
    """与 kaoyan-suite.js computeMastery 完全一致的三连绿 SRS 计算。"""
    cleaned: List[Tuple[date, str]] = []
    for item in attempts:
        res = norm_result(item.get("res") or item.get("status") or item.get("s"))
        if not res:
            continue
        ev_day = parse_event_date(item.get("date") or item.get("ts") or item.get("t"))
        if ev_day is None:
            ev_day = today
        cleaned.append((ev_day, res))

    if not cleaned:
        return {
            "count": 0,
            "latest": "",
            "green_streak": 0,
            "solid": False,
            "last_date": "",
            "days_ago": None,
            "due": False,
            "overdue_days": None,
        }

    cleaned.sort(key=lambda x: x[0])
    green_streak = 0
    for _, res in reversed(cleaned):
        if res == "ok":
            green_streak += 1
        else:
            break

    last_day, last_res = cleaned[-1]
    solid = green_streak >= 3
    days_ago = max(0, (today - last_day).days)
    interval: Optional[int] = None
    if not solid:
        if last_res == "bad":
            interval = SRS_INTERVALS["bad"]
        elif last_res == "half":
            interval = SRS_INTERVALS["half"]
        elif green_streak == 1:
            interval = SRS_INTERVALS["g1"]
        elif green_streak == 2:
            interval = SRS_INTERVALS["g2"]

    due = (not solid) and (interval is not None) and (days_ago >= interval)
    overdue_days = (days_ago - interval) if (due and interval is not None) else None
    return {
        "count": len(cleaned),
        "latest": last_res,
        "green_streak": green_streak,
        "solid": solid,
        "last_date": last_day.isoformat(),
        "days_ago": days_ago,
        "due": due,
        "overdue_days": overdue_days,
    }


def _study_data_dir(obsidian_root: Path) -> Path:
    return Path(obsidian_root) / "学习数据"


def has_web_suite_data(obsidian_root: Path) -> bool:
    base = _study_data_dir(obsidian_root)
    if not base.exists():
        return False
    ws = base / "wall_store"
    if ws.exists() and any(ws.glob("*.json")):
        return True
    if (base / "wrong_queue.json").exists():
        return True
    pa = base / "paper_attempts"
    if pa.exists() and any(pa.glob("*.json")):
        return True
    return False


def _read_store_payload(path: Path) -> Optional[Dict[str, Any]]:
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(envelope, dict):
        return None
    raw_val = envelope.get("value")
    if isinstance(raw_val, str):
        try:
            parsed = json.loads(raw_val)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None
    if isinstance(raw_val, dict):
        return raw_val
    return None


def load_wall_store(obsidian_root: Path) -> Dict[str, Dict[str, Any]]:
    ws = _study_data_dir(obsidian_root) / "wall_store"
    if not ws.exists():
        return {}
    result: Dict[str, Dict[str, Any]] = {}
    for key in SITE_META:
        fp = ws / f"{key}.json"
        if not fp.exists():
            continue
        parsed = _read_store_payload(fp)
        if parsed is not None:
            result[key] = parsed

    # Merge timed Math 1 zhenti logs recorded inside 数学一全库专题中枢 (math1_hub_unified_meta_v1.json)
    hub_fp = ws / "math1_hub_unified_meta_v1.json"
    if hub_fp.exists():
        hub_meta = _read_store_payload(hub_fp)
        z_logs = hub_meta.get("zhentiLogs") if isinstance(hub_meta, dict) else None
        if isinstance(z_logs, list) and z_logs:
            zt_state = result.setdefault("math1_wall_301_state_v1", {"marks": {}, "logs": {}, "notes": {}})
            logs_obj = zt_state.get("logs")
            if not isinstance(logs_obj, dict):
                logs_obj = {}
                zt_state["logs"] = logs_obj
            existing_ids = set()
            existing_sigs = set()
            for qid, arr in logs_obj.items():
                if not isinstance(arr, list):
                    continue
                for e in arr:
                    if not isinstance(e, dict):
                        continue
                    if e.get("id"):
                        existing_ids.add(str(e["id"]))
                    existing_sigs.add((qid, str(e.get("date") or ""), int(e.get("ts") or 0) // 1000))
            for entry in z_logs:
                if not isinstance(entry, dict):
                    continue
                qid = str(entry.get("qid") or "").strip()
                if not qid:
                    continue
                eid = str(entry.get("id") or "")
                sig = (qid, str(entry.get("date") or ""), int(entry.get("ts") or 0) // 1000)
                if (eid and eid in existing_ids) or sig in existing_sigs:
                    continue
                if eid:
                    existing_ids.add(eid)
                existing_sigs.add(sig)
                logs_obj.setdefault(qid, []).append({
                    "id": eid,
                    "res": entry.get("status") or entry.get("res") or "",
                    "status": entry.get("status") or entry.get("res") or "",
                    "date": entry.get("date") or "",
                    "ts": entry.get("ts"),
                    "durationSec": entry.get("durationSec") or 0,
                    "title": entry.get("label") or qid,
                    "note": entry.get("note") or "",
                })
    return result


def load_wrong_queue(obsidian_root: Path) -> List[Dict[str, Any]]:
    qpath = _study_data_dir(obsidian_root) / "wrong_queue.json"
    if not qpath.exists():
        return []
    try:
        data = json.loads(qpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []
    items = data.get("items") if isinstance(data, dict) else data
    return [x for x in items if isinstance(x, dict)] if isinstance(items, list) else []


def load_paper_attempts(obsidian_root: Path, start_day: Optional[date] = None,
                        end_day: Optional[date] = None) -> List[Dict[str, Any]]:
    pa_dir = _study_data_dir(obsidian_root) / "paper_attempts"
    out: List[Dict[str, Any]] = []
    seen_ids = set()

    # 1. Load unified 5-exam score book (wall_store/kaoyan_exam_scores_v1.json)
    sc_fp = _study_data_dir(obsidian_root) / "wall_store" / "kaoyan_exam_scores_v1.json"
    if sc_fp.exists():
        sc_payload = _read_store_payload(sc_fp)
        records = sc_payload.get("records") if isinstance(sc_payload, dict) else (sc_payload if isinstance(sc_payload, list) else [])
        for rec in (records or []):
            if not isinstance(rec, dict):
                continue
            ev_day = parse_event_date(rec.get("date") or rec.get("updatedAt"))
            if start_day and ev_day and ev_day < start_day:
                continue
            if end_day and ev_day and ev_day > end_day:
                continue
            rid = str(rec.get("id") or "")
            if rid:
                seen_ids.add(rid)
            out.append({
                "id": rid,
                "site_id": rec.get("siteId", ""),
                "subject": rec.get("subject", ""),
                "paper_type": rec.get("paperType", ""),
                "paper_id": rec.get("paperId", ""),
                "paper": rec.get("paperTitle", ""),
                "date": rec.get("date", ""),
                "round": rec.get("round", 1),
                "timed": rec.get("timed", True),
                "elapsed_min": rec.get("elapsedMin", 0),
                "score": rec.get("score", 0),
                "max_score": rec.get("maxScore", 0),
                "correct": rec.get("correct", 0),
                "total": rec.get("total", 0),
                "rate": rec.get("rate", 0),
                "sections": rec.get("sections", []),
                "sub_sections": rec.get("subSections", []),
                "note": rec.get("note", ""),
                "_source": "kaoyan_exam_scores_v1",
            })

    # 2. Load individual paper_attempts/*.json (deduped by id)
    if pa_dir.exists():
        for fp in sorted(pa_dir.glob("*.json"), reverse=True):
            try:
                obj = json.loads(fp.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                continue
            if not isinstance(obj, dict):
                continue
            oid = str(obj.get("id") or "")
            if oid and oid in seen_ids:
                continue
            ev_day = parse_event_date(obj.get("date") or obj.get("submitted_at"))
            if start_day and ev_day and ev_day < start_day:
                continue
            if end_day and ev_day and ev_day > end_day:
                continue
            if oid:
                seen_ids.add(oid)
            obj = dict(obj)
            obj["_file"] = fp.name
            out.append(obj)
    out.sort(key=lambda x: str(x.get("date") or ""), reverse=True)
    return out


def _extract_site_events_and_mastery(
    storage_key: str,
    state: Dict[str, Any],
    today: date,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], int]:
    """统一抽取任意站点的数据为 (events, question_mastery_map, notes_count)。"""
    meta = SITE_META[storage_key]
    kind = meta["kind"]
    events: List[Dict[str, Any]] = []
    mastery_map: Dict[str, Dict[str, Any]] = {}
    notes_count = 0

    if kind == "practice_wall":
        records = state.get("records") if isinstance(state.get("records"), dict) else {}
        logs = state.get("logs") if isinstance(state.get("logs"), list) else []
        by_q: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for entry in logs:
            if not isinstance(entry, dict):
                continue
            qid = str(entry.get("qid") or "").strip()
            res = norm_result(entry.get("status") or entry.get("res"))
            ev_day = parse_event_date(entry.get("date") or entry.get("ts"))
            if not qid or not res:
                continue
            dur = int(entry.get("durationSec") or entry.get("sec") or 0)
            ev = {
                "site_key": storage_key,
                "site_id": meta["site_id"],
                "site_label": meta["label"],
                "subject": meta["subject"],
                "qid": qid,
                "title": str(entry.get("title") or qid),
                "res": res,
                "date": ev_day,
                "duration_sec": max(0, dur),
                "note": str(entry.get("note") or ""),
            }
            events.append(ev)
            by_q[qid].append({"res": res, "date": ev_day.isoformat() if ev_day else today.isoformat()})

        for qid, rec in records.items():
            if not isinstance(rec, dict):
                continue
            if str(rec.get("note") or "").strip():
                notes_count += 1
            hist = by_q.get(qid)
            if not hist:
                raw_hist = rec.get("history") if isinstance(rec.get("history"), list) else []
                hist = [
                    {"res": h.get("s") or h.get("res"), "date": h.get("t") or h.get("date")}
                    for h in raw_hist if isinstance(h, dict)
                ]
                if not hist and rec.get("status"):
                    hist = [{"res": rec.get("status"), "date": today.isoformat()}]
                # If no log entries existed, synthesize events from history with explicit dates
                for h in hist:
                    h_day = parse_event_date(h.get("date"))
                    h_res = norm_result(h.get("res"))
                    if h_day and h_res and qid not in by_q:
                        events.append({
                            "site_key": storage_key,
                            "site_id": meta["site_id"],
                            "site_label": meta["label"],
                            "subject": meta["subject"],
                            "qid": qid,
                            "title": qid,
                            "res": h_res,
                            "date": h_day,
                            "duration_sec": 0,
                            "note": str(rec.get("note") or ""),
                        })
            m = compute_three_green_mastery(hist, today)
            if m["count"] > 0:
                mastery_map[qid] = m

    elif kind in {"math_zhenti", "cs408"}:
        marks = state.get("marks") if isinstance(state.get("marks"), dict) else {}
        logs_obj = state.get("logs") if isinstance(state.get("logs"), dict) else {}
        notes_obj = state.get("notes") if isinstance(state.get("notes"), dict) else {}
        notes_count = sum(1 for v in notes_obj.values() if isinstance(v, str) and v.strip())

        logged_qids = set()
        for qid, arr in logs_obj.items():
            if not isinstance(arr, list):
                continue
            logged_qids.add(qid)
            for entry in arr:
                if not isinstance(entry, dict):
                    continue
                res = norm_result(entry.get("res") or entry.get("status"))
                ev_day = parse_event_date(entry.get("date") or entry.get("ts"))
                if not res:
                    continue
                events.append({
                    "site_key": storage_key,
                    "site_id": meta["site_id"],
                    "site_label": meta["label"],
                    "subject": meta["subject"],
                    "qid": qid,
                    "title": str(entry.get("title") or qid),
                    "res": res,
                    "date": ev_day,
                    "duration_sec": max(0, int(entry.get("durationSec") or entry.get("sec") or 0)),
                    "note": str(entry.get("note") or notes_obj.get(qid) or ""),
                })

        all_ids = set(marks.keys()) | set(logs_obj.keys())
        for qid in all_ids:
            arr = logs_obj.get(qid) if isinstance(logs_obj.get(qid), list) and logs_obj.get(qid) else []
            if not arr:
                mk = marks.get(qid)
                if isinstance(mk, dict) and mk.get("status"):
                    mk_day = parse_event_date(mk.get("ts"))
                    mk_res = norm_result(mk.get("status"))
                    arr = [{"res": mk_res, "date": mk_day.isoformat() if mk_day else today.isoformat()}]
                    if qid not in logged_qids and mk_day and mk_res:
                        events.append({
                            "site_key": storage_key,
                            "site_id": meta["site_id"],
                            "site_label": meta["label"],
                            "subject": meta["subject"],
                            "qid": qid,
                            "title": qid,
                            "res": mk_res,
                            "date": mk_day,
                            "duration_sec": 0,
                            "note": str(notes_obj.get(qid) or ""),
                        })
                elif isinstance(mk, str) and mk:
                    arr = [{"res": mk, "date": today.isoformat()}]
            m = compute_three_green_mastery(arr, today)
            if m["count"] > 0:
                mastery_map[qid] = m

    elif kind == "politics":
        attempts = state.get("attempts") if isinstance(state.get("attempts"), dict) else {}
        ratings = state.get("ratings") if isinstance(state.get("ratings"), dict) else {}
        logs_obj = state.get("logs") if isinstance(state.get("logs"), dict) else {}
        notes_obj = state.get("notes") if isinstance(state.get("notes"), dict) else {}
        notes_count = sum(1 for v in notes_obj.values() if isinstance(v, str) and v.strip())

        logged_qids = set()
        for qid, arr in logs_obj.items():
            if not isinstance(arr, list):
                continue
            logged_qids.add(qid)
            for entry in arr:
                if not isinstance(entry, dict):
                    continue
                res = norm_result(entry.get("res") or entry.get("status"))
                ev_day = parse_event_date(entry.get("date") or entry.get("ts"))
                if not res:
                    continue
                events.append({
                    "site_key": storage_key,
                    "site_id": meta["site_id"],
                    "site_label": meta["label"],
                    "subject": meta["subject"],
                    "qid": qid,
                    "title": qid,
                    "res": res,
                    "date": ev_day,
                    "duration_sec": max(0, int(entry.get("durationSec") or entry.get("sec") or 0)),
                    "note": str(entry.get("note") or notes_obj.get(qid) or ""),
                })

        all_ids = set(attempts.keys()) | set(ratings.keys()) | set(logs_obj.keys())
        for qid in all_ids:
            arr = logs_obj.get(qid) if isinstance(logs_obj.get(qid), list) and logs_obj.get(qid) else []
            if not arr:
                a = attempts.get(qid) if isinstance(attempts.get(qid), dict) else None
                r = ratings.get(qid)
                res = norm_result(r) if r else (("ok" if a.get("correct") else "bad") if a else "")
                if res:
                    ev_day = parse_event_date(a.get("ts") if a else None)
                    arr = [{"res": res, "date": ev_day.isoformat() if ev_day else today.isoformat()}]
                    if qid not in logged_qids and ev_day:
                        events.append({
                            "site_key": storage_key,
                            "site_id": meta["site_id"],
                            "site_label": meta["label"],
                            "subject": meta["subject"],
                            "qid": qid,
                            "title": qid,
                            "res": res,
                            "date": ev_day,
                            "duration_sec": 0,
                            "note": str(notes_obj.get(qid) or ""),
                        })
            m = compute_three_green_mastery(arr, today)
            if m["count"] > 0:
                mastery_map[qid] = m

    elif kind == "english1":
        atts = state.get("attempts") if isinstance(state.get("attempts"), list) else []
        marks = state.get("marks") if isinstance(state.get("marks"), list) else []
        ai_notes = state.get("aiNotes") if isinstance(state.get("aiNotes"), dict) else {}
        notes_count = len(marks) + sum(1 for v in ai_notes.values() if isinstance(v, str) and v.strip())
        for idx, a in enumerate(atts):
            if not isinstance(a, dict):
                continue
            ev_day = parse_event_date(a.get("ts") or a.get("date"))
            score = a.get("score")
            max_score = a.get("max")
            res = "ok"
            if isinstance(score, (int, float)) and isinstance(max_score, (int, float)) and max_score > 0:
                ratio = score / max_score
                res = "ok" if ratio >= 0.7 else ("half" if ratio >= 0.5 else "bad")
            ids = a.get("ids") if isinstance(a.get("ids"), list) else []
            qid = str(a.get("id") or f"eng-{idx}")
            events.append({
                "site_key": storage_key,
                "site_id": meta["site_id"],
                "site_label": meta["label"],
                "subject": meta["subject"],
                "qid": qid,
                "title": f"{a.get('year', '')} {a.get('scope', '英语一练习')} ({len(ids)}题)".strip(),
                "res": res,
                "date": ev_day,
                "duration_sec": max(0, int(a.get("elapsedSec") or 0)),
                "note": "",
                "question_count": max(1, len(ids)),
            })
            for sub_id in ids:
                mastery_map[str(sub_id)] = compute_three_green_mastery(
                    [{"res": res, "date": ev_day.isoformat() if ev_day else today.isoformat()}], today
                )

    elif kind == "waikan":
        arts = state.get("articles") if isinstance(state.get("articles"), dict) else {}
        marks = state.get("marks") if isinstance(state.get("marks"), list) else []
        daily = state.get("dailyLog") if isinstance(state.get("dailyLog"), dict) else {}
        notes_count = len(marks)
        for day_str, info in daily.items():
            ev_day = parse_event_date(day_str)
            if not ev_day or not isinstance(info, dict):
                continue
            cnt = int(info.get("articles") or 0) + int(info.get("reviews") or 0)
            if cnt <= 0 and info.get("marks"):
                cnt = 1
            if cnt > 0:
                events.append({
                    "site_key": storage_key,
                    "site_id": meta["site_id"],
                    "site_label": meta["label"],
                    "subject": meta["subject"],
                    "qid": f"waikan-{day_str}",
                    "title": f"外刊精读 {day_str}（{cnt}项）",
                    "res": "ok",
                    "date": ev_day,
                    "duration_sec": max(0, int(info.get("sec") or 0)),
                    "note": "",
                    "question_count": cnt,
                })
        for aid, a in arts.items():
            if not isinstance(a, dict):
                continue
            if a.get("read") or a.get("status") == "done":
                done_day = parse_event_date(a.get("doneAt") or a.get("lastOpened"))
                mastery_map[aid] = {
                    "count": max(1, int(a.get("readCount") or 1)),
                    "latest": "ok",
                    "green_streak": 3,
                    "solid": True,
                    "last_date": done_day.isoformat() if done_day else "",
                    "days_ago": (today - done_day).days if done_day else None,
                    "due": False,
                    "overdue_days": None,
                }
        now_ms = datetime.combine(today, datetime.max.time()).timestamp() * 1000
        for idx, mk in enumerate(marks):
            if not isinstance(mk, dict):
                continue
            nxt = mk.get("nextReview")
            if isinstance(nxt, (int, float)) and nxt <= now_ms:
                mk_id = str(mk.get("id") or f"mark-{idx}")
                mastery_map[f"mark:{mk_id}"] = {
                    "count": 1,
                    "latest": "half",
                    "green_streak": 0,
                    "solid": False,
                    "last_date": "",
                    "days_ago": 0,
                    "due": True,
                    "overdue_days": 0,
                }

    return events, mastery_map, notes_count


def summarize_web_activity(
    obsidian_root: Path,
    start_day: date,
    end_day: date,
    today: Optional[date] = None,
    due_limit: int = 30,
) -> Dict[str, Any]:
    """汇总 [start_day, end_day] 窗口内及全量的 11408 刷题网站数据。"""
    ref_today = today or end_day
    available = has_web_suite_data(obsidian_root)
    if not available:
        return {
            "available": False,
            "period": {"start": start_day.isoformat(), "end": end_day.isoformat()},
            "period_totals": {
                "attempts": 0,
                "ok": 0,
                "half": 0,
                "bad": 0,
                "duration_sec": 0,
                "by_subject": {},
                "by_site": {},
            },
            "overall": {
                "done": 0,
                "solid": 0,
                "due": 0,
                "weak": 0,
                "notes": 0,
                "due_by_subject": {},
            },
            "due_items": [],
            "weak_signals": [],
            "pending_wrong_queue": {"count": 0, "items": []},
            "recent_paper_attempts": [],
            "time_ledger": {
                "period_by_chapter": [],
                "period_by_topic": [],
                "overall_by_chapter": [],
                "overall_by_topic": [],
                "overall_duration_sec": 0,
                "overall_timed_attempts": 0,
                "overall_avg_sec": 0,
                "overall_overtime_count": 0,
                "overall_overtime_ok_count": 0,
            },
        }

    store = load_wall_store(obsidian_root)
    tax_idx = _load_taxonomy_index()
    period_attempts = 0
    period_ok = 0
    period_half = 0
    period_bad = 0
    period_dur = 0
    by_subject: Dict[str, Dict[str, int]] = {}
    by_site: Dict[str, Dict[str, Any]] = {}

    overall_done = 0
    overall_solid = 0
    overall_due = 0
    overall_weak = 0
    overall_notes = 0
    due_by_subject: Dict[str, int] = defaultdict(int)
    due_items: List[Dict[str, Any]] = []
    bad_counter: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    overtime_ok_items: List[Dict[str, Any]] = []
    period_timed = 0

    period_ch_buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    period_tp_buckets: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    overall_ch_buckets: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    overall_tp_buckets: Dict[Tuple[str, str, str, str], Dict[str, Any]] = {}
    overall_dur_total = 0
    overall_timed_total = 0
    overall_ot_total = 0
    overall_ot_ok_total = 0

    def _acc_ledger(ch_map: Dict, tp_map: Dict, info: Dict[str, str], res: str, weight: int, ot_eval: Dict[str, Any]) -> None:
        ck = (info["subject"], info["module"], info["chapter"])
        cb = ch_map.setdefault(ck, {
            "subject": info["subject"],
            "module": info["module"],
            "chapter": info["chapter"],
            "attempts": 0,
            "ok": 0,
            "half": 0,
            "bad": 0,
            "duration_sec": 0,
            "timed_attempts": 0,
            "overtime_count": 0,
            "overtime_ok_count": 0,
        })
        tk = (info["subject"], info["module"], info["chapter"], info["topic_id"] or info["topic"])
        tb = tp_map.setdefault(tk, {
            "subject": info["subject"],
            "module": info["module"],
            "chapter": info["chapter"],
            "topic_id": info["topic_id"],
            "topic": info["topic"],
            "attempts": 0,
            "ok": 0,
            "half": 0,
            "bad": 0,
            "duration_sec": 0,
            "timed_attempts": 0,
            "overtime_count": 0,
            "overtime_ok_count": 0,
        })
        for b in (cb, tb):
            b["attempts"] += weight
            if res == "ok":
                b["ok"] += weight
            elif res == "half":
                b["half"] += weight
            elif res == "bad":
                b["bad"] += weight
            if ot_eval["valid"]:
                b["duration_sec"] += ot_eval["sec"]
                b["timed_attempts"] += 1
                if ot_eval["overtime"]:
                    b["overtime_count"] += 1
                    if res == "ok":
                        b["overtime_ok_count"] += 1

    def _finalize_ledger(bucket_map: Dict) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for b in bucket_map.values():
            att = b["attempts"]
            timed = b["timed_attempts"]
            row = dict(b)
            row["accuracy_pct"] = round(b["ok"] / att * 100.0, 1) if att else 0.0
            row["avg_sec"] = round(b["duration_sec"] / timed) if timed else 0
            row["overtime_rate_pct"] = round(b["overtime_count"] / timed * 100.0, 1) if timed else 0.0
            rows.append(row)
        rows.sort(key=lambda x: (-x["duration_sec"], -x["attempts"], x["subject"], x["module"], x["chapter"]))
        return rows

    for storage_key, state in store.items():
        meta = SITE_META[storage_key]
        subj = meta["subject"]
        events, mastery_map, notes_cnt = _extract_site_events_and_mastery(storage_key, state, ref_today)
        overall_notes += notes_cnt

        s_att = s_ok = s_half = s_bad = s_dur = s_timed = s_ot_ok = 0
        for ev in events:
            weight = int(ev.get("question_count") or 1)
            raw_dur = int(ev.get("duration_sec") or 0)
            ot_eval = evaluate_overtime(subj, raw_dur, ev.get("title", ""), ev.get("qid", ""))
            res = ev["res"]
            tax_info = _resolve_event_taxonomy(ev, tax_idx)
            _acc_ledger(overall_ch_buckets, overall_tp_buckets, tax_info, res, weight, ot_eval)
            if ot_eval["valid"]:
                overall_dur_total += ot_eval["sec"]
                overall_timed_total += 1
                if ot_eval["overtime"]:
                    overall_ot_total += 1
                    if res == "ok":
                        overall_ot_ok_total += 1

            ev_day = ev.get("date")
            if ev_day is None or not (start_day <= ev_day <= end_day):
                continue
            _acc_ledger(period_ch_buckets, period_tp_buckets, tax_info, res, weight, ot_eval)
            s_att += weight
            if ot_eval["valid"]:
                s_dur += raw_dur
                s_timed += 1
            if res == "ok":
                s_ok += weight
                if ot_eval["overtime"]:
                    s_ot_ok += 1
                    overtime_ok_items.append({
                        "subject": subj,
                        "site_id": meta["site_id"],
                        "site_label": meta["label"],
                        "qid": ev["qid"],
                        "title": ev["title"],
                        "chapter": tax_info["chapter"],
                        "topic": tax_info["topic"],
                        "duration_sec": raw_dur,
                        "budget_sec": ot_eval["budget_sec"],
                        "date": ev_day.isoformat(),
                    })
            elif res == "half":
                s_half += weight
            elif res == "bad":
                s_bad += weight
                bkey = (subj, meta["site_id"], ev["qid"])
                rec = bad_counter.setdefault(bkey, {
                    "subject": subj,
                    "site_id": meta["site_id"],
                    "site_label": meta["label"],
                    "qid": ev["qid"],
                    "title": ev["title"],
                    "bad_count": 0,
                    "last_date": ev_day.isoformat(),
                })
                rec["bad_count"] += 1
                if ev_day.isoformat() > rec["last_date"]:
                    rec["last_date"] = ev_day.isoformat()

        if s_att > 0:
            period_attempts += s_att
            period_ok += s_ok
            period_half += s_half
            period_bad += s_bad
            period_dur += s_dur
            period_timed += s_timed
            sub_bucket = by_subject.setdefault(
                subj, {"attempts": 0, "ok": 0, "half": 0, "bad": 0, "duration_sec": 0, "timed_attempts": 0, "overtime_ok": 0}
            )
            sub_bucket["attempts"] += s_att
            sub_bucket["ok"] += s_ok
            sub_bucket["half"] += s_half
            sub_bucket["bad"] += s_bad
            sub_bucket["duration_sec"] += s_dur
            sub_bucket["timed_attempts"] += s_timed
            sub_bucket["overtime_ok"] += s_ot_ok
            by_site[meta["site_id"]] = {
                "label": meta["label"],
                "subject": subj,
                "attempts": s_att,
                "ok": s_ok,
                "half": s_half,
                "bad": s_bad,
                "duration_sec": s_dur,
                "timed_attempts": s_timed,
                "avg_sec": round(s_dur / s_timed) if s_timed else 0,
                "overtime_ok": s_ot_ok,
            }

        for qid, m in mastery_map.items():
            overall_done += 1
            if m["solid"]:
                overall_solid += 1
            if m["latest"] in {"bad", "half"}:
                overall_weak += 1
            if m["due"]:
                overall_due += 1
                due_by_subject[subj] += 1
                due_items.append({
                    "subject": subj,
                    "site_key": storage_key,
                    "site_id": meta["site_id"],
                    "site_label": meta["label"],
                    "qid": qid,
                    "latest": m["latest"],
                    "green_streak": m["green_streak"],
                    "last_date": m["last_date"],
                    "overdue_days": m["overdue_days"] or 0,
                })

    due_items.sort(key=lambda x: (0 if x["latest"] == "bad" else (1 if x["latest"] == "half" else 2), -x["overdue_days"], x["subject"], x["qid"]))

    # Weak signals: questions missed >=2 times in period, or site-level high error cluster (>=3 bad in period)
    weak_signals: List[Dict[str, Any]] = []
    for item in sorted(bad_counter.values(), key=lambda x: (-x["bad_count"], x["subject"], x["qid"])):
        if item["bad_count"] >= 2:
            weak_signals.append({"reason": "web_repeated_wrong", **item})
    for site_id, info in by_site.items():
        if info["bad"] >= 3:
            weak_signals.append({
                "reason": "web_site_error_cluster",
                "subject": info["subject"],
                "site_id": site_id,
                "site_label": info["label"],
                "bad_count": info["bad"],
                "attempts": info["attempts"],
            })

    for sb in by_subject.values():
        sb["avg_sec"] = round(sb["duration_sec"] / sb["timed_attempts"]) if sb["timed_attempts"] else 0

    for ot in overtime_ok_items[:10]:
        weak_signals.append({"reason": "web_overtime_ok", **ot})

    queue_all = load_wrong_queue(obsidian_root)
    pending_q = [q for q in queue_all if q.get("status", "pending") == "pending"]
    paper_attempts = load_paper_attempts(obsidian_root, start_day=start_day - timedelta(days=7), end_day=end_day)

    return {
        "available": True,
        "period": {"start": start_day.isoformat(), "end": end_day.isoformat()},
        "period_totals": {
            "attempts": period_attempts,
            "ok": period_ok,
            "half": period_half,
            "bad": period_bad,
            "duration_sec": period_dur,
            "timed_attempts": period_timed,
            "avg_sec": round(period_dur / period_timed) if period_timed else 0,
            "overtime_ok_count": len(overtime_ok_items),
            "by_subject": by_subject,
            "by_site": by_site,
        },
        "overtime_ok_items": overtime_ok_items[:20],
        "overall": {
            "done": overall_done,
            "solid": overall_solid,
            "due": overall_due,
            "weak": overall_weak,
            "notes": overall_notes,
            "due_by_subject": dict(due_by_subject),
        },
        "due_items": due_items[:due_limit],
        "weak_signals": weak_signals[:20],
        "pending_wrong_queue": {
            "count": len(pending_q),
            "items": [
                {
                    "id": q.get("id", ""),
                    "subject": q.get("subject", ""),
                    "source": q.get("source", ""),
                    "site_key": q.get("site_key", ""),
                    "site_qid": q.get("site_qid", ""),
                    "created_at": q.get("created_at", ""),
                }
                for q in pending_q[:10]
            ],
        },
        "recent_paper_attempts": paper_attempts[:10],
        "time_ledger": {
            "period_by_chapter": _finalize_ledger(period_ch_buckets),
            "period_by_topic": _finalize_ledger(period_tp_buckets),
            "overall_by_chapter": _finalize_ledger(overall_ch_buckets),
            "overall_by_topic": _finalize_ledger(overall_tp_buckets),
            "overall_duration_sec": overall_dur_total,
            "overall_timed_attempts": overall_timed_total,
            "overall_avg_sec": round(overall_dur_total / overall_timed_total) if overall_timed_total else 0,
            "overall_overtime_count": overall_ot_total,
            "overall_overtime_ok_count": overall_ot_ok_total,
        },
    }


def _fmt_duration(sec: int) -> str:
    if sec <= 0:
        return ""
    mins = max(1, round(sec / 60))
    if mins < 60:
        return f"{mins} 分钟"
    return f"{mins // 60} 小时 {mins % 60} 分"


def _fmt_sec_short(sec: int) -> str:
    if sec <= 0:
        return ""
    m, r = divmod(int(sec), 60)
    return f"{m}分{r:02d}秒" if m else f"{r}秒"


def render_today_web_practice_section(summary: Dict[str, Any]) -> str:
    """渲染 log_progress.py 的「## 网页刷题记录」区块；无今日网页刷题时返回空串。"""
    if not summary.get("available"):
        return ""
    totals = summary.get("period_totals") or {}
    attempts = int(totals.get("attempts") or 0)
    if attempts <= 0:
        return ""
    ok = int(totals.get("ok") or 0)
    half = int(totals.get("half") or 0)
    bad = int(totals.get("bad") or 0)
    dur_txt = _fmt_duration(int(totals.get("duration_sec") or 0))
    avg_txt = _fmt_sec_short(int(totals.get("avg_sec") or 0))
    ot_cnt = int(totals.get("overtime_ok_count") or 0)
    acc = (ok / attempts * 100.0) if attempts else 0.0
    overall = summary.get("overall") or {}
    time_tail = ""
    if dur_txt:
        time_tail = f"，网页计时 {dur_txt}" + (f"（均时 {avg_txt}）" if avg_txt else "")
    if ot_cnt:
        time_tail += f"，⏱ 做对但超时 **{ot_cnt}** 题"
    lines = [
        "## 网页刷题记录",
        f"- 今日 11408 刷题网站累计：**{attempts} 题/项**（🟢 {ok} / 🟡 {half} / 🔴 {bad}，独立正确率 {acc:.1f}%）{time_tail}",
    ]
    for site_id, info in sorted((totals.get("by_site") or {}).items()):
        s_dur = _fmt_duration(int(info.get("duration_sec") or 0))
        s_avg = _fmt_sec_short(int(info.get("avg_sec") or 0))
        s_ot = int(info.get("overtime_ok") or 0)
        extra = []
        if s_dur:
            extra.append(f"{s_dur}" + (f"/均{s_avg}" if s_avg else ""))
        if s_ot:
            extra.append(f"超时{s_ot}题")
        lines.append(
            f"- {info['label']}（{info['subject']}）：{info['attempts']} 题"
            f"（🟢{info['ok']} / 🟡{info['half']} / 🔴{info['bad']}）"
            + (f" · {' · '.join(extra)}" if extra else "")
        )
    due_cnt = int(overall.get("due") or 0)
    q_cnt = int((summary.get("pending_wrong_queue") or {}).get("count") or 0)
    ch_rows = [
        r for r in ((summary.get("time_ledger") or {}).get("period_by_chapter") or [])
        if int(r.get("duration_sec") or 0) > 0
    ]
    if ch_rows:
        ch_parts = []
        for r in ch_rows[:6]:
            avg_s = _fmt_sec_short(int(r.get("avg_sec") or 0))
            ot_n = int(r.get("overtime_count") or 0)
            ch_parts.append(
                f"{r['module']}·{r['chapter']} {_fmt_duration(int(r['duration_sec']))}"
                + (f"/均{avg_s}" if avg_s else "")
                + (f"/超时{ot_n}" if ot_n else "")
            )
        lines.append(f"- 今日章节耗时分布：{'；'.join(ch_parts)}")
    if due_cnt or q_cnt:
        lines.append(f"- 网站当前待办：到期复刷 **{due_cnt}** 题 · 待讲错题队列 **{q_cnt}** 题")
    return "\n".join(lines)


def render_recap_web_section(summary: Dict[str, Any]) -> str:
    """渲染 build_recap.py 的周期网页刷题汇总区块；无活跃时返回空串。"""
    if not summary.get("available"):
        return ""
    totals = summary.get("period_totals") or {}
    attempts = int(totals.get("attempts") or 0)
    if attempts <= 0:
        return ""
    ok = int(totals.get("ok") or 0)
    half = int(totals.get("half") or 0)
    bad = int(totals.get("bad") or 0)
    dur_txt = _fmt_duration(int(totals.get("duration_sec") or 0))
    ot_cnt = int(totals.get("overtime_ok_count") or 0)
    acc = (ok / attempts * 100.0) if attempts else 0.0
    overall = summary.get("overall") or {}
    lines = [
        "## 网页刷题统计（11408 网站同步）",
        f"- 周期刷题总量：**{attempts} 题/项**（🟢 {ok} / 🟡 {half} / 🔴 {bad}，正确率 {acc:.1f}%）"
        + (f" · 网页计时 {dur_txt}" if dur_txt else "")
        + (f" · ⏱ 做对但超时 **{ot_cnt}** 题" if ot_cnt else ""),
        f"- 全站累计：已做 **{overall.get('done', 0)}** · 3绿稳固 **{overall.get('solid', 0)}** · 当前到期 **{overall.get('due', 0)}** · 离线笔记 **{overall.get('notes', 0)}**",
    ]
    for subj, info in sorted((totals.get("by_subject") or {}).items()):
        s_acc = (info["ok"] / info["attempts"] * 100.0) if info["attempts"] else 0.0
        s_avg = _fmt_sec_short(int(info.get("avg_sec") or 0))
        s_ot = int(info.get("overtime_ok") or 0)
        tail = (f"，均时 {s_avg}" if s_avg else "") + (f"，做对超时 {s_ot} 题" if s_ot else "")
        lines.append(
            f"- {subj}：{info['attempts']} 题（🟢{info['ok']} / 🟡{info['half']} / 🔴{info['bad']}，正确率 {s_acc:.1f}%{tail}）"
        )
    ledger = summary.get("time_ledger") or {}
    ch_rows = [r for r in (ledger.get("period_by_chapter") or []) if int(r.get("duration_sec") or 0) > 0]
    if ch_rows:
        lines.extend([
            "",
            "### 章节耗时与控速分布（周期 Top 10）",
            "| 科目 / 模块 | 章节 | 累计耗时 | 计时题次 | 单题均时 | 正确率 | 超时率（做对超时） |",
            "|---|---|---:|---:|---:|---:|---:|",
        ])
        for r in ch_rows[:10]:
            ot_txt = f"{r['overtime_rate_pct']:.0f}% ({r['overtime_count']}次" + (f", 对但慢{r['overtime_ok_count']}" if r.get("overtime_ok_count") else "") + ")"
            lines.append(
                f"| {r['subject']} · {r['module']} | {r['chapter']} | {_fmt_duration(int(r['duration_sec']))} | "
                f"{r['timed_attempts']} | {_fmt_sec_short(int(r['avg_sec'])) or '—'} | {r['accuracy_pct']:.1f}% | {ot_txt} |"
            )
    tp_rows = [r for r in (ledger.get("period_by_topic") or []) if int(r.get("duration_sec") or 0) > 0 and r.get("topic")]
    if tp_rows:
        lines.extend([
            "",
            "### 专题耗时 Top 8（按投入时长）",
            "| 科目 | 专题 / 考点 | 累计耗时 | 单题均时 | 正确率 | 超时 |",
            "|---|---|---:|---:|---:|---:|",
        ])
        for r in tp_rows[:8]:
            ot_txt = f"{r['overtime_count']}次" + (f" (对但慢{r['overtime_ok_count']})" if r.get("overtime_ok_count") else "") if r.get("overtime_count") else "0"
            lines.append(
                f"| {r['subject']} · {r['module']} | {r['topic']} | {_fmt_duration(int(r['duration_sec']))} | "
                f"{_fmt_sec_short(int(r['avg_sec'])) or '—'} | {r['accuracy_pct']:.1f}% | {ot_txt} |"
            )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="读取并汇总 11408 刷题网站同步数据")
    parser.add_argument("obsidian_root", nargs="?", default=None, help="Obsidian vault 根目录")
    parser.add_argument("--date", dest="target_date", help="统计截止日期 YYYY-MM-DD（默认今日）")
    parser.add_argument("--days", type=int, default=1, help="向前统计天数（默认 1，仅当天）")
    parser.add_argument("--today", help="SRS 到期计算参考日 YYYY-MM-DD")
    parser.add_argument("--due-limit", type=int, default=30, help="返回到期列表条数上限")
    args = parser.parse_args()
    try:
        if args.days < 1:
            raise ValueError("days 必须 >= 1")
        root = resolve_obsidian_root(args.obsidian_root)
        end_day = parse_today(args.target_date)
        start_day = end_day - timedelta(days=args.days - 1)
        ref_today = parse_today(args.today) if args.today else end_day
        summary = summarize_web_activity(root, start_day, end_day, today=ref_today, due_limit=args.due_limit)
    except (OSError, ValueError) as exc:
        json_error(str(exc))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

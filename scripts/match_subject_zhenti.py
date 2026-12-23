#!/usr/bin/env python3
"""408 / 政治 / 英语一 本地真题与教材语料检索工具（防幻觉核验）。

用法:
  python3 scripts/match_subject_zhenti.py [OBSIDIAN_ROOT] [408|政治|英语一] --query "关键词" [--year 2024] [--limit 5]
"""
import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from env_util import json_error, resolve_obsidian_root


Q408_SPLIT_RE = re.compile(r"^###\s*第\s*(\d{1,2})\s*题\s*$", re.M)


def _tokenize(text: str) -> List[str]:
    cleaned = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", " ", text or "").lower()
    tokens: List[str] = []
    for part in cleaned.split():
        if re.match(r"^[a-z0-9]+$", part):
            if len(part) >= 2:
                tokens.append(part)
        else:
            if len(part) >= 2:
                tokens.append(part)
            for i in range(len(part) - 1):
                tokens.append(part[i:i + 2])
    return list(dict.fromkeys(tokens))


def _score_text(query_tokens: List[str], query_raw: str, haystack: str) -> float:
    if not haystack:
        return 0.0
    low = haystack.lower()
    score = 0.0
    q_low = query_raw.strip().lower()
    if q_low and len(q_low) >= 2 and q_low in low:
        score += 10.0
    for tok in query_tokens:
        if tok in low:
            score += 2.0 if len(tok) >= 3 else 1.0
    return score


def search_408(obsidian_root: Path, query: str, year: Optional[int], limit: int) -> Dict[str, Any]:
    zhenti_dir = Path(obsidian_root) / "资料库" / "408" / "历年真题_MD"
    idx_dir = Path(obsidian_root) / "资料库" / "老汤教材索引"
    files = sorted(zhenti_dir.glob("20*.md")) if zhenti_dir.exists() else []
    if not files:
        return {"subject": "408", "corpus_available": False, "matches": [], "textbook_hits": []}

    q_toks = _tokenize(query)
    matches: List[Dict[str, Any]] = []
    for fp in files:
        m_y = re.match(r"^(20\d{2})\.md$", fp.name)
        if not m_y:
            continue
        f_year = int(m_y.group(1))
        if year and f_year != year:
            continue
        text = fp.read_text(encoding="utf-8", errors="replace")
        parts = Q408_SPLIT_RE.split(text)
        # parts: [preamble, num1, body1, num2, body2, ...]
        for i in range(1, len(parts) - 1, 2):
            qnum = int(parts[i])
            body = parts[i + 1].strip()
            sc = _score_text(q_toks, query, body)
            if sc <= 0:
                continue
            preview = re.sub(r"\s+", " ", body)[:220]
            matches.append({
                "score": round(sc, 2),
                "year": f_year,
                "number": qnum,
                "source": f"{f_year}年408真题 第{qnum}题",
                "file": str(fp.relative_to(obsidian_root)),
                "stem_preview": preview,
            })
    matches.sort(key=lambda x: (-x["score"], -x["year"], x["number"]))

    tb_hits: List[Dict[str, Any]] = []
    if idx_dir.exists():
        for fp in sorted(idx_dir.glob("*.md")):
            for lineno, line in enumerate(fp.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                sc = _score_text(q_toks, query, line)
                if sc >= 4.0:
                    tb_hits.append({
                        "score": round(sc, 2),
                        "file": fp.name,
                        "line": lineno,
                        "snippet": line.strip()[:160],
                    })
        tb_hits.sort(key=lambda x: -x["score"])

    return {
        "subject": "408",
        "corpus_available": True,
        "matches": matches[:limit],
        "textbook_hits": tb_hits[:5],
    }


def search_politics(obsidian_root: Path, query: str, year: Optional[int], limit: int) -> Dict[str, Any]:
    fp = Path(obsidian_root) / "资料库" / "政治" / "历年真题_MD" / "politics_zhenti_2010_2026.json"
    if not fp.exists():
        return {"subject": "政治", "corpus_available": False, "matches": []}
    data = json.loads(fp.read_text(encoding="utf-8"))
    questions = data.get("questions") if isinstance(data, dict) else []
    q_toks = _tokenize(query)
    matches = []
    for q in questions:
        if not isinstance(q, dict):
            continue
        q_year = int(q.get("year") or 0)
        if year and q_year != year:
            continue
        hay = " ".join([
            str(q.get("subject") or ""),
            str(q.get("topic") or ""),
            str(q.get("knowledgePoint") or ""),
            str(q.get("stem") or ""),
            str(q.get("material") or ""),
            str(q.get("shortHint") or ""),
        ])
        sc = _score_text(q_toks, query, hay)
        if sc <= 0:
            continue
        stem = str(q.get("stem") or q.get("material") or "")
        matches.append({
            "score": round(sc, 2),
            "id": str(q.get("id") or ""),
            "year": q_year,
            "number": q.get("number"),
            "type": str(q.get("type") or ""),
            "module": str(q.get("subject") or ""),
            "topic": str(q.get("topic") or ""),
            "knowledge_point": str(q.get("knowledgePoint") or ""),
            "answer": q.get("answer"),
            "stem_preview": re.sub(r"\s+", " ", stem)[:220],
        })
    matches.sort(key=lambda x: (-x["score"], -x["year"], int(x.get("number") or 0)))
    return {"subject": "政治", "corpus_available": True, "matches": matches[:limit]}


def search_english1(obsidian_root: Path, query: str, year: Optional[int], limit: int) -> Dict[str, Any]:
    fp = Path(obsidian_root) / "资料库" / "英语一" / "历年真题_MD" / "english1_zhenti_2005_2026.json"
    if not fp.exists():
        return {"subject": "英语一", "corpus_available": False, "matches": []}
    data = json.loads(fp.read_text(encoding="utf-8"))
    questions = data.get("questions") if isinstance(data, dict) else []
    passages = data.get("passages") if isinstance(data, dict) and isinstance(data.get("passages"), dict) else {}
    q_toks = _tokenize(query)
    matches = []
    for q in questions:
        if not isinstance(q, dict):
            continue
        q_year = int(q.get("year") or 0)
        if year and q_year != year:
            continue
        pid = str(q.get("pid") or "")
        p_obj = passages.get(pid) if isinstance(passages.get(pid), dict) else {}
        hay = " ".join([
            str(q.get("secName") or ""),
            str(q.get("passageTitle") or ""),
            str(q.get("topicName") or ""),
            str(q.get("stem") or ""),
            str(p_obj.get("title") or ""),
        ])
        sc = _score_text(q_toks, query, hay)
        if sc <= 0:
            continue
        matches.append({
            "score": round(sc, 2),
            "id": str(q.get("id") or ""),
            "year": q_year,
            "num": q.get("num"),
            "section": str(q.get("secName") or ""),
            "passage_title": str(q.get("passageTitle") or ""),
            "topic": str(q.get("topicName") or ""),
            "answer": q.get("answer"),
            "stem_preview": re.sub(r"\s+", " ", str(q.get("stem") or ""))[:220],
        })
    matches.sort(key=lambda x: (-x["score"], -x["year"], int(x.get("num") or 0)))
    return {"subject": "英语一", "corpus_available": True, "matches": matches[:limit]}


def main() -> None:
    parser = argparse.ArgumentParser(description="检索 408 / 政治 / 英语一 本地真题库")
    parser.add_argument("arg1", help="Obsidian vault 根目录 或 科目（408|政治|英语一）")
    parser.add_argument("arg2", nargs="?", default=None, help="科目（当首参为 vault 根目录时）")
    parser.add_argument("--query", required=True, help="检索关键词或题干片段")
    parser.add_argument("--year", type=int, default=None, help="限定年份")
    parser.add_argument("--limit", type=int, default=5, help="返回条数上限")
    args = parser.parse_args()

    subjects = {"408", "政治", "英语一", "英语"}
    if args.arg2 is None and args.arg1 in subjects:
        root_arg = None
        subject = "英语一" if args.arg1 == "英语" else args.arg1
    else:
        root_arg = args.arg1
        subject = "英语一" if args.arg2 == "英语" else (args.arg2 or "")

    try:
        root = resolve_obsidian_root(root_arg)
        if subject == "408":
            res = search_408(root, args.query, args.year, args.limit)
        elif subject == "政治":
            res = search_politics(root, args.query, args.year, args.limit)
        elif subject == "英语一":
            res = search_english1(root, args.query, args.year, args.limit)
        else:
            raise ValueError(f"不支持的科目: {subject}（支持 408 / 政治 / 英语一）")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        json_error(str(exc))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""管理 11408 刷题网站一键送入的待讲错题队列（OBSIDIAN_ROOT/学习数据/wrong_queue.json）。"""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from env_util import atomic_write, json_error, resolve_obsidian_root


QUEUE_REL = Path("学习数据") / "wrong_queue.json"


def queue_path(obsidian_root: Path) -> Path:
    return Path(obsidian_root) / QUEUE_REL


def read_queue(obsidian_root: Path) -> Dict[str, Any]:
    path = queue_path(obsidian_root)
    if not path.exists():
        return {"schema": "kaoyan_wrong_queue_v1", "updated_at": "", "items": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return {"schema": "kaoyan_wrong_queue_v1", "updated_at": "", "items": []}
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return {"schema": "kaoyan_wrong_queue_v1", "updated_at": "", "items": []}
    return data


def write_queue(obsidian_root: Path, data: Dict[str, Any]) -> Path:
    path = queue_path(obsidian_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "kaoyan_wrong_queue_v1",
        "updated_at": datetime.now().isoformat(timespec="seconds"),
        "items": data.get("items", []),
    }
    atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return path


def _make_item_id(subject: str, site_key: str, site_qid: str, source: str, stem: str) -> str:
    if site_key and site_qid:
        raw = f"{site_key}:{site_qid}"
    else:
        raw = f"{subject}|{source}|{stem[:120]}"
    digest = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]
    return f"wq-{digest}"


def enqueue_item(
    obsidian_root: Path,
    subject: str,
    source: str,
    stem: str,
    site_key: str = "",
    site_qid: str = "",
    options: Optional[List[str]] = None,
    answer: str = "",
    user_answer: str = "",
    error_hint: str = "",
    chapter: str = "",
    question_number: str = "",
) -> Dict[str, Any]:
    data = read_queue(obsidian_root)
    items: List[Dict[str, Any]] = data["items"]
    item_id = _make_item_id(subject, site_key, site_qid, source, stem)
    now_iso = datetime.now().isoformat(timespec="seconds")

    for existing in items:
        if existing.get("id") == item_id:
            # Refresh note/hint and re-open if previously dismissed
            if error_hint:
                existing["error_hint"] = error_hint
            if user_answer:
                existing["user_answer"] = user_answer
            if existing.get("status") == "dismissed":
                existing["status"] = "pending"
            existing["updated_at"] = now_iso
            write_queue(obsidian_root, data)
            return {"action": "updated", "item": existing}

    item = {
        "id": item_id,
        "status": "pending",
        "created_at": now_iso,
        "updated_at": now_iso,
        "subject": subject.strip() or "数学一",
        "source": source.strip(),
        "chapter": chapter.strip(),
        "question_number": str(question_number or "").strip(),
        "site_key": site_key.strip(),
        "site_qid": site_qid.strip(),
        "site_ref": f"{site_key.strip()}:{site_qid.strip()}" if site_key.strip() and site_qid.strip() else "",
        "stem": stem.strip(),
        "options": options or [],
        "answer": answer.strip(),
        "user_answer": user_answer.strip(),
        "error_hint": error_hint.strip(),
    }
    items.append(item)
    write_queue(obsidian_root, data)
    return {"action": "created", "item": item}


def mark_item(
    obsidian_root: Path,
    item_id: str,
    status: str,
    qid: str = "",
    card_path: str = "",
    reason: str = "",
) -> Dict[str, Any]:
    data = read_queue(obsidian_root)
    now_iso = datetime.now().isoformat(timespec="seconds")
    for item in data["items"]:
        if item.get("id") == item_id:
            item["status"] = status
            item["updated_at"] = now_iso
            if qid:
                item["archived_qid"] = qid
            if card_path:
                item["archived_card_path"] = card_path
            if reason:
                item["dismiss_reason"] = reason
            write_queue(obsidian_root, data)
            return {"updated": True, "item": item}
    raise ValueError(f"未找到队列项: {item_id}")


def list_items(obsidian_root: Path, status: str = "pending", subject: str = "") -> Dict[str, Any]:
    data = read_queue(obsidian_root)
    all_items = data["items"]
    filtered = []
    for item in all_items:
        if status != "all" and item.get("status", "pending") != status:
            continue
        if subject and item.get("subject") != subject:
            continue
        filtered.append(item)
    return {
        "path": str(queue_path(obsidian_root)),
        "total": len(all_items),
        "pending_count": sum(1 for x in all_items if x.get("status", "pending") == "pending"),
        "done_count": sum(1 for x in all_items if x.get("status") == "done"),
        "count": len(filtered),
        "items": filtered,
    }


def clear_items(obsidian_root: Path, status: str = "done") -> Dict[str, Any]:
    data = read_queue(obsidian_root)
    before = len(data["items"])
    if status == "all":
        data["items"] = []
    else:
        data["items"] = [x for x in data["items"] if x.get("status", "pending") != status]
    removed = before - len(data["items"])
    write_queue(obsidian_root, data)
    return {"removed": removed, "remaining": len(data["items"])}


def main() -> None:
    parser = argparse.ArgumentParser(description="管理待讲错题队列")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="查看待讲错题队列")
    p_list.add_argument("obsidian_root", nargs="?", default=None)
    p_list.add_argument("--status", default="pending", choices=["pending", "done", "dismissed", "all"])
    p_list.add_argument("--subject", default="")

    p_enq = sub.add_parser("enqueue", help="加入待讲错题队列")
    p_enq.add_argument("obsidian_root", nargs="?", default=None)
    p_enq.add_argument("--subject", required=True)
    p_enq.add_argument("--source", required=True)
    p_enq.add_argument("--stem", required=True)
    p_enq.add_argument("--site-key", default="")
    p_enq.add_argument("--site-qid", default="")
    p_enq.add_argument("--option", action="append", default=[])
    p_enq.add_argument("--answer", default="")
    p_enq.add_argument("--user-answer", default="")
    p_enq.add_argument("--error-hint", default="")
    p_enq.add_argument("--chapter", default="")
    p_enq.add_argument("--question-number", default="")

    p_done = sub.add_parser("done", help="标记为已归档入库")
    p_done.add_argument("obsidian_root", nargs="?", default=None)
    p_done.add_argument("--id", required=True)
    p_done.add_argument("--qid", default="")
    p_done.add_argument("--card-path", default="")

    p_dis = sub.add_parser("dismiss", help="忽略队列项")
    p_dis.add_argument("obsidian_root", nargs="?", default=None)
    p_dis.add_argument("--id", required=True)
    p_dis.add_argument("--reason", default="")

    p_clr = sub.add_parser("clear", help="清理队列")
    p_clr.add_argument("obsidian_root", nargs="?", default=None)
    p_clr.add_argument("--status", default="done", choices=["done", "dismissed", "all"])

    args = parser.parse_args()
    try:
        root = resolve_obsidian_root(args.obsidian_root)
        if args.cmd == "list":
            res = list_items(root, status=args.status, subject=args.subject)
        elif args.cmd == "enqueue":
            res = enqueue_item(
                root,
                subject=args.subject,
                source=args.source,
                stem=args.stem,
                site_key=args.site_key,
                site_qid=args.site_qid,
                options=args.option,
                answer=args.answer,
                user_answer=args.user_answer,
                error_hint=args.error_hint,
                chapter=args.chapter,
                question_number=args.question_number,
            )
        elif args.cmd == "done":
            res = mark_item(root, args.id, "done", qid=args.qid, card_path=args.card_path)
        elif args.cmd == "dismiss":
            res = mark_item(root, args.id, "dismissed", reason=args.reason)
        else:
            res = clear_items(root, status=args.status)
    except (OSError, ValueError) as exc:
        json_error(str(exc))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""测试 Obsidian 错题本与 11408 刷题网站索引、双向历史同步及 81 黄金题型直链映射。"""
import json

from helpers import run_script


def _create_sample_408_card(vault_root):
    card_dir = vault_root / "错题本" / "408" / "数据结构" / "06第六章查找" / "05B树与B+树"
    card_dir.mkdir(parents=True, exist_ok=True)
    card_path = card_dir / "B树插入分裂-2020年408真题第41题-qid-aabbccddeeff.md"
    card_path.write_text(
        """---
subject: 408
topic: B树插入分裂
source: 2020年408真题 第41题
question_id: qid-aabbccddeeff
question_number: 41
status: 不会
first_wrong_at: 2026-12-10
last_review_at: 2026-12-10
review_interval: 1
next_review: 2026-12-11
---

# 错题卡：B树插入分裂

#status/不会

### 题目
测试题面

### 历史记录
- 2026-12-10 - 不会 - 首次归档
""",
        encoding="utf-8",
    )
    return card_path


def test_index_and_idempotent_sync_from_web(vault_root):
    card_path = _create_sample_408_card(vault_root)

    # Write matching 408 wall state with 3 consecutive greens
    ws = vault_root / "学习数据" / "wall_store"
    ws.mkdir(parents=True, exist_ok=True)
    wall_state = {
        "marks": {"2020-41": "ok"},
        "logs": {
            "2020-41": [
                {"res": "ok", "ts": "2026-12-15T10:00:00"},
                {"res": "ok", "ts": "2026-12-18T10:00:00"},
                {"res": "ok", "ts": "2026-12-22T10:00:00"},
            ]
        },
        "notes": {},
    }
    (ws / "cs408_wall_v2_state.json").write_text(
        json.dumps({"key": "cs408_wall_v2_state", "value": json.dumps(wall_state)}),
        encoding="utf-8",
    )

    # Index finds card & matches ref
    rc, out, err = run_script("sync_site_state.py", ["index", str(vault_root)])
    assert rc == 0, err
    idx = json.loads(out)
    assert idx["total_cards"] == 1
    assert "cs408_wall_v2_state:2020-41" in idx["by_ref"]

    # Dry-run does not mutate card
    rc, out, err = run_script("sync_site_state.py", ["sync", str(vault_root), "--today", "2026-12-23"])
    assert rc == 0, err
    dry = json.loads(out)
    assert dry["apply"] is False
    assert dry["updated_cards"] == 1
    assert dry["changes"][0]["passed"] is True
    assert "2026-12-22" not in card_path.read_text(encoding="utf-8")

    # Apply writes entries and sets status/site_ref
    rc, out, err = run_script("sync_site_state.py", ["sync", str(vault_root), "--today", "2026-12-23", "--apply"])
    assert rc == 0, err
    applied = json.loads(out)
    assert applied["updated_cards"] == 1
    updated_text = card_path.read_text(encoding="utf-8")
    assert "2026-12-22 - 会 - 同步自 408真题墙与老汤题库" in updated_text
    assert "site_ref: cs408_wall_v2_state:2020-41" in updated_text
    assert "#status/会" in updated_text

    # Second apply is strictly idempotent (0 updates)
    rc, out, err = run_script("sync_site_state.py", ["sync", str(vault_root), "--today", "2026-12-23", "--apply"])
    assert rc == 0, err
    assert json.loads(out)["updated_cards"] == 0


def test_math_hub_link_matching(tmp_path):
    tax_dir = tmp_path / "数学一全库专题中枢" / "data"
    tax_dir.mkdir(parents=True)
    (tax_dir / "taxonomy.json").write_text(
        json.dumps([
            {"id": "gs-1.2", "sub": "gs", "ch_no": 1, "ch": "函数、极限、连续", "code": "1.2", "name": "无穷小量的比较与定阶"},
            {"id": "gs-1.4", "sub": "gs", "ch_no": 1, "ch": "函数、极限、连续", "code": "1.4", "name": "数列极限的计算与证明（递推/单调有界/夹逼）"},
        ], ensure_ascii=False),
        encoding="utf-8",
    )
    rc, out, err = run_script("sync_site_state.py", [
        "hub-link", "--topic", "递推数列单调有界求极限", "--chapter", "函数极限", "--site-root", str(tmp_path)
    ])
    assert rc == 0, err
    res = json.loads(out)
    assert res["available"] is True
    assert res["matches"][0]["id"] == "gs-1.4"
    assert "#topic=gs-1.4" in res["matches"][0]["url"]

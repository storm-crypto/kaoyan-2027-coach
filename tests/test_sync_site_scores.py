"""test sync_site_scores.py: 11408 五大考卷成绩登记册 -> Obsidian 成绩记录与档案自动同步。"""
import json
from pathlib import Path

from helpers import run_script
from score_record_lib import parse_score_record


def _write_score_book(vault_root: Path, records: list) -> None:
    ws = vault_root / "学习数据" / "wall_store"
    ws.mkdir(parents=True, exist_ok=True)
    envelope = {
        "key": "kaoyan_exam_scores_v1",
        "updated_at": "2026-12-26T20:00:00",
        "value": json.dumps({"version": 1, "records": records}, ensure_ascii=False),
    }
    (ws / "kaoyan_exam_scores_v1.json").write_text(json.dumps(envelope, ensure_ascii=False), encoding="utf-8")


def test_sync_all_five_exam_types_and_idempotency(sample_archive, vault_root):
    records = [
        # 1. 数学一真题整卷
        {
            "id": "sc_math_zt",
            "siteId": "math_zhenti",
            "subject": "数学一",
            "paperType": "真题",
            "paperId": "2025",
            "paperTitle": "2025年 数学一真题",
            "date": "2026-12-26",
            "round": 1,
            "timed": True,
            "elapsedMin": 165,
            "score": 124,
            "maxScore": 150,
            "correct": 18,
            "total": 22,
            "rate": 82.7,
            "sections": [
                {"key": "choice", "name": "选择题", "correct": 9, "total": 10, "score": 45, "maxScore": 50},
                {"key": "fill", "name": "填空题", "correct": 5, "total": 6, "score": 25, "maxScore": 30},
                {"key": "essay", "name": "解答题", "correct": 4, "total": 6, "score": 54, "maxScore": 70, "subjective": True},
            ],
            "subSections": [
                {"name": "高等数学", "correct": 10, "total": 12, "score": 74, "maxScore": 90},
            ],
            "note": "线代大题算错一步",
        },
        # 2. 数学一模拟卷（仅客观题 -> 自动入选填专项表！）
        {
            "id": "sc_math_obj",
            "siteId": "math_mocks",
            "subject": "数学一",
            "paperType": "模拟",
            "paperId": "2026_chaoyue_01",
            "paperTitle": "2026 超越五套卷 · 卷一",
            "date": "2026-12-25",
            "round": 1,
            "timed": True,
            "elapsedMin": 72,
            "score": 65,
            "maxScore": 80,
            "correct": 13,
            "total": 16,
            "rate": 81.3,
            "sections": [
                {"key": "choice", "name": "选择题", "correct": 8, "total": 10, "score": 40, "maxScore": 50},
                {"key": "fill", "name": "填空题", "correct": 5, "total": 6, "score": 25, "maxScore": 30},
            ],
            "note": "选填控时不错",
        },
        # 3. 408 真题（完整 8 板块）
        {
            "id": "sc_408_zt",
            "siteId": "cs408",
            "subject": "408",
            "paperType": "真题",
            "paperId": "2025",
            "paperTitle": "2025年 408 真题",
            "date": "2026-12-26",
            "round": 1,
            "timed": True,
            "elapsedMin": 170,
            "score": 116,
            "maxScore": 150,
            "correct": 35,
            "total": 47,
            "rate": 77.3,
            "sections": [
                {"key": "c_ds", "name": "数据结构单选", "correct": 9, "total": 11, "score": 18, "maxScore": 22},
                {"key": "c_co", "name": "组成原理单选", "correct": 8, "total": 11, "score": 16, "maxScore": 22},
                {"key": "c_os", "name": "操作系统单选", "correct": 8, "total": 10, "score": 16, "maxScore": 20},
                {"key": "c_cn", "name": "计算机网络单选", "correct": 6, "total": 8, "score": 12, "maxScore": 16},
                {"key": "b_ds", "name": "数据结构大题", "correct": 1, "total": 2, "score": 18, "maxScore": 23, "subjective": True},
                {"key": "b_co", "name": "组成原理大题", "correct": 1, "total": 2, "score": 15, "maxScore": 23, "subjective": True},
                {"key": "b_os", "name": "操作系统大题", "correct": 1, "total": 2, "score": 12, "maxScore": 15, "subjective": True},
                {"key": "b_cn", "name": "计算机网络大题", "correct": 1, "total": 1, "score": 9, "maxScore": 9, "subjective": True},
            ],
            "note": "计组流水线大题丢分",
        },
        # 4. 英语一真题（完整 6 板块）
        {
            "id": "sc_eng_zt",
            "siteId": "english1",
            "subject": "英语一",
            "paperType": "真题",
            "paperId": "2025",
            "paperTitle": "2025年 英语一真题",
            "date": "2026-12-26",
            "round": 1,
            "timed": True,
            "elapsedMin": 175,
            "score": 81.5,
            "maxScore": 100,
            "correct": 41,
            "total": 52,
            "rate": 81.5,
            "sections": [
                {"key": "cl", "name": "完形填空", "correct": 15, "total": 20, "score": 7.5, "maxScore": 10},
                {"key": "rd", "name": "阅读理解", "correct": 17, "total": 20, "score": 34, "maxScore": 40},
                {"key": "nt", "name": "新题型", "correct": 4, "total": 5, "score": 8, "maxScore": 10},
                {"key": "tr", "name": "英译汉翻译", "correct": 3, "total": 5, "score": 7, "maxScore": 10, "subjective": True},
                {"key": "wa", "name": "应用文小作文", "correct": 1, "total": 1, "score": 8, "maxScore": 10, "subjective": True},
                {"key": "wb", "name": "短文大作文", "correct": 1, "total": 1, "score": 17, "maxScore": 20, "subjective": True},
            ],
            "note": "阅读稳住",
        },
        # 5. 政治真题
        {
            "id": "sc_pol_zt",
            "siteId": "politics",
            "subject": "政治",
            "paperType": "真题",
            "paperId": "2025",
            "paperTitle": "2025年 政治真题",
            "date": "2026-12-26",
            "round": 1,
            "timed": True,
            "elapsedMin": 45,
            "score": 38,
            "maxScore": 50,
            "correct": 26,
            "total": 33,
            "rate": 76.0,
            "sections": [
                {"key": "single", "name": "单项选择题", "correct": 14, "total": 16, "score": 14, "maxScore": 16},
                {"key": "multi", "name": "多项选择题", "correct": 12, "total": 17, "score": 24, "maxScore": 34},
            ],
            "note": "多选马原易漏选",
        },
    ]
    _write_score_book(vault_root, records)

    # Dry-run previews all 5 without modifying files
    rc, out, err = run_script("sync_site_scores.py", [str(vault_root)])
    assert rc == 0, err
    preview = json.loads(out)
    assert preview["apply"] is False
    assert preview["synced_count"] == 5
    assert not (vault_root / "成绩记录").exists()

    # Apply writes all 5 records + updates archive
    rc, out, err = run_script("sync_site_scores.py", [str(vault_root), "--apply"])
    assert rc == 0, err
    res = json.loads(out)
    assert res["ok"] is True
    assert res["synced_count"] == 5
    assert res["error_count"] == 0

    # Verify Math 1 full paper record + section breakdown table
    m_path = vault_root / "成绩记录" / "数学一" / "2026-12-26-真题-2025年-数学一真题.md"
    assert m_path.is_file()
    m_txt = m_path.read_text(encoding="utf-8")
    assert "score_objective: 70" in m_txt
    assert "score_big: 54" in m_txt
    assert "site_score_id: sc_math_zt" in m_txt
    assert "## 板块正确数与得分明细" in m_txt
    assert "| 选择题 | 9 / 10 | 45 / 50 |" in m_txt

    # Verify Math 1 objective-only mock went to 选填专项
    mo_path = vault_root / "成绩记录" / "数学一" / "2026-12-25-选填-模拟-2026-超越五套卷-·-卷一.md"
    assert mo_path.is_file()
    mo_rec = parse_score_record(mo_path)
    assert mo_rec["section"] == "选填"
    assert mo_rec["total_score"] == 65.0

    # Verify 408 8-section breakdown + archive row
    c_path = vault_root / "成绩记录" / "408" / "2026-12-26-真题-2025年-408-真题.md"
    assert c_path.is_file()
    c_txt = c_path.read_text(encoding="utf-8")
    assert "score_choice_ds: 18" in c_txt
    assert "score_big_ds: 18" in c_txt
    assert "loss_choice_co: 3" in c_txt

    # Verify English 6-section breakdown
    e_path = vault_root / "成绩记录" / "英语一" / "2026-12-26-真题-2025年-英语一真题.md"
    assert e_path.is_file()
    assert "score_reading: 34" in e_path.read_text(encoding="utf-8")

    # Verify archive updated
    arch_txt = sample_archive.read_text(encoding="utf-8")
    assert "2025年 数学一真题" in arch_txt
    assert "2025年 408 真题" in arch_txt
    assert "2025年 英语一真题" in arch_txt
    assert "2025年 政治真题" in arch_txt
    assert "2026 超越五套卷" in arch_txt

    # Second run is 100% idempotent (skips all 5)
    rc, out, err = run_script("sync_site_scores.py", [str(vault_root), "--apply"])
    assert rc == 0, err
    res2 = json.loads(out)
    assert res2["synced_count"] == 0
    assert res2["skipped_count"] == 5

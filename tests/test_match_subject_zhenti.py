"""测试 408/政治/英语一真题检索脚本及 SKILL.md 结构完整性。"""
import json
import re
from pathlib import Path

from helpers import run_script


SKILL_ROOT = Path(__file__).resolve().parents[1]


def test_match_subject_zhenti_graceful_when_missing(vault_root):
    for subj in ("408", "政治", "英语一"):
        rc, out, err = run_script("match_subject_zhenti.py", [str(vault_root), subj, "--query", "测试"])
        assert rc == 0, err
        data = json.loads(out)
        assert data["corpus_available"] is False
        assert data["matches"] == []


def test_match_subject_zhenti_408_politics_english(vault_root):
    # 408
    d408 = vault_root / "资料库" / "408" / "历年真题_MD"
    d408.mkdir(parents=True)
    (d408 / "2025.md").write_text(
        "### 第 38 题\nTCP 慢开始拥塞窗口 cwnd 初始为 1 MSS，求可新发送段数。\n\n### 第 39 题\n其他题目。\n",
        encoding="utf-8",
    )
    rc, out, err = run_script("match_subject_zhenti.py", [str(vault_root), "408", "--query", "TCP 慢开始 拥塞窗口"])
    assert rc == 0, err
    r408 = json.loads(out)
    assert r408["corpus_available"] is True
    assert r408["matches"][0]["year"] == 2025
    assert r408["matches"][0]["number"] == 38

    # Politics
    dpol = vault_root / "资料库" / "政治" / "历年真题_MD"
    dpol.mkdir(parents=True)
    (dpol / "politics_zhenti_2010_2026.json").write_text(
        json.dumps({
            "questions": [
                {"id": "2024-01", "year": 2024, "number": 1, "type": "single", "subject": "马原",
                 "topic": "矛盾的普遍性与特殊性", "knowledgePoint": "主要矛盾", "stem": "关于主要矛盾与次要矛盾的辩证关系", "answer": "A"}
            ]
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    rc, out, err = run_script("match_subject_zhenti.py", [str(vault_root), "政治", "--query", "主要矛盾"])
    assert rc == 0, err
    rpol = json.loads(out)
    assert rpol["corpus_available"] is True
    assert rpol["matches"][0]["id"] == "2024-01"

    # English
    deng = vault_root / "资料库" / "英语一" / "历年真题_MD"
    deng.mkdir(parents=True)
    (deng / "english1_zhenti_2005_2026.json").write_text(
        json.dumps({
            "passages": {"2023-text1": {"title": "AI Journalism"}},
            "questions": [
                {"id": "2023-21", "year": 2023, "num": 21, "secName": "阅读理解", "pid": "2023-text1",
                 "passageTitle": "AI Journalism", "topicName": "细节题", "stem": "According to Paragraph 1, AI journalism is...", "answer": "B"}
            ],
        }, ensure_ascii=False),
        encoding="utf-8",
    )
    rc, out, err = run_script("match_subject_zhenti.py", [str(vault_root), "英语一", "--query", "AI journalism"])
    assert rc == 0, err
    reng = json.loads(out)
    assert reng["corpus_available"] is True
    assert reng["matches"][0]["id"] == "2023-21"


def test_skill_md_is_lean_clean_and_all_references_exist():
    skill_md = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
    lines = skill_md.splitlines()
    assert len(lines) <= 260, f"SKILL.md 应保持精简，当前 {len(lines)} 行"
    assert "Muse" not in skill_md
    assert "每日 6 点 worker" not in skill_md
    assert "须绕过沙箱" not in skill_md

    # Every relative markdown link to references/ must exist
    for rel in re.findall(r"\((references/[^)]+\.md)\)", skill_md):
        assert (SKILL_ROOT / rel).is_file(), f"SKILL.md 引用了不存在的参考文件: {rel}"

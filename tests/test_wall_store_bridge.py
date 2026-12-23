"""测试 11408 刷题网站数据桥接模块及与日志/计划/复盘/加载入口的集成。"""
import json
from datetime import date

from helpers import run_script
from wall_store_bridge import compute_three_green_mastery, evaluate_overtime, summarize_web_activity


def _write_wall_key(vault_root, key, inner_obj):
    ws = vault_root / "学习数据" / "wall_store"
    ws.mkdir(parents=True, exist_ok=True)
    payload = {"key": key, "updated_at": "2026-12-23T10:00:00", "value": json.dumps(inner_obj, ensure_ascii=False)}
    (ws / f"{key}.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_three_green_mastery_ladder_and_solid():
    today = date(2026, 12, 23)
    # bad -> due after 1 day
    m_bad = compute_three_green_mastery([{"res": "bad", "date": "2026-12-22"}], today)
    assert m_bad["due"] is True
    assert m_bad["solid"] is False
    assert m_bad["green_streak"] == 0

    # half -> not due after 2 days, due after 3 days
    assert compute_three_green_mastery([{"res": "half", "date": "2026-12-21"}], today)["due"] is False
    assert compute_three_green_mastery([{"res": "half", "date": "2026-12-20"}], today)["due"] is True

    # green 1 -> due after 7 days; green 2 -> due after 15 days
    assert compute_three_green_mastery([{"res": "ok", "date": "2026-12-16"}], today)["due"] is True
    assert compute_three_green_mastery(
        [{"res": "ok", "date": "2026-12-01"}, {"res": "ok", "date": "2026-12-08"}], today
    )["due"] is True

    # 3 consecutive greens -> solid, never due
    m_solid = compute_three_green_mastery(
        [
            {"res": "bad", "date": "2026-11-01"},
            {"res": "ok", "date": "2026-11-05"},
            {"res": "ok", "date": "2026-11-12"},
            {"res": "ok", "date": "2026-11-27"},
        ],
        today,
    )
    assert m_solid["solid"] is True
    assert m_solid["green_streak"] == 3
    assert m_solid["due"] is False


def test_summarize_multi_site_activity_and_integrations(sample_archive, vault_root):
    # Populate wall_store across math, 408, politics, waikan
    _write_wall_key(vault_root, "lilin880_27_math1_wall_v1", {
        "records": {
            "ch01-q01": {"status": "bad", "note": "泰勒展开阶数不够", "history": []},
            "ch01-q02": {"status": "ok", "note": "", "history": []},
        },
        "logs": [
            {"qid": "ch01-q01", "status": "bad", "date": "2026-12-22", "durationSec": 180, "title": "880 ch1-q01"},
            {"qid": "ch01-q01", "status": "bad", "date": "2026-12-23", "durationSec": 240, "title": "880 ch1-q01"},
            {"qid": "ch01-q02", "status": "ok", "date": "2026-12-23", "durationSec": 120, "title": "880 ch1-q02"},
        ],
    })
    _write_wall_key(vault_root, "cs408_wall_v2_state", {
        "marks": {"2024-01": "bad", "2024-02": "ok"},
        "logs": {
            "2024-01": [{"res": "bad", "ts": "2026-12-21T10:00:00"}],
            "2024-02": [{"res": "ok", "ts": "2026-12-23T11:00:00"}],
        },
        "notes": {"2024-01": "注意边界"},
    })
    _write_wall_key(vault_root, "waikan_reader_2027_v1", {
        "articles": {"2026-W50-1": {"status": "done", "doneAt": "2026-12-23"}},
        "marks": [],
        "dailyLog": {"2026-12-23": {"articles": 1, "reviews": 2, "sec": 900}},
    })
    # Pending wrong queue
    (vault_root / "学习数据" / "wrong_queue.json").write_text(
        json.dumps({
            "schema": "kaoyan_wrong_queue_v1",
            "items": [{"id": "wq-abc1234567", "status": "pending", "subject": "数学一", "source": "880 ch1-q01"}],
        }, ensure_ascii=False),
        encoding="utf-8",
    )

    summary = summarize_web_activity(vault_root, date(2026, 12, 23), date(2026, 12, 23), today=date(2026, 12, 23))
    assert summary["available"] is True
    assert summary["period_totals"]["attempts"] == 6  # 2 math + 1 408 + 3 waikan
    assert summary["overall"]["due"] >= 1  # cs408 2024-01 bad on 12-21 is due on 12-23
    assert summary["pending_wrong_queue"]["count"] == 1

    # 1. log_progress integrates web_practice section & JSON
    rc, out, err = run_script("log_progress.py", [str(vault_root), "--date", "2026-12-23", "--topic", "网页刷题收尾", "--hours", "4"])
    assert rc == 0, err
    res = json.loads(out)
    assert res["web_practice"]["attempts"] == 6
    log_text = (vault_root / "学习日志" / "2026-W52-1221-1227" / "2026-12-23.md").read_text(encoding="utf-8")
    assert "## 网页刷题记录" in log_text
    assert "27李林880题墙" in log_text

    # 2. get_plan_context includes web_suite when 学习数据 exists
    rc, out, err = run_script("get_plan_context.py", [str(vault_root), "--today", "2026-12-23"])
    assert rc == 0, err
    ctx = json.loads(out)
    assert "web_suite" in ctx
    assert ctx["web_suite"]["pending_wrong_queue"]["count"] == 1

    # 3. check_breakthrough_triggers catches repeated web wrong (ch01-q01 missed twice in 3 days)
    rc, out, err = run_script("check_breakthrough_triggers.py", [str(vault_root), "--days", "3", "--today", "2026-12-23"])
    assert rc == 0, err
    trig = json.loads(out)
    assert any(s["qid"] == "ch01-q01" for s in trig.get("web_weak_signals", []))

    # 4. load_context surfaces web_suite & /wrong queue reminder
    rc, out, err = run_script("load_context.py", [str(vault_root), "--today", "2026-12-23"])
    assert rc == 0, err
    lc = json.loads(out)
    assert lc["web_suite"]["pending_wrong_queue_count"] == 1
    assert "/wrong queue" in lc["markdown"]

    # 5. build_recap appends web practice stats
    rc, out, err = run_script("build_recap.py", [str(vault_root), "--period", "week", "--today", "2026-12-23"])
    assert rc == 0, err
    recap = json.loads(out)
    assert recap["web_practice_attempts"] >= 6
    recap_md = open(recap["path"], encoding="utf-8").read()
    assert "## 网页刷题统计（11408 网站同步）" in recap_md


def test_overtime_ok_detection_and_outlier_cap(vault_root):
    # Math choice redline = 360s, outlier cap = 2100s
    assert evaluate_overtime("数学一", 420, "选择题第1题")["overtime"] is True
    assert evaluate_overtime("数学一", 200, "选择题第1题")["overtime"] is False
    assert evaluate_overtime("数学一", 5000, "选择题第1题")["valid"] is False

    _write_wall_key(vault_root, "lilin880_27_math1_wall_v1", {
        "records": {
            "ch01-mc01": {"status": "ok", "note": "", "history": []},
            "ch01-mc02": {"status": "ok", "note": "", "history": []},
        },
        "logs": [
            {"qid": "ch01-mc01", "status": "ok", "date": "2026-12-23", "durationSec": 480, "title": "选择题 mc01"},
            {"qid": "ch01-mc02", "status": "ok", "date": "2026-12-23", "durationSec": 4200, "title": "选择题 mc02"},  # outlier ignored
        ],
    })
    summary = summarize_web_activity(vault_root, date(2026, 12, 23), date(2026, 12, 23), today=date(2026, 12, 23))
    assert summary["period_totals"]["overtime_ok_count"] == 1
    assert summary["period_totals"]["avg_sec"] == 480
    assert any(s["reason"] == "web_overtime_ok" and s["qid"] == "ch01-mc01" for s in summary["weak_signals"])

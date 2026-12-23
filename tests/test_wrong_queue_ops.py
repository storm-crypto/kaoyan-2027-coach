"""测试待讲错题队列管理脚本 wrong_queue_ops.py。"""
import json

from helpers import run_script


def test_wrong_queue_lifecycle_and_dedupe(vault_root):
    # Enqueue first time
    rc, out, err = run_script("wrong_queue_ops.py", [
        "enqueue", str(vault_root),
        "--subject", "数学一",
        "--source", "2024年数学一真题 第12题",
        "--stem", "求极限 $\\lim_{x\\to 0} \\frac{\\sin x - x}{x^3}$",
        "--site-key", "math1_wall_301_state_v1",
        "--site-qid", "2024-12",
        "--error-hint", "洛必达算错符号",
    ])
    assert rc == 0, err
    r1 = json.loads(out)
    assert r1["action"] == "created"
    qid_item = r1["item"]["id"]
    assert r1["item"]["site_ref"] == "math1_wall_301_state_v1:2024-12"

    # Enqueue duplicate site_key + site_qid updates rather than duplicating
    rc, out, err = run_script("wrong_queue_ops.py", [
        "enqueue", str(vault_root),
        "--subject", "数学一",
        "--source", "2024年数学一真题 第12题",
        "--stem", "求极限",
        "--site-key", "math1_wall_301_state_v1",
        "--site-qid", "2024-12",
        "--error-hint", "泰勒展开漏高阶项",
    ])
    assert rc == 0, err
    r2 = json.loads(out)
    assert r2["action"] == "updated"
    assert r2["item"]["id"] == qid_item
    assert r2["item"]["error_hint"] == "泰勒展开漏高阶项"

    # List pending
    rc, out, err = run_script("wrong_queue_ops.py", ["list", str(vault_root), "--status", "pending"])
    assert rc == 0, err
    listed = json.loads(out)
    assert listed["pending_count"] == 1
    assert listed["count"] == 1

    # Mark done
    rc, out, err = run_script("wrong_queue_ops.py", [
        "done", str(vault_root),
        "--id", qid_item,
        "--qid", "qid-112233445566",
        "--card-path", "错题本/数学一/test.md",
    ])
    assert rc == 0, err
    done = json.loads(out)
    assert done["item"]["status"] == "done"
    assert done["item"]["archived_qid"] == "qid-112233445566"

    # Clear done
    rc, out, err = run_script("wrong_queue_ops.py", ["clear", str(vault_root), "--status", "done"])
    assert rc == 0, err
    assert json.loads(out)["removed"] == 1

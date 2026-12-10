"""测试 match_math_zhenti.py 与 create_wrong_card.py --zhenti-origin。"""
import json
from pathlib import Path

from helpers import run_script
import match_math_zhenti as mmz


SAMPLE_CORPUS = [
    {
        "id": "2026-M1-Q01",
        "year": 2026,
        "exam_num": 1,
        "exam": "数学一",
        "exam_short": "数一",
        "num": 1,
        "qtype": "选择题",
        "module": "高数",
        "topic": "偏导数计算",
        "difficulty": "常规",
        "stem": r"设函数 $z = z(x, y)$ 由方程 $x - az = e^{y + az}$（$a$ 是非零常数）确定，则 $\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y} =$ ____。",
        "twins": ["2026-数二-03", "2026-数三-02"],
        "md_file": "数学一/2026.md",
    },
    {
        "id": "2026-M2-Q03",
        "year": 2026,
        "exam_num": 2,
        "exam": "数学二",
        "exam_short": "数二",
        "num": 3,
        "qtype": "选择题",
        "module": "高数",
        "topic": "偏导数计算",
        "difficulty": "常规",
        "stem": r"设函数 $z = z(x, y)$ 由方程 $x - az = e^{y + az}$（$a$ 是非零常数）确定，则 $\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y} =$ ____。",
        "twins": ["2026-数一-01", "2026-数三-02"],
        "md_file": "数学二/2026.md",
    },
    {
        "id": "2026-M3-Q02",
        "year": 2026,
        "exam_num": 3,
        "exam": "数学三",
        "exam_short": "数三",
        "num": 2,
        "qtype": "选择题",
        "module": "高数",
        "topic": "偏导数计算",
        "difficulty": "常规",
        "stem": r"设函数 $z = z(x, y)$ 由方程 $x - az = e^{y + az}$（$a$ 是非零常数）确定，则 $\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y} =$ ____。",
        "twins": ["2026-数一-01", "2026-数二-03"],
        "md_file": "数学三/2026.md",
    },
    {
        "id": "2018-M2-Q13",
        "year": 2018,
        "exam_num": 2,
        "exam": "数学二",
        "exam_short": "数二",
        "num": 13,
        "qtype": "填空题",
        "module": "高数",
        "topic": "多元隐函数的偏导数",
        "difficulty": "常规",
        "stem": r"设函数 $z = z(x, y)$ 由方程 $z + e^z = xy$ 确定，求 $\frac{\partial z}{\partial x}$ 与 $\frac{\partial^2 z}{\partial x \partial y}$。",
        "twins": [],
        "md_file": "数学二/2018.md",
    },
    {
        "id": "2022-M1-Q02",
        "year": 2022,
        "exam_num": 1,
        "exam": "数学一",
        "exam_short": "数一",
        "num": 2,
        "qtype": "选择题",
        "module": "高数",
        "topic": "偏导数与隐函数求导",
        "difficulty": "中档",
        "stem": r"设二元函数 $z = f(x, y)$ 具有连续偏导数，且由 $F(x+z, y+z) = 0$ 确定，求 $\frac{\partial z}{\partial x} + \frac{\partial z}{\partial y}$。",
        "twins": [],
        "md_file": "数学一/2022.md",
    },
    {
        "id": "2019-M2-Q21",
        "year": 2019,
        "exam_num": 2,
        "exam": "数学二",
        "exam_short": "数二",
        "num": 21,
        "qtype": "解答题",
        "module": "高数",
        "topic": "微分中值定理证明",
        "difficulty": "难题",
        "stem": r"设函数 $f(x)$ 在 $[0, 1]$ 上具有二阶连续导数，且 $f(0) = f(1) = 0$，证明存在 $\xi \in (0, 1)$ 使得 $f''(\xi) + 2f'(\xi) = 0$。",
        "twins": [],
        "md_file": "数学二/2019.md",
    },
    {
        "id": "2021-M1-Q17",
        "year": 2021,
        "exam_num": 1,
        "exam": "数学一",
        "exam_short": "数一",
        "num": 17,
        "qtype": "解答题",
        "module": "高数",
        "topic": "微分中值定理构造辅助函数",
        "difficulty": "中档",
        "stem": r"设函数 $f(x)$ 在 $[0, 2]$ 上二阶可导，且 $f(0)=0, f(2)=0$，证明存在 $\xi \in (0, 2)$ 使得 $f''(\xi) + f'(\xi) = 0$。",
        "twins": [],
        "md_file": "数学一/2021.md",
    },
    {
        "id": "2020-M1-Q06",
        "year": 2020,
        "exam_num": 1,
        "exam": "数学一",
        "exam_short": "数一",
        "num": 6,
        "qtype": "选择题",
        "module": "线代",
        "topic": "二次型正定与相似",
        "difficulty": "中档",
        "stem": r"设 $A$ 为三阶实对称矩阵，满足 $A^2 - 2A = 0$，且二次型 $x^T A x$ 的正惯性指数为 $2$，求矩阵 $A$ 的特征值。",
        "twins": [],
        "md_file": "数学一/2020.md",
    },
]


def _write_corpus(vault: Path) -> Path:
    corpus_path = vault / mmz.CORPUS_RELPATH
    corpus_path.parent.mkdir(parents=True, exist_ok=True)
    corpus_path.write_text(json.dumps(SAMPLE_CORPUS, ensure_ascii=False, indent=2), encoding="utf-8")
    return corpus_path


def _create_sample_math_card(vault: Path, qid: str = "qid-111122223333", extra_args=None):
    args = [
        str(vault),
        "数学一",
        "--chapter", "隐函数微分法",
        "--topic", "隐函数偏导数",
        "--source", "模拟测试题",
        "--question-id", qid,
        "--question", r"设函数 $z = z(x, y)$ 由方程 $2x - 3z = e^{y + 3z}$ 确定，求 $\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y}$。",
        "--point-judgment", "题型：计算题\n章节：高数·多元函数微分学\n考点：隐函数偏导数\n难度：常规\n考频：高频\n突破口：对方程两边同时求偏导消去指数项",
        "--first-step", "看到隐函数方程 $2x - 3z = e^{y+3z}$ 直接对 $x, y$ 求偏导",
        "--formal-solution", "#### 步骤 1：对 $x$ 求偏导\n方程两边关于 $x$ 求导：\n$$\n2 - 3z_x = 3e^{y+3z}z_x\n$$\n\n#### 步骤 2：对 $y$ 求偏导并作差\n类似可得 $z_y$，联立化简即得结论。",
        "--mistake-analysis", "求导时漏乘内层因子 $3$",
        "--pitfall", "复合函数对 $y$ 求偏导时不要把 $y$ 当常数",
        "--next-time", "看到隐函数含 $e^{y+kz}$，先将指数项整体代换为线性项再化简",
        "--check-question", r"若方程改为 $x - az = e^{y + az}$，$\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y}$ 等于什么？",
        "--today", "2026-06-01",
    ]
    if extra_args:
        args.extend(extra_args)
    return run_script("create_wrong_card.py", args)


def test_canonicalize_latex_expands_shorthand_fracs():
    assert mmz.expand_fracs(r"\frac1a + \dfrac{1}{2} + \tfrac\pi2") == "(1)/(a) + (1)/(2) + (\\pi)/(2)"
    full_norm, math_norm, skel_norm = mmz.normalize_all(
        r"设 $\frac1a x^2 + 3y \leqslant \varepsilon$，求 $\mathrm{det}(A^\top)$"
    )
    assert "(1)/(a)" in math_norm
    assert "≤ε" in math_norm
    assert "#" in skel_norm
    assert "3" not in skel_norm


def test_exact_match_merges_twins_and_excludes_self_from_practice():
    q = r"设函数 $z = z(x, y)$ 由方程 $x - az = e^{y + az}$（$a$ 是非零常数）确定，则 $\frac{\partial z}{\partial x} - \frac{\partial z}{\partial y} =$ ____。"
    res = mmz.match_zhenti(SAMPLE_CORPUS, question=q, topic="偏导数计算", chapter="多元函数微分学")
    assert res["corpus_available"] is True
    assert len(res["origin_candidates"]) >= 1
    top = res["origin_candidates"][0]
    # 同年三卷同题合并后应优先保留数学一作为代表，且 twins 中包含数二/数三
    assert top["label"] == "2026-数一-01"
    assert top["match_level"] == "疑似真题原题"
    assert set(top["twins"]) == {"2026-数二-03", "2026-数三-02"}
    # origin_candidates 不应再出现 2026-数二-03 / 2026-数三-02 占坑
    origin_labels = [o["label"] for o in res["origin_candidates"]]
    assert "2026-数二-03" not in origin_labels
    assert "2026-数三-02" not in origin_labels
    # practice_recommendations 应排除原题本体及其孪生题，且推荐其他偏导数真题
    prac_labels = [p["label"] for p in res["practice_recommendations"]]
    assert "2026-数一-01" not in prac_labels
    assert "2026-数二-03" not in prac_labels
    assert "2022-数一-02" in prac_labels or "2018-数二-13" in prac_labels


def test_adaptation_match_detects_cross_paper_mother_and_recommends_paired_practice():
    # 改编自 2019-数二-21：把区间 [0,1] 改为 [0,3]，把系数 2 改为 5
    q = r"设函数 $f(x)$ 在 $[0, 3]$ 上具有二阶连续导数，且 $f(0) = f(3) = 0$，证明存在 $\xi \in (0, 3)$ 使得 $f''(\xi) + 5f'(\xi) = 0$。"
    res = mmz.match_zhenti(SAMPLE_CORPUS, question=q, topic="微分中值定理证明", chapter="高数-ch03-中值定理")
    assert res["origin_candidates"][0]["label"] == "2019-数二-21"
    assert res["origin_candidates"][0]["match_level"] in ("疑似真题改编", "疑似真题原题")
    prac_labels = [p["label"] for p in res["practice_recommendations"]]
    assert "2021-数一-17" in prac_labels
    assert "2019-数二-21" not in prac_labels
    # 线代题不应压过同模块高数中值定理题
    assert prac_labels[0] == "2021-数一-17"


def test_cli_graceful_fallback_when_corpus_missing(tmp_path):
    rc, stdout, stderr = run_script(
        "match_math_zhenti.py",
        [str(tmp_path), "--question", r"求极限 $\lim_{x \to 0} \frac{\sin x}{x}$"],
    )
    assert rc == 0, stderr
    data = json.loads(stdout)
    assert data["corpus_available"] is False
    assert data["origin_candidates"] == []
    assert data["practice_recommendations"] == []
    assert "禁止凭记忆编造" in data["message"]


def test_cli_question_id_lookup_and_idempotent_write(tmp_path):
    _write_corpus(tmp_path)
    rc, stdout, stderr = _create_sample_math_card(tmp_path, qid="qid-aabbccddeeff")
    assert rc == 0, stderr
    card_path = Path(json.loads(stdout)["path"])

    # dry-run 不改文件
    rc_dry, out_dry, err_dry = run_script(
        "match_math_zhenti.py",
        [
            str(tmp_path),
            "--question-id", "qid-aabbccddeeff",
            "--write",
            "--dry-run",
            "--origin-note", "真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）",
            "--diff-note", "原题为 $x - az = e^{y+az}$，本题将常数替换为 $2, 3$",
        ],
    )
    assert rc_dry == 0, err_dry
    dry_data = json.loads(out_dry)
    assert dry_data["corpus_available"] is True
    assert dry_data["dry_run"] is True
    assert dry_data["written"] is False
    assert "### 真题溯源与联练" not in card_path.read_text(encoding="utf-8")

    # 正式 --write 落盘并保持在 ### 历史记录 之前
    rc_w, out_w, err_w = run_script(
        "match_math_zhenti.py",
        [
            str(tmp_path),
            "--question-id", "qid-aabbccddeeff",
            "--write",
            "--origin-note", "真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）",
            "--diff-note", "原题为 $x - az = e^{y+az}$，本题将常数替换为 $2, 3$",
        ],
    )
    assert rc_w == 0, err_w
    w_data = json.loads(out_w)
    assert w_data["written"] is True
    text = card_path.read_text(encoding="utf-8")
    assert "### 真题溯源与联练" in text
    assert "真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）" in text
    assert text.index("### 真题溯源与联练") < text.index("### 历史记录")

    # 再次运行应幂等（written=False）
    rc_w2, out_w2, err_w2 = run_script(
        "match_math_zhenti.py",
        [
            str(tmp_path),
            "--question-id", "qid-aabbccddeeff",
            "--write",
            "--origin-note", "真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）",
            "--diff-note", "原题为 $x - az = e^{y+az}$，本题将常数替换为 $2, 3$",
        ],
    )
    assert rc_w2 == 0, err_w2
    assert json.loads(out_w2)["written"] is False


def test_create_wrong_card_with_zhenti_origin_and_validation(tmp_path):
    # 1) 不传 --zhenti-origin 时不生成该区块（完全向后兼容）
    rc0, out0, err0 = _create_sample_math_card(tmp_path, qid="qid-000011112222")
    assert rc0 == 0, err0
    text0 = Path(json.loads(out0)["path"]).read_text(encoding="utf-8")
    assert "### 真题溯源与联练" not in text0

    # 2) 传入带长 wikilink 路径和合法 LaTeX 的 --zhenti-origin 应正常落盘
    zhenti_block = (
        "溯源结论：真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）\n"
        "改编对比：原方程为 $x - az = e^{y+az}$，本题改为 $2x - 3z = e^{y+3z}$\n"
        "推荐联练：[[资料库/数学一/历年真题_MD/数学一/2022|2022-数一-02]]（同考点·偏导数与隐函数求导）\n"
        "推荐联练：[[资料库/数学一/历年真题_MD/数学二/2018|2018-数二-13]]（数二跨卷·多元隐函数偏导数）"
    )
    rc1, out1, err1 = _create_sample_math_card(
        tmp_path,
        qid="qid-333344445555",
        extra_args=["--zhenti-origin", zhenti_block],
    )
    assert rc1 == 0, err1
    text1 = Path(json.loads(out1)["path"]).read_text(encoding="utf-8")
    assert "### 真题溯源与联练" in text1
    assert "[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]" in text1
    assert text1.index("### 检查你是否真的懂了") < text1.index("### 真题溯源与联练") < text1.index("### 历史记录")

    # 3) --zhenti-origin 中若含未用 $...$ 包裹的裸数学公式，应被 LaTeX 校验拒绝
    rc_bad, out_bad, _ = _create_sample_math_card(
        tmp_path,
        qid="qid-666677778888",
        extra_args=["--zhenti-origin", "改编对比：把原题 x^2 + 1 = 0 改成更高次方程"],
    )
    assert rc_bad != 0
    assert "未用 $...$ 包裹" in out_bad


def test_exam_filter_and_coexistence_with_related_section(tmp_path):
    _write_corpus(tmp_path)
    # --exam 数学一 应只返回数学一记录
    rc_e, out_e, err_e = run_script(
        "match_math_zhenti.py",
        [
            str(tmp_path),
            "--exam", "数学一",
            "--question", r"设函数 $f(x)$ 在 $[0, 3]$ 上具有二阶连续导数，且 $f(0) = f(3) = 0$，证明存在 $\xi \in (0, 3)$ 使得 $f''(\xi) + 5f'(\xi) = 0$。",
            "--topic", "微分中值定理证明",
        ],
    )
    assert rc_e == 0, err_e
    data_e = json.loads(out_e)
    assert all(o["exam"] == "数学一" for o in data_e["origin_candidates"])
    assert all(p["exam"] == "数学一" for p in data_e["practice_recommendations"])

    # 已有 ### 相关题目 时，match_math_zhenti.py --write 应插在 ### 相关题目 之前，不破坏已有区块
    rc_c, out_c, err_c = _create_sample_math_card(tmp_path, qid="qid-777788889999")
    assert rc_c == 0, err_c
    card_path = Path(json.loads(out_c)["path"])
    raw = card_path.read_text(encoding="utf-8")
    raw_with_rel = raw.replace(
        "### 历史记录",
        "### 相关题目\n- [[兄弟错题]] — 同元技能\n\n### 历史记录",
        1,
    )
    card_path.write_text(raw_with_rel, encoding="utf-8")

    rc_w, out_w, err_w = run_script(
        "match_math_zhenti.py",
        [
            str(tmp_path),
            "--question-id", "qid-777788889999",
            "--write",
            "--origin-note", "真题改编（母题：[[资料库/数学一/历年真题_MD/数学一/2026|2026-数一-01]]）",
        ],
    )
    assert rc_w == 0, err_w
    final_text = card_path.read_text(encoding="utf-8")
    assert final_text.index("### 真题溯源与联练") < final_text.index("### 相关题目") < final_text.index("### 历史记录")
    assert "- [[兄弟错题]] — 同元技能" in final_text


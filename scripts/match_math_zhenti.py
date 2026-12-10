#!/usr/bin/env python3
"""考研数学历年真题溯源、母题改编识别与同源真题联练推荐。

用法:
  # 建卡前直接用题面检索（只输出 JSON，不改文件）
  python3 match_math_zhenti.py [OBSIDIAN_ROOT] --question [题面] [--topic 考点] [--chapter 章节] [--limit 5] [--practice-limit 5]

  # 对已有错题卡做真题溯源（自动读取卡片的题目/考点/章节）
  python3 match_math_zhenti.py [OBSIDIAN_ROOT] --question-id qid-xxxxxxxxxxxx

  # 把人工/教练核验后的溯源结论与联练真题回写进已有卡片
  python3 match_math_zhenti.py [OBSIDIAN_ROOT] --question-id qid-xxxxxxxxxxxx \
      --write --origin-note "真题改编（母题：[[...|2019-数二-21]]）" \
      --diff-note "原题区间 $[0,1]$，本题改为 $[0,\\pi]$ 并增加参数讨论"

  # 自定义语料路径或按卷种筛选
  python3 match_math_zhenti.py --corpus /path/to/math_zhenti_1987_2026.json --exam 数学一 --question [题面]

说明:
- 默认读取 `<OBSIDIAN_ROOT>/资料库/数学一/历年真题_MD/math_zhenti_1987_2026.json`
  （也可通过环境变量 `KAOYAN_MATH_ZHENTI_CORPUS` 或 `--corpus` 指定）。
- 若本地未放置真题库 JSON，脚本优雅返回 `{"corpus_available": false, ...}`（exit 0），
  不会崩溃，提醒调用方禁止凭记忆编造真题年份与题号。
- 机筛结果仅作为核验候选与联练依据：是否真题原题/改编及具体改了什么条件，
  必须结合返回的 `stem_preview` 做数学级逐字核验后再给结论。
"""
import argparse
import difflib
import json
import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from env_util import atomic_write, resolve_obsidian_root

CORPUS_RELPATH = Path("资料库") / "数学一" / "历年真题_MD" / "math_zhenti_1987_2026.json"
CORPUS_MD_DIR_REL = "资料库/数学一/历年真题_MD"
SECTION_TITLE = "### 真题溯源与联练"
RELATED_TITLE = "### 相关题目"
HISTORY_TITLE = "### 历史记录"
QID_RE = re.compile(r"qid-([0-9a-f]{12})")

# LaTeX 命令归一化映射（消除排版差异，保留数学骨架）
MACROS: Dict[str, str] = {
    "displaystyle": "", "textstyle": "", "scriptstyle": "", "scriptscriptstyle": "",
    "limits": "", "nolimits": "",
    "mathrm": "", "mathbf": "", "mathit": "", "mathsf": "", "mathtt": "",
    "boldsymbol": "", "bm": "", "pmb": "", "bf": "", "rm": "", "it": "",
    "mbox": "", "text": "", "textrm": "", "textbf": "", "operatorname": "",
    "left": "", "right": "", "big": "", "Big": "", "bigg": "", "Bigg": "",
    "bigl": "", "bigr": "", "Bigl": "", "Bigr": "", "biggl": "", "biggr": "",
    "quad": "", "qquad": "", "hspace": "", "hfill": "", "small": "", "tiny": "",
    "underline": "", "overline": "", "hat": "", "widehat": "", "bar": "", "vec": "",
    "tilde": "", "widetilde": "",
    "begin": "", "end": "", "array": "", "cases": "", "aligned": "", "align": "",
    "matrix": "", "pmatrix": "", "bmatrix": "", "vmatrix": "", "Vmatrix": "",
    "leq": "≤", "le": "≤", "leqslant": "≤",
    "geq": "≥", "ge": "≥", "geqslant": "≥",
    "neq": "≠", "ne": "≠",
    "approx": "≈", "equiv": "≡", "propto": "∝", "sim": "∼", "simeq": "≃",
    "to": "→", "rightarrow": "→", "longrightarrow": "→", "Rightarrow": "⇒",
    "implies": "⇒", "iff": "⇔", "Leftrightarrow": "⇔",
    "cdot": "", "times": "×", "div": "÷", "pm": "±", "mp": "∓", "circ": "∘",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "cup": "∪", "cap": "∩",
    "emptyset": "∅", "varnothing": "∅", "forall": "∀", "exists": "∃",
    "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮", "oiint": "∯",
    "sum": "∑", "prod": "∏", "sqrt": "√", "partial": "∂", "nabla": "∇",
    "infty": "∞", "ell": "l",
    "ldots": "…", "cdots": "…", "dots": "…", "vdots": "…", "ddots": "…",
    "prime": "'",
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε",
    "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "θ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ", "pi": "π", "varpi": "π",
    "rho": "ρ", "varrho": "ρ", "sigma": "σ", "varsigma": "σ", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "lim": "lim", "limsup": "limsup", "liminf": "liminf",
    "max": "max", "min": "min", "sup": "sup", "inf": "inf",
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan", "arccot": "arccot",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh",
    "ln": "ln", "lg": "lg", "log": "log", "exp": "exp",
    "det": "det", "dim": "dim", "tr": "tr", "rank": "rank", "diag": "diag", "sgn": "sgn",
    "Cov": "Cov", "Var": "Var", "cov": "Cov", "var": "Var",
    "mathrmT": "T", "top": "T",
    "dfrac": "frac", "tfrac": "frac", "cfrac": "frac",
}

KEEP_CHARS_RE = re.compile(
    r"[^\u4e00-\u9fffA-Za-z0-9α-ωΑ-Ω∫∬∭∮∑∏√∂∇∞≤≥≠≈≡∼→⇒⇔±×÷/()^_'+\-=<>|]+"
)

# 数学一高频母题关键词，用于从题面/章节/考点抽取核心标签辅助联练推荐
MATH_TOPIC_KEYWORDS: Tuple[Tuple[str, str], ...] = (
    ("反常积分", "高数"), ("广义积分", "高数"), ("定积分", "高数"), ("不定积分", "高数"),
    ("变限积分", "高数"), ("积分不等式", "高数"), ("旋转体", "高数"), ("弧长", "高数"),
    ("极限", "高数"), ("无穷小", "高数"), ("等价无穷小", "高数"), ("间断点", "高数"),
    ("连续", "高数"), ("导数", "高数"), ("隐函数", "高数"), ("参数方程", "高数"),
    ("高阶导数", "高数"), ("中值定理", "高数"), ("罗尔", "高数"), ("拉格朗日", "高数"),
    ("柯西", "高数"), ("泰勒", "高数"), ("麦克劳林", "高数"), ("极值", "高数"),
    ("拐点", "高数"), ("凹凸", "高数"), ("渐近线", "高数"), ("曲率", "高数"),
    ("偏导数", "高数"), ("偏导", "高数"), ("全微分", "高数"), ("方向导数", "高数"),
    ("梯度", "高数"), ("多元极值", "高数"), ("条件极值", "高数"), ("微分方程", "高数"),
    ("欧拉方程", "高数"), ("伯努利", "高数"), ("二重积分", "高数"), ("三重积分", "高数"),
    ("曲线积分", "高数"), ("曲面积分", "高数"), ("格林公式", "高数"), ("高斯公式", "高数"),
    ("斯托克斯", "高数"), ("散度", "高数"), ("旋度", "高数"), ("形心", "高数"),
    ("质心", "高数"), ("幂级数", "高数"), ("傅里叶", "高数"), ("级数", "高数"),
    ("收敛域", "高数"), ("收敛半径", "高数"), ("空间直线", "高数"), ("空间平面", "高数"),
    ("旋转曲面", "高数"), ("切平面", "高数"), ("法线", "高数"),
    ("行列式", "线代"), ("伴随矩阵", "线代"), ("逆矩阵", "线代"), ("初等矩阵", "线代"),
    ("矩阵的秩", "线代"), ("矩阵", "线代"), ("向量组", "线代"), ("线性相关", "线代"),
    ("线性无关", "线代"), ("极大无关组", "线代"), ("线性方程组", "线代"), ("齐次", "线代"),
    ("非齐次", "线代"), ("基础解系", "线代"), ("特征值", "线代"), ("特征向量", "线代"),
    ("相似对角化", "线代"), ("相似", "线代"), ("实对称", "线代"), ("正交矩阵", "线代"),
    ("二次型", "线代"), ("合同", "线代"), ("正定", "线代"), ("规范形", "线代"), ("惯性指数", "线代"),
    ("全概率", "概率"), ("贝叶斯", "概率"), ("条件概率", "概率"), ("独立性", "概率"),
    ("分布函数", "概率"), ("概率密度", "概率"), ("正态分布", "概率"), ("指数分布", "概率"),
    ("均匀分布", "概率"), ("泊松分布", "概率"), ("二项分布", "概率"), ("几何分布", "概率"),
    ("边缘分布", "概率"), ("条件分布", "概率"), ("数字特征", "概率"), ("数学期望", "概率"),
    ("方差", "概率"), ("协方差", "概率"), ("相关系数", "概率"), ("大数定律", "概率"),
    ("中心极限定理", "概率"), ("切比雪夫", "概率"), ("抽样分布", "概率"), ("卡方", "概率"),
    ("最大似然", "概率"), ("极大似然", "概率"), ("矩估计", "概率"), ("无偏估计", "概率"),
    ("置信区间", "概率"), ("区间估计", "概率"), ("假设检验", "概率"),
)

EXAM_SHORT_MAP = {
    "数学一": "数一", "数一": "数一", "1": "数一",
    "数学二": "数二", "数二": "数二", "2": "数二",
    "数学三": "数三", "数三": "数三", "3": "数三",
}


def _read_arg(s: str, i: int) -> Tuple[str, int]:
    """读取 TeX 命令的一个参数（支持 {...}、单命令如 \\pi、或单字符如 \\frac1a）。"""
    n = len(s)
    while i < n and s[i] in " \t\n":
        i += 1
    if i >= n:
        return "", i
    if s[i] == "{":
        depth = 0
        start = i + 1
        while i < n:
            if s[i] == "{":
                depth += 1
            elif s[i] == "}":
                depth -= 1
                if depth == 0:
                    return s[start:i], i + 1
            i += 1
        return s[start:], n
    if s[i] == "\\":
        m = re.match(r"\\[a-zA-Z]+|\\.", s[i:])
        if m:
            return m.group(0), i + len(m.group(0))
    return s[i], i + 1


def expand_fracs(s: str) -> str:
    """将 \\frac / \\dfrac / \\tfrac / \\cfrac（含简写 \\frac12、\\frac1a）展开为 (num)/(den)。"""
    s = re.sub(r"\\(?:d|t|c)frac\b", r"\\frac", s)
    out: List[str] = []
    i = 0
    n = len(s)
    while i < n:
        if s.startswith("\\frac", i) and (i + 5 == n or not s[i + 5].isalpha()):
            num, j = _read_arg(s, i + 5)
            den, k = _read_arg(s, j)
            out.append(f"({expand_fracs(num)})/({expand_fracs(den)})")
            i = k
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def canonicalize_latex(s: str) -> str:
    """把 LaTeX 数学文本规范化为统一符号序列，抹平排版宏差异。"""
    s = unicodedata.normalize("NFKC", s)
    s = re.sub(r"<fig>.*?</fig>", " ", s, flags=re.S)
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"</?tbl>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"!\[\[[^\]]+\]\]", " ", s)
    s = re.sub(r"\\begin\{array\}\{[^}]*\}", "", s)
    s = expand_fracs(s)
    s = re.sub(r"\\sqrt\s*\[([^\]]+)\]", r"root(\1)", s)

    def repl_cmd(m: re.Match) -> str:
        cmd = m.group(1)
        return MACROS.get(cmd, cmd)

    s = re.sub(r"\\([a-zA-Z]+)", repl_cmd, s)
    s = re.sub(r"\\[,;:!~ ]", "", s)
    s = s.replace("\\\\", " ")
    s = s.replace("\\{", "{").replace("\\}", "}").replace("\\|", "|")
    s = re.sub(r"\^\{([^{}]+)\}", r"^\1", s)
    s = re.sub(r"_\{([^{}]+)\}", r"_\1", s)
    s = s.replace("$", "").replace("{", "").replace("}", "").replace("&", "")
    return s


def strip_boilerplate(s: str) -> str:
    """去掉题号、来源前缀、满分标注、选项引导符与填空横线。"""
    s = re.sub(r"(?m)^\s*[-*•]\s*", "", s)
    s = re.sub(r"来源[：:][^\n]+", "", s)
    s = re.sub(
        r"^\s*(?:【?\s*例\s*\$?\d+\$?\s*】?|\(\d+\)|\(\s*[IVX]+\s*\)|\d+\s*[.、．])\s*",
        "",
        s,
    )
    s = re.sub(r"[（(]?本题满分\s*\$?\d+\$?\s*分[）)]?", "", s)
    s = re.sub(r"_{2,}", "", s)
    s = re.sub(r"[（(]\s*[)）]", "", s)
    return s


def extract_math_segments(s: str) -> str:
    """提取文本中所有 LaTeX 数学片段。"""
    segs = []
    for m in re.finditer(r"\$\$(.*?)\$\$|\$(.*?)\$|\\\[(.*?)\\\]|\\\((.*?)\\\)", s, re.S):
        seg = next(g for g in m.groups() if g is not None)
        segs.append(seg)
    return " ".join(segs)


def normalize_all(raw_text: str) -> Tuple[str, str, str]:
    """返回三通道特征：(full_norm, math_norm, skel_norm)。"""
    cleaned = strip_boilerplate(raw_text)
    full_norm = KEEP_CHARS_RE.sub("", canonicalize_latex(cleaned)).lower()

    math_raw = extract_math_segments(cleaned)
    math_norm = KEEP_CHARS_RE.sub("", canonicalize_latex(math_raw)).lower()
    if not math_norm:
        # 纯 ASCII/符号手打公式（未包 $...$）时提取非中文片段作退化数学通道
        ascii_math = re.sub(r"[\u4e00-\u9fff]+", " ", canonicalize_latex(cleaned))
        math_norm = KEEP_CHARS_RE.sub("", ascii_math).lower()

    # 骨架通道：数字统一替换为 #，专抓「改数字/改参数」类真题改编
    skel_norm = re.sub(r"\d+", "#", math_norm)
    return full_norm, math_norm, skel_norm


def char_ngrams(s: str, n: int = 3) -> List[str]:
    if len(s) < n:
        return [s] if s else []
    return [s[i : i + n] for i in range(len(s) - n + 1)]


class TfidfIndex:
    """轻量纯标准库字符 n-gram TF-IDF 倒排索引。"""

    def __init__(self, docs: Sequence[str], n: int = 3):
        self.n = n
        self.N = len(docs)
        df: Counter = Counter()
        raw_tfs: List[Counter] = []
        for d in docs:
            tf = Counter(char_ngrams(d, n))
            raw_tfs.append(tf)
            for g in tf:
                df[g] += 1
        self.idf = {g: math.log((self.N + 1) / (c + 1)) + 1.0 for g, c in df.items()}
        self.inv: Dict[str, List[Tuple[int, float]]] = defaultdict(list)
        for idx, tf in enumerate(raw_tfs):
            if not tf:
                continue
            vec = {}
            sq = 0.0
            for g, cnt in tf.items():
                w = (1.0 + math.log(cnt)) * self.idf[g]
                vec[g] = w
                sq += w * w
            norm = math.sqrt(sq) or 1.0
            for g, w in vec.items():
                self.inv[g].append((idx, w / norm))

    def query(self, text: str, top_k: Optional[int] = 40) -> Dict[int, float]:
        gs = char_ngrams(text, self.n)
        if not gs:
            return {}
        tf = Counter(gs)
        qvec = {}
        sq = 0.0
        for g, cnt in tf.items():
            idf = self.idf.get(g)
            if idf is not None:
                w = (1.0 + math.log(cnt)) * idf
                qvec[g] = w
                sq += w * w
        if sq == 0.0:
            return {}
        qnorm = math.sqrt(sq)
        scores: Dict[int, float] = defaultdict(float)
        for g, w in qvec.items():
            qw = w / qnorm
            for idx, dw in self.inv[g]:
                scores[idx] += qw * dw
        if top_k is None:
            return dict(scores)
        top = sorted(scores.items(), key=lambda kv: -kv[1])[:top_k]
        return dict(top)


def seq_ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def lcs_contain_ratio(a: str, b: str) -> float:
    """最长公共连续子串占较短数学式长度的比例，用于识别公式嵌入/套壳改编。"""
    if not a or not b:
        return 0.0
    shorter = min(len(a), len(b))
    if shorter < 6:
        return 0.0
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size / shorter


def make_label(rec: dict) -> str:
    es = rec.get("exam_short") or EXAM_SHORT_MAP.get(rec.get("exam", ""), "数一")
    return f"{rec['year']}-{es}-{int(rec['num']):02d}"


def make_wikilink(rec: dict) -> str:
    label = make_label(rec)
    md_file = (rec.get("md_file") or "").strip()
    if md_file.endswith(".md"):
        md_file = md_file[:-3]
    if not md_file:
        exam = rec.get("exam") or "数学一"
        md_file = f"{exam}/{rec['year']}"
    return f"[[{CORPUS_MD_DIR_REL}/{md_file}|{label}]]"


def clean_preview(stem: str, max_len: int = 260) -> str:
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "[图]", stem or "")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 1].rstrip() + "…"


def tokenize_cn_bigrams(text: str) -> Set[str]:
    t = re.sub(r"[\s（）()\[\]，。、·：:;/\-—_A-Za-z0-9$]+", "", text or "")
    if len(t) < 2:
        return {t} if t else set()
    return {t[i : i + 2] for i in range(len(t) - 1)}


def jaccard(a: Set[str], b: Set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def infer_module_and_keywords(question: str, topic: str, chapter: str) -> Tuple[str, Set[str]]:
    """从题面/考点/章节推断所属模块（高数/线代/概率）及核心数学关键词集合。"""
    combined = f"{chapter} {topic} {question}"
    mod_votes: Counter = Counter()
    kws: Set[str] = set()
    if any(k in chapter for k in ("高数", "高等数学", "微积分")):
        mod_votes["高数"] += 4
    if any(k in chapter for k in ("线代", "线性代数")):
        mod_votes["线代"] += 4
    if any(k in chapter for k in ("概率", "数理统计")):
        mod_votes["概率"] += 4

    for kw, mod in MATH_TOPIC_KEYWORDS:
        if kw in combined:
            kws.add(kw)
            mod_votes[mod] += 2 if kw in f"{chapter} {topic}" else 1

    inferred_mod = mod_votes.most_common(1)[0][0] if mod_votes else ""
    return inferred_mod, kws


def build_twin_groups(records: Sequence[dict]) -> Dict[str, str]:
    """用并查集把同年跨卷同题归为同一 canonical label（优先数一，其次数二，最后数三）。"""
    label_to_rec = {make_label(r): r for r in records}
    parent: Dict[str, str] = {lb: lb for lb in label_to_rec}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        if a not in parent or b not in parent:
            return
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for lb, r in label_to_rec.items():
        for tw in r.get("twins") or []:
            if tw in parent:
                union(lb, tw)

    groups: Dict[str, List[str]] = defaultdict(list)
    for lb in label_to_rec:
        groups[find(lb)].append(lb)

    exam_rank = {"数一": 0, "数二": 1, "数三": 2}
    canonical_of: Dict[str, str] = {}
    for members in groups.values():
        members.sort(key=lambda lb: (exam_rank.get(label_to_rec[lb].get("exam_short", "数一"), 9), int(label_to_rec[lb]["num"])))
        rep = members[0]
        for lb in members:
            canonical_of[lb] = rep
    return canonical_of


def classify_match_level(
    score: float, cf: float, cm: float, cs: float, r_full: float, r_math: float, lcs_r: float
) -> Tuple[str, str]:
    """给出机筛级别与改编特征提示（仅供教练逐字核验，不替代数学判断）。"""
    hint = ""
    if cs >= 0.45 and (cs - cm) >= 0.08:
        hint = "数学骨架高度一致但数字/系数不同，疑似改数改编"
    elif lcs_r >= 0.68 and r_full < 0.72:
        hint = "核心表达式片段高度重合，疑似套壳/换问法改编"

    if score >= 0.72 or r_full >= 0.78 or (r_math >= 0.82 and cf >= 0.50):
        return "疑似真题原题", hint
    if score >= 0.48 or (cs >= 0.58 and cf >= 0.35) or (lcs_r >= 0.70 and cf >= 0.35):
        return "疑似真题改编", hint
    if score >= 0.30:
        return "同母题候选", hint
    return "弱相关参考", hint


def resolve_corpus_path(root: Optional[Path], corpus_arg: str) -> Path:
    if corpus_arg:
        return Path(corpus_arg).expanduser().resolve()
    env_path = os.environ.get("KAOYAN_MATH_ZHENTI_CORPUS", "").strip()
    if env_path:
        return Path(env_path).expanduser().resolve()
    if root is not None:
        return (root / CORPUS_RELPATH).resolve()
    return CORPUS_RELPATH.resolve()


def _frontmatter_val(text: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*(.+)$", text, re.M)
    return m.group(1).strip().strip("\"'") if m else ""


def _card_section(text: str, name: str) -> str:
    m = re.search(rf"###\s*{re.escape(name)}\s*\n(.*?)(?=\n### |\Z)", text, re.S)
    return m.group(1).strip() if m else ""


def find_card_by_qid(root: Path, qid: str) -> Optional[dict]:
    clean_qid = qid.replace("qid-", "").strip()
    if not clean_qid:
        return None
    base = root / "错题本"
    if not base.exists():
        return None
    for md in base.rglob("*.md"):
        m = QID_RE.search(md.name)
        if m and m.group(1) == clean_qid:
            text = md.read_text(encoding="utf-8", errors="ignore")
            return {
                "qid": f"qid-{clean_qid}",
                "path": md,
                "topic": _frontmatter_val(text, "topic"),
                "chapter": _frontmatter_val(text, "chapter_display") or md.parent.name,
                "source": _frontmatter_val(text, "source"),
                "question": _card_section(text, "题目"),
            }
    return None


def match_zhenti(
    records: Sequence[dict],
    question: str,
    topic: str = "",
    chapter: str = "",
    exam_filter: str = "all",
    limit: int = 5,
    practice_limit: int = 5,
) -> dict:
    """核心匹配与联练推荐引擎（纯内存，方便单元测试直接调用）。"""
    # 先对全库建 twin 分组，再按 exam_filter 过滤
    canonical_of = build_twin_groups(records)

    target_exam_short = EXAM_SHORT_MAP.get(exam_filter, "") if exam_filter != "all" else ""
    filtered: List[dict] = []
    for r in records:
        es = r.get("exam_short") or EXAM_SHORT_MAP.get(r.get("exam", ""), "数一")
        if target_exam_short and es != target_exam_short:
            continue
        filtered.append(r)

    if not filtered:
        return {
            "corpus_available": True,
            "corpus_size": 0,
            "origin_candidates": [],
            "practice_recommendations": [],
        }

    # 为语料构建三通道归一化缓存
    norm_docs = [normalize_all(r.get("stem") or "") for r in filtered]
    idx_full = TfidfIndex([d[0] for d in norm_docs], n=3)
    idx_math = TfidfIndex([d[1] for d in norm_docs], n=3)
    idx_skel = TfidfIndex([d[2] for d in norm_docs], n=4)

    q_full, q_math, q_skel = normalize_all(question)
    s_full = idx_full.query(q_full, top_k=60) if q_full else {}
    s_math = idx_math.query(q_math, top_k=60) if q_math else {}
    s_skel = idx_skel.query(q_skel, top_k=60) if q_skel else {}

    cand_indices = set(s_full) | set(s_math) | set(s_skel)

    # 1) 真题溯源与改编候选（按 twin 组去重，每组保留最高分代表）
    group_best: Dict[str, dict] = {}
    for ci in cand_indices:
        rec = filtered[ci]
        cf = s_full.get(ci, 0.0)
        cm = s_math.get(ci, 0.0)
        cs = s_skel.get(ci, 0.0)
        d_full, d_math, _ = norm_docs[ci]
        r_full = seq_ratio(q_full, d_full) if q_full and d_full else 0.0
        r_math = seq_ratio(q_math, d_math) if q_math and d_math else 0.0
        lcs_r = lcs_contain_ratio(q_math, d_math) if q_math and d_math else 0.0

        score = 0.30 * cf + 0.22 * cm + 0.16 * cs + 0.14 * r_full + 0.10 * r_math + 0.08 * lcs_r
        if score < 0.12:
            continue

        lb = make_label(rec)
        gid = canonical_of.get(lb, lb)
        level, hint = classify_match_level(score, cf, cm, cs, r_full, r_math, lcs_r)

        entry = {
            "id": rec.get("id") or lb,
            "label": lb,
            "canonical_group": gid,
            "twins": list(rec.get("twins") or []),
            "year": int(rec["year"]),
            "exam": rec.get("exam") or "数学一",
            "exam_short": rec.get("exam_short") or "数一",
            "num": int(rec["num"]),
            "qtype": rec.get("qtype") or "",
            "module": rec.get("module") or "",
            "topic": rec.get("topic") or "",
            "difficulty": rec.get("difficulty") or "",
            "md_file": rec.get("md_file") or "",
            "wikilink": make_wikilink(rec),
            "score": round(score, 4),
            "channels": {
                "full": round(cf, 3),
                "math": round(cm, 3),
                "skel": round(cs, 3),
                "seq_full": round(r_full, 3),
                "seq_math": round(r_math, 3),
                "lcs": round(lcs_r, 3),
            },
            "match_level": level,
            "adaptation_hint": hint,
            "stem_preview": clean_preview(rec.get("stem") or ""),
            "_idx": ci,
        }

        prev = group_best.get(gid)
        # 同 twin 组：分差极小(<0.02)时优先展示数学一代表题
        if prev is None or entry["score"] > prev["score"] + 0.02 or (
            abs(entry["score"] - prev["score"]) <= 0.02
            and entry["exam_short"] == "数一"
            and prev["exam_short"] != "数一"
        ):
            group_best[gid] = entry

    ranked_origins = sorted(group_best.values(), key=lambda x: (-x["score"], -x["year"]))
    origin_candidates = []
    for item in ranked_origins[:limit]:
        clean_item = {k: v for k, v in item.items() if k not in ("_idx", "canonical_group")}
        origin_candidates.append(clean_item)

    # 2) 同母题/同考点可一起练习的对应真题推荐：
    # 仅排除排名第一的原题/母题自身 twin 组（以及字面几乎完全一致的跨年重题 seq_full >= 0.92），
    # 保留其他年份高相似的同母题真题作为最高价值联练推荐。
    exact_groups: Set[str] = set()
    if ranked_origins:
        top0 = ranked_origins[0]
        if top0["match_level"] == "疑似真题原题" or (
            top0["match_level"] == "疑似真题改编" and top0["score"] >= 0.52
        ):
            exact_groups.add(top0["canonical_group"])
        for item in ranked_origins[1:]:
            if item["channels"]["seq_full"] >= 0.92:
                exact_groups.add(item["canonical_group"])

    inferred_mod, query_kws = infer_module_and_keywords(question, topic, chapter)
    # 若 top 溯源候选信号较强且自带 module/topic，补强目标考点锚点
    anchor_topic = topic.strip()
    if ranked_origins and ranked_origins[0]["score"] >= 0.35:
        top0 = ranked_origins[0]
        if not inferred_mod and top0["module"]:
            inferred_mod = top0["module"]
        if top0["topic"]:
            anchor_topic = f"{anchor_topic} {top0['topic']}".strip()
            for kw, _ in MATH_TOPIC_KEYWORDS:
                if kw in top0["topic"]:
                    query_kws.add(kw)

    query_topic_tokens = tokenize_cn_bigrams(anchor_topic or chapter)
    # 获取更宽的骨架/数学召回池供联练打分
    broad_full = idx_full.query(q_full, top_k=120) if q_full else {}
    broad_math = idx_math.query(q_math, top_k=120) if q_math else {}
    broad_skel = idx_skel.query(q_skel, top_k=120) if q_skel else {}

    prac_group_best: Dict[str, dict] = {}
    for ci, rec in enumerate(filtered):
        lb = make_label(rec)
        gid = canonical_of.get(lb, lb)
        if gid in exact_groups:
            continue

        cand_topic = (rec.get("topic") or "").strip()
        cand_mod = (rec.get("module") or "").strip()
        cand_es = rec.get("exam_short") or "数一"
        cand_year = int(rec["year"])

        # 考点语义匹配
        t_sim = 0.0
        kw_hits: List[str] = []
        if cand_topic:
            if query_topic_tokens:
                t_sim = jaccard(query_topic_tokens, tokenize_cn_bigrams(cand_topic))
            if anchor_topic and (cand_topic in anchor_topic or anchor_topic in cand_topic):
                t_sim = max(t_sim, 0.80)
            for kw in query_kws:
                if kw in cand_topic:
                    kw_hits.append(kw)
            if kw_hits:
                t_sim = max(t_sim, min(0.85, 0.45 + 0.20 * len(kw_hits)))

        # 结构/数学相似度（让无 topic 标签的 1987-2009 经典母题也能被召回）
        cf = broad_full.get(ci, 0.0)
        cm = broad_math.get(ci, 0.0)
        cs = broad_skel.get(ci, 0.0)
        struct_sim = 0.40 * cs + 0.35 * cm + 0.25 * cf

        if t_sim < 0.15 and struct_sim < 0.16:
            continue

        # 模块一致性加减分
        mod_adj = 0.0
        if inferred_mod and cand_mod:
            mod_adj = 0.12 if cand_mod == inferred_mod else -0.25

        # 数一优先 + 近10年优先（温和权重，不掩盖强相关数二/数三经典题）
        exam_adj = 0.08 if cand_es == "数一" else 0.02
        recency_adj = 0.06 if cand_year >= 2016 else (0.03 if cand_year >= 2010 else 0.0)

        p_score = 0.52 * t_sim + 0.48 * struct_sim + mod_adj + exam_adj + recency_adj
        if p_score < 0.22:
            continue

        reasons: List[str] = []
        if cand_topic and (t_sim >= 0.35 or kw_hits):
            reasons.append(f"同考点「{cand_topic}」")
        elif kw_hits:
            reasons.append(f"命中「{'/'.join(kw_hits[:2])}」")
        if cs >= 0.35 or cm >= 0.32:
            reasons.append("同母题骨架")
        elif struct_sim >= 0.22:
            reasons.append("题面结构相近")
        if cand_es != "数一":
            reasons.append(f"{cand_es}跨卷联练")
        elif cand_year >= 2016:
            reasons.append("数一近十年真题")
        if rec.get("difficulty"):
            reasons.append(rec["difficulty"])

        entry = {
            "id": rec.get("id") or lb,
            "label": lb,
            "canonical_group": gid,
            "twins": list(rec.get("twins") or []),
            "year": cand_year,
            "exam": rec.get("exam") or "数学一",
            "exam_short": cand_es,
            "num": int(rec["num"]),
            "qtype": rec.get("qtype") or "",
            "module": cand_mod,
            "topic": cand_topic,
            "difficulty": rec.get("difficulty") or "",
            "md_file": rec.get("md_file") or "",
            "wikilink": make_wikilink(rec),
            "practice_score": round(p_score, 4),
            "reason": "·".join(reasons) or "同类真题参考",
            "stem_preview": clean_preview(rec.get("stem") or "", max_len=180),
        }

        prev = prac_group_best.get(gid)
        if prev is None or entry["practice_score"] > prev["practice_score"] + 0.02 or (
            abs(entry["practice_score"] - prev["practice_score"]) <= 0.02
            and entry["exam_short"] == "数一"
            and prev["exam_short"] != "数一"
        ):
            prac_group_best[gid] = entry

    ranked_prac = sorted(prac_group_best.values(), key=lambda x: (-x["practice_score"], -x["year"]))
    # 年份多样性约束：同一年最多选 2 道，避免集中于同一套卷子
    practice_recs: List[dict] = []
    year_counts: Counter = Counter()
    for item in ranked_prac:
        if len(practice_recs) >= practice_limit:
            break
        if year_counts[item["year"]] >= 2:
            continue
        year_counts[item["year"]] += 1
        practice_recs.append({k: v for k, v in item.items() if k != "canonical_group"})

    return {
        "corpus_available": True,
        "corpus_size": len(filtered),
        "inferred_module": inferred_mod,
        "extracted_keywords": sorted(query_kws),
        "origin_candidates": origin_candidates,
        "practice_recommendations": practice_recs,
    }


def render_zhenti_section(
    origin_candidates: Sequence[dict],
    practice_recs: Sequence[dict],
    origin_note: str = "",
    diff_note: str = "",
) -> str:
    """生成写入错题卡的 `### 真题溯源与联练` Markdown 区块。"""
    lines = [SECTION_TITLE]
    if origin_note.strip():
        lines.append(f"- 溯源结论：{origin_note.strip()}")
    elif origin_candidates:
        top = origin_candidates[0]
        tw = f"（跨卷同题：{'、'.join(top['twins'])}）" if top.get("twins") else ""
        lines.append(
            f"- 机筛候选（待复核）：{top['match_level']} — {top['wikilink']}{tw}（匹配度 {top['score']:.2f}）"
        )
    else:
        lines.append("- 溯源结论：未检索到高置信度历年真题对应（暂按常规模拟/教材题归档）")

    if diff_note.strip():
        lines.append(f"- 改编对比：{diff_note.strip()}")

    for rec in practice_recs:
        reason = " ".join((rec.get("reason") or "").split())
        lines.append(f"- 推荐联练：{rec['wikilink']} — {reason}")

    return "\n".join(lines) + "\n"


def inject_zhenti_section(path: Path, block: str) -> bool:
    """幂等写入/更新 `### 真题溯源与联练`，位于 `### 相关题目` 或 `### 历史记录` 之前。"""
    text = path.read_text(encoding="utf-8")
    if SECTION_TITLE in text:
        new = re.sub(
            rf"{re.escape(SECTION_TITLE)}\s*\n.*?(?=\n### |\Z)",
            block.rstrip() + "\n",
            text,
            count=1,
            flags=re.S,
        )
    elif RELATED_TITLE in text:
        new = text.replace(RELATED_TITLE, block + "\n" + RELATED_TITLE, 1)
    elif HISTORY_TITLE in text:
        new = text.replace(HISTORY_TITLE, block + "\n" + HISTORY_TITLE, 1)
    else:
        new = text.rstrip() + "\n\n" + block
    if new == text:
        return False
    atomic_write(path, new)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="考研数学真题溯源、母题改编识别与同源联练推荐")
    parser.add_argument("obsidian_root", nargs="?", default=None)
    parser.add_argument("--question-id", dest="question_id", default="", help="已有错题卡 qid（自动读取题面/考点/章节）")
    parser.add_argument("--question", default="", help="题面文本（含 LaTeX 与选项）")
    parser.add_argument("--topic", default="", help="考点关键词")
    parser.add_argument("--chapter", default="", help="所属章节")
    parser.add_argument("--exam", default="all", choices=["all", "数学一", "数学二", "数学三"], help="限定卷种（默认全三卷）")
    parser.add_argument("--limit", type=int, default=5, help="返回溯源候选条数")
    parser.add_argument("--practice-limit", type=int, default=5, help="返回可一起练习的对应真题条数")
    parser.add_argument("--corpus", default="", help="自定义 math_zhenti_1987_2026.json 路径")
    parser.add_argument("--write", action="store_true", help="将溯源与联练区块幂等回写到 --question-id 对应卡片")
    parser.add_argument("--origin-note", default="", help="配合 --write：教练数学核验后的溯源结论")
    parser.add_argument("--diff-note", default="", help="配合 --write：与真题母题的改编对比说明")
    parser.add_argument("--dry-run", action="store_true", help="配合 --write 仅预览拟写入内容，不落盘")
    args = parser.parse_args()

    root: Optional[Path] = None
    try:
        root = resolve_obsidian_root(args.obsidian_root)
    except SystemExit:
        if not args.corpus:
            raise

    card = find_card_by_qid(root, args.question_id) if (root and args.question_id) else None
    question = args.question.strip() or (card["question"] if card else "")
    topic = args.topic.strip() or (card["topic"] if card else "")
    chapter = args.chapter.strip() or (card["chapter"] if card else "")

    corpus_path = resolve_corpus_path(root, args.corpus)
    if not corpus_path.exists():
        print(
            json.dumps(
                {
                    "corpus_available": False,
                    "corpus_path": str(corpus_path),
                    "message": (
                        "未找到本地数学真题库 JSON（默认路径：资料库/数学一/历年真题_MD/math_zhenti_1987_2026.json），"
                        "已跳过真题溯源；禁止凭记忆编造具体年份与题号。"
                    ),
                    "query": {
                        "question_id": card["qid"] if card else (args.question_id or None),
                        "topic": topic,
                        "chapter": chapter,
                    },
                    "origin_candidates": [],
                    "practice_recommendations": [],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    records = json.loads(corpus_path.read_text(encoding="utf-8"))
    result = match_zhenti(
        records=records,
        question=question,
        topic=topic,
        chapter=chapter,
        exam_filter=args.exam,
        limit=max(1, args.limit),
        practice_limit=max(0, args.practice_limit),
    )
    result["corpus_path"] = str(corpus_path)
    result["query"] = {
        "question_id": card["qid"] if card else (args.question_id or None),
        "topic": topic,
        "chapter": chapter,
        "exam": args.exam,
    }

    if args.write and card:
        block = render_zhenti_section(
            result["origin_candidates"],
            result["practice_recommendations"],
            origin_note=args.origin_note,
            diff_note=args.diff_note,
        )
        result["rendered_section"] = block
        if args.dry_run:
            result["written"] = False
            result["dry_run"] = True
        else:
            result["written"] = inject_zhenti_section(card["path"], block)
            result["card_path"] = str(card["path"])

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

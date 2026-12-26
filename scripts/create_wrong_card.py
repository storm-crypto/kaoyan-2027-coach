#!/usr/bin/env python3
"""创建新的错题追踪卡，并尽量完整保留题面原文。

用法:
  python3 create_wrong_card.py [OBSIDIAN_ROOT] [科目]
      --chapter [章节]
      --topic [考点关键词]
      --source [来源]
      --question-id [qid-xxxxxxxxxxxx]
      --question [题干文本]
      [--options [多行选项文本]]
      [--option [单个选项]]
      [--error-tag 标签]
      [--wrong-reason 文本]
      [--diagnosis 文本]        # 408潜在误区，不冒充实际错因
      [--core-rule 文本]        # 408带适用前提的长期规则
      [--solution 文本]
      [--pitfall 文本]
      [--point-judgment 文本]
      [--first-step 文本]
      [--formal-solution 文本]
      [--mistake-analysis 文本]
      [--next-time 文本]        # 408可用别名 --sop
      [--point-location 文本]
      [--breakthrough 文本]
      [--question-type 选择题|综合题]
      [--answer-analysis 文本]  # 旧别名 --option-analysis
      [--mechanism 文本]        # 旧别名 --dual-track
      [--trap 文本]
      [--knowledge-link 文本]
      [--memory-hook 文本]
      [--check-question 文本]   # 408可用别名 --variant，完整无答案变式
      [--zhenti-origin 文本]    # 数学一可选：经核验的真题溯源、母题改编对比与推荐联练真题
      [--figure "vault相对路径|图N：说明[|宽度]"]
      [--question-figure "vault相对路径|图N：说明[|宽度]"]
      [--status 不会|半会|会]
      [--comment 简评]
      [--today YYYY-MM-DD]

说明:
- 题面统一只写入“### 题目”，不再单独生成“### 选项（如有）”区块。
- 配图先用 create_figure.py 生成，再把它返回的 figure_arg 原样传给 --figure；
  --figure 落在“### 图示”（紧跟突破口小节之后），--question-figure 落在题面末尾。
- 若传入 --options/--option，会直接按原顺序拼接到题目正文末尾。
- 新建卡片时必须一次性传入完整解析；脚本会拒绝写出“待补充”占位符。
- 题干、选项与详解中的数学公式必须使用 $...$ 或 $$...$$ 包裹。
"""
import argparse
import json
import re
import sys
from datetime import timedelta
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from constants import (
    SRS_DEFAULT_EASE_FACTOR,
    SRS_EASE_REWARD_STEP,
    SRS_GRADUATED_INTERVAL_DAYS,
    SRS_HALF_KNOWN_INTERVAL_MULTIPLIER,
)
from env_util import atomic_write, json_error, resolve_obsidian_root, sanitize_path_segment
from figure_ops import figure_captions, parse_figure_specs, render_figure_block
from frontmatter import serialize_frontmatter
from study_ops import parse_today
from wrong_card_path_map import resolve_wrong_card_chapter
from paper_card_links import ERROR_TYPES, question_number, validate_question_number
from cs_card_layout import DIAGNOSIS, BREAKTHROUGH, ANALYSIS, SOP, VARIANT, PENDING_VARIANT, heading_name
from card_progress import upsert_card_progress

QUESTION_ID_RE = re.compile(r"^qid-[0-9a-f]{12}$")
INVALID_PATH_CHARS_RE = re.compile(r'[\\/:*?"<>|]+')
WHITESPACE_RE = re.compile(r"\s+")
LATEX_SEGMENT_RE = re.compile(r"\$\$.*?\$\$|\$(?!\$).*?(?<!\$)\$", re.S)
DISPLAY_MATH_SEGMENT_RE = re.compile(r"\$\$.*?\$\$", re.S)
INLINE_MATH_SEGMENT_RE = re.compile(r"\$[^$]+\$")
WIKILINK_ALIAS_RE = re.compile(r"\[\[[^|\]]+\|([^\]]+)\]\]")
WIKILINK_PLAIN_RE = re.compile(r"\[\[([^\]]+)\]\]")
DISPLAY_BLOCK_DELIM = "$$"
TAG_VALUE_MAX_LENGTH = 32
PLACEHOLDER_TOKENS = ("待补充", "待补题干")
UNWRAPPED_MATH_PATTERNS = (
    re.compile(
        r"\\(?:frac|dfrac|tfrac|sqrt|sum|prod|int|lim|sin|cos|tan|cot|sec|csc|ln|log|exp|"
        r"cdot|times|leq|geq|neq|infty|left|right|mathrm|text)\b"
    ),
    re.compile(r"[A-Za-z0-9\)\]]\s*(?:\^|_)\s*[{(]?[A-Za-z0-9+-]"),
    re.compile(r"[A-Za-z](?:['′]{0,2})?\([^)\n]+\)\s*(?:[<>]=?|=|≤|≥|≠)\s*[-+*/()A-Za-z0-9]"),
    re.compile(r"(?<![A-Za-z])[A-Za-z](?:['′]{0,2})?\s*(?:[<>]=?|=|≤|≥|≠)\s*[-+*/()A-Za-z0-9]"),
)

# 排版可读性硬约束：单条详解行的散文长度上限（LaTeX 不计），以及规范解法单行散文上限。
# 长度衡量的是“散文密度”，公式先被 strip 掉，避免合法的长块公式被误判为拥挤。
MAX_DETAIL_LINE_LENGTH = 120
MAX_SINGLE_LINE_FORMAL_SOLUTION_LENGTH = 80
# 规范解法挤成一行时的「行内公式墙」阈值：散文 strip 掉 LaTeX 后量不出来，
# 所以另按「一行里连排多少段行内 $...$」和「单行 raw 字数」来兜。
MAX_FORMAL_INLINE_SEGMENTS_PER_LINE = 3
MAX_SINGLE_LINE_FORMAL_RAW_LENGTH = 140
# 考点判断/考点定位 里若把多个字段塞进同一行，就属于拥挤；这些是结构化字段标签。
STRUCTURED_POINT_LABELS = ("题型定位", "题型", "章节", "考点", "难度", "考频", "关键题眼", "核心障碍", "突破口")


SUBJECT_MAP = {
    "数学一": "数学一",
    "数学": "数学一",
    "408": "408",
    "政治": "政治",
    "英语一": "英语一",
    "英语": "英语一",
}

SUBJECT_TAGS = {
    "数学一": "math1",
    "408": "408",
    "政治": "politics",
    "英语一": "english1",
}


def parse_args() -> Tuple[Path, argparse.Namespace]:
    raw_args = sys.argv[1:]
    obsidian_root_arg = None
    if (
        raw_args
        and raw_args[0] not in SUBJECT_MAP
        and not raw_args[0].startswith("--")
        and looks_like_obsidian_root_arg(raw_args[0])
    ):
        obsidian_root_arg = raw_args[0]
        raw_args = raw_args[1:]

    parser = argparse.ArgumentParser(description="创建新的错题追踪卡")
    parser.add_argument("subject", help="科目，如 数学一 / 408 / 政治 / 英语一")
    parser.add_argument("--chapter", required=True, help="章节/模块")
    parser.add_argument("--topic", required=True, help="考点关键词")
    parser.add_argument("--source", required=True, help="来源，如 900题 / 王道")
    parser.add_argument("--question-id", required=True, help="题卡主键 qid-xxxxxxxxxxxx")
    parser.add_argument("--question-number", type=int, help="可选卷面题号，用于 /score 自动关联")
    parser.add_argument("--error-type", choices=ERROR_TYPES, help="可选结构化错误类型，由调用方判断")
    parser.add_argument("--question", required=True, help="题面原文；如有选项，建议直接一起传入")
    parser.add_argument("--options", default="", help="多行选项文本，可选")
    parser.add_argument("--option", action="append", default=[], help="单个选项，可重复传入")
    parser.add_argument("--error-tag", action="append", default=[], help="错因标签，可重复传入")
    parser.add_argument("--wrong-reason", default="", help="错误原因，可多行")
    parser.add_argument("--solution", default="", help="正确思路/核心结论，可多行")
    parser.add_argument("--pitfall", default="", help="易错点/变式提醒，可多行")
    parser.add_argument("--point-judgment", default="", help="数学详解：考点判断，可多行")
    parser.add_argument("--first-step", default="", help="数学详解：第一步怎么想到，可多行")
    parser.add_argument("--formal-solution", default="", help="数学详解：规范解法，可多行")
    parser.add_argument("--mistake-analysis", default="", help="数学详解：错因定位，可多行")
    parser.add_argument("--next-time", "--sop", dest="next_time", default="", help="数学一的下次动作 / 408 的三步 SOP；--sop 为别名")
    parser.add_argument("--diagnosis", default="", help="408：本题诱发的误区与原因；与 --wrong-reason 中的用户实际表现分开")
    parser.add_argument("--core-rule", default="", help="408：带适用前提的一句话正确规则，写入提炼 SOP")
    parser.add_argument("--point-location", default="", help="408详解：模块、叶子章节与核心考点，可多行")
    parser.add_argument("--breakthrough", default="", help="408详解：题面触发信号、为什么选方法及第一步动作")
    parser.add_argument("--question-type", choices=["选择题", "综合题"], help="408题型；无选项的问答、计算、算法设计题均用综合题。省略时仅按题面选项识别")
    parser.add_argument("--answer-analysis", "--option-analysis", dest="option_analysis", default="", help="408详解：选项判断或逐问解答；--option-analysis 为兼容别名")
    parser.add_argument("--mechanism", "--dual-track", dest="dual_track", default="", help="408可选补充：关键机制与边界；--dual-track 为兼容别名")
    parser.add_argument("--trap", default="", help="兼容旧调用：潜在误区，放入精准把脉；新调用用 --diagnosis")
    parser.add_argument("--knowledge-link", default="", help="408详解：知识网络串联，可多行")
    parser.add_argument("--memory-hook", default="", help="408：10字以内考场口令，放入提炼 SOP")
    parser.add_argument(
        "--check-question",
        "--variant",
        dest="check_question",
        action="append",
        default=[],
        help="数学一理解检查 / 408完整变式题面（不含答案）；--variant 为别名，408新归档只传一道",
    )
    parser.add_argument(
        "--zhenti-origin",
        default="",
        help="数学一可选：经 match_math_zhenti.py 核验的真题溯源、母题改编对比与推荐联练真题，可多行",
    )
    parser.add_argument(
        "--site-ref",
        default="",
        help="可选：11408 刷题网站题号引用，格式 site_key:site_qid，写入 frontmatter 以支持双向同步",
    )
    parser.add_argument(
        "--figure",
        action="append",
        default=[],
        help='解题辅助图，格式 "vault相对路径|图N：说明[|宽度]"，可重复；来自 create_figure.py 的 figure_arg',
    )
    parser.add_argument(
        "--question-figure",
        action="append",
        default=[],
        help='题面自带的图（题目原本就画了图），格式同 --figure，落在题面末尾而非详解区',
    )
    parser.add_argument(
        "--status",
        default="不会",
        choices=["不会", "半会", "会"],
        help="新建卡片时的初始掌握状态，默认 不会",
    )
    parser.add_argument("--comment", default="首次归档", help="历史记录中的一句话简评")
    parser.add_argument("--today", help="用于测试的日期 YYYY-MM-DD")
    args = parser.parse_args(raw_args)
    return resolve_obsidian_root(obsidian_root_arg), args


def split_nonempty_lines(text: str) -> List[str]:
    return [line.strip() for line in text.splitlines() if line.strip()]


def looks_like_obsidian_root_arg(token: str) -> bool:
    candidate = Path(token).expanduser()
    return (
        candidate.exists()
        or candidate.is_absolute()
        or token in {".", ".."}
        or token.startswith(("~/", "./", "../"))
        or "/" in token
        or "\\" in token
    )


def normalize_subject(subject: str) -> str:
    normalized = SUBJECT_MAP.get(subject)
    if not normalized:
        json_error(f"未知科目 '{subject}'，支持: {', '.join(SUBJECT_MAP.keys())}")
    return normalized


def sanitize_tag_value(text: str) -> str:
    value = text.strip().lower()
    value = INVALID_PATH_CHARS_RE.sub("-", value)
    value = WHITESPACE_RE.sub("-", value)
    value = re.sub(r"-{2,}", "-", value).strip("-")
    if len(value) > TAG_VALUE_MAX_LENGTH:
        truncated = value[:TAG_VALUE_MAX_LENGTH].rstrip("-")
        if "-" in truncated:
            truncated = truncated.rsplit("-", 1)[0]
        value = truncated or value[:TAG_VALUE_MAX_LENGTH].strip("-")
    return value or "unknown"


def merge_explicit_options(options_text: str, option_args: Sequence[str]) -> List[str]:
    lines = split_nonempty_lines(options_text)
    for item in option_args:
        lines.extend(split_nonempty_lines(item))
    return lines


def detect_duplicate_options(question_text: str, explicit_options: Sequence[str]) -> List[str]:
    """检测 --question 是否已包含与 --option/--options 完全相同的选项行。

    返回重复出现的选项列表（按字面 strip 后比较）。空表示无冲突。
    调用方应在拼接前检查并 fail fast，避免双传导致选项在 ### 题目 区块重复落盘。
    """
    if not explicit_options:
        return []
    question_lines = split_nonempty_lines(question_text)
    question_set = {line.strip() for line in question_lines if line.strip()}
    explicit_set = {opt.strip() for opt in explicit_options if opt.strip()}
    return sorted(question_set & explicit_set)


def build_question_lines(question_text: str, explicit_options: Sequence[str]) -> Tuple[List[str], str]:
    question_lines = split_nonempty_lines(question_text)
    if explicit_options:
        question_lines = [*question_lines, *explicit_options]
        return question_lines, "explicit"
    return question_lines, "none"


def clean_bullet_line(line: str) -> str:
    """去除已有列表标记（-、*、+ 以及嵌套的 `- - `），避免重复包装产生双圆点。"""
    stripped = line.strip()
    return re.sub(r"^(?:[-*+]\s+)+", "", stripped).strip()


def render_bullet_block(lines: Sequence[str], fallback: str, *, normalize_markers: bool = True) -> str:
    items = list(lines) or [fallback]
    return "\n".join(f"- {clean_bullet_line(line) if normalize_markers else line}" for line in items)


def _has_rich_markdown_structure(text: str) -> bool:
    """判断是否包含标题、表格、引用块、代码围栏或独立块公式。"""
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped == DISPLAY_BLOCK_DELIM:
            return True
        if re.match(r"^#{2,6}\s+", stripped):
            return True
        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            return True
        if stripped.startswith(">"):
            return True
        if re.match(r"^(?:`{3,}|~{3,})", stripped):
            return True
    return False


def render_math_structured_block(text: str, fallback: str) -> str:
    """数学详解结构化区块渲染器（完全向后兼容）。

    - 普通纯文本/列表输入 → 沿用 render_bullet_block，保证旧调用与单测输出 100% 一致。
    - 包含子标题（####）、Markdown 表格（如六维思维反应表）、块公式（$$...$$）、
      引用块（> 思维口令）或代码围栏（```mermaid）时 → 保留结构化 Markdown 版式，
      确保表格行、块公式、代码围栏、列表组内部连续（单 \\n），不同块之间留一个空行。
    """
    if not has_nonempty_text(text):
        return f"- {fallback}"
    if not _has_rich_markdown_structure(text):
        return render_bullet_block(split_nonempty_lines(text), fallback)

    units: List[str] = []
    buf: List[str] = []
    mode = ""  # "", "math", "fence", "table", "quote", "list"
    fence_marker = ""

    def flush_buf() -> None:
        nonlocal buf, mode
        if buf:
            units.append("\n".join(buf))
            buf = []
        mode = ""

    for raw_line in text.splitlines():
        stripped = raw_line.strip()

        if mode == "fence":
            buf.append(raw_line.rstrip())
            if re.fullmatch(re.escape(fence_marker[0]) + "{" + str(len(fence_marker)) + r",}[ \t]*", stripped):
                flush_buf()
                fence_marker = ""
            continue

        if mode == "math":
            if stripped == DISPLAY_BLOCK_DELIM:
                buf.append(DISPLAY_BLOCK_DELIM)
                flush_buf()
            elif stripped:
                buf.append(stripped)
            continue

        if not stripped:
            flush_buf()
            continue

        fence_m = re.match(r"^(`{3,}|~{3,})", stripped)
        if fence_m:
            flush_buf()
            mode = "fence"
            fence_marker = fence_m.group(1)
            buf = [raw_line.rstrip()]
            continue

        if stripped == DISPLAY_BLOCK_DELIM:
            flush_buf()
            mode = "math"
            buf = [DISPLAY_BLOCK_DELIM]
            continue

        if stripped.startswith("|") and stripped.endswith("|") and stripped.count("|") >= 2:
            if mode != "table":
                flush_buf()
                mode = "table"
            buf.append(stripped)
            continue

        if stripped.startswith(">"):
            if mode != "quote":
                flush_buf()
                mode = "quote"
            buf.append(stripped)
            continue

        if re.match(r"^(?:[-*+]\s+|\d+[\.\)]\s+)", stripped):
            if mode != "list":
                flush_buf()
                mode = "list"
            buf.append(raw_line.rstrip())
            continue

        flush_buf()
        units.append(stripped)

    if mode == "math":
        # `$$` 未闭合时保守退回原非空行，不丢内容
        return "\n".join(split_nonempty_lines(text))
    flush_buf()
    return "\n\n".join(units) if units else f"- {fallback}"


def render_preserved_markdown_block(text: str, fallback: str) -> str:
    """保留作者写出的段落、标题、表格和列表，不把每一行强制变成 bullet。"""
    return text.strip() or fallback


def render_markdown_block(text: str, fallback: str) -> str:
    """把规范解法规整成「疏朗」版式：块单元之间留恰好一个空行。

    块单元 = 一段 `$$...$$` 块公式（可跨多行，内部保持单 `\\n` 连续，MathJax/Obsidian
    才认 display），或块外一行非空文字。模型传入的空行先统一丢弃，再在单元之间重新
    插入恰好一个空行——这样无论模型写得紧还是松，落盘都是同一套可扫读版式，且 `$$`
    块前后必有空行。否则 Obsidian 会把步骤行和块公式挤成一坨、`$$` 也得不到 display 间距。

    单行 `$$...$$`（定界与公式同一行）当普通文字单元原样保留。`$$` 不成对（块未闭合）
    时保守降级：按原非空行单 `\\n` 拼接，绝不臆造闭合或丢内容。空内容才回退占位。
    """
    units: List[str] = []
    block_buf: List[str] = []
    in_block = False
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped == DISPLAY_BLOCK_DELIM:
            if in_block:
                block_buf.append(DISPLAY_BLOCK_DELIM)
                units.append("\n".join(block_buf))
                block_buf = []
                in_block = False
            else:
                block_buf = [DISPLAY_BLOCK_DELIM]
                in_block = True
            continue
        if in_block:
            if stripped:
                block_buf.append(stripped)
            continue
        if stripped:
            units.append(stripped)
    if in_block:  # `$$` 未闭合：放弃疏朗重排，保守拼接，不损坏内容
        lines = split_nonempty_lines(text)
        return "\n".join(lines) if lines else f"- {fallback}"
    if not units:
        return f"- {fallback}"
    return "\n\n".join(units)


def clean_numbered_line(line: str) -> str:
    """去除已有编号符号（1.、1)、(1) 以及双编号 `1. 1. ` 等），避免产生重复编号。"""
    stripped = line.strip()
    return re.sub(r"^(?:\(?\d+[\.\)、]\s+)+", "", stripped).strip()


def render_numbered_block(lines: Sequence[str], fallback: str) -> str:
    items = list(lines) or [fallback]
    return "\n".join(f"{index}. {clean_numbered_line(line)}" for index, line in enumerate(items, start=1))


def merge_repeated_lines(values: Sequence[str]) -> List[str]:
    lines: List[str] = []
    for value in values:
        lines.extend(split_nonempty_lines(value))
    return lines


def has_nonempty_text(value: str) -> bool:
    return bool(split_nonempty_lines(value))


def has_nonempty_values(values: Sequence[str]) -> bool:
    return bool(merge_repeated_lines(values))


def validate_chapter_argument(chapter: str) -> None:
    normalized = chapter.strip()
    if "/" in normalized or "\\" in normalized:
        json_error(
            "--chapter 应传章节键而不是目录路径，例如传“数列极限”，不要传“高等数学/01 第一章 函数、极限、连续/03 第三节 数列极限”"
        )


def validate_required_detail_fields(subject: str, args: argparse.Namespace) -> None:
    if subject == "数学一":
        checks = [
            ("--point-judgment", has_nonempty_text(args.point_judgment)),
            ("--first-step", has_nonempty_text(args.first_step)),
            ("--formal-solution", has_nonempty_text(args.formal_solution)),
            ("--mistake-analysis", has_nonempty_text(args.mistake_analysis)),
            ("--pitfall", has_nonempty_text(args.pitfall)),
            ("--next-time", has_nonempty_text(args.next_time)),
            ("--check-question（至少 1 条）", has_nonempty_values(args.check_question)),
        ]
    elif subject == "408":
        checks = [
            ("--point-location", has_nonempty_text(args.point_location)),
            ("--breakthrough", has_nonempty_text(args.breakthrough)),
            ("--answer-analysis（兼容 --option-analysis）", has_nonempty_text(args.option_analysis)),
            ("--next-time（兼容 --trap / --memory-hook）", any(has_nonempty_text(v) for v in (args.next_time, args.trap, args.memory_hook))),
            ("--check-question（至少 1 条）", has_nonempty_values(args.check_question)),
        ]
    else:
        checks = [
            ("--wrong-reason", has_nonempty_text(args.wrong_reason)),
            ("--solution", has_nonempty_text(args.solution)),
            ("--pitfall", has_nonempty_text(args.pitfall)),
        ]

    missing_fields = [label for label, ok in checks if not ok]
    if missing_fields:
        json_error(
            f"{subject} 新建错题卡时必须一次性传入完整解析，缺少: {', '.join(missing_fields)}"
        )


def strip_wikilink_targets(text: str) -> str:
    """将 Obsidian wikilink 路径替换为其显示文本，避免路径中的下划线或长度干扰正文校验。"""
    text = WIKILINK_ALIAS_RE.sub(r"\1", text)
    return WIKILINK_PLAIN_RE.sub(" ", text)


def strip_latex_segments(text: str) -> str:
    return LATEX_SEGMENT_RE.sub(" ", text)


def prose_outside_code(text: str) -> str:
    """代码中的赋值、比较和长语句不属于散文公式或散文密度检查。"""
    lines = []
    fence = ""
    for line in text.splitlines():
        if fence:
            if re.fullmatch(r"[ \t]{0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*", line):
                fence = ""
            lines.append("")
            continue
        match = re.match(r"^[ \t]{0,3}(`{3,}|~{3,})", line)
        if match:
            fence = match.group(1)
            lines.append("")
        else:
            lines.append(line)
    return "\n".join(lines)


def has_inline_display_math_text(text: str) -> Optional[str]:
    for original_line in split_nonempty_lines(prose_outside_code(text)):
        # 只拦“同一行里 $$...$$ 块公式与文字混排”；裸 $$ 定界行（多行块公式的开/合）放过。
        if not DISPLAY_MATH_SEGMENT_RE.search(original_line):
            continue
        stripped_line = DISPLAY_MATH_SEGMENT_RE.sub(" ", original_line).strip()
        if stripped_line:
            return original_line.strip()
    return None


def find_unwrapped_math_excerpt(text: str) -> Optional[str]:
    # 先整体抹掉 $$...$$ 块公式（含跨行，DISPLAY_MATH_SEGMENT_RE 带 re.S），
    # 这样多行块公式内部的 \int、上下标等不会被误判成“未包裹的裸公式”。
    scrubbed = DISPLAY_MATH_SEGMENT_RE.sub(" ", prose_outside_code(text))
    for original_line in split_nonempty_lines(scrubbed):
        stripped_line = strip_latex_segments(strip_wikilink_targets(original_line))
        for pattern in UNWRAPPED_MATH_PATTERNS:
            if pattern.search(stripped_line):
                return original_line.strip()
    return None


def validate_latex_wrapping(
    args: argparse.Namespace,
    explicit_options: Sequence[str],
    figure_caption_values: Sequence[str] = (),
) -> None:
    field_values = [
        ("--figure 说明", list(figure_caption_values)),
        ("--question", [args.question]),
        ("--option", explicit_options),
        ("--wrong-reason", [args.wrong_reason]),
        ("--diagnosis", [args.diagnosis]),
        ("--core-rule", [args.core_rule]),
        ("--solution", [args.solution]),
        ("--pitfall", [args.pitfall]),
        ("--point-judgment", [args.point_judgment]),
        ("--first-step", [args.first_step]),
        ("--formal-solution", [args.formal_solution]),
        ("--mistake-analysis", [args.mistake_analysis]),
        ("--next-time", [args.next_time]),
        ("--point-location", [args.point_location]),
        ("--breakthrough", [args.breakthrough]),
        ("--option-analysis", [args.option_analysis]),
        ("--dual-track", [args.dual_track]),
        ("--trap", [args.trap]),
        ("--knowledge-link", [args.knowledge_link]),
        ("--memory-hook", [args.memory_hook]),
        ("--check-question", list(args.check_question)),
        ("--zhenti-origin", [args.zhenti_origin]),
    ]
    violations = []
    style_violations = []
    for field_name, values in field_values:
        for value in values:
            if not value or not value.strip():
                continue
            excerpt = find_unwrapped_math_excerpt(value)
            if excerpt:
                violations.append(f"{field_name}: {excerpt}")
            if len(violations) >= 3:
                break
            style_excerpt = has_inline_display_math_text(value)
            if style_excerpt:
                style_violations.append(f"{field_name}: {style_excerpt}")
            if len(style_violations) >= 3:
                break
        if len(violations) >= 3:
            break
        if len(style_violations) >= 3:
            break

    if violations:
        json_error(
            "检测到疑似未用 $...$ 包裹的数学公式，请改成 LaTeX 后重试："
            + "；".join(violations)
        )
    if style_violations:
        json_error(
            "检测到把 $$...$$ 块公式嵌进了解释句中，请把句中短公式改成 $...$，块公式单独成行："
            + "；".join(style_violations)
        )


def visual_len(text: str) -> int:
    """衡量一行的“散文长度”：先去掉 LaTeX 片段与 wikilink 路径再数字符。

    长块公式（`\\frac`、`\\int`、反斜杠、花括号都算字符）和长 wikilink 路径不应被当成“拥挤”，
    真正要拦的是把多个判断/字段塞进同一行的长散文。所以统一按 strip 掉公式
    与链接路径后的可读文本长度来量。
    """
    return len(strip_latex_segments(strip_wikilink_targets(text)).strip())


def count_inline_math_segments(line: str) -> int:
    """数一行里有多少段行内 `$...$`（先抹掉 `$$...$$` 块，避免误算块公式里的 `$`）。

    用于识别「行内公式墙」：把整段推导写成一行连排的 `$...$`，散文密度量不出来，
    但段数能暴露它该被拆成多步、关键变形该用独立块公式。
    """
    scrubbed = DISPLAY_MATH_SEGMENT_RE.sub(" ", line)
    return len(INLINE_MATH_SEGMENT_RE.findall(scrubbed))


def count_structured_labels(line: str) -> int:
    """统计一行里出现了多少个结构化字段标签（题型：/章节：/...）。

    半角冒号先归一化成全角，避免 `题型:` 这种写法漏检。
    """
    normalized = line.replace(":", "：")
    return sum(1 for label in STRUCTURED_POINT_LABELS if f"{label}：" in normalized)


def find_overlong_detail_line(field_name: str, text: str) -> Optional[str]:
    for line in split_nonempty_lines(prose_outside_code(text)):
        # Markdown 表格行（如六维思维反应表）按列排布，不按单行散文拥挤拦截。
        if line.startswith("|") and line.endswith("|") and line.count("|") >= 2:
            continue
        if visual_len(line) > MAX_DETAIL_LINE_LENGTH:
            return f"{field_name}: {line}"
    return None


def find_crammed_label_line(text: str) -> Optional[str]:
    for line in split_nonempty_lines(text):
        if count_structured_labels(line) >= 2:
            return line
    return None


def validate_readable_layout(subject: str, args: argparse.Namespace) -> None:
    """排版可读性硬约束：拒绝拥挤详解，让错题卡保持可复习。

    1. 任意详解行散文超过 MAX_DETAIL_LINE_LENGTH（LaTeX 不计）→ 拒绝落盘。
    2. 考点判断/考点定位 把 ≥2 个结构化字段塞进同一行 → 拒绝落盘。
    3. 规范解法只有一行且散文超过 MAX_SINGLE_LINE_FORMAL_SOLUTION_LENGTH
       → 拒绝落盘，提示拆成步骤。
    题面原文（--question）和选项不参与本校验，允许保留长原文。
    """
    if subject == "数学一":
        detail_fields = [
            ("--point-judgment", args.point_judgment),
            ("--first-step", args.first_step),
            ("--formal-solution", args.formal_solution),
            ("--mistake-analysis", args.mistake_analysis),
            ("--pitfall", args.pitfall),
            ("--next-time", args.next_time),
            ("--zhenti-origin", args.zhenti_origin),
        ] + [("--check-question", q) for q in args.check_question]
        label_fields = [("--point-judgment", args.point_judgment)]
    elif subject == "408":
        detail_fields = [
            ("--wrong-reason", args.wrong_reason),
            ("--diagnosis", args.diagnosis),
            ("--core-rule", args.core_rule),
            ("--solution", args.solution),
            ("--next-time", args.next_time),
            ("--point-location", args.point_location),
            ("--breakthrough", args.breakthrough),
            ("--option-analysis", args.option_analysis),
            ("--dual-track", args.dual_track),
            ("--trap", args.trap),
            ("--knowledge-link", args.knowledge_link),
            ("--memory-hook", args.memory_hook),
        ] + [("--check-question", q) for q in args.check_question]
        label_fields = [("--point-location", args.point_location)]
    else:
        detail_fields = [
            ("--wrong-reason", args.wrong_reason),
            ("--solution", args.solution),
            ("--pitfall", args.pitfall),
        ]
        label_fields = []

    overlong = []
    for field_name, text in detail_fields:
        if not text or not text.strip():
            continue
        excerpt = find_overlong_detail_line(field_name, text)
        if excerpt:
            overlong.append(excerpt)
        if len(overlong) >= 3:
            break
    if overlong:
        json_error(
            f"详解排版过密：以下行散文超过 {MAX_DETAIL_LINE_LENGTH} 字（LaTeX 不计），"
            "请拆成多条，每条只写一个判断/动作：" + "；".join(overlong)
        )

    for field_name, text in label_fields:
        if not text or not text.strip():
            continue
        crammed = find_crammed_label_line(text)
        if crammed:
            json_error(
                f"详解排版过密：{field_name} 同一行包含多个字段。请拆成多行：\n"
                "题型：...\n章节：...\n考点：...\n难度：...\n考频：...\n突破口：...\n"
                f"问题行：{crammed}"
            )

    if subject == "数学一":
        formal_lines = split_nonempty_lines(args.formal_solution)
        if len(formal_lines) == 1:
            line = formal_lines[0]
            prose_wall = visual_len(line) > MAX_SINGLE_LINE_FORMAL_SOLUTION_LENGTH
            # 行内公式墙：整行没有独立块公式，却把多段行内 $...$ 连排成一长行
            # （或单段巨型行内公式）。散文密度量不出来，靠段数 / raw 长度兜。
            inline_wall = DISPLAY_MATH_SEGMENT_RE.search(line) is None and (
                count_inline_math_segments(line) >= MAX_FORMAL_INLINE_SEGMENTS_PER_LINE
                or len(line) > MAX_SINGLE_LINE_FORMAL_RAW_LENGTH
            )
            if prose_wall or inline_wall:
                json_error(
                    "规范解法排版过密：--formal-solution 挤成一行。请拆成多步——"
                    "每步单独成行，关键变形/最终结论用独立成行的块公式 $$...$$，"
                    "不要把整段推导写成一行连排的行内 $...$。"
                )


def ensure_no_placeholder_tokens(card_text: str) -> None:
    remaining = [token for token in PLACEHOLDER_TOKENS if token in card_text]
    if remaining:
        json_error(f"卡片仍包含未落盘占位符: {', '.join(remaining)}")


def render_figure_section(figure_block: str) -> str:
    """图示区块；没有图时返回空串，绝不留空壳小节。"""
    return f"### 图示\n{figure_block}\n\n" if figure_block else ""


def render_zhenti_origin_section(zhenti_origin: str) -> str:
    """数学一真题溯源与联练区块；未传入时返回空串，保持向后兼容。"""
    lines = split_nonempty_lines(zhenti_origin)
    if not lines:
        return ""
    return f"\n### 真题溯源与联练\n{render_bullet_block(lines, '待补充')}\n"


def build_math_detail_sections(args: argparse.Namespace, figure_block: str = "") -> str:
    # 图示紧跟「第一步怎么想到」：图就是突破口的可视化，规范解法里可以直接写「见图1」。
    return (
        f"### 考点判断\n{render_bullet_block(split_nonempty_lines(args.point_judgment), '待补充')}\n\n"
        f"### 第一步怎么想到\n{render_math_structured_block(args.first_step, '待补充')}\n\n"
        f"{render_figure_section(figure_block)}"
        f"### 规范解法\n{render_markdown_block(args.formal_solution, '待补充')}\n\n"
        f"### 错因定位\n{render_bullet_block(split_nonempty_lines(args.mistake_analysis), '待补充')}\n\n"
        f"### 易错点\n{render_math_structured_block(args.pitfall, '待补充')}\n\n"
        f"### 下次怎么做\n{render_math_structured_block(args.next_time, '待补充')}\n\n"
        f"### 检查你是否真的懂了\n{render_numbered_block(merge_repeated_lines(args.check_question), '待补充')}\n"
        f"{render_zhenti_origin_section(args.zhenti_origin)}"
    )


def resolve_408_question_type(args: argparse.Namespace, explicit_options: Sequence[str]) -> str:
    if args.question_type:
        return args.question_type
    # 只识别题面中的选项证据；不从年份、题号或解析里的 A/B 推断。
    labels = re.findall(r"^\s*(?:-\s*)?[（(]?([A-D])[）).．、：:]\s*", args.question, re.M)
    return "选择题" if explicit_options or len(set(labels)) >= 2 else "综合题"


def build_408_detail_sections(args: argparse.Namespace, figure_block: str = "") -> str:
    finding = args.wrong_reason.strip() or f"本次表现：{args.status}；未提供具体作答过程。"
    diagnosis = (f"**正确结论：** {args.solution.strip()}\n\n" if args.solution.strip() else "")
    diagnosis += render_bullet_block(split_nonempty_lines(args.point_location), "待补充")
    diagnosis += f"\n\n**本次表现**\n\n{finding}"
    traps = list(dict.fromkeys(v.strip() for v in (args.diagnosis, args.trap) if v.strip()))
    if traps:
        diagnosis += "\n\n**本题易错机制（不等于用户已犯）**\n\n" + "\n\n".join(traps)
    analysis = args.option_analysis.strip()
    if args.dual_track.strip():
        analysis += f"\n\n#### 关键机制与边界（解释为什么、何时成立）\n\n{args.dual_track.strip()}"
    if args.knowledge_link.strip():
        analysis += f"\n\n#### 关联知识（连接可迁移的考点）\n\n{args.knowledge_link.strip()}"
    # 兼容旧调用：已有 next-time 就用它，缺少时保留口令/陷阱原文作为动作总结。
    sop = args.next_time.strip() or args.memory_hook.strip() or args.trap.strip()
    if args.memory_hook.strip() and args.memory_hook.strip() != sop:
        sop += f"\n\n**口令：** {args.memory_hook.strip()}"
    if args.core_rule.strip():
        sop += f"\n\n#### 正确规则（保留适用前提与结论）\n\n{args.core_rule.strip()}"
    sections = (
        f"### {heading_name(DIAGNOSIS)}\n\n{diagnosis}\n\n"
        f"### {heading_name(BREAKTHROUGH)}\n\n{args.breakthrough.strip()}\n\n"
    )
    if figure_block:
        sections += f"### {heading_name('图示')}\n\n{figure_block}\n\n"
    # 变式是完整题面；不能把选项、代码和跨行公式拆成多个编号问题。
    variant = "\n\n".join(v.strip() for v in args.check_question if v.strip())
    sections += (
        f"### {heading_name(ANALYSIS)}\n\n{analysis}\n\n"
        f"### {heading_name(SOP)}\n\n{sop}\n\n"
        f"### {heading_name(VARIANT)}\n\n{PENDING_VARIANT}\n\n{variant}\n"
    )
    return sections


def build_generic_detail_sections(args: argparse.Namespace, figure_block: str = "") -> str:
    return (
        f"### 错误原因\n{render_bullet_block(split_nonempty_lines(args.wrong_reason), '待补充')}\n\n"
        f"### 正确思路 / 核心结论\n{render_bullet_block(split_nonempty_lines(args.solution), '待补充')}\n\n"
        f"{render_figure_section(figure_block)}"
        f"### 易错点 / 变式提醒\n{render_bullet_block(split_nonempty_lines(args.pitfall), '待补充')}\n"
    )


def build_detail_sections(subject: str, args: argparse.Namespace, figure_block: str = "") -> str:
    if subject == "数学一":
        return build_math_detail_sections(args, figure_block)
    if subject == "408":
        return build_408_detail_sections(args, figure_block)
    return build_generic_detail_sections(args, figure_block)


def compute_initial_review_schedule(status: str) -> Tuple[int, float]:
    if status == "不会":
        return 1, SRS_DEFAULT_EASE_FACTOR
    if status == "半会":
        return max(int(1 * SRS_HALF_KNOWN_INTERVAL_MULTIPLIER), 2), SRS_DEFAULT_EASE_FACTOR
    return min(max(int(1 * SRS_DEFAULT_EASE_FACTOR), 1), SRS_GRADUATED_INTERVAL_DAYS), (
        SRS_DEFAULT_EASE_FACTOR + SRS_EASE_REWARD_STEP
    )


def build_card_body(
    subject: str,
    topic: str,
    source: str,
    question_id: str,
    question_lines: Sequence[str],
    question_figure_block: str,
    detail_sections: str,
    status: str,
    comment: str,
    today: str,
) -> str:
    topic_tag = sanitize_tag_value(topic)
    source_tag = sanitize_tag_value(source)
    subject_tag = SUBJECT_TAGS[subject]
    # 题面里的星号/正负号可能是代码或运算符，保持原文，不按详解列表去重。
    question_block = render_bullet_block(question_lines, "待补题干", normalize_markers=False)
    if question_figure_block:
        question_block = f"{question_block}\n\n{question_figure_block}"

    return (
        f"\n#subject/{subject_tag} #topic/{topic_tag} #status/{status} #source/{source_tag}\n\n"
        f"## {topic} — {source} — {question_id}\n\n"
        f"### 题目\n{question_block}\n\n"
        f"{detail_sections}\n\n"
        f"### 历史记录\n- {today} - {status} - {comment.strip() or '首次归档'}\n"
    )


def main() -> None:
    obsidian_root, args = parse_args()
    subject = normalize_subject(args.subject)
    try:
        number = question_number({"source": args.source, "question_number": args.question_number or ""}, args.question)
        if args.question_number == 0:
            raise ValueError("题号必须是正整数")
        if number is not None:
            validate_question_number(subject, number)
    except ValueError as exc:
        json_error(str(exc))
    validate_chapter_argument(args.chapter)
    if not QUESTION_ID_RE.match(args.question_id):
        json_error(f"question_id 格式非法: {args.question_id}")

    explicit_options = merge_explicit_options(args.options, args.option)
    duplicates = detect_duplicate_options(args.question, explicit_options)
    if duplicates:
        listing = "\n".join(f"  - {item}" for item in duplicates)
        json_error(
            "题面与显式选项重复：以下选项同时出现在 --question 和 --option/--options 中：\n"
            f"{listing}\n"
            "题面输入只能二选一：要么 --question 传完整题面（含选项），"
            "要么 --question 只传题干、选项走 --option/--options。禁止同一组选项两边都传。"
        )
    question_lines, options_source = build_question_lines(args.question, explicit_options)
    if subject == "408":
        args.question_type = resolve_408_question_type(args, explicit_options)
    if not question_lines:
        json_error("题目不能为空")
    figure_specs = parse_figure_specs("--figure", args.figure, obsidian_root)
    question_figure_specs = parse_figure_specs("--question-figure", args.question_figure, obsidian_root)
    validate_required_detail_fields(subject, args)
    validate_latex_wrapping(
        args,
        explicit_options,
        figure_captions(figure_specs) + figure_captions(question_figure_specs),
    )
    validate_readable_layout(subject, args)

    today_obj = parse_today(args.today)
    today = today_obj.isoformat()
    review_interval, ease_factor = compute_initial_review_schedule(args.status)
    next_review = (today_obj + timedelta(days=review_interval)).isoformat()

    try:
        chapter_resolution = resolve_wrong_card_chapter(subject, args.chapter, strict=True)
    except ValueError as exc:
        json_error(str(exc))

    relative_dir = chapter_resolution.relative_dir
    card_dir = Path(obsidian_root) / "错题本" / subject
    for segment in Path(relative_dir).parts:
        card_dir /= sanitize_path_segment(segment)
    card_dir.mkdir(parents=True, exist_ok=True)
    filename = (
        f"{sanitize_path_segment(args.topic)}-"
        f"{sanitize_path_segment(args.source)}-"
        f"{args.question_id}.md"
    )
    output_path = card_dir / filename
    if output_path.exists():
        json_error(f"目标文件已存在: {output_path}")

    frontmatter = {
        "source": args.source.strip(),
        "question_id": args.question_id,
        "topic": args.topic.strip(),
        "chapter_id": chapter_resolution.chapter_id,
        "chapter_path": chapter_resolution.chapter_path,
        "chapter_display": chapter_resolution.chapter_display,
        "error_tags": args.error_tag,
        "first_wrong_at": today,
        "last_review_at": today,
        "wrong_count": "1",
        "consecutive_failures": "0",
        "status": args.status,
        "next_review": next_review,
        "review_interval": str(review_interval),
        "ease_factor": f"{ease_factor:.2f}",
    }
    key_order = [
        "source",
        "question_id",
        "topic",
        "chapter_id",
        "chapter_path",
        "chapter_display",
        "error_tags",
        "first_wrong_at",
        "last_review_at",
        "wrong_count",
        "status",
        "next_review",
        "review_interval",
        "ease_factor",
    ]
    if number is not None:
        frontmatter["question_number"] = str(number)
    if args.error_type:
        frontmatter["error_type"] = args.error_type
    if args.site_ref.strip():
        frontmatter["site_ref"] = args.site_ref.strip()
        key_order.append("site_ref")
    if subject == "408":
        frontmatter["question_type"] = args.question_type

    detail_sections = build_detail_sections(subject, args, render_figure_block(figure_specs))
    body = build_card_body(
        subject=subject,
        topic=args.topic.strip(),
        source=args.source.strip(),
        question_id=args.question_id,
        question_lines=question_lines,
        question_figure_block=render_figure_block(question_figure_specs),
        detail_sections=detail_sections,
        status=args.status,
        comment=args.comment,
        today=today,
    )
    body = upsert_card_progress(body)
    rendered_card = serialize_frontmatter(frontmatter, key_order, body)
    ensure_no_placeholder_tokens(rendered_card)
    atomic_write(output_path, rendered_card)

    print(json.dumps({
        "path": str(output_path),
        "subject": subject,
        "chapter": chapter_resolution.chapter_display or sanitize_path_segment(args.chapter),
        "chapter_id": chapter_resolution.chapter_id,
        "chapter_path": chapter_resolution.chapter_path,
        "topic": args.topic.strip(),
        "question_id": args.question_id,
        "site_ref": args.site_ref.strip() or None,
        "question_number": number,
        "error_type": args.error_type,
        "question_type": args.question_type if subject == "408" else None,
        "question_line_count": len(question_lines),
        "option_count": len(explicit_options),
        "figure_count": len(figure_specs),
        "question_figure_count": len(question_figure_specs),
        "options_source": options_source,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

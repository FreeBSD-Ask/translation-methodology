#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""翻译交付物只读检查器（v3.1）。

用途：检查中文 Markdown 交付物的编码、标题、脚注、表格、围栏、链接、
引号、标点体例（GB/T 15834-2011 可机检条款）、无效输出、守恒与密度指标。
脚本只读本地文件，不联网、不写文件、不执行源文。

用法：
    check_output.py FILE [FILE ...]
    check_output.py --dir output [--dir docs] [--exclude drafts]
    check_output.py --strict --json FILE
    check_output.py --source en/paper.md zh/paper.md          # 双语对账
    check_output.py --source-dir en --dir zh                  # 按相对路径配对
    check_output.py --terms terms.tsv --thresholds th.json FILE
    check_output.py --lexicon extra.tsv --baseline corpus.md FILE

级别：error 总是失败；warn 在 --strict 下升为错误；info 只提示，永不失败。
退出码：0 通过；1 判据违例；2 输入缺失或参数错误；3 数据或实现错误。
错误码、JSON 结构与参数说明见 scripts/README.md。
"""

import argparse
import fnmatch
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

TOOL_VERSION = "3.4.0"
SCHEMA = "translation-methodology/check-output/v2"
TOOL = "translation-methodology/check_output"

EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_INPUT_MISSING = 2
EXIT_DATA_ERROR = 3

SKILL_ROOT = Path(__file__).resolve().parent.parent
BUILTIN_LEXICONS = ("assets/lexicon/ai-flavor-zh.tsv", "assets/lexicon/deeuro-patterns-zh.tsv")
RULE_REGISTRY = "assets/rules/rule-registry.json"
CODE_RULE = {}
METRIC_RULE = {}
HARD_CODES = {}
THRESHOLD_MIN_UNITS = {}

HAN = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
HAN_RE = re.compile("[" + HAN + "]")
PARAGRAPH_END = "。！？…：”’）〕］｝〉》」』】〙〗〟"
CJK_OPEN_PUNCT = "（《“‘〈《「『【〔［"
CJK_CLOSE_PUNCT = "，。；：？！、）》”’〉》」』】〕］"

FENCE_RE = re.compile(r"^(`{3,}|~{3,})(.*)$")
ATX_RE = re.compile(r"^(#{1,6})(?:[ \t]+(.*))?[ \t]*$")
SETEXT_RE = re.compile(r"^(=+|-+)[ \t]*$")
QUOTE_PREFIX_RE = re.compile(r"^ {0,3}(?:> ?)*")
LIST_RE = re.compile(r"^(?:[-*+]|\d{1,9}[.)])[ \t]+")
FOOT_DEF_RE = re.compile(r"^\[\^([^\]\s]+)\]:")
FOOT_REF_RE = re.compile(r"\[\^([^\]\s]+)\](?!:)")
REF_DEF_RE = re.compile(r"^\[([^\]^][^\]]*)\]:[ \t]*(<[^>]+>|\S+)(?:[ \t]+[\"'(].*)?$")
REF_USE_RE = re.compile(r"!?\[([^\]]+)\] ?\[([^\]]*)\]")
SHORTCUT_USE_RE = re.compile(r"(?<!\!)\[([^\]^][^\]]*)\](?!\(|\[)")
BIB_HEADING_RE = re.compile(
    r"^(?:参考文献|引用文献|引文文献|参考书目|引文注释|References?|Bibliography|Works Cited|Literatur)\s*$", re.I)
RIGHT_ANGLE_RE = re.compile(r"[\u300c-\u300f\uff62\uff63]")
FULLWIDTH_STRAIGHT_RE = re.compile(r"[\uff02\uff07]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
INVISIBLE_RE = re.compile("[\u00ad\u200b-\u200f\u2060-\u2064\u180e\ufeff\ufffe\uffff\ue000-\uf8ff]")
URL_RE = re.compile(r"(?:https?|ftp)://[^\s<>\"'“”‘’（）【】《》，。；：！？、]+")
AUTOLINK_RE = re.compile(r"<(?:https?://|mailto:)[^>]+>")
HTML_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)([^>]*)>")
HTML_ALLOWED = {"sub", "sup", "br"}
HTML_UNSAFE = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "link", "meta"}
ELLIPSIS_RUN_RE = re.compile(r"(?:\.{3,}|…+|。{2,})")
ELLIPSIS_BAD_RE = re.compile(r"\.{3,}|。{2,}")
ELLIPSIS_DENG_RE = re.compile(r"(?:\.{3,}|…+)等")
EN_DASH_RE = re.compile("\u2013")
LATIN_RUN_RE = re.compile(r"[A-Za-z]")
RANGE_TILDE_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?~\d+(?:\.\d+)?(?![\w.])")
RANGE_HYPHEN_RE = re.compile(r"(?<![\w.-])\d+(?:\.\d+)?-\d+(?:\.\d+)?(?![\w.-])")
DATE_HYPHEN_RE = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
SINGLE_EM_DASH_RE = re.compile("(?<!\u2014)\u2014(?!\u2014)")
HALFWIDTH_PUNCT_RE = re.compile(
    "[" + HAN + r"][,;:?!]|[,;:?!][" + HAN + "]|"
    "[" + HAN + r"]\(|\([" + HAN + r"]|[" + HAN + r"]\)|\)[" + HAN + "]")
SPACE_AFTER_OPEN_RE = re.compile("[" + CJK_OPEN_PUNCT + r"][ \t]+[" + HAN + "]")
SPACE_BEFORE_CLOSE_RE = re.compile("[" + HAN + r"][ \t]+[" + CJK_CLOSE_PUNCT + "]")
SPACE_AFTER_CLOSE_RE = re.compile("[" + CJK_CLOSE_PUNCT + r"][ \t]+[" + HAN + "]")
CJK_LATIN_ADJ_RE = re.compile("[" + HAN + r"][A-Za-z0-9]|[A-Za-z0-9][" + HAN + "]")
META_DISCOURSE_RE = re.compile(
    r"^\s*(?:>\s*)?(?:以下|下面|这)?(?:是)?(?:中文)?译文(?:如下|：|:|$)|^\s*(?:>\s*)?翻译如下|"
    r"^\s*(?:>\s*)?(?:Here(?: is|'s)|Below is|The (?:Chinese )?translation(?: is)?|Translation:)\b", re.I)
UNRESOLVED_MARKER_RE = re.compile(r"\[(?:术语|理解|引文|数字|背景|源文)\?|\[待确认\]|\bTODO\b|\bTBD\b")
DOUBLE_LATIN_RE = re.compile(r"\b([A-Za-z]{3,})[ \t]+\1\b", re.I)
SENTENCE_SPLIT_RE = re.compile(r"[。；！？]")
DE_CHAIN_RE = re.compile("[" + HAN + r"]的[^。；！？]{0,12}的[^。；！？]{0,12}的")
WEAK_VERB_RE = re.compile(r"(?:进行|作出|加以|予以|给予)了?(?:进一步|初步|全面|深入)?[" + HAN + "]{2}")
ADVERSATIVE_RE = re.compile(r"但是|然而|不过|却|相反|尽管如此|另一方面")
PLACEHOLDER_FAMILIES = (
    ("double-bracket", re.compile(r"\[\[[A-Z]+-\d+\]\]")),
    ("printf", re.compile(r"%(?:\d+\$)?[sd]")),
    ("brace", re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")),
)
MARKER_KINDS = (
    ("footnote-ref", re.compile(r"\[\^[^\]\s]+\](?!:)")),
    ("link", re.compile(r"!?\[[^\]]*\]\([^)]*\)")),
    ("bold", re.compile(r"\*\*")),
    ("math-display", re.compile(r"\$\$")),
    ("sub", re.compile(r"<sub>", re.I)),
    ("sup", re.compile(r"<sup>", re.I)),
    ("br", re.compile(r"<br\s*/?>", re.I)),
)
SCALE_EN = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "trillion": 1e12}
SCALE_ZH = {"千": 1e3, "万": 1e4, "十万": 1e5, "百万": 1e6, "千万": 1e7, "亿": 1e8, "十亿": 1e9, "百亿": 1e10}
NUM_EN_RE = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(\s?(?:thousand|million|billion|trillion|bn|k|m|b))?(?![\w])", re.I)
NUM_ZH_RE = re.compile(r"(?<![\w.])(\d[\d,]*(?:\.\d+)?)(十亿|百亿|千万|百万|十万|千|万|亿)?")
YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d{2}|20\d{2})(?:s|’s|'s)?(?!\d)")
LATIN_LETTER_RE = re.compile(r"[A-Za-z]")


class Report:
    """收集 error／warn／info 三级诊断；info 永不被 --strict 升级。"""

    def __init__(self):
        self.errors = []
        self.warnings = []
        self.infos = []
        self.input_error = False

    def _add(self, bucket, level, code, kind, path, message, line, rule=None):
        bucket.append({
            "level": level,
            "code": code,
            "rule": rule if rule is not None else CODE_RULE.get(code, ""),
            "kind": kind,
            "message": message,
            "path": str(path) if path is not None else "",
            "line": line,
        })

    def error(self, code, kind, path, message, line=None, rule=None):
        self._add(self.errors, "error", code, kind, path, message, line, rule)

    def warn(self, code, kind, path, message, line=None, rule=None):
        self._add(self.warnings, "warn", code, kind, path, message, line, rule)

    def info(self, code, kind, path, message, line=None, rule=None):
        self._add(self.infos, "info", code, kind, path, message, line, rule)

    def promote_warnings(self):
        for item in self.warnings:
            self.errors.append(dict(item, level="error", code="WARN-" + item["code"]))
        self.warnings = []


def count_units(text):
    """N = 汉字数 + 西文词数 + 数字串数（06-quality/02 §3.1）。"""
    han = len(HAN_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z0-9]+(?:[-'’][A-Za-z0-9]+)*", HAN_RE.sub(" ", text)))
    return han + latin


def within(root, resolved):
    try:
        root_resolved = root.resolve()
        target_resolved = resolved.resolve()
    except OSError:
        return False
    return target_resolved == root_resolved or root_resolved in target_resolved.parents


def split_cells(line):
    """按未转义、且不在行内代码中的竖线切分表格单元格。"""
    cells, buf, i, n, in_code = [], [], 0, len(line), 0
    while i < n:
        ch = line[i]
        if ch == "`":
            j = i
            while j < n and line[j] == "`":
                j += 1
            run = j - i
            if in_code == 0:
                in_code = run
            elif in_code == run:
                in_code = 0
            buf.append(line[i:j])
            i = j
            continue
        if ch == "\\" and i + 1 < n and line[i + 1] == "|":
            buf.append("|")
            i += 2
            continue
        if ch == "|" and in_code == 0:
            cells.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    cells.append("".join(buf))
    stripped = line.strip()
    if stripped.startswith("|"):
        cells = cells[1:]
    if stripped.endswith("|") and not stripped.endswith("\\|"):
        cells = cells[:-1]
    return cells


def is_separator_row(line):
    body = QUOTE_PREFIX_RE.sub("", line).strip()
    if "|" not in body:
        return False
    cells = split_cells(body)
    return bool(cells) and all(re.fullmatch(r"[ \t]*:?-+:?[ \t]*", c) for c in cells)


def _slugify(title):
    slug = title.strip().lower()
    slug = re.sub(r"`[^`]*`", "", slug)
    slug = re.sub(r"[^\w\u4e00-\u9fff\s-]", "", slug)
    slug = re.sub(r"\s+", "-", slug)
    return slug.strip("-")


def gap_is_space(raw, a, b):
    """遮罩产生的空隙不算空格：只有原文对应位置确实是空白才算。"""
    return raw[a:b].strip() == ""


class Lexicon:
    """词表：id、pattern、level（info 逐处提示／metric 只计数）、axis、note。"""

    def __init__(self):
        self.entries = []

    def load(self, path, report, required):
        try:
            text = Path(path).read_text(encoding="utf-8")
        except FileNotFoundError:
            if required:
                report.error("E_LEXICON_MISSING", "lexicon", path, "词表文件不存在")
            return
        except (OSError, UnicodeDecodeError) as exc:
            report.error("E_LEXICON_UNREADABLE", "lexicon", path, "词表无法读取：%s" % exc)
            return
        for lineno, raw in enumerate(text.splitlines(), 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 3:
                report.error("E_LEXICON_FORMAT", "lexicon", path, "第 %d 行列数不足 3（需 id、pattern、level）" % lineno, lineno)
                continue
            ident, pattern, level = parts[0].strip(), parts[1], parts[2].strip()
            axis = parts[3].strip() if len(parts) > 3 else ""
            note = "\t".join(parts[4:]).strip() if len(parts) > 4 else ""
            if level not in ("info", "metric"):
                report.error("E_LEXICON_FORMAT", "lexicon", path, "第 %d 行 level 须为 info 或 metric" % lineno, lineno)
                continue
            if not pattern.strip():
                report.error("E_LEXICON_FORMAT", "lexicon", path, "第 %d 行 pattern 为空" % lineno, lineno)
                continue
            try:
                rx = re.compile(pattern[3:]) if pattern.startswith("re:") else re.compile(re.escape(pattern.strip()))
            except re.error as exc:
                report.error("E_LEXICON_FORMAT", "lexicon", path, "第 %d 行正则无效：%s" % (lineno, exc), lineno)
                continue
            self.entries.append((ident, rx, level, axis, note))

    def load_builtin(self, report, disabled):
        if disabled:
            return
        for rel in BUILTIN_LEXICONS:
            path = SKILL_ROOT / rel
            if not path.is_file():
                report.info("I_LEXICON_MISSING", "lexicon", path, "内置词表不存在，已跳过")
                continue
            self.load(path, report, required=True)


class FileContext:
    """一个交付物文件的行、遮罩与结构信息。"""

    def __init__(self, path):
        self.path = path
        self.lines = []
        self.mask = []
        self.in_fence = []
        self.in_bib = []
        self.is_heading = []
        self.is_list = []
        self.is_table = []
        self.is_fndef = []
        self.is_quote = []
        self.headings = []
        self.tables = []
        self.dests = []          # (lineno, destination, is_definition)
        self.ref_uses = []       # (lineno, label)
        self.definitions = {}    # label -> destination
        self.explicit_ids = set()
        self.fence_start = None

    def prose_indexes(self):
        for i in range(len(self.lines)):
            if self.in_fence[i] or self.in_bib[i]:
                continue
            if not self.mask[i].strip():
                continue
            if self.is_heading[i] or self.is_list[i] or self.is_table[i] or self.is_fndef[i]:
                continue
            yield i

    def visible_text(self, include_bib=False):
        return "\n".join(
            self.mask[i] for i in range(len(self.lines))
            if not self.in_fence[i] and (include_bib or not self.in_bib[i]))

    def body_text(self, include_bib=False):
        """未遮蔽的正文（不含代码围栏），用于 URL、占位符与标记计数。"""
        return "\n".join(
            self.lines[i] for i in range(len(self.lines))
            if not self.in_fence[i] and (include_bib or not self.in_bib[i]))


def mask_inline(raw, state, ctx, lineno, report):
    """遮蔽行内代码、公式、注释、链接目标、URL 与 HTML 标签，保留列位置。"""
    out = list(raw)
    n = len(raw)

    def blank(a, b):
        for k in range(a, min(b, n)):
            out[k] = " "

    # 1) HTML 注释（可跨行）
    if state.get("comment"):
        end = raw.find("-->")
        if end == -1:
            blank(0, n)
            return "".join(out)
        blank(0, end + 3)
    pos = 0
    while True:
        start = raw.find("<!--", pos)
        if start == -1:
            break
        end = raw.find("-->", start)
        if end == -1:
            blank(start, n)
            state["comment"] = True
            return "".join(out)
        blank(start, end + 3)
        pos = end + 3
    # 2) 行内代码：闭合串须与开串等长（CommonMark 规则）
    i = 0
    while i < n:
        if raw[i] != "`":
            i += 1
            continue
        j = i
        while j < n and raw[j] == "`":
            j += 1
        run = j - i
        k, closed = j, None
        while k < n:
            if raw[k] == "`":
                m = k
                while m < n and raw[m] == "`":
                    m += 1
                if m - k == run:
                    closed = m
                    break
                k = m
            else:
                k += 1
        if closed is None:
            report.warn("W_UNCLOSED_CODE_SPAN", "code", ctx.path, "第 %d 行有未闭合的行内代码" % lineno, lineno)
            blank(i, n)
            break
        blank(i, closed)
        i = closed
    # 3) 公式：先 $$…$$，再 $…$
    for rx in (re.compile(r"\$\$.+?\$\$"), re.compile(r"(?<!\\)\$(?!\$)([^\s$][^$]*?[^\s$])\$")):
        for m in rx.finditer("".join(out)):
            blank(m.start(), m.end())
    # 4) 链接目标：](dest "title")，按括号配对
    pos = 0
    while True:
        idx = "".join(out).find("](", pos)
        if idx == -1:
            break
        depth, k = 0, idx + 1
        dest_start = k + 1
        while k < n:
            ch = raw[k]
            if ch == "\\" and k + 1 < n:
                k += 2
                continue
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            k += 1
        if k >= n:
            break
        ctx.dests.append((lineno, raw[dest_start:k].strip(), False))
        blank(idx + 1, k + 1)
        pos = k + 1
    # 5) 自动链接与裸 URL
    for m in AUTOLINK_RE.finditer("".join(out)):
        blank(m.start(), m.end())
    for m in URL_RE.finditer("".join(out)):
        if not ctx.in_bib[lineno - 1]:
            report.warn("W_BARE_URL", "link", ctx.path, "第 %d 行有裸 URL，应改用链接语法（文献条目除外）" % lineno, lineno)
        blank(m.start(), m.end())
    # 6) HTML 标签：允许 sub／sup／br；其余提示，危险标签报错；标签整体遮蔽
    for m in HTML_TAG_RE.finditer("".join(out)):
        name = m.group(2).lower()
        closing = m.group(1) == "/"
        attrs = m.group(3) or ""
        if name in HTML_UNSAFE and not closing:
            report.error("E_HTML_UNSAFE", "html", ctx.path, "第 %d 行含禁止的 HTML 标签 <%s>" % (lineno, name), lineno)
        elif re.search(r"\bon[a-z]+\s*=|javascript:", attrs, re.I):
            report.error("E_HTML_UNSAFE", "html", ctx.path, "第 %d 行 HTML 含事件属性或脚本地址" % lineno, lineno)
        elif name not in HTML_ALLOWED and not closing:
            report.warn("W_HTML_TAG", "html", ctx.path, "第 %d 行含非必要 HTML 标签 <%s>（仅允许 sub、sup、br）" % (lineno, name), lineno)
        ident = re.search(r"\b(?:id|name)\s*=\s*[\"']?([\w-]+)", attrs)
        if ident:
            ctx.explicit_ids.add(ident.group(1).lower())
        blank(m.start(), m.end())
    return "".join(out)


def build_context(path, lines, report):
    ctx = FileContext(path)
    ctx.lines = lines
    n = len(lines)
    ctx.mask = [""] * n
    ctx.in_fence = [False] * n
    ctx.in_bib = [False] * n
    ctx.is_heading = [False] * n
    ctx.is_list = [False] * n
    ctx.is_table = [False] * n
    ctx.is_fndef = [False] * n
    ctx.is_quote = [False] * n
    state = {}
    # front matter：整体视为非正文
    start = 0
    if n and lines[0].strip() == "---":
        end = next((i for i in range(1, n) if lines[i].strip() in ("---", "...")), None)
        if end is None:
            report.error("E_FRONTMATTER_UNCLOSED", "frontmatter", path, "YAML front matter 未闭合", 1)
        else:
            for i in range(0, end + 1):
                ctx.in_fence[i] = True
                ctx.mask[i] = " " * len(lines[i])
            start = end + 1
    fence = None
    bib_level = None
    for i in range(start, n):
        raw = lines[i]
        prefix = QUOTE_PREFIX_RE.match(raw)
        body = raw[prefix.end():]
        ctx.is_quote[i] = ">" in raw[:prefix.end()]
        if fence is not None:
            ctx.in_fence[i] = True
            ctx.mask[i] = " " * len(raw)
            fm = FENCE_RE.match(body)
            if fm and fm.group(1)[0] == fence[0] and len(fm.group(1)) >= fence[1] and not fm.group(2).strip():
                fence = None
            continue
        fm = FENCE_RE.match(body)
        if fm:
            fence = (fm.group(1)[0], len(fm.group(1)))
            ctx.in_fence[i] = True
            ctx.mask[i] = " " * len(raw)
            ctx.fence_start = ctx.fence_start or (i + 1)
            info = fm.group(2).strip()
            if not info:
                report.warn("W_FENCE_LANG", "code", path, "第 %d 行代码围栏缺语言标注（无法判断时用 text）" % (i + 1), i + 1)
            elif "`" in info:
                report.error("E_FENCE_INFO", "code", path, "第 %d 行代码围栏信息串含反引号" % (i + 1), i + 1)
            continue
        # 引用式链接定义：整行不参与正文检查，但目标参与链接检查
        rdm = REF_DEF_RE.match(body)
        if rdm and not body.startswith("[^"):
            ctx.definitions[rdm.group(1).strip().lower()] = rdm.group(2).strip("<>")
            ctx.mask[i] = " " * len(raw)
            ctx.is_fndef[i] = True
            ctx.dests.append((i + 1, rdm.group(2).strip("<>"), True))
            continue
        if FOOT_DEF_RE.match(body):
            ctx.is_fndef[i] = True
        ctx.in_bib[i] = bib_level is not None
        ctx.mask[i] = mask_inline(raw, state, ctx, i + 1, report)
        if ctx.is_fndef[i]:
            continue
        am = ATX_RE.match(body)
        if am and not ctx.is_quote[i]:
            level = len(am.group(1))
            title = (am.group(2) or "").strip()
            ctx.is_heading[i] = True
            ctx.headings.append((i + 1, level, ctx.mask[i].strip()))
            if BIB_HEADING_RE.match(ctx.mask[i].strip()):
                bib_level = level
            elif bib_level is not None and level <= bib_level:
                bib_level = None
            continue
        if LIST_RE.match(body):
            ctx.is_list[i] = True
    if fence is not None:
        report.error("E_FENCE_UNCLOSED", "code", path, "第 %d 行代码围栏未闭合" % (ctx.fence_start or start + 1), ctx.fence_start or start + 1)
    if state.get("comment"):
        report.error("E_COMMENT_UNCLOSED", "html", path, "HTML 注释未闭合")
    # 表格：表头行＋分隔行＋连续表体行
    i = start
    while i < n:
        if ctx.in_fence[i] or ctx.is_fndef[i]:
            i += 1
            continue
        body = QUOTE_PREFIX_RE.sub("", lines[i])
        if "|" in body and i + 1 < n and not ctx.in_fence[i + 1] and is_separator_row(lines[i + 1]):
            header = split_cells(body.strip())
            sep = split_cells(QUOTE_PREFIX_RE.sub("", lines[i + 1]).strip())
            if len(sep) != len(header):
                report.error("E_TABLE_SEP", "table", path, "第 %d 行分隔行列数 %d，表头 %d" % (i + 2, len(sep), len(header)), i + 2)
            ctx.is_table[i] = True
            ctx.is_table[i + 1] = True
            j = i + 2
            while j < n and not ctx.in_fence[j] and not ctx.is_fndef[j] and lines[j].strip():
                jb = QUOTE_PREFIX_RE.sub("", lines[j])
                if "|" not in jb or is_separator_row(lines[j]):
                    break
                cols = len(split_cells(jb.strip()))
                if cols != len(header):
                    report.error("E_TABLE_COLS", "table", path, "第 %d 行列数 %d，表头 %d" % (j + 1, cols, len(header)), j + 1)
                ctx.is_table[j] = True
                j += 1
            ctx.tables.append((i, j - 1, len(header)))
            if j == i + 2:
                report.warn("W_TABLE_EMPTY", "table", path, "第 %d 行的表格只有表头与分隔行，没有表体" % (i + 1), i + 1)
            i = j
            continue
        i += 1
    for i in range(start, n):
        if ctx.in_fence[i] or ctx.is_table[i] or ctx.is_fndef[i] or ctx.is_list[i] or ctx.is_heading[i]:
            continue
        if QUOTE_PREFIX_RE.sub("", lines[i]).lstrip().startswith("|"):
            report.warn("W_ORPHAN_TABLE_ROW", "table", path, "第 %d 行是孤立的表格行（前面没有表头与分隔行）" % (i + 1), i + 1)
            ctx.is_table[i] = True
    # setext 标题：段落行紧随下划线
    i = start
    while i < n:
        if ctx.in_fence[i] or ctx.is_table[i] or ctx.is_fndef[i] or ctx.is_list[i] or ctx.is_heading[i] or ctx.is_quote[i]:
            i += 1
            continue
        body = QUOTE_PREFIX_RE.sub("", lines[i])
        if i + 1 < n and body.strip() and "|" not in body and not body.startswith(("[", "!")) and not ctx.in_fence[i + 1]:
            underline = QUOTE_PREFIX_RE.sub("", lines[i + 1])
            if SETEXT_RE.match(underline):
                level = 1 if underline.startswith("=") else 2
                title = ctx.mask[i].strip()
                ctx.is_heading[i] = True
                ctx.headings.append((i + 1, level, title))
                ctx.mask[i + 1] = " " * len(lines[i + 1])
                if BIB_HEADING_RE.match(title):
                    for k in range(i + 2, n):
                        if ctx.is_heading[k]:
                            break
                        ctx.in_bib[k] = True
                i += 2
                continue
        i += 1
    # 引用式与快捷式链接的使用
    for i, vis in enumerate(ctx.mask):
        if ctx.in_fence[i] or ctx.is_fndef[i]:
            continue
        without_full = REF_USE_RE.sub("", vis)
        for m in REF_USE_RE.finditer(vis):
            ctx.ref_uses.append((i + 1, (m.group(2) or m.group(1)).strip().lower()))
        for m in SHORTCUT_USE_RE.finditer(without_full):
            key = m.group(1).strip().lower()
            if key in ctx.definitions:
                ctx.ref_uses.append((i + 1, key))
    return ctx


def check_encoding(path, data, report):
    if data.startswith(b"\xef\xbb\xbf"):
        report.error("E_BOM", "encoding", path, "文件含 UTF-8 BOM")
    if b"\r" in data:
        report.error("E_CRLF", "encoding", path, "文件含 CR／CRLF；应为 LF")
    if data and not data.endswith(b"\n"):
        report.error("E_FINAL_NEWLINE", "encoding", path, "文件末尾缺少换行")
    if data.endswith(b"\n\n"):
        report.error("E_FINAL_BLANK_LINES", "encoding", path, "文件末尾有多余空行；应恰有一个换行")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        report.error("E_UTF8", "encoding", path, "不是合法 UTF-8：%s" % exc)
        return None
    m = CONTROL_RE.search(text)
    if m:
        lineno = text.count("\n", 0, m.start()) + 1
        report.error("E_CONTROL", "encoding", path, "第 %d 行含不可见控制字符" % lineno, lineno)
    return text


def first_line_with(ctx, needle):
    for i, vis in enumerate(ctx.mask):
        if not ctx.in_fence[i] and needle in vis:
            return i + 1
    return None


def check_invisible(ctx, report):
    for i, raw in enumerate(ctx.lines):
        for m in INVISIBLE_RE.finditer(raw):
            if i == 0 and m.start() == 0:
                continue  # 文件头的 BOM 已由 E_BOM 报告
            code = "U+%04X" % ord(m.group(0))
            if ctx.in_fence[i]:
                report.warn("W_INVISIBLE_CODE", "encoding", ctx.path, "第 %d 行代码内含不可见或私用区字符 %s" % (i + 1, code), i + 1)
            else:
                report.error("E_INVISIBLE_CHAR", "encoding", ctx.path, "第 %d 行含不可见或私用区字符 %s（零宽字符、软连字符、私用区）" % (i + 1, code), i + 1)


def check_quotes(ctx, report):
    counts = {"\u201c": 0, "\u201d": 0, "\u2018": 0, "\u2019": 0}
    for i in range(len(ctx.lines)):
        if ctx.in_fence[i] or ctx.is_fndef[i]:
            continue
        vis = ctx.mask[i]
        line = i + 1
        if RIGHT_ANGLE_RE.search(vis):
            report.error("E_RIGHT_ANGLE_QUOTE", "quote", ctx.path, "第 %d 行含直角引号" % line, line)
        if FULLWIDTH_STRAIGHT_RE.search(vis):
            report.error("E_FULLWIDTH_QUOTE", "quote", ctx.path, "第 %d 行含全角直引号" % line, line)
        if not ctx.in_bib[i]:
            if '"' in vis:
                report.error("E_STRAIGHT_QUOTE", "quote", ctx.path, "第 %d 行含英文直双引号" % line, line)
            for m in re.finditer("'", vis):
                pos = m.start()
                prev = vis[pos - 1] if pos > 0 else ""
                nxt = vis[pos + 1] if pos + 1 < len(vis) else ""
                if re.match(r"[A-Za-z0-9]", prev) and re.match(r"[A-Za-z0-9]", nxt):
                    continue
                report.warn("W_STRAIGHT_SINGLE_QUOTE", "quote", ctx.path, "第 %d 行含英文直单引号" % line, line)
        for ch in counts:
            counts[ch] += vis.count(ch)
    if counts["\u201c"] != counts["\u201d"]:
        report.warn("W_QUOTE_PAIR", "quote", ctx.path, "弯双引号不成对：“ %d 个，” %d 个" % (counts["\u201c"], counts["\u201d"]))
    # 弯撇号 ’（U+2019）同时用于英文所有格（don’t），只在出现左单引号 ‘ 且数量多于右单引号时提示。
    if counts["\u2018"] and counts["\u2018"] > counts["\u2019"]:
        report.warn("W_QUOTE_PAIR", "quote", ctx.path, "弯单引号不成对：‘ %d 个，’ %d 个" % (counts["\u2018"], counts["\u2019"]))


def check_headings(ctx, report):
    levels = ctx.headings
    if not levels:
        report.error("E_NO_HEADING", "heading", ctx.path, "没有标题")
        return
    if levels[0][1] != 1:
        report.error("E_FIRST_H1", "heading", ctx.path, "第一个标题应为 H1，实际 H%d" % levels[0][1], levels[0][0])
    if sum(1 for _, lv, _ in levels if lv == 1) != 1:
        report.error("E_H1_COUNT", "heading", ctx.path, "应恰有一个 H1")
    prev = 0
    seen = {}
    for lineno, level, title in levels:
        if not title.strip():
            report.error("E_EMPTY_HEADING", "heading", ctx.path, "第 %d 行标题为空" % lineno, lineno)
        if prev and level > prev + 1:
            report.error("E_HEADING_SKIP", "heading", ctx.path, "第 %d 行 H%d 跳级（前一个 H%d）：%s" % (lineno, level, prev, title), lineno)
        if title in seen:
            if ctx.path.name != "CHANGELOG.md":
                report.warn("W_DUPLICATE_HEADING", "heading", ctx.path, "第 %d 行标题与第 %d 行重复：%s" % (lineno, seen[title], title), lineno)
        else:
            seen[title] = lineno
        prev = level


def heading_ids(ctx):
    ids = set(ctx.explicit_ids)
    for _, _, title in ctx.headings:
        ids.add(_slugify(title))
    return ids


def classify_local_target(target, base_dir, root):
    clean = target.split("#", 1)[0].split("?", 1)[0]
    if not clean:
        return ("ok", "")
    low = clean.lower()
    if low.startswith("file:"):
        return ("escape", "file:")
    if re.match(r"^[a-z]:[\\/]", low):
        return ("escape", "绝对路径")
    if clean.startswith("//") or clean.startswith("\\\\"):
        return ("escape", "UNC 路径")
    if clean.startswith("/"):
        return ("escape", "绝对路径")
    resolved = (base_dir / unquote(clean)).resolve()
    if root is None or not within(root, resolved):
        return ("escape", "越出根目录")
    if not resolved.exists():
        return ("missing", clean)
    return ("ok", clean)


def check_links(ctx, root, report):
    ids = heading_ids(ctx)
    for lineno, dest, _ in ctx.dests:
        target = dest.strip()
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1]
        parts = target.split()
        target = parts[0] if parts else ""
        if not target:
            report.error("E_LINK_EMPTY", "link", ctx.path, "第 %d 行链接目标为空" % lineno, lineno)
            continue
        if target.startswith(("http://", "https://", "mailto:", "tel:", "ftp://")):
            continue
        if target.startswith("#"):
            fragment = unquote(target[1:]).lower()
            if fragment and fragment not in ids:
                report.warn("W_LINK_ANCHOR", "link", ctx.path, "第 %d 行锚点可能不存在：%s" % (lineno, target), lineno)
            continue
        verdict = classify_local_target(target, ctx.path.parent, root)
        if verdict[0] == "escape":
            report.error("E_LINK_ESCAPE", "link", ctx.path, "第 %d 行链接越出检查根目录（%s），已拒绝探测：%s" % (lineno, verdict[1], target), lineno)
        elif verdict[0] == "missing":
            report.error("E_LINK_BROKEN", "link", ctx.path, "第 %d 行坏链：%s" % (lineno, target), lineno)
    for lineno, label in ctx.ref_uses:
        if label and label not in ctx.definitions:
            report.warn("W_REF_UNDEFINED", "link", ctx.path, "第 %d 行引用链接未定义：%s" % (lineno, label), lineno)


def check_footnotes(ctx, report):
    refs, defs = [], {}
    for i, raw in enumerate(ctx.lines):
        if ctx.in_fence[i]:
            continue
        refs.extend(m.group(1) for m in FOOT_REF_RE.finditer(ctx.mask[i]))
        body = QUOTE_PREFIX_RE.sub("", raw)
        fm = FOOT_DEF_RE.match(body)
        if fm:
            defs[fm.group(1)] = defs.get(fm.group(1), 0) + 1
    for key in sorted(defs):
        if defs[key] > 1:
            report.error("E_FOOTNOTE_DUP_DEF", "footnote", ctx.path, "脚注定义 [^%s] 重复 %d 次" % (key, defs[key]), first_line_with(ctx, "[^%s]:" % key))
    for key in sorted(set(refs)):
        if key not in defs:
            report.error("E_FOOTNOTE_MISSING_DEF", "footnote", ctx.path, "脚注 marker [^%s] 无定义" % key, first_line_with(ctx, "[^%s]" % key))
    for key in sorted(defs):
        if key not in refs:
            report.error("E_FOOTNOTE_UNUSED_DEF", "footnote", ctx.path, "脚注定义 [^%s] 无 marker" % key, first_line_with(ctx, "[^%s]:" % key))


def check_whitespace(ctx, report):
    blank_run = 0
    for i, raw in enumerate(ctx.lines):
        line = i + 1
        if raw.rstrip() != raw:
            report.warn("W_TRAILING_SPACE", "whitespace", ctx.path, "第 %d 行有行尾空格" % line, line)
        if "\t" in raw:
            report.warn("W_TAB", "whitespace", ctx.path, "第 %d 行含制表符" % line, line)
        if not raw.strip():
            blank_run += 1
            if blank_run > 1 and not ctx.in_fence[i]:
                report.warn("W_BLANK_RUN", "whitespace", ctx.path, "第 %d 行出现连续多个空行；段落之间只留一个" % line, line)
        else:
            blank_run = 0
        if ctx.is_table[i] or ctx.in_fence[i]:
            continue
        visible_len = len(re.sub(r"\s", "", ctx.mask[i]))
        if visible_len > 200:
            report.warn("W_LONG_LINE", "whitespace", ctx.path, "第 %d 行可见内容超过 200 字符（%d）" % (line, visible_len), line)


def check_punctuation(ctx, report):
    for i in ctx.prose_indexes():
        vis = ctx.mask[i]
        raw = ctx.lines[i]
        line = i + 1
        for m in ELLIPSIS_RUN_RE.finditer(vis):
            token = m.group(0)
            if token == "……":
                continue
            before = vis[m.start() - 1] if m.start() > 0 else ""
            after = vis[m.end()] if m.end() < len(vis) else ""
            near_han = bool(HAN_RE.match(before or " ") or HAN_RE.match(after or " ")) or (before == "" and after == "")
            if ELLIPSIS_BAD_RE.fullmatch(token) or token == "\u2026":
                if near_han:
                    report.error("E_ELLIPSIS_FORM", "punctuation", ctx.path, "第 %d 行省略号形式错误（应为 ……）：%s" % (line, token), line)
            else:
                report.warn("W_ELLIPSIS_RUN", "punctuation", ctx.path, "第 %d 行省略号多于两个：%s" % (line, token), line)
        for m in ELLIPSIS_DENG_RE.finditer(vis):
            report.warn("W_ELLIPSIS_WITH_DENG", "punctuation", ctx.path, "第 %d 行省略号与“等”连用：%s" % (line, m.group(0)), line)
        for m in EN_DASH_RE.finditer(vis):
            before = vis[m.start() - 1] if m.start() > 0 else ""
            after = vis[m.end()] if m.end() < len(vis) else ""
            if HAN_RE.match(before or " ") or HAN_RE.match(after or " "):
                report.warn("W_EN_DASH", "punctuation", ctx.path, "第 %d 行中文旁用了 en dash（–）；起止用一字线（—）或浪纹线（～）" % line, line)
            elif not (LATIN_RUN_RE.match(before or " ") or LATIN_RUN_RE.match(after or " ")):
                report.info("I_RANGE_EN_DASH", "punctuation", ctx.path, "第 %d 行数字间用了 en dash（–）；中文文本的起止用一字线（—）或浪纹线（～）" % line, line)
        for m in RANGE_TILDE_RE.finditer(vis):
            report.warn("W_RANGE_TILDE", "punctuation", ctx.path, "第 %d 行数值范围用了半角波浪线：%s（应为 ～）" % (line, m.group(0)), line)
        for m in RANGE_HYPHEN_RE.finditer(vis):
            if DATE_HYPHEN_RE.match(m.group(0)):
                continue
            before_id = re.search(r"\d-$", vis[max(0, m.start() - 3):m.start() + 1])
            after_id = re.match(r"-\d", vis[m.end():m.end() + 2])
            if before_id or after_id:
                continue  # 多段编号（如标准号、ISBN）不算范围
            report.info("I_RANGE_HYPHEN", "punctuation", ctx.path, "第 %d 行数字间用短横线：%s（起止应为一字线 —；日期与编号除外）" % (line, m.group(0)), line)
        for m in SINGLE_EM_DASH_RE.finditer(vis):
            before = vis[m.start() - 1] if m.start() > 0 else ""
            after = vis[m.end()] if m.end() < len(vis) else ""
            if HAN_RE.match(before or " ") or HAN_RE.match(after or " "):
                report.info("I_SINGLE_EM_DASH", "punctuation", ctx.path, "第 %d 行单个一字线：可能是起止线，也可能是未写全的破折号（——）" % line, line)
        for m in HALFWIDTH_PUNCT_RE.finditer(vis):
            report.warn("W_HALFWIDTH_PUNCT", "punctuation", ctx.path, "第 %d 行中文旁用了半角标点：%s" % (line, m.group(0)), line)
        for rx, text in ((SPACE_AFTER_OPEN_RE, "开引号或括号后"), (SPACE_BEFORE_CLOSE_RE, "闭引号或标点前"), (SPACE_AFTER_CLOSE_RE, "闭引号或标点后")):
            for m in rx.finditer(vis):
                gap_a, gap_b = (m.start() + 1, m.end() - 1)
                if gap_is_space(raw, gap_a, gap_b):
                    report.warn("W_SPACE_NEAR_PUNCT", "punctuation", ctx.path, "第 %d 行%s有多余空格：%r" % (line, text, m.group(0)), line)


def check_sentences(ctx, metrics, report):
    long_count = 0
    for i in ctx.prose_indexes():
        vis = ctx.mask[i]
        line = i + 1
        for sent in SENTENCE_SPLIT_RE.split(vis):
            han = len(HAN_RE.findall(sent))
            if not han:
                continue
            metrics["sentences"] += 1
            if han > 70:
                long_count += 1
                if long_count <= 5:
                    report.info("I_LONG_SENTENCE", "sentence", ctx.path, "第 %d 行单句超过 70 个汉字（%d）" % (line, han), line)
            if sent.count("：") >= 2:
                report.info("I_COLON_NEST", "punctuation", ctx.path, "第 %d 行同一句内套用了两个以上冒号" % line, line)
            if sent.count("的") >= 6 or DE_CHAIN_RE.search(sent):
                metrics["de_chain"] += 1
        metrics["dash"] += vis.count("\u2014\u2014")
        metrics["yige"] += vis.count("一个")
        metrics["bei"] += vis.count("被")
        metrics["weak_verb"] += len(WEAK_VERB_RE.findall(vis))
        metrics["adversative"] += len(ADVERSATIVE_RE.findall(vis))
        for m in CJK_LATIN_ADJ_RE.finditer(vis):
            metrics["cjk_latin_adjacent"] += 1
            if metrics["cjk_latin_adjacent"] <= 5:
                report.info("I_CJK_LATIN_SPACE", "whitespace", ctx.path, "第 %d 行中文与西文、数字之间缺半角空格：%s" % (line, m.group(0)), line)
    metrics["long_sentences"] = long_count


def repeated_ngram(text, size):
    compact = re.sub(r"\s", "", text)
    counts = {}
    for k in range(0, max(0, len(compact) - size + 1)):
        gram = compact[k:k + size]
        if not HAN_RE.search(gram):
            continue
        counts[gram] = counts.get(gram, 0) + 1
        if counts[gram] >= 3:
            return gram
    return None


def check_invalid_output(ctx, metrics, report, target_lang):
    seen_paragraphs = {}
    for i in ctx.prose_indexes():
        vis = ctx.mask[i]
        stripped = vis.strip()
        line = i + 1
        if META_DISCOURSE_RE.search(vis):
            report.warn("W_META_DISCOURSE", "output", ctx.path, "第 %d 行像模型的元话语而非译文（“以下是译文”之类）" % line, line)
        for m in UNRESOLVED_MARKER_RE.finditer(vis):
            report.warn("W_UNRESOLVED_MARKER", "output", ctx.path, "第 %d 行有未处置的标记：%s" % (line, m.group(0)), line)
        for m in DOUBLE_LATIN_RE.finditer(vis):
            report.warn("W_DOUBLE_WORD", "output", ctx.path, "第 %d 行重复词：%s" % (line, m.group(0)), line)
        han = len(HAN_RE.findall(vis))
        latin = len(LATIN_LETTER_RE.findall(vis))
        compact_len = max(1, len(re.sub(r"\s", "", vis)))
        if han == 0 and latin >= 80 and latin / compact_len >= 0.6 and target_lang.lower().startswith("zh"):
            report.info("I_UNTRANSLATED_PARAGRAPH", "output", ctx.path, "第 %d 行整段为西文，疑似未译（引文、参考文献除外）" % line, line)
        if len(stripped) >= 20:
            if stripped in seen_paragraphs:
                report.warn("W_DUPLICATE_PARAGRAPH", "output", ctx.path, "第 %d 行与第 %d 行完全重复" % (line, seen_paragraphs[stripped]), line)
            else:
                seen_paragraphs[stripped] = line
        tail = re.sub(r"(?:\[\^[^\]\s]+\])+$", "", stripped).rstrip("*_ ")
        if not ctx.is_quote[i] and han >= 40 and tail and tail[-1] not in PARAGRAPH_END:
            report.warn("W_SENTENCE_END", "output", ctx.path, "第 %d 行段落末尾不是句末标点，可能被截断" % line, line)
        for size in (12, 8):
            hit = repeated_ngram(vis, size)
            if hit:
                report.warn("W_REPEATED_NGRAM", "output", ctx.path, "第 %d 行同一片段重复出现 3 次以上（振荡）：%s…" % (line, hit), line)
                break
        metrics["units"] += count_units(vis)


def check_lexicon(ctx, lexicon, metrics, report):
    for ident, rx, level, axis, note in lexicon.entries:
        for i in ctx.prose_indexes():
            vis = ctx.mask[i]
            for m in rx.finditer(vis):
                if level == "info":
                    tail = "（%s）" % note if note else ""
                    report.info("I_AI_FLAVOR", "lexicon", ctx.path, "第 %d 行命中词表 %s%s：%s" % (i + 1, ident, tail, m.group(0)), i + 1)
                    metrics["ai_hits"] += 1
                else:
                    metrics["pattern_hits"][ident] = metrics["pattern_hits"].get(ident, 0) + 1


def new_metrics():
    return {"units": 0, "dash": 0, "bei": 0, "weak_verb": 0, "adversative": 0, "de_chain": 0,
            "sentences": 0, "long_sentences": 0, "ai_hits": 0, "cjk_latin_adjacent": 0,
            "yige": 0, "pattern_hits": {}}


def compute_density(metrics):
    units = metrics["units"] or 1
    return {
        "units": metrics["units"],
        "dash": metrics["dash"],
        "dash_per_1000": round(metrics["dash"] * 1000 / units, 3),
        "yige": metrics["yige"],
        "yige_per_1000": round(metrics["yige"] * 1000 / units, 3),
        "bei_per_1000": round(metrics["bei"] * 1000 / units, 3),
        "weak_verb_per_1000": round(metrics["weak_verb"] * 1000 / units, 3),
        "adversative_per_1000": round(metrics["adversative"] * 1000 / units, 3),
        "de_chain_sentences": metrics["de_chain"],
        "sentences": metrics["sentences"],
        "long_sentences": metrics["long_sentences"],
        "long_sentence_share": round(metrics["long_sentences"] / metrics["sentences"], 3) if metrics["sentences"] else 0.0,
        "ai_hits": metrics["ai_hits"],
        "ai_hits_per_1000": round(metrics["ai_hits"] * 1000 / units, 3),
        "pattern_hits": dict(metrics["pattern_hits"]),
        "cjk_latin_adjacent": metrics["cjk_latin_adjacent"],
    }


def apply_thresholds(path, density, thresholds, report):
    if not thresholds:
        return
    units = density.get("units")
    for key, limit in thresholds.items():
        value = density.get(key)
        if not (isinstance(value, (int, float)) and isinstance(limit, (int, float)) and not isinstance(value, bool) and value > limit):
            continue
        min_units = THRESHOLD_MIN_UNITS.get(key, 0)
        if min_units and isinstance(units, (int, float)) and units < min_units:
            continue
        rule = METRIC_RULE.get(key, "")
        hard_code = HARD_CODES.get(key)
        if hard_code:
            report.error(
                hard_code,
                "metric",
                path,
                "指标 %s 为 %s，超过独立硬上限 %s" % (key, value, limit),
                rule=rule,
            )
        else:
            report.info("I_THRESHOLD", "metric", path, "指标 %s 为 %s，超过复核线 %s" % (key, value, limit), rule=rule)


def ratio_report(path, density, baseline_density, report):
    for key, base in baseline_density.items():
        value = density.get(key)
        if isinstance(value, (int, float)) and isinstance(base, (int, float)) and not isinstance(value, bool) and base > 0:
            ratio = value / base
            if ratio >= 2 or ratio <= 0.5:
                report.info("I_BASELINE_RATIO", "metric", path, "指标 %s 为基线语料的 %.1f 倍（%s 对 %s）" % (key, ratio, value, base))


# ---------- 双语对账 ----------

def extract_numbers_en(text):
    values = []
    for m in NUM_EN_RE.finditer(text):
        try:
            value = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        scale = (m.group(2) or "").strip().lower()
        if scale:
            value *= SCALE_EN.get(scale, 1)
        values.append(round(value, 6))
    return values


def extract_numbers_zh(text):
    values = []
    for m in NUM_ZH_RE.finditer(text):
        try:
            value = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        value *= SCALE_ZH.get(m.group(2) or "", 1)
        values.append(round(value, 6))
    return values


def fmt_num(value):
    return str(int(value)) if float(value).is_integer() else str(value)


def check_bilingual(src_ctx, tgt_ctx, report, thresholds):
    src_visible = src_ctx.visible_text()
    tgt_visible = tgt_ctx.visible_text()
    src_body = src_ctx.body_text()
    tgt_body = tgt_ctx.body_text()
    # 年份：源文 1990s 允许译文写作“20 世纪 90 年代”
    years_s = {m.group(1) for m in YEAR_RE.finditer(src_visible)}
    years_t = {m.group(1) for m in YEAR_RE.finditer(tgt_visible)}
    for year in sorted(years_s - years_t):
        if re.search(r"%s\s*年代" % year[-2:], tgt_visible):
            continue
        report.warn("W_YEAR_MISMATCH", "bilingual", tgt_ctx.path, "源文有年份 %s，译文未找到（已改写为世纪年代写法的可豁免）" % year)
    # 数字：归一化后比较多重集
    s_values, t_values = Counter(extract_numbers_en(src_visible)), Counter(extract_numbers_zh(tgt_visible))
    missing, extra = list((s_values - t_values).elements()), list((t_values - s_values).elements())
    if missing:
        report.info("I_NUMBER_MISSING", "bilingual", tgt_ctx.path, "译文缺少源文中的数字 %d 个，例如：%s" % (len(missing), "、".join(fmt_num(v) for v in missing[:8])))
    if extra:
        report.info("I_NUMBER_EXTRA", "bilingual", tgt_ctx.path, "译文多出源文没有的数字 %d 个，例如：%s" % (len(extra), "、".join(fmt_num(v) for v in extra[:8])))
    # URL 与占位符
    urls_s, urls_t = set(URL_RE.findall(src_body)), set(URL_RE.findall(tgt_body))
    if urls_s != urls_t:
        report.warn("W_URL_MISMATCH", "bilingual", tgt_ctx.path, "URL 集合不一致：源 %d 个，译文 %d 个" % (len(urls_s), len(urls_t)))
    for name, rx in PLACEHOLDER_FAMILIES:
        cs, ct = len(rx.findall(src_body)), len(rx.findall(tgt_body))
        if cs and cs != ct:
            report.error("E_PLACEHOLDER_MISMATCH", "bilingual", tgt_ctx.path, "占位符 %s 数量不一致：源 %d，译文 %d" % (name, cs, ct))
    for name, rx in MARKER_KINDS:
        cs, ct = len(rx.findall(src_body)), len(rx.findall(tgt_body))
        if cs != ct:
            report.warn("W_MARKER_COUNT_MISMATCH", "bilingual", tgt_ctx.path, "标记 %s 数量不一致：源 %d，译文 %d" % (name, cs, ct))
    # 段落对齐与长度比
    paras_s = [re.sub(r"\s", "", src_ctx.mask[i]) for i in src_ctx.prose_indexes()]
    paras_t = [re.sub(r"\s", "", tgt_ctx.mask[i]) for i in tgt_ctx.prose_indexes()]
    if len(paras_s) != len(paras_t):
        report.info("I_PARAGRAPH_COUNT", "bilingual", tgt_ctx.path, "正文段落数不一致：源 %d，译文 %d" % (len(paras_s), len(paras_t)))
    lo = thresholds.get("length_ratio_min", 0.15) if thresholds else 0.15
    hi = thresholds.get("length_ratio_max", 0.9) if thresholds else 0.9
    flagged = 0
    for k, (ps, pt) in enumerate(zip(paras_s, paras_t)):
        if len(ps) >= 40 and (len(pt) / len(ps) < lo or len(pt) / len(ps) > hi):
            flagged += 1
            if flagged <= 5:
                report.info("I_LENGTH_RATIO", "bilingual", tgt_ctx.path,
                            "第 %d 个正文段落长度比异常：译文 %d 字符／源文 %d 字符 = %.2f（默认应在 %.2f–%.2f）" % (k + 1, len(pt), len(ps), len(pt) / len(ps), lo, hi))
    return flagged


# ---------- 术语表 ----------

def load_terms(path, report):
    terms = []
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        report.error("E_TERMS_UNREADABLE", "term", path, "术语表无法读取：%s" % exc)
        return terms
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        parts = [p.strip() for p in re.split(r"\t|,", line)]
        if parts[0].lower() in ("source", "源词"):
            continue
        if len(parts) < 2 or not parts[0] or not parts[1]:
            report.error("E_TERMS_FORMAT", "term", path, "第 %d 行需至少 source 与 preferred 两列" % lineno, lineno)
            continue
        deprecated = [v.strip() for v in re.split(r"[|;；]", parts[2]) if v.strip()] if len(parts) > 2 else []
        terms.append((parts[0], parts[1], deprecated))
    return terms


def check_terms(terms, tgt_ctx, src_ctx, report):
    tgt = tgt_ctx.visible_text()
    src = src_ctx.visible_text() if src_ctx is not None else ""
    for source_term, preferred, deprecated in terms:
        for bad in deprecated:
            if bad and bad in tgt:
                lineno = first_line_with(tgt_ctx, bad)
                report.error("E_DEPRECATED_TERM", "term", tgt_ctx.path, "第 %d 行出现弃用译法“%s”（应为“%s”）" % (lineno, bad, preferred), lineno)
        if src_ctx is not None and source_term and preferred:
            if source_term.lower() in src.lower() and preferred.lower() not in tgt.lower():
                report.info("I_TERM_MISSING", "term", tgt_ctx.path, "源文出现“%s”，译文未找到定译“%s”" % (source_term, preferred))


# ---------- 主流程 ----------

def iter_markdown(directory, excludes):
    for path in sorted(Path(directory).rglob("*.md")):
        rel = path.relative_to(directory)
        if any(fnmatch.fnmatch(part, pat) for part in rel.parts for pat in excludes):
            continue
        yield path


def rel_posix(path, base):
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return None


def load_json_object(path, code, report):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        report.error(code, "input", path, "JSON 文件无法读取：%s" % exc)
        return None
    if not isinstance(data, dict):
        report.error(code, "input", path, "JSON 文件须是对象")
        return None
    return data


def default_root(unique):
    """默认检查根：当前目录（若所有输入都在其内），否则为输入文件的最近公共祖先。"""
    cwd = Path.cwd()
    try:
        if all(within(cwd, p.resolve()) for p in unique):
            return cwd
        return Path(os.path.commonpath([str(p.resolve().parent) for p in unique]))
    except (OSError, ValueError):
        return cwd


def density_of_standalone(path, report):
    """基线语料的密度（只取正文可见文本）。"""
    text = Path(path).read_bytes().decode("utf-8", errors="replace")
    ctx = build_context(path, text.split("\n"), Report())
    metrics = new_metrics()
    for i in ctx.prose_indexes():
        vis = ctx.mask[i]
        metrics["units"] += count_units(vis)
        metrics["dash"] += vis.count("\u2014\u2014")
        metrics["bei"] += vis.count("被")
        metrics["weak_verb"] += len(WEAK_VERB_RE.findall(vis))
        metrics["adversative"] += len(ADVERSATIVE_RE.findall(vis))
    return compute_density(metrics)


def check_one(path, root, opts, report, lexicon, thresholds):
    """检查单个文件；返回 (context, density)。"""
    data = path.read_bytes()
    text = check_encoding(path, data, report)
    if text is None:
        return None, None
    lines = text.split("\n")[:-1] if text.endswith("\n") else text.split("\n")
    ctx = build_context(path, lines, report)
    check_invisible(ctx, report)
    check_quotes(ctx, report)
    check_headings(ctx, report)
    check_footnotes(ctx, report)
    check_links(ctx, root, report)
    check_whitespace(ctx, report)
    check_punctuation(ctx, report)
    metrics = new_metrics()
    check_sentences(ctx, metrics, report)
    check_invalid_output(ctx, metrics, report, opts.target_lang)
    if not opts.no_lexicon:
        check_lexicon(ctx, lexicon, metrics, report)
    density = compute_density(metrics)
    apply_thresholds(path, density, thresholds, report)
    return ctx, density


def build_parser():
    parser = argparse.ArgumentParser(prog="check_output", description="只读检查中文 Markdown 交付物")
    parser.add_argument("files", nargs="*", help="待检查的 Markdown 文件")
    parser.add_argument("--dir", action="append", default=[], help="递归检查目录下的 *.md（可重复）")
    parser.add_argument("--exclude", action="append", default=[], help="排除的目录名或 glob 模式（可重复）")
    parser.add_argument("--root", help="本地链接的检查根目录（默认：单个 --dir 的目录，否则为文件所在目录）")
    parser.add_argument("--strict", action="store_true", help="警告按错误处理；info 级不受影响")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--format", choices=("text", "json"), default=None)
    parser.add_argument("--quiet", action="store_true", help="只输出汇总")
    parser.add_argument("--version", action="version", version="%(prog)s " + TOOL_VERSION)
    parser.add_argument("--target-lang", default="zh", help="目标语言标签，影响未译段判定（默认 zh）")
    parser.add_argument("--source", action="append", default=[], help="双语对账的源文文件或目录（可重复）")
    parser.add_argument("--terms", help="术语表 TSV 或无引号 CSV：source、preferred、deprecated")
    parser.add_argument("--lexicon", action="append", default=[], help="追加词表 TSV（可重复）")
    parser.add_argument("--no-lexicon", action="store_true", help="停用全部词表")
    parser.add_argument("--thresholds", help="项目阈值 JSON（指标名到上限）")
    parser.add_argument("--baseline", help="基线语料 Markdown，用于密度比值")
    return parser


def load_registry(report):
    """读取规则登记册：返回默认阈值、code/metric→rule、硬上限代码与最小 units。"""
    path = SKILL_ROOT / RULE_REGISTRY
    defaults = {}
    code_map = {}
    metric_map = {}
    hard_codes = {}
    min_units = {}
    if not path.is_file():
        report.info("I_REGISTRY_MISSING", "registry", path, "规则登记册不存在，跳过默认阈值与规则映射")
        return defaults, code_map, metric_map, hard_codes, min_units
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        report.error("E_REGISTRY_UNREADABLE", "registry", path, "规则登记册无法读取：%s" % exc)
        return defaults, code_map, metric_map, hard_codes, min_units
    for item in data.get("rules", []):
        rid = item.get("id", "")
        item_codes = [str(c) for c in item.get("codes", [])]
        for code in item_codes:
            if code not in code_map:
                code_map[code] = rid
        metric = item.get("metric") or ""
        if metric:
            metric_map.setdefault(metric, rid)
            thr = item.get("threshold") or {}
            if isinstance(thr, dict) and isinstance(thr.get("default"), (int, float)) and thr.get("unit") == "per_1000_N":
                defaults[metric] = thr["default"]
                if isinstance(thr.get("min_units"), int) and thr["min_units"] > 0:
                    min_units[metric] = thr["min_units"]
                if item.get("level") == "error":
                    err_code = next((c for c in item_codes if c.startswith("E_")), "")
                    if err_code:
                        hard_codes[metric] = err_code
    return defaults, code_map, metric_map, hard_codes, min_units


def main(argv=None):
    args = build_parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    report = Report()
    paths = []
    root = None
    if args.root:
        root = Path(args.root)
        if not root.is_dir():
            report.error("E_ROOT", "input", root, "--root 目录不存在")
            report.input_error = True
            root = None
    for d in args.dir:
        directory = Path(d)
        if not directory.is_dir():
            report.error("E_INPUT_DIR_MISSING", "input", directory, "目录不存在")
            report.input_error = True
            continue
        paths.extend(iter_markdown(directory, args.exclude))
    paths.extend(Path(p) for p in args.files)
    seen, unique = set(), []
    for p in paths:
        try:
            key = str(p.resolve())
        except OSError:
            key = str(p)
        if key in seen:
            continue
        seen.add(key)
        unique.append(p)
    if not unique:
        report.error("E_NO_INPUT", "input", Path("."), "没有输入文件")
        report.input_error = True
    if root is None and unique:
        root = default_root(unique)
    lexicon = Lexicon()
    lexicon.load_builtin(report, args.no_lexicon)
    for extra in args.lexicon:
        lexicon.load(extra, report, required=True)
    reg_thresholds, code_map, metric_map, hard_codes, min_units = load_registry(report)
    CODE_RULE.update(code_map)
    METRIC_RULE.update(metric_map)
    HARD_CODES.update(hard_codes)
    THRESHOLD_MIN_UNITS.update(min_units)
    thresholds = dict(reg_thresholds)
    if args.thresholds:
        user_thresholds = load_json_object(args.thresholds, "E_THRESHOLDS_UNREADABLE", report)
        if isinstance(user_thresholds, dict):
            thresholds.update(user_thresholds)
        elif user_thresholds is not None:
            report.error("E_THRESHOLDS_UNREADABLE", "input", args.thresholds, "阈值文件须是 JSON 对象")
    terms = load_terms(args.terms, report) if args.terms else None
    sources = {}
    for item in args.source:
        p = Path(item)
        if p.is_dir():
            for sp in sorted(p.rglob("*.md")):
                sources[sp] = rel_posix(sp, p)
        elif p.is_file():
            sources[p] = None
        else:
            report.error("E_SOURCE_MISSING", "input", p, "源文不存在")
            report.input_error = True
    baseline_density = None
    if args.baseline:
        bp = Path(args.baseline)
        if bp.is_file():
            baseline_density = density_of_standalone(bp, report)
        else:
            report.error("E_BASELINE_MISSING", "input", bp, "基线语料不存在")
            report.input_error = True
    file_reports = []
    for path in unique:
        if not path.is_file():
            report.error("E_INPUT_MISSING", "input", path, "文件不存在")
            report.input_error = True
            continue
        file_root = root if root is not None else path.parent
        ctx, density = check_one(path, file_root, args, report, lexicon, thresholds)
        if ctx is None:
            file_reports.append({"path": str(path), "ok": False, "metrics": None})
            continue
        if density is not None and baseline_density is not None:
            ratio_report(path, density, baseline_density, report)
        src_ctx = None
        if sources:
            src_path = sources.get(path)
            if src_path is None:
                rel = None
                for d in args.dir:
                    rel = rel_posix(path, Path(d))
                    if rel is not None:
                        break
                if rel is not None:
                    src_path = next((sp for sp, r in sources.items() if r == rel), None)
            if src_path is None and len(sources) == 1:
                only = next(iter(sources))
                if only.resolve() != path.resolve():
                    src_path = only
            if src_path is not None:
                stext = src_path.read_bytes().decode("utf-8", errors="replace")
                src_ctx = build_context(src_path, stext.split("\n"), Report())
                density["length_ratio_outliers"] = check_bilingual(src_ctx, ctx, report, thresholds)
            else:
                report.warn("W_SOURCE_UNPAIRED", "bilingual", path, "未找到配对的源文")
        if terms is not None:
            check_terms(terms, ctx, src_ctx, report)
        file_reports.append({"path": str(path), "ok": True, "metrics": density})
    if args.strict:
        report.promote_warnings()
    if report.input_error:
        exit_code = EXIT_INPUT_MISSING
    else:
        exit_code = EXIT_OK if not report.errors else EXIT_VIOLATION
    envelope = {
        "schema": SCHEMA,
        "tool": TOOL,
        "command": " ".join(argv if argv is not None else sys.argv[1:]),
        "tool_version": TOOL_VERSION,
        "ok": exit_code == EXIT_OK,
        "exit_code": exit_code,
        "errors": report.errors,
        "warnings": report.warnings,
        "infos": report.infos,
        "data": {
            "strict": bool(args.strict),
            "root": str(root) if root is not None else None,
            "counts": {"errors": len(report.errors), "warnings": len(report.warnings), "infos": len(report.infos)},
            "baseline": baseline_density,
            "files": file_reports,
        },
    }
    if args.json or args.format == "json":
        print(json.dumps(envelope, ensure_ascii=False, indent=1))
    else:
        if not args.quiet:
            for item in report.errors:
                print("[FAIL] %s %s %s：%s" % (item["code"], item["kind"], location(item), item["message"]))
            for item in report.warnings:
                print("[WARN] %s %s %s：%s" % (item["code"], item["kind"], location(item), item["message"]))
            for item in report.infos:
                print("[INFO] %s %s %s：%s" % (item["code"], item["kind"], location(item), item["message"]))
        print("结果：%s（错误 %d，警告 %d，提示 %d）" % (
            "通过" if exit_code == EXIT_OK else "失败", len(report.errors), len(report.warnings), len(report.infos)))
    return exit_code


def location(item):
    return "%s:%d" % (item["path"], item["line"]) if item.get("line") else item["path"]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # 明确失败，不静默跳过
        print("check_output 内部错误：%s" % exc, file=sys.stderr)
        sys.exit(EXIT_DATA_ERROR)

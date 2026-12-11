#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""翻译交付物只读检查器。

用途：检查中文 Markdown 交付物的文件编码、标题层级、脚注配对、
表格列数、代码围栏、相对链接与中文直角引号。脚本只读本地文件，
不联网、不写文件、不执行源文。

用法：
    python scripts/check_output.py FILE [FILE ...]
    python scripts/check_output.py --dir output
    python scripts/check_output.py --json FILE

退出码：0 通过；1 有错误。
"""

import argparse
import json
import re
import sys
from pathlib import Path

LINK_RE = re.compile(r"\]\(([^)\n]+)\)")
FOOT_REF_RE = re.compile(r"\[\^([^\]]+)\](?!:)")
FOOT_DEF_RE = re.compile(r"(?m)^\[\^([^\]]+)\]:")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)\s*([^\s`]*)")
RIGHT_ANGLE_RE = re.compile(r"[\u300c-\u300f]")


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, kind, path, detail):
        self.errors.append({"kind": kind, "path": str(path), "detail": detail})

    def warn(self, kind, path, detail):
        self.warnings.append({"kind": kind, "path": str(path), "detail": detail})

    @property
    def ok(self):
        return not self.errors


def mask_code(lines):
    """把代码围栏与行内代码替换为空白，保留行数，避免把示例当正文。"""
    out = []
    in_fence = False
    fence = None
    for line in lines:
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence = True
                fence = m.group(1)[0]
            elif m.group(1)[0] == fence:
                in_fence = False
            out.append("")
            continue
        out.append("" if in_fence else re.sub(r"`[^`]*`", "", line))
    return out


def count_pipes(line):
    return line.replace("\\|", "").count("|") - 1


def check_file(path, report):
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        report.error("encoding", path, "文件含 UTF-8 BOM")
    if b"\r\n" in data:
        report.error("encoding", path, "文件含 CRLF；应为 LF")
    if data and not data.endswith(b"\n"):
        report.error("encoding", path, "文件末尾缺少换行")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        report.error("encoding", path, "不是合法 UTF-8：%s" % exc)
        return
    lines = text.splitlines()
    masked = mask_code(lines)
    for i, line in enumerate(lines, 1):
        if line.rstrip() != line:
            report.warn("whitespace", path, "第 %d 行有行尾空格" % i)
        if RIGHT_ANGLE_RE.search(line):
            report.error("quote", path, "第 %d 行含直角引号" % i)
    check_headings(path, masked, report)
    check_footnotes(path, "\n".join(masked), report)
    check_tables(path, masked, report)
    check_fences(path, lines, report)
    check_links(path, text, report)


def check_headings(path, lines, report):
    levels = []
    for i, line in enumerate(lines, 1):
        m = HEADING_RE.match(line)
        if m:
            levels.append((i, len(m.group(1)), m.group(2)))
    if not levels:
        report.error("heading", path, "没有标题")
        return
    if levels[0][1] != 1:
        report.error("heading", path, "第一个标题应为 H1，实际 H%d" % levels[0][1])
    if sum(1 for _, lv, _ in levels if lv == 1) != 1:
        report.error("heading", path, "应恰有一个 H1")
    prev = 0
    for lineno, level, title in levels:
        if prev and level > prev + 1:
            report.error("heading", path, "第 %d 行 H%d 跳级（前一个 H%d）：%s" % (lineno, level, prev, title))
        prev = level


def check_footnotes(path, text, report):
    refs = FOOT_REF_RE.findall(text)
    defs = FOOT_DEF_RE.findall(text)
    for key in sorted(set(refs)):
        if key not in defs:
            report.error("footnote", path, "脚注 marker [^%s] 无定义" % key)
    for key in sorted(set(defs)):
        if key not in refs:
            report.warn("footnote", path, "脚注定义 [^%s] 无 marker" % key)


def check_tables(path, lines, report):
    in_table = False
    expected = None
    saw_sep = False
    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("|"):
            cols = count_pipes(stripped)
            if not in_table:
                in_table = True
                expected = cols
                saw_sep = False
            else:
                if expected is not None and cols != expected:
                    report.error("table", path, "第 %d 行列数 %d，表头 %d" % (i, cols, expected))
                if re.match(r"^\|[\s:\-|]+\|$", stripped):
                    saw_sep = True
        else:
            if in_table and not saw_sep:
                report.warn("table", path, "第 %d 行前表格缺少分隔行" % i)
            in_table = False
            expected = None


def check_fences(path, lines, report):
    in_fence = False
    fence = None
    start = 0
    lang = ""
    for i, line in enumerate(lines, 1):
        m = FENCE_RE.match(line)
        if not m:
            continue
        mark = m.group(1)[0]
        if not in_fence:
            in_fence = True
            fence = mark
            start = i
            lang = m.group(2)
            if not lang:
                report.warn("code", path, "第 %d 行代码围栏缺语言标注" % i)
        elif mark == fence:
            in_fence = False
            fence = None
    if in_fence:
        report.error("code", path, "第 %d 行代码围栏未闭合" % start)


def check_links(path, text, report):
    # 去掉代码块与行内代码，避免把语法示例当链接
    out = []
    in_fence = False
    fence = None
    for line in text.splitlines():
        m = FENCE_RE.match(line)
        if m:
            if not in_fence:
                in_fence = True
                fence = m.group(1)[0]
            elif m.group(1)[0] == fence:
                in_fence = False
            out.append("")
            continue
        out.append("" if in_fence else re.sub(r"`[^`]*`", "", line))
    for m in LINK_RE.finditer("\n".join(out)):
        raw = m.group(1).strip()
        if raw.startswith("<") and raw.endswith(">"):
            raw = raw[1:-1]
        target = raw.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        resolved = (path.parent / target).resolve()
        if not resolved.exists():
            report.error("link", path, "坏链：%s" % raw)


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读检查中文 Markdown 交付物")
    parser.add_argument("files", nargs="*", help="待检查的 Markdown 文件")
    parser.add_argument("--dir", help="递归检查目录下的 *.md")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    paths = []
    if args.dir:
        paths.extend(sorted(Path(args.dir).rglob("*.md")))
    paths.extend(Path(p) for p in args.files)
    report = Report()
    if not paths:
        report.error("input", Path("."), "没有输入文件")
    for path in paths:
        if not path.is_file():
            report.error("input", path, "文件不存在")
            continue
        check_file(path, report)
    result = {
        "ok": report.ok,
        "errors": report.errors,
        "warnings": report.warnings,
        "counts": {"errors": len(report.errors), "warnings": len(report.warnings)},
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        for item in report.errors:
            print("[FAIL] %s %s：%s" % (item["kind"], item["path"], item["detail"]))
        for item in report.warnings:
            print("[WARN] %s %s：%s" % (item["kind"], item["path"], item["detail"]))
        print("结果：%s（错误 %d，警告 %d）" % ("通过" if report.ok else "失败", len(report.errors), len(report.warnings)))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())

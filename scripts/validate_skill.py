#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""translation-methodology skill 只读校验器。

用途：在本地与 CI 校验 Agent Skill 的结构、frontmatter、链接闭包、
版本一致性、文件预算与安全模式。脚本只读本地文件，不联网、不写文件、
不执行源文或外部命令。

用法：
    python scripts/validate_skill.py            # 校验本 skill
    python scripts/validate_skill.py --audit    # 额外列出文档中的危险命令示例
    python scripts/validate_skill.py --json     # 机器可读输出
    python scripts/validate_skill.py --root DIR # 校验指定 skill 目录

退出码：0 通过；1 有错误。
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".github", ".mimosa", ".work", "node_modules", "__pycache__"}
ENTRY_FILES = {"SKILL.md", "README.md", "CHANGELOG.md", "SECURITY.md", "CONTRIBUTING.md", "LICENSE"}
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"\]\(([^)\n]+)\)")
SECRET_RES = [
    ("AWS access key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{20,}")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("generic secret assignment", re.compile(r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*[\"'][^\"']{16,}[\"']")),
]
ABSOLUTE_PATH_RES = [
    ("Windows 绝对路径", re.compile(r"\b[A-Za-z]:\\[A-Za-z0-9_][A-Za-z0-9_.\-]*")),
    ("Unix 用户目录", re.compile(r"(?<!\w)/(?:home|Users)/[^\s`\"'<>]+")),
]
DANGEROUS_MD_RES = [
    ("递归删除", re.compile(r"rm\s+-rf\b")),
    ("全仓清理", re.compile(r"git\s+clean\s+-fdx\b")),
    ("管道执行远程脚本", re.compile(r"(?:curl|wget)[^\n|]{0,200}\|\s*(?:sh|bash)\b")),
    ("eval/exec", re.compile(r"\b(?:eval|exec)\s*\(")),
    ("shell 执行", re.compile(r"\b(?:os\.system|subprocess\.(?:run|call|Popen|check_output))\b")),
    ("强制加入", re.compile(r"git\s+add\s+-f\b")),
]
FORBIDDEN_IMPORTS = {"requests", "urllib", "http", "socket", "subprocess", "ctypes"}
FORBIDDEN_CALLS = {
    "eval", "exec", "compile", "__import__",
    "os.system", "os.popen", "os.remove", "os.unlink", "os.rmdir",
    "os.removedirs", "os.rename", "os.replace",
    "shutil.rmtree", "shutil.copy", "shutil.copy2", "shutil.move",
}
WRITE_MODE_RE = re.compile(r"[wax+]")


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


def read_text(path):
    return path.read_text(encoding="utf-8")


def iter_md(root):
    for path in sorted(root.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        yield path


def parse_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("SKILL.md 缺少 YAML frontmatter")
    end = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end = i
            break
    if end is None:
        raise ValueError("YAML frontmatter 未闭合")
    data = {}
    current = None
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            data[key] = val
            current = key
            continue
        m2 = re.match(r"^\s+([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m2 and current == "metadata":
            key, val = m2.group(1), m2.group(2).strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            data["metadata." + key] = val
    return data


def check_frontmatter(root, report):
    skill = root / "SKILL.md"
    if not skill.is_file():
        report.error("frontmatter", skill, "缺少 SKILL.md")
        return {}
    try:
        data = parse_frontmatter(read_text(skill))
    except ValueError as exc:
        report.error("frontmatter", skill, str(exc))
        return {}
    name = data.get("name", "")
    if not name:
        report.error("frontmatter", skill, "缺少 name")
    elif not NAME_RE.fullmatch(name) or len(name) > 64:
        report.error("frontmatter", skill, "name 须为 1-64 位小写字母数字与连字符，且不得首尾或连续连字符")
    elif name != root.name:
        report.error("frontmatter", skill, "name 必须与父目录名一致（%s != %s）" % (name, root.name))
    desc = data.get("description", "")
    if not desc:
        report.error("frontmatter", skill, "缺少 description")
    elif len(desc) > 1024:
        report.error("frontmatter", skill, "description 超过 1024 字符（%d）" % len(desc))
    compat = data.get("compatibility", "")
    if compat and len(compat) > 500:
        report.error("frontmatter", skill, "compatibility 超过 500 字符（%d）" % len(compat))
    if not data.get("license"):
        report.warn("frontmatter", skill, "建议填写 license")
    lines = len(read_text(skill).splitlines())
    if lines > 500:
        report.error("budget", skill, "SKILL.md 超过 500 行（%d）" % lines)
    chars = len(read_text(skill))
    if chars > 20000:
        report.warn("budget", skill, "SKILL.md 约 %d 字符，可能超过 5000 tokens 建议值" % chars)
    return data


def strip_code(text):
    out = []
    in_fence = False
    fence = None
    for line in text.splitlines():
        m = re.match(r"^\s*(```+|~~~+)", line)
        if m:
            if not in_fence:
                in_fence = True
                fence = m.group(1)[0]
            elif m.group(1)[0] == fence:
                in_fence = False
            out.append("")
            continue
        out.append("" if in_fence else re.sub(r"`[^`]*`", "", line))
    return "\n".join(out)


def iter_links(path, text):
    for m in MD_LINK_RE.finditer(strip_code(text)):
        raw = m.group(1).strip()
        if raw.startswith("<") and raw.endswith(">"):
            raw = raw[1:-1]
        target = raw.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "#")):
            continue
        yield raw, target


def check_links(root, report):
    seen = set()
    for path in iter_md(root):
        text = read_text(path)
        for raw, target in iter_links(path, text):
            resolved = (path.parent / target).resolve()
            if not resolved.exists():
                report.error("link", path, "坏链：%s" % raw)
            else:
                seen.add(resolved)
    return seen


def check_orphans(root, report, linked):
    for path in iter_md(root):
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] in {"references", "assets"}:
            if path.resolve() not in linked:
                report.error("orphan", path, "文件未被任何 Markdown 链接引用")


def check_versions(root, report, fm):
    version = fm.get("metadata.version", "")
    if not version:
        report.error("version", root / "SKILL.md", "metadata.version 缺失")
        return
    patterns = [
        (root / "CHANGELOG.md", re.compile(r"^##\s+(\d+\.\d+\.\d+)\b", re.M)),
        (root / "README.md", re.compile(r"版本[：:]\s*(\d+\.\d+\.\d+)")),
        (root / "references" / "README.md", re.compile(r"\*\*版本\*\*[：:]\s*(\d+\.\d+\.\d+)")),
    ]
    for path, pattern in patterns:
        if not path.is_file():
            report.error("version", path, "版本文件缺失")
            continue
        m = pattern.search(read_text(path))
        if not m:
            report.error("version", path, "找不到版本号")
        elif m.group(1) != version:
            report.error("version", path, "版本 %s 与 SKILL metadata.version %s 不一致" % (m.group(1), version))


def check_budget(root, report):
    for path in iter_md(root):
        data = read_text(path)
        lines = data.count("\n") + (1 if data and not data.endswith("\n") else 0)
        size = len(data.encode("utf-8"))
        if lines > 1000:
            report.error("budget", path, "超过 1000 行（%d）" % lines)
        if size > 100000:
            report.error("budget", path, "超过 100 KB（%d 字节）" % size)


def check_secrets(root, report):
    for path in root.rglob("*"):
        if not path.is_file() or any(part in SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in {".md", ".py", ".yml", ".yaml", ".json", ".txt", ""}:
            continue
        try:
            text = read_text(path)
        except UnicodeDecodeError:
            continue
        for label, pattern in SECRET_RES:
            if pattern.search(text):
                report.error("secret", path, "疑似%s" % label)
        if path.suffix.lower() in {".md", ".py", ".yml", ".yaml"}:
            for label, pattern in ABSOLUTE_PATH_RES:
                if pattern.search(text):
                    report.warn("absolute-path", path, "疑似%s；skill 应使用相对路径" % label)


def check_scripts(root, report):
    scripts = root / "scripts"
    if not scripts.is_dir():
        return
    for path in sorted(scripts.rglob("*.py")):
        try:
            tree = ast.parse(read_text(path), filename=str(path))
        except SyntaxError as exc:
            report.error("script", path, "语法错误：%s" % exc)
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in FORBIDDEN_IMPORTS:
                        report.error("script", path, "禁止的网络／执行模块：%s" % alias.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[0] in FORBIDDEN_IMPORTS:
                    report.error("script", path, "禁止的网络／执行模块：%s" % node.module)
            elif isinstance(node, ast.Call):
                name = ""
                if isinstance(node.func, ast.Name):
                    name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    parts = []
                    cur = node.func
                    while isinstance(cur, ast.Attribute):
                        parts.append(cur.attr)
                        cur = cur.value
                    if isinstance(cur, ast.Name):
                        parts.append(cur.id)
                    name = ".".join(reversed(parts))
                if name in FORBIDDEN_CALLS:
                    report.error("script", path, "禁止的调用：%s" % name)
                if name == "open" and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
                    mode = node.args[1].value
                    if isinstance(mode, str) and WRITE_MODE_RE.search(mode):
                        report.error("script", path, "脚本只读；发现写入模式 open(..., %r)" % mode)


def check_hygiene(root, report):
    forbidden = {".work", ".mimosa", "node_modules", "__pycache__", ".DS_Store"}
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if any(part in forbidden for part in rel.parts):
            report.error("hygiene", path, "不应随 skill 分发的运行态／缓存路径")
        if path.suffix == ".pyc":
            report.error("hygiene", path, "不应分发 .pyc")


def audit_md(root, report):
    for path in iter_md(root):
        text = read_text(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            for label, pattern in DANGEROUS_MD_RES:
                if pattern.search(line):
                    report.warn("audit", path, "第 %d 行含%s：%s" % (lineno, label, line.strip()[:120]))


def main(argv=None):
    parser = argparse.ArgumentParser(description="只读校验 translation-methodology skill")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--audit", action="store_true", help="列出文档中的危险命令示例")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    report = Report()
    if not root.is_dir():
        report.error("root", root, "目录不存在")
    else:
        fm = check_frontmatter(root, report)
        linked = check_links(root, report)
        check_orphans(root, report, linked)
        check_versions(root, report, fm)
        check_budget(root, report)
        check_secrets(root, report)
        check_scripts(root, report)
        check_hygiene(root, report)
        if args.audit:
            audit_md(root, report)
    result = {
        "root": str(root),
        "ok": report.ok,
        "errors": report.errors,
        "warnings": report.warnings,
        "counts": {"errors": len(report.errors), "warnings": len(report.warnings)},
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print("skill 校验：%s" % root)
        for item in report.errors:
            print("[FAIL] %s %s：%s" % (item["kind"], item["path"], item["detail"]))
        for item in report.warnings:
            print("[WARN] %s %s：%s" % (item["kind"], item["path"], item["detail"]))
        print("结果：%s（错误 %d，警告 %d）" % ("通过" if report.ok else "失败", len(report.errors), len(report.warnings)))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())

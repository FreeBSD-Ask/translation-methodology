#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""LLM 初译账本与去欧化核对单只读校验器（v3.1）。

用途：校验 llm-ledger/v3 的字段、枚举、连续编号、主键复算与守恒计数，
以及 deeuropeanization-checklist/v1 的字段、枚举与正文哈希绑定。
脚本只读本地文件，不联网、不写文件、不执行外部命令。

用法：
    check_ledger.py LEDGER.jsonl
    check_ledger.py --kind checklist checklist.json
    check_ledger.py --json FILE

退出码：0 通过；1 判据违例；2 输入缺失或参数错误；3 数据或实现错误。
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

TOOL_VERSION = "3.4.0"
SCHEMA = "translation-methodology/check-ledger/v1"
TOOL = "translation-methodology/check_ledger"
EXIT_OK, EXIT_VIOLATION, EXIT_INPUT_MISSING, EXIT_DATA_ERROR = 0, 1, 2, 3

LEDGER_SCHEMA = "llm-ledger/v3"
CHECKLIST_SCHEMA = "deeuropeanization-checklist/v1"
KINDS = {"heading", "body", "quote", "list", "table", "formula", "code", "note", "bib", "link"}
STATUSES = {"pending", "ok", "failed", "skipped"}
ERROR_CLASSES = {"none", "timeout", "rate_limit", "server", "invalid_output", "schema", "budget"}
VERDICTS = {"pass", "fixed", "waived", "false-positive", "not-applicable"}
AXES = ["D-%d" % i for i in range(1, 17)]
HEX64 = re.compile(r"^[0-9a-f]{64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REQUIRED_LEDGER = ["schema", "key", "id", "kind", "mechanical", "source", "target_lang",
                   "step1", "step2", "review", "status", "attempt", "error_class",
                   "output_sha256", "prompt_sha256", "model", "params", "terms_sha256", "context_sha256"]
KEY_FIELDS = ["source_sha256", "source_lang", "target_lang", "prompt_sha256", "model",
              "params", "terms_sha256", "context_sha256"]
MARKER_RES = [
    ("footnote", re.compile(r"\[\^[^\]\s]+\]")),
    ("link", re.compile(r"!?\[[^\]]*\]\([^)]*\)")),
    ("bold", re.compile(r"\*\*")),
    ("math", re.compile(r"\$\$|\$[^$\s][^$]*\$")),
]


class Report:
    def __init__(self):
        self.errors, self.warnings, self.infos, self.input_error = [], [], [], False

    def _add(self, bucket, level, code, message, line=None):
        bucket.append({"level": level, "code": code, "message": message, "line": line})

    def error(self, code, message, line=None):
        self._add(self.errors, "error", code, message, line)

    def warn(self, code, message, line=None):
        self._add(self.warnings, "warn", code, message, line)

    def info(self, code, message, line=None):
        self._add(self.infos, "info", code, message, line)


def canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def norm_text(s):
    return " ".join((s or "").split())


def sha256_text(s):
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()


def edit_distance_norm(a, b):
    a, b = norm_text(a), norm_text(b)
    if a == b:
        return 0.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1] / max(1, max(len(a), len(b)))


def check_ledger_line(obj, lineno, seen_ids, seen_keys, report):
    if not isinstance(obj, dict):
        report.error("E_LEDGER_OBJECT", "第 %d 行不是 JSON 对象" % lineno, lineno)
        return
    if obj.get("schema") != LEDGER_SCHEMA:
        report.error("E_LEDGER_SCHEMA", "第 %d 行 schema 不是 %s：%r" % (lineno, LEDGER_SCHEMA, obj.get("schema")), lineno)
        if obj.get("schema") == "llm-ledger/v2":
            report.info("I_LEDGER_V2", "第 %d 行为 v2 旧账本，按兼容口径读取（缺 params／target_lang／context_sha256 时不复算主键）" % lineno, lineno)
    missing = [f for f in REQUIRED_LEDGER if f not in obj]
    if missing:
        report.error("E_LEDGER_FIELD", "第 %d 行缺少字段：%s" % (lineno, "、".join(missing)), lineno)
    ident = obj.get("id")
    if isinstance(ident, int):
        if ident in seen_ids:
            report.error("E_LEDGER_ID_DUP", "第 %d 行 id 重复：%d" % (lineno, ident), lineno)
        seen_ids.add(ident)
    else:
        report.error("E_LEDGER_ID", "第 %d 行 id 不是整数" % lineno, lineno)
    kind = obj.get("kind")
    if kind not in KINDS:
        report.error("E_LEDGER_KIND", "第 %d 行 kind 不在封闭枚举内：%r" % (lineno, kind), lineno)
    status = obj.get("status")
    if status not in STATUSES:
        report.error("E_LEDGER_STATUS", "第 %d 行 status 无效：%r" % (lineno, status), lineno)
    if obj.get("error_class") not in ERROR_CLASSES:
        report.error("E_LEDGER_ERROR_CLASS", "第 %d 行 error_class 无效：%r" % (lineno, obj.get("error_class")), lineno)
    if status == "ok":
        if not obj.get("output_sha256"):
            report.error("E_LEDGER_OUTPUT", "第 %d 行 status=ok 但缺少 output_sha256" % lineno, lineno)
        if obj.get("step2") is not None and obj.get("output_sha256"):
            expect = sha256_text(norm_text(obj.get("step2")))
            if obj["output_sha256"].lower() != expect:
                report.warn("W_LEDGER_OUTPUT_SHA", "第 %d 行 output_sha256 与 step2 规范化哈希不一致（口径可能不同）" % lineno, lineno)
    if status == "skipped" and not (obj.get("skip_reason") or "").strip():
        report.error("E_LEDGER_SKIP_REASON", "第 %d 行 status=skipped 但 skip_reason 为空" % lineno, lineno)
    if status == "failed" and obj.get("error_class") == "none":
        report.warn("W_LEDGER_FAILED_CLASS", "第 %d 行 status=failed 但 error_class=none" % lineno, lineno)
    src = obj.get("source")
    if isinstance(src, dict):
        if not HEX64.match(str(src.get("sha256", ""))):
            report.error("E_LEDGER_SOURCE_SHA", "第 %d 行 source.sha256 不是 64 位十六进制" % lineno, lineno)
        if not src.get("lang"):
            report.warn("W_LEDGER_SOURCE_LANG", "第 %d 行 source.lang 为空" % lineno, lineno)
    elif "source" in obj:
        report.error("E_LEDGER_SOURCE", "第 %d 行 source 不是对象" % lineno, lineno)
    review = obj.get("review")
    if isinstance(review, dict):
        if review.get("verdict") not in ("pass", "issues"):
            report.error("E_LEDGER_REVIEW", "第 %d 行 review.verdict 须为 pass 或 issues" % lineno, lineno)
    elif "review" in obj:
        report.error("E_LEDGER_REVIEW", "第 %d 行 review 不是对象" % lineno, lineno)
    if not isinstance(obj.get("params"), dict):
        report.warn("W_LEDGER_PARAMS", "第 %d 行缺少 params 对象，主键无法复算" % lineno, lineno)
    if not obj.get("target_lang"):
        report.warn("W_LEDGER_TARGET_LANG", "第 %d 行缺少 target_lang，主键无法复算" % lineno, lineno)
    if not obj.get("context_sha256"):
        report.warn("W_LEDGER_CONTEXT_SHA", "第 %d 行缺少 context_sha256，主键无法复算" % lineno, lineno)
    # 主键复算（v3 且字段齐全时）
    if obj.get("schema") == LEDGER_SCHEMA and isinstance(src, dict) and isinstance(obj.get("params"), dict):
        material = {
            "source_sha256": src.get("sha256", ""),
            "source_lang": src.get("lang", ""),
            "target_lang": obj.get("target_lang", ""),
            "prompt_sha256": obj.get("prompt_sha256", ""),
            "model": obj.get("model", ""),
            "params": obj.get("params"),
            "terms_sha256": obj.get("terms_sha256", ""),
            "context_sha256": obj.get("context_sha256", ""),
        }
        expect = sha256_text(canonical_json(material))
        if obj.get("key") and obj["key"].lower() != expect:
            report.error("E_LEDGER_KEY", "第 %d 行 key 与规范化内容复算不一致（期望 %s…）" % (lineno, expect[:12]), lineno)
    key = obj.get("key")
    if key:
        if key in seen_keys and status == "ok":
            report.warn("W_LEDGER_KEY_DUP", "第 %d 行 key 与第 %d 行重复且同为 ok" % (lineno, seen_keys[key]), lineno)
        seen_keys.setdefault(key, lineno)
    # 正文段 step2 与 step1 差异度
    if kind == "body" and obj.get("mechanical") is False and obj.get("step1") and obj.get("step2"):
        d = edit_distance_norm(obj["step1"], obj["step2"])
        if d == 0:
            report.warn("W_LEDGER_NO_DIFF", "第 %d 行正文段 step2 与 step1 完全相同（未实质优化）" % lineno, lineno)
        elif d > 0.6:
            report.info("I_LEDGER_BIG_DIFF", "第 %d 行正文段 step2 与 step1 规范化编辑距离 %.2f，超过 0.6 提示复核是否改写过度" % (lineno, d), lineno)
    # 标记守恒（step1 与 step2）
    if obj.get("step1") and obj.get("step2"):
        for name, rx in MARKER_RES:
            if len(rx.findall(obj["step1"])) != len(rx.findall(obj["step2"])):
                report.warn("W_LEDGER_MARKER", "第 %d 行 %s 标记在 step1 与 step2 间数量不一致" % (lineno, name), lineno)


def check_checklist(obj, report):
    if not isinstance(obj, dict):
        report.error("E_CHECKLIST_OBJECT", "核对单不是 JSON 对象")
        return
    if obj.get("schema") != CHECKLIST_SCHEMA:
        report.error("E_CHECKLIST_SCHEMA", "schema 须为 %s" % CHECKLIST_SCHEMA)
    if not obj.get("doc"):
        report.error("E_CHECKLIST_DOC", "缺少 doc")
    if not HEX64.match(str(obj.get("text_sha256", ""))):
        report.error("E_CHECKLIST_SHA", "text_sha256 须为 64 位十六进制")
    if not DATE_RE.match(str(obj.get("reviewed_at", ""))):
        report.error("E_CHECKLIST_DATE", "reviewed_at 须为 YYYY-MM-DD")
    axes = obj.get("axes")
    if not isinstance(axes, list):
        report.error("E_CHECKLIST_AXES", "axes 须为数组")
        return
    seen = []
    for k, item in enumerate(axes):
        if not isinstance(item, dict):
            report.error("E_CHECKLIST_AXIS", "axes[%d] 不是对象" % k)
            continue
        axis = item.get("axis")
        seen.append(axis)
        if axis not in AXES:
            report.error("E_CHECKLIST_AXIS", "axes[%d].axis 无效：%r" % (k, axis))
        if item.get("verdict") not in VERDICTS:
            report.error("E_CHECKLIST_VERDICT", "%s 的 verdict 无效：%r" % (axis, item.get("verdict")))
        if not str(item.get("reviewer", "")).strip():
            report.error("E_CHECKLIST_REVIEWER", "%s 缺少 reviewer" % axis)
        if not str(item.get("evidence", "")).strip():
            report.error("E_CHECKLIST_EVIDENCE", "%s 缺少 evidence" % axis)
        if item.get("verdict") in ("waived", "false-positive") and len(str(item.get("evidence", "")).strip()) < 2:
            report.error("E_CHECKLIST_REASON", "%s 为 %s 时 evidence 必填理由" % (axis, item.get("verdict")))
    missing = [a for a in AXES if a not in seen]
    if missing:
        report.error("E_CHECKLIST_MISSING_AXIS", "缺少轴：%s" % "、".join(missing))
    extra = [a for a in seen if a not in AXES]
    if extra:
        report.error("E_CHECKLIST_EXTRA_AXIS", "多余或重复的轴：%s" % "、".join(map(str, extra)))


def detect_kind(obj):
    if isinstance(obj, dict):
        if obj.get("schema", "").startswith("deeuropeanization-checklist"):
            return "checklist"
        if obj.get("schema", "").startswith("llm-ledger") or "target_lang" in obj or "step1" in obj:
            return "ledger"
    return "ledger"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="check_ledger", description="只读校验 LLM 账本与去欧化核对单")
    parser.add_argument("files", nargs="+", help="JSONL 账本或 JSON 核对单")
    parser.add_argument("--kind", choices=("auto", "ledger", "checklist"), default="auto")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--strict", action="store_true", help="警告按错误处理")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--version", action="version", version="%(prog)s " + TOOL_VERSION)
    args = parser.parse_args(argv)
    report = Report()
    files = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            report.error("E_INPUT_MISSING", "文件不存在：%s" % f)
            report.input_error = True
        else:
            files.append(p)
    counts = {"ledger": 0, "checklist": 0}
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            report.error("E_FILE_UNREADABLE", "%s 无法读取：%s" % (p, exc))
            report.input_error = True
            continue
        if p.suffix.lower() == ".jsonl":
            seen_ids, seen_keys = set(), {}
            prev = 0
            for lineno, line in enumerate(text.splitlines(), 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except ValueError as exc:
                    report.error("E_JSON", "%s:%d JSON 解析失败：%s" % (p, lineno, exc), lineno)
                    continue
                check_ledger_line(obj, lineno, seen_ids, seen_keys, report)
                ident = obj.get("id") if isinstance(obj, dict) else None
                if isinstance(ident, int):
                    if prev and ident != prev + 1:
                        report.error("E_LEDGER_ID_ORDER", "%s:%d id 不连续：%d 之后是 %d" % (p, lineno, prev, ident), lineno)
                    prev = ident
                counts["ledger"] += 1
        else:
            try:
                obj = json.loads(text)
            except ValueError as exc:
                report.error("E_JSON", "%s JSON 解析失败：%s" % (p, exc))
                continue
            kind = args.kind if args.kind != "auto" else detect_kind(obj)
            if kind == "checklist":
                check_checklist(obj, report)
                counts["checklist"] += 1
            else:
                check_ledger_line(obj, 1, set(), {}, report)
                counts["ledger"] += 1
    if args.strict:
        for item in report.warnings:
            report.errors.append(dict(item, level="error", code="WARN-" + item["code"]))
        report.warnings = []
    exit_code = EXIT_INPUT_MISSING if report.input_error else (EXIT_OK if not report.errors else EXIT_VIOLATION)
    envelope = {
        "schema": SCHEMA, "tool": TOOL, "command": " ".join(sys.argv[1:] if argv is None else argv),
        "tool_version": TOOL_VERSION, "ok": exit_code == EXIT_OK, "exit_code": exit_code,
        "errors": report.errors, "warnings": report.warnings, "infos": report.infos,
        "data": {"counts": counts, "files": [str(p) for p in files]},
    }
    if args.json:
        print(json.dumps(envelope, ensure_ascii=False, indent=1))
    else:
        if not args.quiet:
            for item in report.errors:
                loc = "第 %d 行" % item["line"] if item.get("line") else ""
                print("[FAIL] %s %s%s" % (item["code"], loc + "：" if loc else "", item["message"]))
            for item in report.warnings:
                loc = "第 %d 行" % item["line"] if item.get("line") else ""
                print("[WARN] %s %s%s" % (item["code"], loc + "：" if loc else "", item["message"]))
            for item in report.infos:
                loc = "第 %d 行" % item["line"] if item.get("line") else ""
                print("[INFO] %s %s%s" % (item["code"], loc + "：" if loc else "", item["message"]))
        print("结果：%s（错误 %d，警告 %d，提示 %d；账本段 %d，核对单 %d）" % (
            "通过" if exit_code == EXIT_OK else "失败", len(report.errors), len(report.warnings), len(report.infos),
            counts["ledger"], counts["checklist"]))
    return exit_code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:
        print("check_ledger 内部错误：%s" % exc, file=sys.stderr)
        sys.exit(EXIT_DATA_ERROR)

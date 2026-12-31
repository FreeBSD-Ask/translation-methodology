#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_ledger.py 回归测试（标准库 unittest）。"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_ledger  # noqa: E402


def make_row(**over):
    row = {
        "schema": "llm-ledger/v3",
        "id": 1,
        "kind": "body",
        "mechanical": False,
        "source": {"path": "en/a.md", "lines": "1-2", "sha256": "a" * 64, "lang": "en"},
        "target_lang": "zh-Hans",
        "step1": "这是初译文本。",
        "step2": "这是经过优化的译文。",
        "review": {"verdict": "pass", "issues": [], "reviewer": "r", "evidence": "e"},
        "status": "ok",
        "attempt": 1,
        "error_class": "none",
        "skip_reason": "",
        "output_sha256": check_ledger.sha256_text(check_ledger.norm_text("这是经过优化的译文。")),
        "prompt_sha256": "b" * 64,
        "model": "m-1",
        "params": {"temperature": 0, "top_p": 1, "max_tokens": 4096},
        "terms_sha256": "c" * 64,
        "context_sha256": "d" * 64,
    }
    row.update(over)
    material = {
        "source_sha256": row["source"]["sha256"], "source_lang": row["source"]["lang"],
        "target_lang": row["target_lang"], "prompt_sha256": row["prompt_sha256"],
        "model": row["model"], "params": row["params"], "terms_sha256": row["terms_sha256"],
        "context_sha256": row["context_sha256"],
    }
    row["key"] = check_ledger.sha256_text(check_ledger.canonical_json(material))
    return row


def checklist(verdict="pass", evidence="回源第 3 行"):
    return {
        "schema": "deeuropeanization-checklist/v1",
        "doc": "output/a.md",
        "source_lang": "en",
        "target_lang": "zh-Hans",
        "text_sha256": "e" * 64,
        "reviewed_at": "2027-01-01",
        "axes": [{"axis": "D-%d" % i, "verdict": verdict, "reviewer": "r", "evidence": evidence} for i in range(1, 17)],
    }


class CheckLedgerTest(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = check_ledger.main(list(args))
        return code, buf.getvalue()

    def test_valid_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "l.jsonl"
            p.write_bytes((json.dumps(make_row(), ensure_ascii=False) + "\n").encode("utf-8"))
            code, out = self.run_cli("--json", str(p))
            self.assertEqual(code, 0, out)

    def test_key_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            row = make_row()
            row["key"] = "0" * 64
            p = Path(d) / "l.jsonl"
            p.write_bytes((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_LEDGER_KEY", out)

    def test_missing_params_warns_and_kind_closed(self):
        with tempfile.TemporaryDirectory() as d:
            row = make_row(kind="other")
            p = Path(d) / "l.jsonl"
            p.write_bytes((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_LEDGER_KIND", out)

    def test_skipped_requires_reason_and_body_diff(self):
        with tempfile.TemporaryDirectory() as d:
            row = make_row(status="skipped", skip_reason="", step2=make_row()["step1"])
            p = Path(d) / "l.jsonl"
            p.write_bytes((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1, out)
            self.assertIn("E_LEDGER_SKIP_REASON", out)
            self.assertIn("W_LEDGER_NO_DIFF", out)

    def test_id_order(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [make_row(id=1), make_row(id=3)]
            p = Path(d) / "l.jsonl"
            p.write_bytes(("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)).encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_LEDGER_ID_ORDER", out)

    def test_valid_checklist(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "c.json"
            p.write_bytes(json.dumps(checklist(), ensure_ascii=False).encode("utf-8"))
            code, out = self.run_cli("--kind", "checklist", "--json", str(p))
            self.assertEqual(code, 0, out)

    def test_checklist_missing_axis_and_bad_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            obj = checklist(verdict="ok")
            obj["axes"] = obj["axes"][:15]
            p = Path(d) / "c.json"
            p.write_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_CHECKLIST_VERDICT", out)
            self.assertIn("E_CHECKLIST_MISSING_AXIS", out)

    def test_waived_requires_reason(self):
        with tempfile.TemporaryDirectory() as d:
            obj = checklist()
            obj["axes"][0]["verdict"] = "waived"
            obj["axes"][0]["evidence"] = "x"
            p = Path(d) / "c.json"
            p.write_bytes(json.dumps(obj, ensure_ascii=False).encode("utf-8"))
            code, out = self.run_cli(str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_CHECKLIST_REASON", out)

    def test_missing_file_returns_2(self):
        code, _ = self.run_cli("no-such-file.jsonl")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()

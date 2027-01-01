#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_output.py 回归测试（标准库 unittest）。"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_output  # noqa: E402


def w(path, text):
    path.write_bytes(text.encode("utf-8"))
    return path


class CheckOutputTest(unittest.TestCase):
    def run_cli(self, *args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                code = check_output.main(list(args))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 2
        return code, buf.getvalue()

    def test_valid_fixture(self):
        code, out = self.run_cli("--strict", "--no-lexicon", str(ROOT / "tests" / "fixtures" / "valid-output.md"))
        self.assertEqual(code, 0, out)

    def test_bom_crlf_final_newline(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.md"
            p.write_bytes(b"\xef\xbb\xbf# T\r\n\r\ntext")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_BOM", out)
            self.assertIn("E_CRLF", out)
            self.assertIn("E_FINAL_NEWLINE", out)

    def test_right_angle_and_straight_quotes(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n「直角」和 \"直引号\"。\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_RIGHT_ANGLE_QUOTE", out)
            self.assertIn("E_STRAIGHT_QUOTE", out)

    def test_table_column_mismatch(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n| a | b |\n| --- | --- |\n| 1 | 2 | 3 |\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_TABLE_COLS", out)

    def test_orphan_table_row_and_empty_table(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n| a | b |\n| --- | --- |\n\n正文。\n\n| c | d |\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 0, out)
            self.assertIn("W_TABLE_EMPTY", out)
            self.assertIn("W_ORPHAN_TABLE_ROW", out)

    def test_footnote_missing_and_duplicate_and_unused(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n正文[^a]与[^b]。\n\n[^a]: 定义一\n[^a]: 定义二\n\n[^c]: 未引用。\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_FOOTNOTE_MISSING_DEF", out)
            self.assertIn("E_FOOTNOTE_DUP_DEF", out)
            self.assertIn("E_FOOTNOTE_UNUSED_DEF", out)

    def test_unclosed_fence_and_missing_lang(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n```\ncode\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_FENCE_UNCLOSED", out)
            self.assertIn("W_FENCE_LANG", out)

    def test_heading_skip_and_duplicate(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n### 跳级\n\n## 重复\n\n## 重复\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_HEADING_SKIP", out)
            self.assertIn("W_DUPLICATE_HEADING", out)

    def test_broken_link_and_anchor(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n[坏](missing.md) [锚](#不存在)\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_LINK_BROKEN", out)
            self.assertIn("W_LINK_ANCHOR", out)

    def test_link_escape_rejected_without_probe(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n[上](../../../secret.md) [绝对](C:/Windows/win.ini) [UNC](//host/share/x)\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_LINK_ESCAPE", out)
            self.assertNotIn("E_LINK_BROKEN", out)

    def test_frontmatter_not_flagged(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "---\nname: \"x\"\n---\n\n# T\n\n正文。\n")
            code, out = self.run_cli("--strict", "--no-lexicon", str(p))
            self.assertEqual(code, 0, out)

    def test_invisible_char(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n正文\u200b。\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1)
            self.assertIn("E_INVISIBLE_CHAR", out)

    def test_ellipsis_and_range_and_halfwidth(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n等等...然后 25~30 个,中文。\n")
            code, out = self.run_cli("--no-lexicon", str(p))
            self.assertEqual(code, 1, out)
            self.assertIn("E_ELLIPSIS_FORM", out)
            self.assertIn("W_RANGE_TILDE", out)
            self.assertIn("W_HALFWIDTH_PUNCT", out)

    def test_strict_promotes_warning(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n行尾空格 \n")
            code, out = self.run_cli("--no-lexicon", "--strict", str(p))
            self.assertEqual(code, 1)
            self.assertIn("WARN-W_TRAILING_SPACE", out)

    def test_info_never_fails_even_strict(self):
        long_sentence = "春天来了，山上的雪慢慢融化，河水涨起来，田里的麦苗绿了，村里的人们开始忙碌，孩子们在树下读书，老人坐在门口晒太阳，远处的钟声响起，集市上渐渐热闹，大家都在为新的一年做准备。" * 1
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n" + long_sentence + "\n")
            code, out = self.run_cli("--no-lexicon", "--strict", "--json", str(p))
            self.assertEqual(code, 0, out)
            self.assertIn("I_LONG_SENTENCE", out)

    def test_bilingual_number_and_year(self):
        with tempfile.TemporaryDirectory() as d:
            src = w(Path(d) / "en.md", "# T\n\nIn 1990 there were 25 million people.\n")
            tgt = w(Path(d) / "zh.md", "# T\n\n1991 年有 25 万人。\n")
            code, out = self.run_cli("--no-lexicon", "--source", str(src), "--json", str(tgt))
            self.assertEqual(code, 0, out)
            data = json.loads(out)
            msgs = [x["code"] for x in data["infos"] + data["warnings"]]
            self.assertIn("W_YEAR_MISMATCH", msgs)
            self.assertIn("I_NUMBER_MISSING", msgs)

    def test_terms_deprecated(self):
        with tempfile.TemporaryDirectory() as d:
            tgt = w(Path(d) / "a.md", "# T\n\n这一案例很重要。\n")
            src = w(Path(d) / "en.md", "# T\n\nThis particular case matters.\n")
            terms = w(Path(d) / "terms.tsv", "source\tpreferred\tdeprecated\nparticular\t殊例\t个例\n")
            code, out = self.run_cli("--no-lexicon", "--terms", str(terms), "--source", str(src), str(tgt))
            self.assertEqual(code, 0, out)
            self.assertIn("I_TERM_MISSING", out)
            tgt2 = w(Path(d) / "b.md", "# T\n\n这个个例很重要。\n")
            code, out = self.run_cli("--no-lexicon", "--terms", str(terms), str(tgt2))
            self.assertEqual(code, 1, out)
            self.assertIn("E_DEPRECATED_TERM", out)

    def test_dir_missing_returns_2(self):
        code, _ = self.run_cli("--no-lexicon", "--dir", "no-such-dir-xyz")
        self.assertEqual(code, 2)

    def test_no_input_returns_2(self):
        code, _ = self.run_cli("--no-lexicon")
        self.assertEqual(code, 2)


    def test_yige_metric_and_rule_field(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n这是一个例子。\n\n「直角」。\n")
            code, out = self.run_cli("--no-lexicon", "--json", str(p))
            self.assertEqual(code, 1)
            data = json.loads(out)
            self.assertGreaterEqual(data["data"]["files"][0]["metrics"]["yige"], 1)
            self.assertIn("punct.quote.curly", [x.get("rule") for x in data["errors"]])

    def test_dash_density_hard_error_over_limit(self):
        with tempfile.TemporaryDirectory() as d:
            para = "天地玄黄宇宙洪荒——日月盈昃辰宿列张。" * 35
            p = w(Path(d) / "a.md", "# T\n\n" + para + "\n")
            code, out = self.run_cli("--no-lexicon", "--json", str(p))
            self.assertEqual(code, 1, out)
            data = json.loads(out)
            hits = [x for x in data["errors"] if x["code"] == "E_DASH_DENSITY"]
            self.assertTrue(hits, data["errors"])
            self.assertEqual(hits[0].get("rule"), "punct.dash.density")

    def test_yige_density_hard_error_over_limit(self):
        with tempfile.TemporaryDirectory() as d:
            para = "这是一个例子。" * 90
            p = w(Path(d) / "a.md", "# T\n\n" + para + "\n")
            code, out = self.run_cli("--no-lexicon", "--json", str(p))
            self.assertEqual(code, 1, out)
            data = json.loads(out)
            hits = [x for x in data["errors"] if x["code"] == "E_YIGE_DENSITY"]
            self.assertTrue(hits, data["errors"])
            self.assertEqual(hits[0].get("rule"), "style.yige")

    def test_density_gate_ignores_short_text_below_min_units(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n天地玄黄——宇宙洪荒，这是一个例子。\n")
            code, out = self.run_cli("--no-lexicon", "--json", str(p))
            self.assertEqual(code, 0, out)
            data = json.loads(out)
            codes = [x["code"] for x in data["errors"]]
            self.assertNotIn("E_DASH_DENSITY", codes)
            self.assertNotIn("E_YIGE_DENSITY", codes)


    def test_high_baseline_connectors_not_flagged_by_ai_flavor(self):
        with tempfile.TemporaryDirectory() as d:
            text = "# T\n\n首先说明前提。其次给出定义。最后总结结论。此外补充一点。另一方面看反面。总之保持克制。\n"
            p = w(Path(d) / "a.md", text)
            code, out = self.run_cli("--strict", "--json", str(p))
            self.assertEqual(code, 0, out)
            self.assertNotIn("I_AI_FLAVOR", out)

    def test_remaining_ai_flavor_lexicon_still_info_under_strict(self):
        with tempfile.TemporaryDirectory() as d:
            p = w(Path(d) / "a.md", "# T\n\n值得注意的是，前提本身仍需论证。\n")
            code, out = self.run_cli("--strict", "--json", str(p))
            self.assertEqual(code, 0, out)
            self.assertIn("I_AI_FLAVOR", out)
            self.assertIn("style.ai-flavor.lexicon", out)


if __name__ == "__main__":
    unittest.main()

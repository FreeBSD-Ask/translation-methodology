# 校验脚本参考

本目录三个只读脚本：`validate_skill.py`（技能本体）、`check_output.py`（交付物）、`check_ledger.py`（LLM 账本与去欧化核对单）。三者均只用 Python 标准库，只读本地文件，不联网、不写文件、不执行源文；需 Python 3.11+。

## 退出码与输出

| 退出码 | 含义 |
| ------ | ---- |
| 0 | 通过 |
| 1 | 判据违例 |
| 2 | 输入缺失或参数错误 |
| 3 | 数据或实现错误 |

`--json` 输出信封：`{"schema","tool","command","tool_version","ok","exit_code","errors":[],"warnings":[],"infos":[],"data":{}}`。每条诊断为 `{"level","code","rule","kind","message","path","line"}`，`rule` 是规则登记册的规则 ID（未映射时为空串；`check_ledger.py` 无 `kind`/`path`/`rule`）。`error` 总是失败；`warn` 在 `--strict` 下升为错误；`info` 只提示，永不被 `--strict` 升级。

## validate_skill.py

```sh
python -B scripts/validate_skill.py --strict --audit
python -B scripts/validate_skill.py --json
```

校验 frontmatter、命名、链接闭包（根内）、孤儿文件、版本一致性（SKILL、README、CHANGELOG、references/README、CITATION.cff、scripts 的 TOOL_VERSION）、预算、秘密模式、脚本安全边界（导入白名单、写盘／网络调用拦截）、卫生与 Markdown 基本项。

错误码：`E_FRONTMATTER_MISSING/PARSE`、`E_NAME_*`、`E_DESC_*`、`E_COMPAT_LENGTH`、`E_VERSION_*`、`E_UPDATED_DATE`、`E_BUDGET_*`、`E_LINK_BROKEN`、`E_LINK_ESCAPE`、`E_ORPHAN`、`E_SECRET`、`E_SCRIPT_SYNTAX/IMPORT/CALL/WRITE`、`E_HYGIENE_DIR/FILE/PYC`、`E_MD_BOM/CRLF/FINAL_NL/UTF8/EMPTY_HEADING`、`E_RIGHT_ANGLE_QUOTE`、`E_ROOT`、`E_FILE_UNREADABLE`。警告：`W_ABSOLUTE_PATH`、`W_AUDIT_DANGEROUS`（`--audit` 展示的文档反例，不随 `--strict` 升级）、`W_BUDGET_SKILL_CHARS`、`W_LICENSE_MISSING`、`W_LINK_ANCHOR`、`W_MD_DUPLICATE_HEADING`、`W_MD_TRAILING_SPACE`、`W_UNKNOWN_KEY`、`W_VERSION_DATE`。

## check_output.py

```sh
python -B scripts/check_output.py FILE [FILE ...]
python -B scripts/check_output.py --dir output --dir docs --exclude drafts
python -B scripts/check_output.py --strict --json FILE
python -B scripts/check_output.py --source en/paper.md zh/paper.md
python -B scripts/check_output.py --source-dir en --dir zh
python -B scripts/check_output.py --terms terms.tsv --thresholds th.json FILE
python -B scripts/check_output.py --lexicon extra.tsv --baseline corpus.md FILE
```

参数：`--dir`（可重复）、`--exclude`、`--root`（本地链接检查根；默认当前目录，或输入文件的公共祖先）、`--strict`、`--json`、`--format text|json`、`--quiet`、`--target-lang`（默认 `zh`）、`--source`（可重复）、`--terms`（TSV／CSV：source、preferred、deprecated）、`--lexicon`（可重复追加）、`--no-lexicon`、`--thresholds`（指标名到上限的 JSON）、`--baseline`（基线语料 Markdown）。

检查面：编码（BOM、LF、末尾换行、控制字符、不可见与私用区字符）；标题（唯一 H1、层级、空标题）；脚注；表格（列数、分隔行、空表体、孤立管道行）；围栏。

检查面（续）：链接（根内、锚点、引用式定义可达）；引号；标点体例（省略号、连接号、en dash、数值范围、半角标点、标点旁空格、冒号套用）；句子（长句、的链）；无效输出（元话语、未处置标记、重复词、重复段落、振荡 n-gram、疑似未译段、截断句）；密度指标；词表提示；双语对账（数字守恒、年份、URL、占位符、标记计数、段落数、长度比）；术语表（弃用译法、定译缺失）。

错误码（节选）：`E_BOM`、`E_CRLF`、`E_FINAL_NEWLINE`、`E_FINAL_BLANK_LINES`、`E_UTF8`、`E_CONTROL`、`E_INVISIBLE_CHAR`、`E_RIGHT_ANGLE_QUOTE`、`E_FULLWIDTH_QUOTE`、`E_STRAIGHT_QUOTE`、`E_NO_HEADING`、`E_FIRST_H1`、`E_H1_COUNT`、`E_EMPTY_HEADING`、`E_HEADING_SKIP`、`E_FENCE_UNCLOSED`、`E_FENCE_INFO`、`E_FOOTNOTE_DUP_DEF`、`E_FOOTNOTE_MISSING_DEF`、`E_FOOTNOTE_UNUSED_DEF`、`E_TABLE_SEP`、`E_TABLE_COLS`、`E_LINK_EMPTY`、`E_LINK_BROKEN`、`E_LINK_ESCAPE`、`E_HTML_UNSAFE`、`E_ELLIPSIS_FORM`、`E_PLACEHOLDER_MISMATCH`、`E_DEPRECATED_TERM`、`E_LEXICON_MISSING/FORMAT/UNREADABLE`、`E_TERMS_FORMAT/UNREADABLE`、`E_THRESHOLDS_UNREADABLE`、`E_FRONTMATTER_UNCLOSED`、`E_COMMENT_UNCLOSED`、`E_SOURCE_MISSING`、`E_BASELINE_MISSING`、`E_INPUT_MISSING`、`E_INPUT_DIR_MISSING`、`E_NO_INPUT`、`E_ROOT`、`E_DASH_DENSITY`、`E_YIGE_DENSITY`、`E_REGISTRY_UNREADABLE`。

警告码（节选，`--strict` 升级）：`W_FENCE_LANG`、`W_TRAILING_SPACE`、`W_TAB`、`W_BLANK_RUN`、`W_LONG_LINE`、`W_DUPLICATE_HEADING`、`W_LINK_ANCHOR`、`W_REF_UNDEFINED`、`W_QUOTE_PAIR`、`W_STRAIGHT_SINGLE_QUOTE`、`W_BARE_URL`、`W_HTML_TAG`、`W_UNCLOSED_CODE_SPAN`、`W_TABLE_EMPTY`、`W_ORPHAN_TABLE_ROW`、`W_ELLIPSIS_RUN`、`W_ELLIPSIS_WITH_DENG`、`W_EN_DASH`、`W_RANGE_TILDE`、`W_HALFWIDTH_PUNCT`、`W_SPACE_NEAR_PUNCT`、`W_META_DISCOURSE`、`W_UNRESOLVED_MARKER`、`W_DOUBLE_WORD`、`W_DUPLICATE_PARAGRAPH`、`W_REPEATED_NGRAM`、`W_SENTENCE_END`、`W_INVISIBLE_CODE`、`W_YEAR_MISMATCH`、`W_URL_MISMATCH`、`W_MARKER_COUNT_MISMATCH`、`W_SOURCE_UNPAIRED`。

提示码（`info`，永不失败）：`I_LONG_SENTENCE`、`I_COLON_NEST`、`I_CJK_LATIN_SPACE`、`I_SINGLE_EM_DASH`、`I_RANGE_EN_DASH`、`I_RANGE_HYPHEN`、`I_UNTRANSLATED_PARAGRAPH`、`I_AI_FLAVOR`、`I_NUMBER_MISSING`、`I_NUMBER_EXTRA`、`I_LENGTH_RATIO`、`I_PARAGRAPH_COUNT`、`I_TERM_MISSING`、`I_THRESHOLD`、`I_BASELINE_RATIO`、`I_LEXICON_MISSING`。

说明：标点体例依据 GB/T 15834—2011 的可机检条款（见 [标准条款照录](../references/09-appendix/06-standard-clauses.md)）；规则编号与阈值见 [规则登记册](../references/09-appendix/07-rule-registry.md)。

默认阈值来自 `assets/rules/rule-registry.json`：破折号密度 `dash_per_1000` 与量词“一个”密度 `yige_per_1000` 各为 **6.0/千 N 单位独立硬上限**（正文 `units ≥ 500` 才判定，超线报 `E_DASH_DENSITY`／`E_YIGE_DENSITY`，退出码 1；`--thresholds` 可覆盖数值）；其余阈值仍输出 `I_THRESHOLD` 提示。AI 味词表命中只作提示（`I_AI_FLAVOR`），不判错、不自动改写（已退役的 `AI-033`～`AI-038` 不再命中）；独立 AI 味检测规格见 [05-ai-flavor-detection-spec.md](../references/07-tooling/05-ai-flavor-detection-spec.md)。默认检查根：当前目录（若输入均在其内），否则输入文件的公共祖先。

## check_ledger.py

```sh
python -B scripts/check_ledger.py ledger.jsonl
python -B scripts/check_ledger.py --kind checklist checklist.json
python -B scripts/check_ledger.py --json --strict FILE
```

校验 `llm-ledger/v3`（字段、封闭枚举、id 连续、key 复算、output_sha256、skip_reason、source.sha256、review、step1/step2 差异度与标记守恒）与 `deeuropeanization-checklist/v1`（schema、doc、text_sha256、reviewed_at、D-1…D-16 逐轴 verdict／reviewer／evidence）。

规则见 [07-tooling/03-llm-engineering.md](../references/07-tooling/03-llm-engineering.md) 与 [04-standards/07-deeuropeanization-axis.md](../references/04-standards/07-deeuropeanization-axis.md) §6。

错误码：`E_LEDGER_SCHEMA/FIELD/OBJECT/ID/ID_DUP/ID_ORDER/KIND/STATUS/ERROR_CLASS/OUTPUT/REVIEW/SOURCE/SOURCE_SHA/KEY/SKIP_REASON`、`E_CHECKLIST_SCHEMA/OBJECT/DOC/SHA/DATE/AXES/AXIS/VERDICT/REVIEWER/EVIDENCE/REASON/MISSING_AXIS/EXTRA_AXIS`、`E_JSON`、`E_INPUT_MISSING`、`E_FILE_UNREADABLE`。警告：`W_LEDGER_PARAMS`、`W_LEDGER_TARGET_LANG`、`W_LEDGER_CONTEXT_SHA`、`W_LEDGER_OUTPUT_SHA`、`W_LEDGER_KEY_DUP`、`W_LEDGER_NO_DIFF`、`W_LEDGER_MARKER`、`W_LEDGER_FAILED_CLASS`、`W_LEDGER_SOURCE_LANG`。提示：`I_LEDGER_V2`、`I_LEDGER_BIG_DIFF`。

## 自检与测试

```sh
python -B scripts/validate_skill.py --strict --audit
python -B scripts/check_output.py --strict --dir . --exclude .git --exclude .github --exclude .mimosa
python -B scripts/check_output.py --strict tests/fixtures/valid-output.md
python -B scripts/check_ledger.py tests/fixtures/valid-ledger.jsonl
python -B -m unittest discover -s tests -v
```

注意：运行 unittest 时须加 `-B`（或设 `PYTHONDONTWRITEBYTECODE=1`），否则解释器会在技能目录写出 `__pycache__/`，被 `validate_skill.py` 判为卫生错误。

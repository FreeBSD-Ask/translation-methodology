## 变更说明

<!-- 说明改了什么、为什么改、影响哪些文件。 -->

## 校验

- [ ] `python -B scripts/validate_skill.py --strict --audit`
- [ ] `python -B scripts/check_output.py --strict tests/fixtures/valid-output.md`
- [ ] `python -B scripts/check_output.py --strict --dir . --exclude .git --exclude .github`（技能自身文档自检）
- [ ] `python -B -m unittest discover -s tests -v`
- [ ] 官方校验：`cd .. && uvx --from skills-ref==0.1.1 agentskills validate translation-methodology`
- [ ] 版本号六处已同步：`SKILL.md`、`README.md`、`references/README.md`、`CHANGELOG.md`、`CITATION.cff`、`scripts/*.py` 的 `TOOL_VERSION`（如适用）

<!-- Python 命令加 -B 或设 PYTHONDONTWRITEBYTECODE=1：测试会写字节码，否则解释器会在技能目录写出 __pycache__/，被自带校验判为卫生错误。 -->

## 检查项

- [ ] 单一事实源：规则只在一处定义，其他文件引用
- [ ] 无秘密、绝对路径、运行态缓存、`.work/` 残留
- [ ] 无新增写盘、网络、执行外部命令的脚本
- [ ] 链接闭包与孤儿检查通过
- [ ] 规则依赖的标准条款已逐字照录并注明出处（如涉及）

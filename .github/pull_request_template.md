## 变更说明

<!-- 说明改了什么、为什么改、影响哪些文件。 -->

## 校验

- [ ] `python scripts/validate_skill.py --strict --audit`
- [ ] `python scripts/check_output.py --strict tests/fixtures/valid-output.md`
- [ ] `python -m unittest discover -s tests -v`
- [ ] 官方校验：`cd .. && uvx --from skills-ref agentskills validate translation-methodology`
- [ ] 版本号与 `CHANGELOG.md` 已同步（如适用）

## 检查项

- [ ] 单一事实源：规则只在一处定义，其他文件引用
- [ ] 无秘密、绝对路径、运行态缓存、`.work/` 残留
- [ ] 无新增写盘、网络、执行外部命令的脚本
- [ ] 链接闭包与孤儿检查通过

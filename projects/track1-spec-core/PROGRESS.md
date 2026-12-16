# PROGRESS

- 状态：进行中。
- 已完成：规则→执行者表和一致性检查；授权模式、基础决策及可逆/不可逆矩阵配置校验；任务、依赖、事件等核心校验及正反例测试。
- 本轮完成：新增 `assess_authorization_with_matrix`，组合 off/observe/auto 基础决策和调用方的可逆性矩阵；原决策未放行则不执行类别判断，执行需对应格 True，observe 仍返回 would-accept/reject。补充规范及 6 项组合测试，未定义任何默认放行格或预授权来源，未改 CONTRACT.md。
- 测试：`python3 -B -m unittest discover -s tests`，98 项全部通过，退出码 0。
- 下一步：处理 AUTOMATION.md P0 acceptance 可检查谓词；先界定可独立实现的解析/验证助手，避免改变 CONTRACT.md 任务卡字段接口。
- 契约疑问：1) prev_hash 哈希算法、序列化和 genesis 值未定义。2) level=1 主目标表示未定义。3) done evidence 与 acceptance 关联结构未定义。4) 授权依据字段未定义。5) acceptance 谓词目标与 CONTRACT.md 的字符串数组类型冲突，谓词对象字段与迁移兼容方式待明确。6) off/auto 的可逆/不可逆矩阵值需由人预配置；不可逆操作是否还需单独预授权未定义。均不擅自扩展 CONTRACT.md。

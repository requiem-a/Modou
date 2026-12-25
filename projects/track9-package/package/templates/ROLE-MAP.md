# Modou 角色→站点/模型映射

本表是项目级路由策略说明；由获授权的 Router/调度器读取。占位值须由项目维护者填写，不代表已配置或已验证可用的 provider API。不得在此记录密钥或凭据。

| Role / domain | Site / provider | Model | Allowed task scope | Fallback | Failure policy |
| --- | --- | --- | --- | --- | --- |
| 主会话 / Router | `<configured-site>` | `<configured-model>` | 只拆解、分派和验收 | `<approved-fallback>` | 同一任务连续失败 2 次后暂停该映射并升级 |
| 一级-<领域> | `<configured-site>` | `<configured-model>` | 领域内拆分与质量把关 | `<approved-fallback>` | 同一任务连续失败 2 次后升级给主会话 |
| 二级-<领域>-<序号> | `<configured-site>` | `<configured-model>` | 任务卡验收范围内的原子执行 | `<approved-fallback>` | 同一任务连续失败 2 次后停止重试并升级 |

## 使用约束

- 只把角色、站点、模型和任务范围映射到项目已配置且获授权的执行端；此模板不创建连接、不探测账户，也不设置凭据。
- fallback 也必须在预先授权范围内；鉴权/额度错误按故障策略停止，不能靠切换站点绕过授权。
- 失败次数按同一任务持久化统计；第二次失败时记录证据和黑板事件、停止自动重试并升级，不能静默重置计数。
- 映射缺失、站点/模型不可用或范围不匹配时停止分派并报告阻塞，不猜测默认值。

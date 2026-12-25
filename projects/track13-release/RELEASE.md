# Modou 发布检查

Release-Version: 0.1.0

此版本只标识本轨发布工具候选产物；项目发布由主会话验收授权。

本地检查入口：

```sh
python3 -B release_check.py
```

入口以脚本所在目录为根，依次检查以下验收谓词，输出 JSON；全部通过退出 0，否则退出 1，便于自动化验证后决定是否交付。

- `VERSION` 为稳定版 MAJOR.MINOR.PATCH；本页 Release-Version 与 CHANGELOG 最新版本标题均须一致。
- `python3 -B -m unittest discover -s tests` 成功且实际运行测试。
- 运行版本 CLI 的 patch 示例，退出码为 0 且输出等于预期下一版本。

版本策略：不兼容变更升 major 并清零低位，兼容新增升 minor 并清零 patch，兼容修复升 patch；当前工具只接受稳定版本。
先用 `python3 -B release_version.py 0.1.0 patch` 计算版本，再同步上述三个文件；检查入口仅验证，不修改版本或发布。

检查可在已有授权的交付阶段调用，JSON 结果作为验收证据；建票、分派、黑板记录及后续路由沿用主流程接口。

离线一键安装入口：

```sh
python3 -B install.py .release-test-artifacts/installed
python3 -B .release-test-artifacts/installed/release_check.py
```

安装器先运行完整发布门，通过后复制 9 个本轨工具、文档和测试文件，输出 JSON 安装清单；任一检查或安装操作失败均退出 1。
安装前预检全部目标文件，内容冲突时拒绝写入；相同内容可重复安装，不删文件。
安装测试仅在本轨 `.release-test-artifacts/` 内保留隔离产物，供复核且不纳入版本控制。

交付范围：本轨发布工具及其可复制测试，不含其他轨的 Modou 主程序；本次验收不代表项目发布授权。
主会话集成时需对主项目产物另做验收；本轨不修改其他轨接口，也不负责实际发布。
安装复制过程遇 I/O 故障可能留下部分文件，返回失败后可重新运行；不提供事务回滚。

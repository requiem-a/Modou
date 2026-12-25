# 黑板锁边界

`append_event` 在读取历史、校验、取链头与追加期间持有同一把锁；
`read_events` 在读取完整快照期间持锁。`query_events` 复用读取路径。
调用方使用公开接口，不直接写 JSONL；锁是协作锁，无法阻止绕过接口的写入。

- 线程：按解析后的绝对路径共享 RLock。
- POSIX：同目录持久 `.lock` 文件上的 `flock(LOCK_EX)`。
- Windows：同目录 `.lock` 文件第 0 字节的 `msvcrt.locking`；
  空文件先写入一个零字节，已有内容保持不变。
- 锁取得后，即使校验或临界区抛错也在 finally 中解锁；
  锁取得失败直接传播 OSError，不进入读写临界区，不尝试解锁未取得的锁。

不要在其他 worker 仍运行时删除或替换锁文件；这会产生不同锁对象。
硬链接别名、外部进程替换文件、网络文件系统锁语义不在当前保证内。
锁文件需要目录写权限；已有日志读取也可能创建缺失的锁文件，
缺失日志读取则返回空列表且不创建锁文件。

POSIX 分支已通过本地多线程和 spawn 多进程真实追加测试；
Windows 分支在本环境用标准库 mock 验证字节位置、初始化、释放和失败路径，
尚未在 Windows 主机实测。Windows 的 LK_LOCK 按系统有限重试行为运行，
持续占锁会抛 OSError；POSIX 默认阻塞等待。

`read_events`、`query_events`、`append_event` 支持可选
`lock_timeout`（秒）：默认 None 保留上述行为；有限非负值将线程锁及文件锁
共用一个 monotonic 等待预算。0 表示立即尝试，锁竞争时抛 TimeoutError；
其他 I/O 错误仍直接传播。超时不进入读写临界区，不写日志。
该预算只限制锁竞争等待，不限制路径解析、文件打开或实际读写耗时。
Windows 有限预算使用 LK_NBLCK 重试，本环境仍仅 mock 验证。

相关测试：`tests/test_blackboard.py`、`tests/test_blackboard_locks.py`。
这些测试不更改共享契约，CLI 层应将锁错误作为观测/写入失败处理，
不能将其映射成“健康”或“已交付”。

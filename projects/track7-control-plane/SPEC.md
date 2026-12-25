# track7-control-plane — S4 控制面硬化

控制面硬化模块：healthcheck.py（重启后沙箱可写/各轨真实推进验证）、adaptive_concurrency.py（429 降档+静默窗口自动升档、并发上限探测）、metrics_alert.py（toolRate/cacheRate 阈值告警）、结构化错误分类器（只认结构化状态码，禁止自由文本匹配）。纯标准库+单元测试。

约束：纯 Python 3 标准库；小步推进，每步跑本地测试并更新 PROGRESS.md；不改兄弟轨文件；不发布、不删文件、不碰密钥。

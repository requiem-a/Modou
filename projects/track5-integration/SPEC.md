# track5-integration — S2 集成包

把四模块组装成可分发包的集成层：package/ 目录布局、统一入口 agentspec.py 聚合 core/cli/blackboard/gate、跨模块对齐测试（只读引用 ../track1-spec-core 等兄弟目录的公开接口，不改它们的文件）、INTEGRATION-TESTS 证据。接口冲突记 PROGRESS.md 契约问题，不擅自改兄弟轨。

约束：纯 Python 3 标准库；小步推进，每步跑本地测试并更新 PROGRESS.md；不改兄弟轨文件；不发布、不删文件、不碰密钥。

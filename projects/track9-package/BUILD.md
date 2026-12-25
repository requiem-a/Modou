# 真实源码装配与验证

```sh
python3 -B stage_sources.py --upstream .. --output sources
python3 -B build_package.py --sources sources --output package
python3 -B verify_distribution.py --package package --project acceptance/run-unique-name
python3 -B -m unittest discover -s tests
```

`stage_sources.py` 使用授权的 track1/2/3/4 公开源码和本轨验证器，写入本地
`sources/` 及摘要清单；不得将 fixture 放入源码映射。`build_package.py` 按
`PACKAGE-FILES.json` 显式复制真实文件，输出清单及 SHA-256；源缺失时退出 2，
不创建输出。所有输出目录须为新路径，避免覆盖之前的证据。

`verify_distribution.py` 将包复制到新项目，运行包内 install、CLI init/session
register/check/report，使用真实 core/gate/blackboard 探针验证模块加载路径、
check evidence 验收和黑板写入，并核验 stdout 报告与唯一落盘 JSON 一致。
精确步骤和退出码留在项目的 `S2-EVIDENCE.json`。源码快照文件映射、已完成
验收项目、范围及限制见 [DELIVERY.md](DELIVERY.md)。

import unittest
from pathlib import Path


README = Path(__file__).resolve().parents[1] / "README.md"


class ReadmeTests(unittest.TestCase):
    def test_documented_workflow_and_exit_contract_are_present(self):
        text = README.read_text(encoding="utf-8")
        for required in (
                "template_sync.py --check",
                "install.py .test-runs/example-project --dry-run",
                "install.py .test-runs/example-project",
                "agentspec.py check --json",
                "unittest discover -s tests",
                "dry-run 只预览", "默认 observe", "预授权 auto",
                "追加规范引用及首读/登记说明", "再运行 `check --json`", "退出码",
                "[共享规范](../../.agent/spec.md)",
                "规范路径以项目根目录为基准", "原始字节 SHA-256",
                "[验证清单](templates/VERIFY.md)",
                "[角色映射表](templates/ROLE-MAP.md)",
                "部署到 `.agent/verify/VERIFY.md`", "部署到 `.agent/ROLE-MAP.md`",
                "登记字段、命令和哈希输入规范"):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_install_targets_match_installer_mapping(self):
        from install import ENTRIES, RUNTIME_FILES
        from template_sync import HEADINGS

        text = README.read_text(encoding="utf-8")
        for source, target in ENTRIES.items():
            with self.subTest(source=source):
                self.assertIn(f"`templates/{source}`", text)
                self.assertIn(f"`{target}`", text)
        self.assertEqual(set(ENTRIES), set(HEADINGS) | {"VERIFY.md", "ROLE-MAP.md"})
        for source, target in RUNTIME_FILES.items():
            with self.subTest(source=source):
                self.assertIn(f"`distribution/{source}`", text)
                self.assertIn(f"`{target}`", text)

    def test_independent_template_links_resolve_to_existing_files(self):
        text = README.read_text(encoding="utf-8")
        for relative in ("templates/VERIFY.md", "templates/ROLE-MAP.md"):
            with self.subTest(relative=relative):
                self.assertIn(f"]({relative})", text)
                self.assertTrue((README.parent / relative).is_file())

    def test_recovery_documentation_preserves_verified_limits(self):
        text = README.read_text(encoding="utf-8")
        for required in (
                "预检失败不写目标", "不保证事务回滚",
                "不完整 UTF-8", "重试在预检阶段退出 1",
                "UTF-8 合法且已有规范引用", "重试仍可能显示 unchanged",
                "关闭错误并不保证文件完整", "不能据此交付"):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_hardlink_merge_behavior_is_documented(self):
        text = README.read_text(encoding="utf-8")
        for required in ("与其他文件互为硬链接", "同时出现在所有别名中",
                         "保留同一 inode", "`--dry-run` 和 `--check-updates` 不写入别名",
                         "合法本地合并后的入口仍可能报告 `different`",
                         "若两个受管入口互为硬链接且需要不同追加内容",
                         "正常安装和 `--dry-run` 会在写入前拒绝",
                         "相同追加内容只写一次",
                         "`--check-updates` 只读比较，不判断追加冲突",
                         "已有 VERIFY 或 ROLE-MAP 与需要合并的常规入口共用 inode",
                         "会报告硬链接冲突并保持文件不变"):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_source_sync_hardlink_alias_behavior_is_documented(self):
        text = README.read_text(encoding="utf-8")
        self.assertIn("若源模板与备份互为硬链接，覆盖也会同步更新全部别名", text)

    def test_conflicting_managed_source_hardlinks_are_documented(self):
        text = README.read_text(encoding="utf-8")
        for required in ("两个不同的受管模板若意外互为硬链接",
                         "检查和同步会在写入前报出冲突",
                         "避免顺序写入相互覆盖"):
            with self.subTest(required=required):
                self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()

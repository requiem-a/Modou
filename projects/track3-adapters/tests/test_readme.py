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
                "unittest discover -s tests",
                "dry-run 只预览", "默认 observe", "预授权 auto",
                "追加规范引用及首读/登记说明", "尚不安装 `.agent/spec.md`",
                "不执行安装后共享 `check`", "退出码",
                "[共享规范](../../.agent/spec.md)",
                "规范路径以项目根目录为基准", "原始字节 SHA-256",
                "登记字段、命令和哈希输入规范"):
            with self.subTest(required=required):
                self.assertIn(required, text)

    def test_install_targets_match_installer_mapping(self):
        from install import ENTRIES

        text = README.read_text(encoding="utf-8")
        for source, target in ENTRIES.items():
            with self.subTest(source=source):
                self.assertIn(f"`templates/{source}`", text)
                self.assertIn(f"`{target}`", text)

    def test_recovery_documentation_preserves_verified_limits(self):
        text = README.read_text(encoding="utf-8")
        for required in (
                "预检失败不写目标", "不保证事务回滚",
                "不完整 UTF-8", "重试在预检阶段退出 1",
                "UTF-8 合法且已有规范引用", "重试仍可能显示 unchanged",
                "关闭错误并不保证文件完整", "不能据此交付"):
            with self.subTest(required=required):
                self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()

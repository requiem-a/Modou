import json
import re
import unittest
from pathlib import Path

from install import ENTRIES
from template_sync import HEADINGS


PROGRESS = Path(__file__).resolve().parents[1] / "PROGRESS.md"


class ProgressTests(unittest.TestCase):
    def test_module_summary_counts_match_managed_template_mappings(self):
        text = PROGRESS.read_text(encoding="utf-8")
        summary = next(line for line in text.splitlines() if line.startswith("- 模块："))
        self.assertIn(f"install.py（{len(ENTRIES)} 项入口映射", summary)
        self.assertIn(f"template_sync.py（{len(HEADINGS) + 2} 项受管模板同源检查/重建）",
                      summary)

    def test_acceptance_evidence_is_valid_json_for_all_checks(self):
        text = PROGRESS.read_text(encoding="utf-8")
        match = re.search(
            r"本轮 evidence（cmd 对应谓词）：\n```json\n(.*?)\n```", text, re.S)
        self.assertIsNotNone(match)
        evidence = json.loads(match.group(1))
        self.assertEqual(
            [item["cmd"] for item in evidence],
            ["python3 -B -m unittest discover -s tests",
             "python3 -B template_sync.py --check",
             "python3 -B -m unittest tests.test_distribution_install"])
        self.assertTrue(all(item["exit"] == 0 for item in evidence))
        test_count = re.search(r"Ran (\d+) tests in ", evidence[0]["output_tail"])
        summary_count = re.search(r"- 测试数：(\d+) 项；", text)
        self.assertIsNotNone(test_count)
        self.assertIsNotNone(summary_count)
        self.assertEqual(test_count.group(1), summary_count.group(1))


if __name__ == "__main__":
    unittest.main()

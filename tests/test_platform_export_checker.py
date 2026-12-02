"""check_platform_export.py 的规则回归：覆盖 SH-DICT-01..06、SH-FLD-01..05 及边界与编码契约。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "skills", "shenergy-dwd-development", "scripts", "check_platform_export.py")


def run(csv_text: str, kind: str, *, clean_env: bool = False) -> tuple[int, dict]:
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "export.csv")
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(csv_text)
        env = os.environ.copy()
        if clean_env:
            env.pop("PYTHONUTF8", None)
            env.pop("PYTHONIOENCODING", None)
        proc = subprocess.run(
            [sys.executable, SCRIPT, "--kind", kind, "--json", path],
            capture_output=True, text=True, encoding="utf-8", env=env,
        )
    return proc.returncode, json.loads(proc.stdout)


def rules(payload: dict) -> set[str]:
    return {item["rule"] for item in payload["findings"]}


class DictExportTest(unittest.TestCase):
    def test_clean_dict_passes(self):
        code, data = run("中文词,英文词根,分类\n分摊|分配,allocation,电力\n停运,outage,电力\n", "dict")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertEqual(data["findings"], [])

    def test_doc_prefix_rejected_without_spurious_length_warn(self):
        code, data = run("中文词,英文词根,分类\n2.3非市场化,nonmarket,电力\n", "dict")
        self.assertEqual(code, 1)
        found = rules(data)
        self.assertIn("SH-DICT-01", found)
        self.assertNotIn("SH-DICT-06", found)

    def test_duplicate_english_rejected(self):
        code, data = run("中文词,英文词根,分类\n与,and,电力\n及,and,电力\n", "dict")
        self.assertEqual(code, 1)
        self.assertIn("SH-DICT-02", rules(data))

    def test_empty_cn_with_duplicate_english_still_caught(self):
        code, data = run("中文词,英文词根,分类\n分摊,allocation,电力\n,allocation,电力\n", "dict")
        self.assertEqual(code, 1)
        self.assertIn("SH-DICT-02", rules(data))

    def test_pipe_only_cn_rejected(self):
        code, data = run("中文词,英文词根,分类\n | ,allocation,电力\n", "dict")
        self.assertEqual(code, 1)
        self.assertIn("SH-DICT-01", rules(data))

    def test_composite_english_warns(self):
        code, data = run("中文词,英文词根,分类\n发电,generation,电力\n用电,consumption,电力\n电量,energy,电力\n发用电量,generation_consumption_energy,电力\n", "dict")
        self.assertEqual(code, 0)
        self.assertIn("SH-DICT-04", rules(data))

    def test_dict_hyphen_warns_only(self):
        code, data = run("中文词,英文词根,分类\n中-长期,midlong,电力\n", "dict")
        self.assertEqual(code, 0)
        self.assertIn("SH-DICT-05", rules(data))

    def test_unknown_header(self):
        code, data = run("a,b,c\n1,2,3\n", "dict")
        self.assertEqual(code, 1)
        self.assertIn("SH-EXP-00", rules(data))

    def test_platform_template_header_and_spaced_pipe_aliases_pass(self):
        csv_text = "中文词(多个用|分隔),英文词根,分类\n分配 | 分摊 | 清分,allocation,电力\n"
        code, data = run(csv_text, "dict", clean_env=True)
        self.assertEqual(code, 0, data)
        self.assertTrue(data["ok"])
        self.assertEqual(data["findings"], [])

    def test_pipe_alias_checks_each_term_for_prefix_and_cross_row_duplicate(self):
        csv_text = (
            "中文词(多个用|分隔),英文词根,分类\n"
            "分摊 | 0202分配,allocation,电力\n"
            "\n"
            "分摊,split,电力\n"
        )
        code, data = run(csv_text, "dict")
        self.assertEqual(code, 1)
        found = rules(data)
        self.assertIn("SH-DICT-01", found)
        self.assertIn("SH-DICT-03", found)
        # 空行不偏移实际行号：第 4 行分摊与第 2 行重复
        dup_msgs = [f["message"] for f in data["findings"] if f["rule"] == "SH-DICT-03"]
        self.assertTrue(any("[2, 4]" in m for m in dup_msgs), dup_msgs)

    def test_long_dict_root_over_4_chars_warns(self):
        csv_text = "中文词,英文词根,分类\n临时非计划停运,unplanned_outage,电力\n"
        code, data = run(csv_text, "dict")
        self.assertEqual(code, 0)
        self.assertIn("SH-DICT-06", rules(data))


class FieldExportTest(unittest.TestCase):
    def test_clean_single_root_field_passes_without_warnings(self):
        code, data = run("中文名,英文字段名,拆词\n分摊,allocation,分摊\n", "field", clean_env=True)
        self.assertEqual(code, 0)
        self.assertEqual(data["findings"], [])

    def test_separator_rejected(self):
        code, data = run("中文名,英文字段名,拆词\n合计_电量,total_energy,合计电量\n", "field")
        self.assertEqual(code, 1)
        self.assertIn("SH-FLD-01", rules(data))

    def test_same_cn_different_en_rejected(self):
        code, data = run("中文名,英文字段名,拆词\n退补,refund,退补\n退补,refund_adjustment_electricfee,退补\n", "field")
        self.assertEqual(code, 1)
        self.assertIn("SH-FLD-02", rules(data))

    def test_exact_duplicate_field_rows_rejected(self):
        code, data = run("中文名,英文字段名,拆词\n电费,electricfee,电|费\n电费,electricfee,电|费\n", "field")
        self.assertEqual(code, 1)
        self.assertIn("SH-FLD-02", rules(data))

    def test_empty_normalized_cn_does_not_trigger_false_fld02(self):
        code, data = run("中文名,英文字段名,拆词\n1.1,a,\n2.2,b,\n", "field")
        self.assertEqual(code, 1)
        self.assertNotIn("SH-FLD-02", rules(data))

    def test_same_en_different_cn_rejected(self):
        code, data = run("中文名,英文字段名,拆词\n时间,time,时间\n分时,time,分时\n", "field")
        self.assertEqual(code, 1)
        self.assertIn("SH-FLD-03", rules(data))

    def test_degenerate_parts_warns(self):
        code, data = run("中文名,英文字段名,拆词\n合计本期电费,total_current_period_electricfee,合计本期电费\n", "field")
        self.assertEqual(code, 0)
        self.assertIn("SH-FLD-04", rules(data))

    def test_hyphen_separator_warns_only(self):
        code, data = run("中文名,英文字段名,拆词\n合计-本期电费,total_current_period_electricfee,合计|本期|电费\n", "field")
        self.assertEqual(code, 0)
        self.assertIn("SH-FLD-05", rules(data))

    def test_ghost_part_warns(self):
        code, data = run("中文名,英文字段名,拆词\n电量,energy,电量|电费\n", "field")
        self.assertEqual(code, 0)
        self.assertIn("SH-FLD-04", rules(data))

    def test_missing_parts_column_emits_explicit_warning(self):
        code, data = run("中文名,英文字段名\n中长期电费,midlong_electricfee\n", "field")
        self.assertEqual(code, 0)
        self.assertIn("SH-FLD-04", rules(data))
        self.assertTrue(any("拆词" in item["message"] for item in data["findings"]))

    def test_missing_file_returns_exit_code_2(self):
        proc = subprocess.run(
            [sys.executable, SCRIPT, "--kind", "dict", "--json", "not_exist_999.csv"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()

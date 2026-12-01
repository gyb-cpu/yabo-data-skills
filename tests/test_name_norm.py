#!/usr/bin/env python3
"""BI看 指标名归一与近名重复闸的回归测试。

覆盖：
  1. `scripts/name_norm.py`：`norm_cn` 剥文档大纲编号与分隔符、`duplicate_cn_groups` 的归组边界；
  2. `check_shenergy_artifacts.py --kind csv` 的 `SH-CSV-05`（同表归一重名为 error，跨表同名不算重复）；
  3. `parse_bi_snapshot.py --json` 的 `cn_duplicates`。

约束：只使用 Python 3.10+ 标准库；不连接数据库、不访问网络。
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "skills" / "shenergy-dwd-development" / "scripts"
CHECKER_SCRIPT = SCRIPTS_DIR / "check_shenergy_artifacts.py"
PARSER_SCRIPT = SCRIPTS_DIR / "parse_bi_snapshot.py"

spec = importlib.util.spec_from_file_location("name_norm", SCRIPTS_DIR / "name_norm.py")
assert spec and spec.loader
name_norm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(name_norm)

CSV_HEADER = [
    "目标表", "区块", "物理序号", "英文名称", "中文名称（BI看）", "库注释",
    "BI看行", "取值来源表", "取值来源表字段", "口径/说明", "单位", "缺值规则",
]


def _run_py(script: pathlib.Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )


def _csv_bytes(rows: list[list[str]]) -> bytes:
    lines = [",".join(CSV_HEADER)]
    lines += [",".join(row) for row in rows]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _field_row(table: str, cn: str, en: str = "some_col") -> list[str]:
    return [table, "清分", "1", en, cn, "", "2", "db.t1", "", "", "", ""]


def _xlsx(path: pathlib.Path, rows: list[list[str]]) -> None:
    """构建只含 BI看 sheet 的最小 xlsx（inlineStr，物理不含 I/J/K）。"""
    cols = ["A", "B", "C", "D", "E", "F", "G", "H", "L"]
    def row_xml(idx: int, values: list[str]) -> str:
        cells = "".join(
            f'<c r="{cols[i]}{idx}" t="inlineStr"><is><t>{v}</t></is></c>'
            for i, v in enumerate(values)
            if v
        )
        return f'<row r="{idx}">{cells}</row>'

    header = ["目标表", "区块", "中文名称", "当数据为空时当0", "单位", "原始数据频度", "交易中心来源", "口径", "取值来源表"]
    body = "".join(row_xml(idx, row) for idx, row in enumerate([header, *rows], start=1))
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?><worksheet '
        'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{body}</sheetData></worksheet>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8"?><workbook '
        'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="BI看" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?><Relationships '
        'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/></Relationships>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet)


class NormCnTest(unittest.TestCase):
    def test_outline_numbers_are_stripped(self):
        variants = ["3、现货日前偏差电量", "1.1现货日前偏差电量", "现货日前偏差_电量"]
        self.assertEqual({name_norm.norm_cn(v) for v in variants}, {"现货日前偏差电量"})

    def test_numeric_codes_are_stripped(self):
        self.assertEqual(name_norm.norm_cn("0202市场运营费用"), name_norm.norm_cn("市场运营费用"))
        self.assertEqual(
            name_norm.norm_cn("01020203实时交易结算电费"), name_norm.norm_cn("实时交易结算电费")
        )

    def test_separators_and_fullwidth_fold(self):
        self.assertEqual(name_norm.norm_cn("合计-本期电费"), name_norm.norm_cn("合计本期电费"))
        self.assertEqual(name_norm.norm_cn("３、现货日前偏差电量"), "现货日前偏差电量")

    def test_dotted_outline_with_trailing_punctuation(self):
        self.assertEqual(name_norm.norm_cn("1.1、现货日前偏差电量"), "现货日前偏差电量")

    def test_year_prefix_is_preserved(self):
        self.assertEqual(name_norm.norm_cn("2026年度电量"), "2026年度电量")

    def test_meaningful_leading_digits_survive(self):
        self.assertEqual(name_norm.norm_cn("220kV线路电量"), "220kv线路电量")


class DuplicateGroupsTest(unittest.TestCase):
    def test_same_table_duplicate_is_reported(self):
        rows = [
            _field_row("dwd_a", "现货日前偏差_电量"),
            _field_row("dwd_a", "3、现货日前偏差电量"),
            _field_row("dwd_a", "实时偏差电量"),
        ]
        self.assertEqual(
            name_norm.duplicate_cn_groups(rows), {"dwd_a / 现货日前偏差电量": [2, 3]}
        )

    def test_same_name_across_tables_is_allowed(self):
        rows = [
            _field_row("dwd_a", "现货日前偏差电量"),
            _field_row("dwd_b", "3、现货日前偏差电量"),
        ]
        self.assertEqual(name_norm.duplicate_cn_groups(rows), {})

    def test_pending_target_table_is_skipped(self):
        rows = [
            _field_row("待确认", "现货日前偏差电量"),
            _field_row("待确认", "3、现货日前偏差电量"),
        ]
        self.assertEqual(name_norm.duplicate_cn_groups(rows), {})

    def test_alias_candidates_surface_across_unknown_tables(self):
        rows = [
            _field_row("待确认", "现货日前偏差_电量"),
            _field_row("待确认", "3、现货日前偏差电量"),
            _field_row("dwd_b", "1.1现货日前偏差电量"),
        ]
        self.assertEqual(name_norm.duplicate_cn_groups(rows), {})
        groups = name_norm.alias_candidate_groups(rows)
        self.assertEqual(list(groups), ["现货日前偏差电量"])
        self.assertEqual(len(groups["现货日前偏差电量"]), 3)


class CsvRuleTest(unittest.TestCase):
    def _check(self, rows: list[list[str]]) -> tuple[int, dict]:
        with tempfile.TemporaryDirectory(prefix="sh-nn-") as tmp:
            fp = pathlib.Path(tmp) / "field.csv"
            fp.write_bytes(_csv_bytes(rows))
            proc = _run_py(CHECKER_SCRIPT, "--kind", "csv", "--json", str(fp))
        return proc.returncode, json.loads(proc.stdout)

    def test_duplicate_names_fail_with_sh_csv_05(self):
        rc, payload = self._check([
            _field_row("dwd_a", "现货日前偏差_电量"),
            _field_row("dwd_a", "3、现货日前偏差电量"),
        ])
        self.assertEqual(rc, 1)
        self.assertIn("SH-CSV-05", [v["rule"] for v in payload["violations"]])

    def test_duplicate_english_name_in_same_table_fails(self):
        rc, payload = self._check([
            _field_row("dwd_a", "现货日前偏差电量", "spot_dayahead_deviation_energy"),
            _field_row("dwd_a", "现货日前偏差电量", "spot_dayahead_deviation_energy"),
        ])
        self.assertEqual(rc, 1)
        self.assertIn("SH-CSV-06", [v["rule"] for v in payload["violations"]])

    def test_same_english_name_across_tables_is_allowed(self):
        rc, payload = self._check([
            _field_row("dwd_a", "现货日前偏差电量", "spot_dayahead_deviation_energy"),
            _field_row("dwd_b", "现货日前偏差电量", "spot_dayahead_deviation_energy"),
        ])
        self.assertEqual(rc, 0, payload)

    def test_clean_csv_passes(self):
        rc, payload = self._check([
            _field_row("dwd_a", "现货日前偏差电量"),
            _field_row("dwd_b", "实时偏差电量"),
        ])
        self.assertEqual(rc, 0, payload)
        self.assertTrue(payload["ok"])


class ParserCnDuplicatesTest(unittest.TestCase):
    def test_parser_reports_normalized_duplicates(self):
        rows = [
            ["dwd_a", "清分", "现货日前偏差_电量", "null", "", "24点", "日前偏差", "", "db.t1"],
            ["dwd_a", "清分", "3、现货日前偏差电量", "null", "", "24点", "日前偏差", "", "db.t1"],
            ["dwd_b", "清算", "1.1现货日前偏差电量", "null", "", "日", "日前偏差", "", "db.t2"],
        ]
        with tempfile.TemporaryDirectory(prefix="nn-xlsx-") as tmp:
            xlsx = pathlib.Path(tmp) / "bi.xlsx"
            _xlsx(xlsx, rows)
            proc = _run_py(PARSER_SCRIPT, str(xlsx), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["cn_duplicates"], {"dwd_a / 现货日前偏差电量": [2, 3]})

    def test_screenshot_shape_without_target_table_still_reports_aliases(self):
        """贵州快照没有目标表列：此时不能靠 SH-CSV-05，必须仍给出近似候选。"""
        rows = [
            ["", "清分", "现货日前偏差_电量", "null", "", "24点", "日前偏差", "", "db.t1"],
            ["", "清算", "3、现货日前偏差电量", "null", "", "日", "日前偏差", "", "db.t2"],
            ["", "结算", "1.1现货日前偏差电量", "null", "", "月", "日前偏差", "", "db.t3"],
        ]
        with tempfile.TemporaryDirectory(prefix="nn-real-") as tmp:
            xlsx = pathlib.Path(tmp) / "bi.xlsx"
            _xlsx(xlsx, rows)
            proc = _run_py(PARSER_SCRIPT, str(xlsx), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["cn_duplicates"], {})
        self.assertEqual(len(payload["cn_alias_candidates"]["现货日前偏差电量"]), 3)


if __name__ == "__main__":
    unittest.main()

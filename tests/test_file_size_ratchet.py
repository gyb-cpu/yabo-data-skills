#!/usr/bin/env python3
"""文件规模棘轮：新代码文件不超过 400 行，存量超限文件只允许缩小。

背景：仓库里已有若干历史大文件（最大 2202 行），一次性拆分风险高、收益不在当下；
先冻结规模，禁止继续膨胀，等下次真正改到该文件时再拆分。

更新方式：
  - 文件拆分或缩小后，把 FROZEN 里的数字下调（或删掉该条，让它回到 400 行约束）；
  - 文件超限时先拆分或抽模块，不要抬高 FROZEN。
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 400
SCAN_DIRS = ("skills", "tests", "scripts")

# 实测基线（2026-11-30）：现有 >400 行的代码文件。只允许小于等于这些数字。
FROZEN: dict[str, int] = {
    "skills/pg-function-craft/scripts/check_sql_output.py": 1309,
    "skills/pg-function-craft/tests/test_output_contract_modes.py": 448,
    "skills/pg-function-craft/scripts/verify_offline.py": 427,
    "skills/shenergy-dwd-development/scripts/check_shenergy_artifacts.py": 2202,
    "skills/shenergy-dwd-development/scripts/generate_validation_sql.py": 866,
    "skills/shenergy-dwd-development/scripts/parse_bi_snapshot.py": 517,
    "skills/shenergy-dwd-development/scripts/verify_offline.py": 401,
    "tests/test_pg_checker_v2.py": 884,
    "tests/test_shenergy_scripts.py": 1042,
    "tests/test_skill_handoff_contract.py": 621,
}


def code_files() -> list[Path]:
    found: list[Path] = []
    for name in SCAN_DIRS:
        base = ROOT / name
        if not base.is_dir():
            continue
        for path in base.rglob("*.py"):
            if "__pycache__" in path.parts:
                continue
            found.append(path)
    return sorted(found)


def line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


class FileSizeRatchetTest(unittest.TestCase):
    def test_frozen_files_exist(self):
        missing = [rel for rel in FROZEN if not (ROOT / rel).is_file()]
        self.assertEqual(missing, [], f"FROZEN 里的文件已不存在，请删除对应基线：{missing}")

    def test_new_files_stay_within_limit(self):
        oversized = []
        for path in code_files():
            rel = path.relative_to(ROOT).as_posix()
            if rel in FROZEN:
                continue
            lines = line_count(path)
            if lines > LIMIT:
                oversized.append(f"{rel}: {lines} > {LIMIT}")
        self.assertEqual(
            oversized,
            [],
            f"新增代码文件超过 {LIMIT} 行，请拆分后再提交：{oversized}",
        )

    def test_frozen_files_do_not_grow(self):
        grown = []
        for rel, baseline in FROZEN.items():
            path = ROOT / rel
            if not path.is_file():
                continue
            lines = line_count(path)
            if lines > baseline:
                grown.append(f"{rel}: {lines} > 冻结基线 {baseline}（+{lines - baseline}）")
        self.assertEqual(
            grown,
            [],
            "存量超限文件不允许继续变大，先拆分或抽模块：" + "；".join(grown),
        )


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""文档契约：测试职责表覆盖、版本标识三处一致、AGENTS.md 开发约定完整。

锁定三条容易漂移、口头约定管不住的规矩：

1. `tests/` 下每个 `test_*.py` 都在 `tests/README.md` 的职责表里登记；
2. 两个 `SKILL.md` 的 frontmatter、根 `README.md` 技能表与封面 SVG 的版本标识一致；
3. `AGENTS.md` 含 `yabo-dev` 开发约定必填条目，快测命令带缩圈过滤，小节不超 12 行，
   文件总大小保持在 4–8KB 的路由体量。

约束：只读文件；不连数据库、不访问网络。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"
TESTS_README = TESTS_DIR / "README.md"
README = ROOT / "README.md"
AGENTS = ROOT / "AGENTS.md"
HERO_SVG = ROOT / "assets" / "yabo-data-skills-hero.svg"
SKILLS = (
    ROOT / "skills" / "pg-function-craft" / "SKILL.md",
    ROOT / "skills" / "shenergy-dwd-development" / "SKILL.md",
)
SHENERGY_RULES = ROOT / "skills" / "shenergy-dwd-development" / "references" / "流程与门禁.md"
SEMVER = r"\d+\.\d+\.\d+"


def frontmatter_version(skill_md: Path) -> str:
    text = skill_md.read_text(encoding="utf-8")
    match = re.search(rf"(?m)^version:\s*({SEMVER})\s*$", text)
    if not match:
        raise AssertionError(f"{skill_md} 缺少合法 version")
    return match.group(1)


def readme_version(skill_name: str) -> str:
    text = README.read_text(encoding="utf-8")
    match = re.search(rf"(?m)^\| `{re.escape(skill_name)}` \| ({SEMVER}) \|", text)
    if not match:
        raise AssertionError(f"README 技能表缺少 {skill_name} 版本")
    return match.group(1)


def dev_profile_lines() -> list[str]:
    """返回 `## 开发约定（yabo-dev）` 小节的条目行（代码块内容不计入）。"""
    lines = AGENTS.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index("## 开发约定（yabo-dev）")
    except ValueError as exc:
        raise AssertionError("AGENTS.md 缺少「## 开发约定（yabo-dev）」小节") from exc
    section: list[str] = []
    in_fence = False
    for line in lines[start + 1 :]:
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence and re.match(r"^#{1,2} ", line):
            break
        if in_fence:
            continue
        if line.strip():
            section.append(line.strip())
    return section


class TestResponsibilityTableTest(unittest.TestCase):
    def test_every_test_file_is_registered(self):
        readme = TESTS_README.read_text(encoding="utf-8")
        files = sorted(path.name for path in TESTS_DIR.glob("test_*.py"))
        self.assertTrue(files, "tests/ 下没有测试文件")
        missing = [name for name in files if name not in readme]
        self.assertEqual(missing, [], f"tests/README.md 职责表漏登记：{missing}")

    def test_readme_does_not_hardcode_test_count(self):
        readme = TESTS_README.read_text(encoding="utf-8")
        self.assertNotRegex(
            readme,
            r"\d+\s*passed",
            "tests/README.md 不要手工维护测试计数，数量以 `python scripts/check.py --full` 输出为准",
        )


class VersionMarkerTest(unittest.TestCase):
    def test_skill_frontmatter_matches_readme_table(self):
        for skill_md in SKILLS:
            with self.subTest(skill=skill_md.parent.name):
                self.assertEqual(
                    frontmatter_version(skill_md),
                    readme_version(skill_md.parent.name),
                    "README 技能表版本必须与 SKILL.md frontmatter 一致",
                )

    def test_hero_svg_uses_current_versions(self):
        svg = HERO_SVG.read_text(encoding="utf-8")
        expected = {
            "pg-function-craft": frontmatter_version(SKILLS[0]),
            "shenergy-dwd-development": frontmatter_version(SKILLS[1]),
        }
        found = set(re.findall(rf"\b({SEMVER})\b", svg))
        self.assertEqual(
            found,
            set(expected.values()),
            "封面 SVG 的版本标识必须与 SKILL.md frontmatter 同步",
        )
        self.assertIn(f"PG-FUNCTION-CRAFT {expected['pg-function-craft']}", svg)
        self.assertIn(f"SHENERGY-DWD-DEVELOPMENT {expected['shenergy-dwd-development']}", svg)


class DevProfileTest(unittest.TestCase):
    def test_agents_md_stays_a_routing_document(self):
        size = AGENTS.stat().st_size
        self.assertGreaterEqual(size, 4096, "AGENTS.md 过薄，缺少路由与红线信息")
        self.assertLessEqual(size, 8192, "AGENTS.md 超过 8KB，应把细节移入单一来源文档")

    def test_dev_profile_has_required_entries(self):
        lines = dev_profile_lines()
        joined = "\n".join(lines)
        for key in ("快测", "门禁", "高风险"):
            self.assertRegex(joined, rf"(?m)^- {key}[:：]", f"yabo-dev 缺少必填条目：{key}")
        quick = re.search(r"(?m)^- 快测[:：]\s*(.+)$", joined)
        self.assertIsNotNone(quick, "yabo-dev 缺少快测命令")
        self.assertTrue(
            "--changed" in quick.group(1) or "{target}" in quick.group(1),
            "快测命令必须带缩圈过滤（--changed 或 {target}）",
        )
        self.assertIn("scripts/check.py", joined, "快测、门禁应统一走 scripts/check.py")

    def test_dev_profile_is_short(self):
        self.assertLessEqual(
            len(dev_profile_lines()),
            12,
            "yabo-dev 小节超过 12 行，常驻规范应保持精简",
        )


class SkillRuleTextTest(unittest.TestCase):
    """锁定两条容易回退的规则文本：函数双检不得降级，规则文件不留单次案例指纹。"""

    def test_shenergy_func_gate_is_mandatory(self):
        text = SKILLS[1].read_text(encoding="utf-8")
        self.assertIn("必须运行一键双检", text, "阶段 5 的双检门禁必须是必做步骤")
        self.assertNotIn(
            "推荐运行一键双检",
            text,
            "双检门禁不得降级为推荐；与阶段速查表、bootstrap 口径保持一致",
        )

    def test_rules_have_no_dated_incident_claims(self):
        text = SHENERGY_RULES.read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\d{4}-\d{2}-\d{2}\s*实测", text),
            "规则文件不得用带日期的单次实测叙述描述平台行为，案例细节放 CHANGELOG",
        )


if __name__ == "__main__":
    unittest.main()

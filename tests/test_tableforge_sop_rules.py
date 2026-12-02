#!/usr/bin/env python3
"""申能 DWD 技能：建表工匠端到端 SOP、双向路由与入口质量回归测试。

锁定 0.6.0 新增与整改内容：
  1. `references/建表工匠操作.md` 作为阶段 3 与 bootstrap 步骤 3 唯一入口，覆盖 Step 0–6
     完整流程（离线基线体检、BI看原文归一、字段列表复用、缺失新增字段与补词根、
     补齐信息与回读、建表面板归零出 DDL、PG 纠偏/MySQL 转换与降级）；
  2. 区分词根全命中拼名（过核验闸人工确认复用）与缺词根自动拆词兜底（禁止）；
  3. 区分人工界面操作与自动化写操作防坑，且不编造未验证的字段写入路由；
  4. 统一补录记录栏目并声明 `bootstrap` 的 `SH-BOOT-02` 目录白名单约束；
  5. 双向路由闭环、反过拟合（无残留存量案例指纹）与 `SKILL.md` description 路由契约。

约束：只使用 Python 标准库；不连接数据库、不访问网络。
"""

from __future__ import annotations

import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILL_ROOT = REPO_ROOT / "skills" / "shenergy-dwd-development"
SKILL_MD = SKILL_ROOT / "SKILL.md"
TF_DOC = SKILL_ROOT / "references" / "建表工匠操作.md"
FLOW_DOC = SKILL_ROOT / "references" / "流程与门禁.md"
BOOT_DOC = SKILL_ROOT / "references" / "首次开发.md"
ARTIFACT_DOC = SKILL_ROOT / "references" / "产物契约.md"
CONN_DOC = SKILL_ROOT / "references" / "连接配置.md"
VERIFY_PY = SKILL_ROOT / "scripts" / "verify_offline.py"


class TableForgeSopContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = SKILL_MD.read_text(encoding="utf-8")
        cls.tf = TF_DOC.read_text(encoding="utf-8")
        cls.flow = FLOW_DOC.read_text(encoding="utf-8")
        cls.boot = BOOT_DOC.read_text(encoding="utf-8")
        cls.artifact = ARTIFACT_DOC.read_text(encoding="utf-8")
        cls.conn = CONN_DOC.read_text(encoding="utf-8")
        cls.verify = VERIFY_PY.read_text(encoding="utf-8")

    def test_guide_registered_in_verify_offline(self):
        self.assertTrue(TF_DOC.is_file(), "缺少 references/建表工匠操作.md")
        self.assertIn('"references/建表工匠操作.md"', self.verify)

    def test_bidirectional_routing_closed_loop(self):
        self.assertIn("references/建表工匠操作.md", self.skill)
        for doc_name, text in (
            ("流程与门禁.md", self.flow),
            ("首次开发.md", self.boot),
            ("产物契约.md", self.artifact),
            ("连接配置.md", self.conn),
        ):
            with self.subTest(doc=doc_name):
                self.assertIn("[建表工匠操作](建表工匠操作.md)", text)
        for backlink in ("../SKILL.md", "流程与门禁.md", "首次开发.md", "连接配置.md"):
            self.assertIn(backlink, self.tf)

    def test_sop_covers_steps_0_to_6_and_manual_workflow(self):
        for marker in (
            "### Step 0",
            "### Step 1",
            "### Step 2",
            "### Step 3",
            "### Step 4",
            "### Step 5",
            "### Step 6",
            "字段列表",
            "添加字段",
            "缺少词根",
            "建表面板",
            "0 个未找到",
            "平台原始DDL.sql",
        ):
            self.assertIn(marker, self.tf, f"建表工匠操作.md 缺少关键步骤要素：{marker}")

    def test_distinguishes_full_hit_composition_vs_auto_tokenization(self):
        self.assertIn("词根齐全", self.tf)
        self.assertIn("人工确认后复用", self.tf)
        self.assertIn("不得直接定名", self.tf)

    def test_distinguishes_manual_ui_vs_automation_guardrails(self):
        self.assertIn("人工界面操作", self.tf)
        self.assertIn("自动化或脚本写操作", self.tf)
        self.assertIn("undefined", self.tf)
        self.assertIn("POST /api/field/match", self.tf)
        self.assertIn("POST /api/dict/", self.tf)
        self.assertIn("口径不同则保留多条", self.tf)
        self.assertIn("以当次平台真实接口或既有适配器为准", self.tf)
        # 不得编造未在仓库核实的字段库写入接口路径
        self.assertNotRegex(self.tf, r"/api/field/(?:create|add|update|delete|save)")

    def test_supports_pg_direct_export_and_mysql_fallback(self):
        self.assertIn("PostgreSQL", self.tf)
        self.assertIn("MySQL", self.tf)
        self.assertIn("纠偏", self.flow)
        self.assertIn("Step 6", self.skill)
        self.assertIn("Step 6", self.boot)

    def test_ddl_comment_must_restore_bi_original_text(self):
        self.assertIn("不得直接沿用平台导出的规范中文名", self.tf)
        self.assertIn("0101中长期电费", self.tf)
        self.assertIn("强制回写为 `BI看` 原文格式", self.flow)
        self.assertIn("回写为 `BI看` 原文格式", self.boot)

    def test_unifies_changelog_fields_and_bootstrap_whitelist(self):
        for field in ("命中闸（五道闸 ①–⑤）", "简化理由", "长度", "查重结果", "403"):
            self.assertIn(field, self.tf)
        self.assertIn("SH-BOOT-02", self.tf)
        self.assertIn("系统临时目录", self.tf)

    def test_no_legacy_incident_fingerprints_in_rules(self):
        combined = self.flow + "\n" + self.tf
        for fingerprint in ("实际 → actual", "两个细则费用", "实测会拆出无关外文词"):
            self.assertNotIn(fingerprint, combined)

    def test_skill_description_compact_with_trigger_boundaries(self):
        match = re.search(r"(?m)^description:\s*(.+)$", self.skill)
        self.assertIsNotNone(match, "SKILL.md description 应为精简单行或合法块")
        desc = match.group(1).strip()
        self.assertLessEqual(len(desc), 180, f"description 过长（{len(desc)} 字）")
        self.assertNotIn("<", desc)
        self.assertNotIn(">", desc)
        self.assertTrue(any(w in desc for w in ("当用户", "使用", "触发")))
        self.assertTrue(any(w in desc for w in ("不用于", "不要", "仅在", "仅当")))
        self.assertIn("pg-function-craft", desc)


if __name__ == "__main__":
    unittest.main()

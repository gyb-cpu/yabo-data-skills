#!/usr/bin/env python3
"""仓库检查入口：按改动缩圈快测、全量回归与合并门禁。

用法（在仓库根目录执行）：
    python scripts/check.py --changed      # 快测：只跑与本次改动相关的测试（目标 20 秒内）
    python scripts/check.py --full         # 全量回归：仓库根测试 + pg 技能自带契约测试
    python scripts/check.py --gate         # 门禁：全量回归 + 两个技能的离线自检

可选参数：
    --base REF     额外把 REF 到 HEAD 的提交纳入改动范围（默认只看工作区与 HEAD）
    --dry-run      只打印将执行的命令，不运行
    -v/--verbose   透传 unittest 的详细输出
    -h/--help      显示本帮助

改动到测试模块的映射集中在下面的 RULES 表里；新增测试或调整依赖时同步这张表，
tests/test_doc_contract.py 会校验每个测试文件都已在 tests/README.md 登记。
退出码：0 通过；1 失败；2 用法错误。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = ROOT / "tests"
PG_SKILL = ROOT / "skills" / "pg-function-craft"
SHENERGY_SKILL = ROOT / "skills" / "shenergy-dwd-development"

# 重模块：单进程内耗时集中在子进程调用上，快测默认不选，除非改动直接命中。
SLOW_MODULES = (
    "test_shenergy_scripts",
    "test_structure_deploy_red",
    "test_skill_handoff_contract",
)

# 任何改动都值得跑的低成本不变量（文档契约、文件规模棘轮），单次合计不到 0.2 秒。
INVARIANT_MODULES = (
    "test_doc_contract",
    "test_file_size_ratchet",
)

PG_SUITE = "<pg-suite>"

# 改动路径前缀 -> 需要跑的测试模块。按最长前缀匹配，命中后取并集。
# 值为 tests/ 下的模块名，PG_SUITE 表示 skills/pg-function-craft/tests 整套。
RULES: tuple[tuple[str, frozenset[str]], ...] = (
    (
        "skills/pg-function-craft/references/",
        frozenset(
            {
                "test_etl_path_rules",
                "test_reference_consistency_red",
                "test_incremental_module_red",
                "test_sql_output_rules_red",
                "test_sop_coverage_rules",
            }
        ),
    ),
    (
        "skills/pg-function-craft/SKILL.md",
        frozenset(
            {
                "test_etl_path_rules",
                "test_reference_consistency_red",
                "test_release_contract_red",
                "test_structure_deploy_red",
                "test_sql_output_rules_red",
            }
        ),
    ),
    (
        "skills/pg-function-craft/README.md",
        frozenset({"test_release_contract_red", "test_structure_deploy_red"}),
    ),
    ("skills/pg-function-craft/CHANGELOG.md", frozenset({"test_release_contract_red"})),
    (
        "skills/pg-function-craft/scripts/check_sql_output.py",
        frozenset(
            {
                "test_sql_output_rules_red",
                "test_pg_checker_v2",
                "test_skill_handoff_contract",
            }
        ),
    ),
    (
        "skills/pg-function-craft/scripts/verify_output_contract.py",
        frozenset({"test_pg_checker_v2"}),
    ),
    (
        "skills/pg-function-craft/scripts/verify_offline.py",
        frozenset({"test_release_contract_red", "test_structure_deploy_red"}),
    ),
    ("skills/pg-function-craft/scripts/", frozenset({"test_sql_output_rules_red", "test_pg_checker_v2"})),
    ("skills/pg-function-craft/tests/", frozenset({PG_SUITE})),
    ("skills/pg-function-craft/assets/", frozenset({"test_structure_deploy_red"})),
    (
        "skills/shenergy-dwd-development/references/",
        frozenset(
            {
                "test_bootstrap_mode",
                "test_etl_path_rules",
                "test_function_contract_rules",
                "test_sop_coverage_rules",
                "test_tableforge_sop_rules",
                "test_timeperiod_conversion_rules",
            }
        ),
    ),
    (
        "skills/shenergy-dwd-development/SKILL.md",
        frozenset(
            {
                "test_bootstrap_mode",
                "test_etl_path_rules",
                "test_function_contract_rules",
                "test_sop_coverage_rules",
                "test_structure_deploy_red",
                "test_tableforge_sop_rules",
                "test_timeperiod_conversion_rules",
            }
        ),
    ),
    (
        "skills/shenergy-dwd-development/CHANGELOG.md",
        frozenset({"test_function_contract_rules", "test_release_contract_red"}),
    ),
    ("skills/shenergy-dwd-development/.env.example", frozenset({"test_shenergy_scripts"})),
    (
        "skills/shenergy-dwd-development/scripts/",
        frozenset(
            {
                "test_bootstrap_mode",
                "test_name_norm",
                "test_platform_export_checker",
                "test_shenergy_scripts",
                "test_skill_handoff_contract",
                "test_tableforge_sop_rules",
            }
        ),
    ),
    (
        "README.md",
        frozenset(
            {"test_bootstrap_mode", "test_release_contract_red", "test_structure_deploy_red"}
        ),
    ),
    ("assets/", frozenset({"test_structure_deploy_red"})),
    ("AGENTS.md", frozenset()),
    ("scripts/", frozenset()),
    (".github/", frozenset()),
)


def _reconfigure_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def _run(cmd: list[str], cwd: Path, dry_run: bool) -> tuple[int, float]:
    rel_cwd = cwd.relative_to(ROOT) if cwd != ROOT else Path(".")
    shown = " ".join(cmd)
    print(f"$ (cd {rel_cwd.as_posix()}) {shown}")
    if dry_run:
        return 0, 0.0
    started = time.perf_counter()
    code = subprocess.call(cmd, cwd=str(cwd))
    return code, time.perf_counter() - started


def _git_changed(base: str | None) -> list[str]:
    commands = [
        ["git", "diff", "--name-only", "HEAD"],
        ["git", "ls-files", "--others", "--exclude-standard"],
    ]
    if base:
        commands.append(["git", "diff", "--name-only", f"{base}...HEAD"])
    found: set[str] = set()
    for cmd in commands:
        proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8")
        if proc.returncode != 0:
            raise SystemExit(
                f"读取改动失败：{' '.join(cmd)}\n{proc.stderr.strip()}\n"
                "在非 git 环境中请改用 --full。"
            )
        found.update(line.strip() for line in proc.stdout.splitlines() if line.strip())
    return sorted(found)


def _select_modules(paths: list[str]) -> tuple[list[str], bool]:
    """把改动路径映射成测试模块；返回 (根 tests 模块列表, 是否跑 pg 套件)。"""
    selected: set[str] = set()
    run_pg = False
    for path in paths:
        if path.startswith("tests/"):
            if path.startswith("tests/test_") and path.endswith(".py"):
                selected.add(Path(path).stem)
            else:
                selected.add("test_doc_contract")
            continue
        for prefix, modules in RULES:
            if path == prefix or path.startswith(prefix):
                if PG_SUITE in modules:
                    run_pg = True
                selected.update(m for m in modules if m != PG_SUITE)
                break
    selected.update(INVARIANT_MODULES)
    return sorted(selected), run_pg


def _all_root_modules() -> list[str]:
    return sorted(p.stem for p in TESTS_DIR.glob("test_*.py"))


def _without_slow(names: list[str]) -> list[str]:
    return [name for name in names if name not in SLOW_MODULES]


def _unittest_cmd(modules: list[str], verbose: bool) -> list[str]:
    cmd = [sys.executable, "-m", "unittest"]
    cmd.extend(f"tests.{name}" for name in modules)
    if verbose:
        cmd.append("-v")
    return cmd


def _pg_suite_cmd(verbose: bool) -> list[str]:
    cmd = [
        sys.executable,
        "-m",
        "unittest",
        "discover",
        "-s",
        str(PG_SKILL / "tests"),
        "-p",
        "test_*.py",
    ]
    if verbose:
        cmd.append("-v")
    return cmd


def _verify_offline_cmd(skill: Path) -> list[str]:
    return [sys.executable, str(skill / "scripts" / "verify_offline.py"), "--json"]


def _run_full(verbose: bool, dry_run: bool) -> list[tuple[str, int, float]]:
    # 根测试用 discover，不用显式模块列表：新增测试文件自动纳入全量。
    steps = [
        ("仓库根回归", _full_root_cmd(verbose), ROOT),
        ("pg 技能契约测试", _pg_suite_cmd(verbose), ROOT),
    ]
    results = []
    for label, cmd, cwd in steps:
        print(f"\n== {label} ==")
        code, elapsed = _run(cmd, cwd, dry_run)
        results.append((label, code, elapsed))
    return results


def _full_root_cmd(verbose: bool) -> list[str]:
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]
    if verbose:
        cmd.append("-v")
    return cmd


def _run_gate(verbose: bool, dry_run: bool) -> list[tuple[str, int, float]]:
    results = _run_full(verbose, dry_run)
    for skill in (PG_SKILL, SHENERGY_SKILL):
        label = f"{skill.name} 离线自检"
        print(f"\n== {label} ==")
        code, elapsed = _run(_verify_offline_cmd(skill), skill, dry_run)
        results.append((label, code, elapsed))
    return results


def _summarize(results: list[tuple[str, int, float]]) -> int:
    print("\n== 汇总 ==")
    failed = 0
    for label, code, elapsed in results:
        status = "OK" if code == 0 else f"失败({code})"
        print(f"  {status:<10} {elapsed:6.2f}s  {label}")
        if code != 0:
            failed += 1
    total = sum(elapsed for _, _, elapsed in results)
    print(f"  合计 {total:.2f}s，{len(results)} 个步骤，失败 {failed} 个")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    _reconfigure_streams()
    parser = argparse.ArgumentParser(
        description="仓库检查入口：按改动缩圈快测、全量回归与合并门禁。",
        add_help=True,
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--changed", action="store_true", help="快测：只跑与改动相关的测试")
    group.add_argument("--full", action="store_true", help="全量回归：仓库根测试 + pg 契约测试")
    group.add_argument("--gate", action="store_true", help="门禁：全量回归 + 两个技能的离线自检")
    parser.add_argument("--base", default=None, help="额外把 REF...HEAD 的提交纳入改动范围")
    parser.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    parser.add_argument("-v", "--verbose", action="store_true", help="透传详细输出")
    args = parser.parse_args(argv)

    if args.full:
        return _summarize(_run_full(args.verbose, args.dry_run))
    if args.gate:
        return _summarize(_run_gate(args.verbose, args.dry_run))

    paths = _git_changed(args.base)
    if not paths:
        modules = _without_slow(_all_root_modules())
        print("工作区没有改动（或改动已提交），退化为快测集合（不含重模块）。")
        run_pg = False
    else:
        modules, run_pg = _select_modules(paths)
        print(f"改动 {len(paths)} 个文件：")
        for path in paths:
            print(f"  - {path}")
        if not modules and not run_pg:
            modules = _without_slow(_all_root_modules())
            print("改动没有对应的测试映射，退化为快测集合。")

    print(f"\n选中 {len(modules)} 个根测试模块{' + pg 套件' if run_pg else ''}：")
    for name in modules:
        print(f"  - tests/{name}.py")

    cmd = _unittest_cmd(modules, args.verbose)
    print()
    code, elapsed = _run(cmd, ROOT, args.dry_run)
    results = [("快测", code, elapsed)]
    if run_pg:
        pg_code, pg_elapsed = _run(_pg_suite_cmd(args.verbose), ROOT, args.dry_run)
        results.append(("pg 技能契约测试", pg_code, pg_elapsed))
    return _summarize(results)


if __name__ == "__main__":
    sys.exit(main())

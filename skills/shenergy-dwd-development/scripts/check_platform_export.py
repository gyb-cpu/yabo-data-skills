#!/usr/bin/env python3
"""平台导出体检：建表工匠「字典（词根）」与「字段库」导出文件的离线检查。

为什么要它：`check_shenergy_artifacts.py` 的 SH-CSV-01~06 只校验 12 列字段对照表，
而表里的「中文名称（BI看）」本来就带快照原文编号，且检查器会先归一——带编号的中文名
可以合法通过全部检查，再原样灌进平台字段库。本脚本直接吃平台导出文件，在写入前
把这些形态问题拦住。

用法（在技能根目录）：
  python scripts/check_platform_export.py --kind dict  --json 字典导出.csv
  python scripts/check_platform_export.py --kind field --json 字段库导出.csv

规则：
  字典 SH-DICT-01 中文名含文档编号、分隔符或空词项（error）
       SH-DICT-02 同一英文词根出现在多行（error）
       SH-DICT-03 中文归一后重复（按 | 拆分逐词校验，error）
       SH-DICT-04 英文由已知词根拼接，疑似字段名混入词根（warn）
       SH-DICT-05 中文名含连字符等软分隔符（warn）
       SH-DICT-06 中文词根剥前缀后超过 4 字，疑似整字段名混入词根（warn）
  字段库 SH-FLD-01 中文名含文档编号或分隔符（error）
         SH-FLD-02 同一中文名对应多个英文，或存在完全重复行（error）
         SH-FLD-03 同一英文对应多个中文（error）
         SH-FLD-04 复合字段拆词退化、含不存在片段，或导出缺少拆词列（warn）
         SH-FLD-05 中文名含连字符等软分隔符（warn）

只使用 Python 3.10+ 标准库；不连接数据库、不访问网络。退出码：0=通过，1=规则错误，
2=用法或文件读取错误。列名按平台导出模板匹配，表头识别失败时报 SH-EXP-00 并退出。
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys

import name_norm

CN_ALIASES = ("中文词", "中文名", "中文名称", "中文", "cn", "cn_name")
EN_ALIASES = ("英文词根", "英文字段名", "英文名", "英文", "en", "en_name")
PARTS_ALIASES = ("拆词", "parts", "词根拆分")
HARD_SEPARATOR_RE = re.compile(r"[\s_＿]")      # 编号、下划线、空白：确定违规
SOFT_SEPARATOR_RE = re.compile(r"[·・\-－—]")    # 连字符类：存量常见，只提示
HEADER_NOTE_RE = re.compile(r"[（(][^）)]*[）)]")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DICT_ROOT_MAX_LEN = 4


def find_column(header: list[str], aliases: tuple[str, ...]) -> int | None:
    normalized = [name_norm.norm_cn(h) for h in header]
    for alias in aliases:
        key = name_norm.norm_cn(alias)
        if key in normalized:
            return normalized.index(key)
    stripped = [name_norm.norm_cn(HEADER_NOTE_RE.sub("", h)) for h in header]
    for alias in aliases:
        key = name_norm.norm_cn(alias)
        if key in stripped:
            return stripped.index(key)
    return None


def split_dict_terms(cell: str) -> list[str]:
    return [part.strip() for part in cell.split("|") if part.strip()]


def load_rows(path: str) -> tuple[list[str], list[tuple[int, list[str]]]]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header: list[str] = []
        indexed: list[tuple[int, list[str]]] = []
        for line_no, row in enumerate(reader, start=1):
            if not any(cell.strip() for cell in row):
                continue
            if not header:
                header = row
            else:
                indexed.append((line_no, row))
    return header, indexed


def has_doc_prefix(cn: str) -> bool:
    """文档大纲编号或业务编码前缀。"""
    return bool(name_norm.PREFIX_RE.match(cn))


def strip_doc_prefix(cn: str) -> str:
    return name_norm.LEADING_PUNCT_RE.sub("", name_norm.PREFIX_RE.sub("", cn)).strip()


def separator_level(cn: str) -> str | None:
    if HARD_SEPARATOR_RE.search(cn):
        return "error"
    if SOFT_SEPARATOR_RE.search(cn):
        return "warn"
    return None


def split_parts(cell: str) -> list[str]:
    return [p.strip() for p in re.split(r"[|/,、;；\s]+", cell) if p.strip()]


def is_composite_field(cn: str, en: str) -> bool:
    return ("_" in en) or (len(name_norm.norm_cn(cn)) > DICT_ROOT_MAX_LEN)


def check_dict(path: str) -> list[dict]:
    header, rows = load_rows(path)
    cn_i = find_column(header, CN_ALIASES)
    en_i = find_column(header, EN_ALIASES)
    if cn_i is None or en_i is None:
        return [{"rule": "SH-EXP-00", "level": "error", "line": 1,
                 "message": f"无法识别中文/英文列，表头为 {header}"}]
    findings: list[dict] = []
    by_en: dict[str, list[int]] = {}
    by_cn: dict[str, list[tuple[int, str]]] = {}
    en_set: set[str] = set()
    for line, row in rows:
        cn = row[cn_i].strip() if len(row) > cn_i else ""
        en = row[en_i].strip().lower() if len(row) > en_i else ""
        if en:
            en_set.add(en)
            by_en.setdefault(en, []).append(line)
        if not cn:
            continue
        terms = split_dict_terms(cn)
        if not terms:
            findings.append({"rule": "SH-DICT-01", "level": "error", "line": line,
                             "message": f"中文词 {cn!r} 缺少有效词项（仅含分隔符）"})
            continue
        for term in terms:
            if has_doc_prefix(term):
                findings.append({"rule": "SH-DICT-01", "level": "error", "line": line,
                                 "message": f"中文词 {term!r} 含文档大纲编号或业务编码前缀，写入平台前必须去掉"})
            sep = separator_level(term)
            if sep == "error":
                findings.append({"rule": "SH-DICT-01", "level": "error", "line": line,
                                 "message": f"中文词 {term!r} 含下划线或空白，词根字典不得带分隔符"})
            elif sep == "warn":
                findings.append({"rule": "SH-DICT-05", "level": "warn", "line": line,
                                 "message": f"中文词 {term!r} 含连字符，确认是否为业务原名"})
            clean = strip_doc_prefix(term)
            if CJK_RE.search(clean) and len(clean) > DICT_ROOT_MAX_LEN:
                findings.append({"rule": "SH-DICT-06", "level": "warn", "line": line,
                                 "message": f"中文词根 {clean!r} 超过 {DICT_ROOT_MAX_LEN} 字（共 {len(clean)} 字），疑似整字段名混入词根字典"})
            norm_term = name_norm.norm_cn(term)
            if norm_term:
                by_cn.setdefault(norm_term, []).append((line, term))
    for en, lines in by_en.items():
        if len(lines) > 1:
            findings.append({"rule": "SH-DICT-02", "level": "error", "line": lines[1],
                             "message": f"英文词根 {en!r} 出现在多行（第 {lines} 行），应合并为一行的 cn_list"})
    for key, items in by_cn.items():
        if len(items) > 1:
            findings.append({"rule": "SH-DICT-03", "level": "error", "line": items[0][0],
                             "message": f"中文词归一后重复：{key!r} 见第 {[line for line, _ in items]} 行"})
    for line, row in rows:
        en = row[en_i].strip().lower() if len(row) > en_i else ""
        parts = [p for p in en.split("_") if p]
        if len(parts) > 1 and all(p in en_set for p in parts):
            findings.append({"rule": "SH-DICT-04", "level": "warn", "line": line,
                             "message": f"英文 {en!r} 由已知词根 {'+'.join(parts)} 拼接，疑似字段名混入词根字典"})
    return findings


def check_field(path: str) -> list[dict]:
    header, rows = load_rows(path)
    cn_i = find_column(header, CN_ALIASES)
    en_i = find_column(header, EN_ALIASES)
    parts_i = find_column(header, PARTS_ALIASES)
    if cn_i is None or en_i is None:
        return [{"rule": "SH-EXP-00", "level": "error", "line": 1,
                 "message": f"无法识别中文/英文列，表头为 {header}"}]
    findings: list[dict] = []
    if parts_i is None:
        findings.append({"rule": "SH-FLD-04", "level": "warn", "line": 1,
                         "message": "导出文件缺少拆词（parts）列，未校验拆词一致性；建议导出包含拆词列后复检"})
    by_cn: dict[str, list[tuple[int, str, str]]] = {}
    by_en: dict[str, list[tuple[int, str, str]]] = {}
    for line, row in rows:
        cn = row[cn_i].strip() if len(row) > cn_i else ""
        en = row[en_i].strip().lower() if len(row) > en_i else ""
        if not cn:
            continue
        if has_doc_prefix(cn):
            findings.append({"rule": "SH-FLD-01", "level": "error", "line": line,
                             "message": f"中文名 {cn!r} 含文档大纲编号或业务编码前缀，写入平台前必须去掉"})
        sep = separator_level(cn)
        if sep == "error":
            findings.append({"rule": "SH-FLD-01", "level": "error", "line": line,
                             "message": f"中文名 {cn!r} 含下划线或空白，字段库中文名不得带分隔符"})
        elif sep == "warn":
            findings.append({"rule": "SH-FLD-05", "level": "warn", "line": line,
                             "message": f"中文名 {cn!r} 含连字符，确认是否为业务原名"})
        norm_key = name_norm.norm_cn(cn)
        if en:
            if norm_key:
                by_cn.setdefault(norm_key, []).append((line, cn, en))
            by_en.setdefault(en, []).append((line, cn, en))
        if parts_i is not None and len(row) > parts_i:
            cell = row[parts_i].strip()
            parts = split_parts(cell)
            if parts:
                if parts == [cn] and is_composite_field(cn, en):
                    findings.append({"rule": "SH-FLD-04", "level": "warn", "line": line,
                                     "message": f"{cn!r} 的拆词退化为整名一段，建表面板无法用它组合字段"})
                elif parts != [cn]:
                    ghost = [p for p in parts if p and p not in cn]
                    if ghost:
                        findings.append({"rule": "SH-FLD-04", "level": "warn", "line": line,
                                         "message": f"{cn!r} 的拆词含中文名里不存在的片段：{ghost}"})
    for key, items in by_cn.items():
        ens = {en for _, _, en in items}
        if len(ens) > 1:
            findings.append({"rule": "SH-FLD-02", "level": "error", "line": items[0][0],
                             "message": f"中文名归一后重复且英文不同：{key!r} → {sorted(ens)}（第 {[l for l, _, _ in items]} 行）"})
        elif len(items) > 1:
            findings.append({"rule": "SH-FLD-02", "level": "error", "line": items[1][0],
                             "message": f"字段库存在完全重复行：{key!r} → {next(iter(ens))!r}（第 {[l for l, _, _ in items]} 行）"})
    for en, items in by_en.items():
        cns = {cn for _, cn, _ in items}
        if len(cns) > 1:
            findings.append({"rule": "SH-FLD-03", "level": "error", "line": items[0][0],
                             "message": f"英文 {en!r} 对应多个中文名：{sorted(cns)}（第 {[l for l, _, _ in items]} 行）"})
    return findings


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8")
            except Exception:
                pass
    parser = argparse.ArgumentParser(
        description="建表工匠字典/字段库导出 CSV 离线体检（不连库、不联网）。"
    )
    parser.add_argument("--kind", required=True, choices=("dict", "field"))
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出体检结果")
    parser.add_argument("path", help="平台导出 CSV 文件路径")
    args = parser.parse_args(argv)
    try:
        findings = check_dict(args.path) if args.kind == "dict" else check_field(args.path)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"读取文件失败：{exc}", file=sys.stderr)
        return 2
    findings.sort(key=lambda f: (f["line"], f["rule"]))
    errors = [f for f in findings if f["level"] == "error"]
    payload = {
        "ok": not errors,
        "kind": args.kind,
        "file": args.path,
        "summary": {"error": len(errors), "warn": len(findings) - len(errors)},
        "findings": findings,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
    else:
        status = "通过" if not errors else f"失败（error={len(errors)}, warn={len(findings) - len(errors)}）"
        print(f"[{args.kind}] {args.path}: {status}")
        for item in findings:
            print(f"  L{item['line']} [{item['level']}] {item['rule']}: {item['message']}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

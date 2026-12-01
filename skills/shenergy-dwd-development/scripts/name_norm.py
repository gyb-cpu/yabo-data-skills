#!/usr/bin/env python3
"""BI看 指标中文名的归一化与近名归组。

BI看 的「数据项名称」常混入文档大纲编号（`3、`、`1.1`、`0202`）、分隔符（`_`、`-`）
和空白，同一个指标因此写成多个名字；按字面去重会把它们当成不同指标，进而在建表工匠
字段库里补出多条近似重复词条。本模块只做归一与归组，不改写业务名。

两个出口，用途不同：
  - `duplicate_cn_groups`：同一目标表内归一后重名，是确定的冲突，由 `SH-CSV-05` 报错；
  - `alias_candidate_groups`：忽略目标表、只看归一名字的近似候选，供人工按粒度、来源和
    算式确认（跨表或目标表未定时不能自动判为重复）。

只使用 Python 3.10+ 标准库；不连接数据库、不访问网络。

shortcut: 只剥大纲编号（`1.1`/`3、`）、短数字码（`0202`/`0301`）和长位码；年份前缀
（`2026年度电量`）与型号数字（`220kV`）不剥。升级时机：出现更多以数字开头且数字本身
带业务含义的指标名。
"""

from __future__ import annotations

import re
import unicodedata

PREFIX_RE = re.compile(
    r"^\d{1,2}(?:\.\d{1,2})+"  # 1.1 / 2.3
    r"|^\d{1,2}[、,，.．:：)）]"  # 3、/ 03.
    r"|^\d{2,4}(?!年)(?=[\u4e00-\u9fff])"  # 0202 / 0301 / 03（年份不剥）
    r"|^\d{5,}(?=\D)"  # 01020203 位码
)
LEADING_PUNCT_RE = re.compile(r"^[、,，.．:：;；)）\]]+")
SEPARATOR_RE = re.compile(r"[\s_＿·・\-－—]+")
PENDING_TABLE = {"", "待确认"}


def norm_cn(name: str) -> str:
    """归一后的业务名：全半角折叠、去大纲编号与残留标点、去分隔符和空白、小写。"""
    text = unicodedata.normalize("NFKC", str(name or "")).strip()
    text = LEADING_PUNCT_RE.sub("", PREFIX_RE.sub("", text))
    return SEPARATOR_RE.sub("", text).lower()


def _collect(
    rows: list[list[str]], table_index: int, cn_index: int
) -> dict[str, list[tuple[int, str, str]]]:
    groups: dict[str, list[tuple[int, str, str]]] = {}
    for offset, row in enumerate(rows):
        if len(row) <= max(table_index, cn_index):
            continue
        cn = row[cn_index].strip()
        key = norm_cn(cn)
        if key:
            groups.setdefault(key, []).append((offset + 2, row[table_index].strip(), cn))
    return groups


def duplicate_cn_groups(
    rows: list[list[str]], table_index: int = 0, cn_index: int = 4
) -> dict[str, list[int]]:
    """同一目标表内归一后重名，返回出现多于一次的组合及其行号。

    `rows` 按 12 列契约表头之后的物理行顺序传入，行号从 2 起算。不同目标表可以有
    同名指标（同一指标在不同表分表建），因此分组键包含目标表；目标表未定的行不判定。
    """
    groups: dict[tuple[str, str], list[int]] = {}
    for key, items in _collect(rows, table_index, cn_index).items():
        for line, table, _ in items:
            if table not in PENDING_TABLE:
                groups.setdefault((table, key), []).append(line)
    return {
        f"{table} / {cn}": lines
        for (table, cn), lines in groups.items()
        if len(lines) > 1
    }


def alias_candidate_groups(
    rows: list[list[str]], table_index: int = 0, cn_index: int = 4
) -> dict[str, list[str]]:
    """归一后同名但写法不同的候选，供人工确认，不判为重复。

    跨表同名与目标表未定都会命中：同一指标在不同表分表建属正常，因此这里只提示、
    不报错。每组列出全部写法及所在行，确认为同一指标后再决定合并或分表。
    """
    return {
        key: [f"第{line}行 {table or '<目标表未定>'} / {cn}" for line, table, cn in items]
        for key, items in _collect(rows, table_index, cn_index).items()
        if len({cn for _, _, cn in items}) > 1
    }

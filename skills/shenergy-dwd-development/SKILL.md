---
name: shenergy-dwd-development
version: 1.0.0
description: 当用户按省份与业态开展申能 DWD 开发、迁移或存量维护时使用，支持 bootstrap（首版 DDL 与函数初稿）、full 与 maintenance 模式，串联 BI看口径、建表工匠、DDL、计算脚本与验收交接。仅编写或审查独立 PostgreSQL 函数时不用于本技能，直接使用 pg-function-craft。
---

# 申能省份 DWD 开发

## 先判定模式

开始任何操作前先判定模式，判定规则见 [首次开发](references/首次开发.md) §1：

- **`bootstrap`（首次开发）**：目标库还没有源表。只读 [首次开发](references/首次开发.md) 及其点名资料（含 [建表工匠操作](references/建表工匠操作.md)），走完 5 步后跑 `--kind bootstrap` 停止，不执行阶段 6–9。
- **`full`（源表已同步）**：执行完整阶段 1–9，保证目标表数据准确。
- **`maintenance`（存量维护）**：目标表已存在，按阶段流程执行，业务列名以现库为准。

提示词与库内实况冲突时停止并报告，不自行切换模式。

### 参考文档路由

- 主流程与门禁：[流程与门禁](references/流程与门禁.md)
- 建表工匠端到端操作：[建表工匠操作](references/建表工匠操作.md)（阶段 3 与 `bootstrap` 步骤 3 唯一入口）
- 产物与 Spec 契约：[产物契约](references/产物契约.md)
- 函数工程与验收规范：[函数与验收](references/函数与验收.md)（冲突层级见 §2.10）
- 平台与数据库配置：[连接配置](references/连接配置.md)（以随包 `.env.example` 配置运行环境）

具体省份、业态、业务表、源表与字段以当次资料及实查为准，不把历史案例复制成当前事实。

### 不可自行发挥的硬约束

- **时段方向与骨架**：涉及 `timeperiod` 的表须展开为 96 点（24→96 电量 `/4.0`、电价沿用），禁用 `_d24`，严禁 96 点源先降采样为 24 点再展开回 96 槽；时段骨架只能取自 `dim.dim_timeperiod_change`，禁止 `generate_series` 自造（[函数与验收](references/函数与验收.md) §2.1）。
- **稀疏增量**：按 `update_time` 水位线收 `date[]` 变化集合，删除与重算同集合，禁止扩成 `min/max` 区间；推导 `v_changed_dates` 时禁止过滤 `deleted = 0`（§2.4）。
- **返回契约与既有兼容**：新建 DWD 函数用 `RETURNS integer` 返回 `v_rows integer`（`-1参数异常, >=0影响行数`）；既有函数保留 `RETURN -1`、异常包装、头部字段与观测点，不得把 `RETURN -1` 改为 `RAISE EXCEPTION`（§2.3、§2.5、§2.8）。
- **参数校验与函数体精简**：入口只校验 `p_flag`（非 `0`/`1` 或 `NULL` 时 `RETURN -1`），不写其余参数校验与业务数据质量诊断告警（如未映射主体计数告警、源表存在性探测），保留 `p_flag = 0` 增量空集合早退及表达式内 `nullif`/`WHERE` 过滤（[函数与验收](references/函数与验收.md) §2.6）。
- **函数头与排版**：函数头须写在 `AS $function$` 之后、`DECLARE`/`BEGIN` 之前并采用八字段块注释（§2.8）。`pg-function-craft` 的 F-32 只校验同层列表项，不要为过检把跨行表达式压成超长单行。

## 阶段硬约束与脚本速查表

下表命令在对应技能根目录加 `python scripts/` 前缀执行；`bootstrap` 结束时运行 `python scripts/check_shenergy_artifacts.py --kind bootstrap --json <省份业态目录>`。

### 阶段 1–4：口径、探源、平台与 DDL

| 阶段 | 核心硬约束 | 离线脚本 |
|---|---|---|
| 1 口径 | 只读 `BI看` A–H/L；先归一去重，`cn_duplicates` 空 | `parse_bi_snapshot.py <xlsx> --out-csv <csv> --json` |
| 2 探源 | 具名源逐表登记；查粒度、空值、`update_time`/`deleted` | 按授权只读探源，缺口记待确认 |
| 3 平台 | 按 [建表工匠操作](references/建表工匠操作.md) 复用/补词根/0 未找到 | `check_platform_export.py --kind dict\|field --json <csv>` |
| 4 DDL | 禁 `_d24`；`numeric(20,6)`；`ext_1..10`+`updated_time` 最末 | `check_shenergy_artifacts.py --kind spec --json <spec>` 与 `--kind ddl --spec <spec> --json <ddl>` |

### 阶段 5–9：函数、部署、验收与交付

| 阶段 | 核心硬约束 | 离线脚本 |
|---|---|---|
| 5 函数 | 必调 `pg-function-craft`；禁 `ext_1..10`；`INC-07` | `check_shenergy_artifacts.py --kind func --with-pg-checker --spec <spec> --json <func.sql>`（联动 `scripts/check_sql_output.py --json`） |
| 6 部署 | 查覆盖并备份；分回滚、`p_flag=1`/`0` | `generate_validation_sql.py --kind compile --spec <spec>` |
| 7 验收 | 三层对账、24→96 守恒、抽样与缺失五态 | `generate_validation_sql.py --kind reconcile\|sample\|missing --spec <spec>` |
| 8 血缘 | 两张血缘表 8 项校验与回滚 | `generate_validation_sql.py --kind blood --spec <spec>` |
| 9 交付 | 五维审查、P0 清单与留痕 | `check_shenergy_artifacts.py --kind csv\|report --json <file>` 与 `verify_offline.py --json` |

## 输入与边界

- 先确认省份、业态、工作区、任务日期、已有对象与授权范围；凭据只按需从本地配置读取，禁止输出或写入交付物。
- 按 `observed`、`inferred`、`unverified` 区分已证事实、推断与未验证项，标注文件行号或单元格；旧导出不替代当次现库查询。
- 严格遵守本次离线、只读或写授权边界，未经授权不写库、不改平台；区分本地候选、事务回滚、已部署与已验收，不以静态通过代替运行通过。

## 目录和交付物

`bootstrap` 只产出 [首次开发](references/首次开发.md) §4 的固定文件；`full` 与 `maintenance` 按 [产物契约](references/产物契约.md) 在 `<省份业态>/` 下按需创建 `README.md`、`参考资料/`、`DDL/`、`计算脚本/`、`复核验证/`，不预建空 SQL 冒充完成，历史快照保留原件不覆盖。

## 阶段流程与门禁

### 阶段 1–4：口径、探源、建表工匠与 DDL

1. **口径确认（SOP §1）**：只用任务当天快照的 `BI看`，按 A 列筛选省份与业态，用 `scripts/parse_bi_snapshot.py` 物理忽略 I/J/K 并展开合并单元格。指标名先经 `scripts/name_norm.py` 归一再去重，`cn_duplicates` 须为空；跨表同名按 `cn_alias_candidates` 逐组确认。产出对照表 MD/CSV 与待确认清单，运行 `--kind csv --json` 校验。
2. **源库探查与映射（§2）**：逐表登记 L 列具名源与额外依赖，按授权只读核查类型、范围、NULL/0、`update_time`、`deleted`、时段数、主体映射与一对多；不可访问则标待核，L 空白不视作完成。
3. **命名与建表工匠（§3）**：严格按 [建表工匠操作](references/建表工匠操作.md) Step 0–5 执行——离线导出体检 → 归一中文名 → 字段列表查复用 → 缺失新增字段（词根全命中拼名过核验闸后人工确认复用；缺词根先查重补词根再重拼，禁自动拆词兜底）→ 补齐信息并回读 → 建表面板填表至 0 个未找到、留档原始 DDL 并复查重复组（未授权或不可用时停在候选名）。**目标表已存在时，业务列名以既有列名为准**；改名属破坏性变更，须单独列影响面并获授权。
4. **建表 DDL 与 Spec（§4）**：衔接 [建表工匠操作](references/建表工匠操作.md) Step 6 与 [流程与门禁](references/流程与门禁.md) §4 生成 PG DDL（直出 PG 则纠偏类型/注释/`SET` 头，MySQL 方言则机械转换），保留 `BI看` 原文作 `COMMENT ON COLUMN`；量值列一律 `numeric(20,6)`，年月 `varchar(10)`，末尾为 `ext_1`–`ext_10` 与 `updated_time`。`ext_1`–`ext_10` 不进入计算脚本的 `INSERT` 或 `SELECT`。已有数据表禁止 `DROP`。建表后沉淀 `<目标表名>_spec.json` 并运行 `--kind spec` 与 `--kind ddl --spec` 检查。

### 阶段 5–9：计算脚本、部署、验收与交付

5. **计算脚本（§5）**：
   - **必调协同与双检**：写函数前必调 `pg-function-craft`（传入 `<目标表名>_spec.json` 与 §2.10 Profile）；交付前必须运行一键双检 `scripts/check_shenergy_artifacts.py --kind func --with-pg-checker --spec <spec.json> --json <func.sql>`（联动 `scripts/check_sql_output.py --json`）并留存输出，再做数据库编译验证（`generate_validation_sql.py --kind compile`）。两项检查器为必调项，包外 `sqlglot`/`sqlfluff` 才可选；依赖缺失则阻塞函数阶段。
   - **实现硬契约**：函数头位于 `AS $function$` 之后（§2.8）；入口仅校验 `p_flag`（不写其余参数校验、92 天保护及未映射主体告警等业务数据诊断判断，保留增量空集合早退与 `nullif`/`WHERE` 过滤），落实电价不补零、无源列 `NULL::numeric(20,6)` 与月表 `YYYY-MM` 比较（§2.6、§2.7）；96 点取 `dim.dim_timeperiod_change` 且 24→96 量值守恒（96 点源直传禁先降维再升维）；过滤下推至 `UNION ALL` 各分支内部，独立业务域单元先对齐目标主键粒度再平铺关联，大辅助表（如合同基础信息表）去重前按窗口或驱动键半连接裁剪；未确认替换禁自造回退源、同一业务分类单点归类、下线字段跨脚本/DDL/血缘全链路清理；复杂派生公式上方写单行中文算式，最终 `INSERT`/`SELECT` 逐列中文注释与 DDL/血缘一致（§2）。稀疏增量用 `date[]` 且推导不过滤 `deleted = 0`；`p_flag = 0` 不得当全量，首次先跑 `p_flag = 1`。不写 `ext_1`–`ext_10` 及占位列。
6. **运行与回填（§6）**：仅在授权环境执行；重跑前核查覆盖、一对多并备份区间，准备回滚；分别记录部署、事务回滚试跑、首次全量与日常增量结果，不凭返回 0 判成功。
7. **验收对账（§7）**：按同口径执行总量→分日→分主体三层双向差集对账（期望 0）、24→96 日量守恒、三类抽样（样本不足标 `SAMPLE_NOT_READY`）、缺失五态与幂等检查；可用 `generate_validation_sql.py` 生成模板，未执行标未验证。
8. **血缘登记（§8）**：核实 `dim.dim_dictionary_blood` 与 `dim.dim_dictionary_blood2` 实际结构与范围，获授权后成对写入并运行 8 项校验与精确回滚准备，不套用他省历史批次或列数。
9. **评审交付（§9）**：完成五维审查、结果级双向差集等价验证、语义与排版变更分离及 P0 清单；单列已回退近似列；更新 README，运行 `--kind report --json` 与 `verify_offline.py --json` 留痕。

## 执行与交付契约

每阶段固定汇报 `artifacts`（路径与状态）、`gates`（通过/阻塞/未验证及证据）、`open_questions`（缺口及影响）、`next`（后续动作与所需授权）。当期表头、最新用户要求、项目规范与已验证现库优先于历史模板；无法消解的冲突记录并停止相关实现。

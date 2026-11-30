# AGENTS.md

本仓库发布两个 Agent 技能包：`skills/pg-function-craft`（PG 函数产出与只读检查）和
`skills/shenergy-dwd-development`（神能源 DWD 开发流程）。`tests/` 是两个技能包唯一的
回归验证，`.github/workflows/ci.yml` 在 push/PR 上跑门禁。

本文件只做路由与红线，不抄写规则细节：每条规则只有一处来源，改之前先读来源。

## 先读什么

| 你要做的事 | 先读 |
| --- | --- |
| 了解仓库提供什么、怎么安装、版本号 | `README.md` |
| 改/加测试，确认每条测试锁定哪条规则 | `tests/README.md` |
| 改某条业务规则文本 | 对应技能 `SKILL.md` 的「参考文档路由」表 → 指向的 `references/` 文件 |
| 改检查器、生成器、校验脚本 | 对应技能 `scripts/`；规则 ID 与判定口径以 `references/` 为准 |
| 发版（版本号、CHANGELOG、封面） | `README.md` §技能修改与发版约定 |
| 排查门禁为什么红 | `scripts/check.py` 输出的失败步骤 → `tests/README.md` 对应行 → 该测试注释 |
| 看某个技能对外承诺了什么 | 该技能 `SKILL.md` 的 frontmatter `description` 与正文首节 |

## 硬规则

1. **版本三处同步**：`skills/*/SKILL.md` frontmatter 的 `version`、该技能 `CHANGELOG.md`
   顶部条目、根 `README.md` 技能表与封面 `assets/yabo-data-skills-hero.svg` 的版本文案必须
   一致；递增级别按 `README.md` §技能修改与发版约定。`tests/test_doc_contract.py` 会拦截。
2. **离线可跑**：技能脚本与仓库测试只用 Python 标准库，不连数据库、不访问网络、不执行 SQL；
   不要往技能目录引入 `psycopg`、`requests`、`httpx` 等依赖。`verify_offline.py` 与既有测试守这条。
3. **不带凭据与语料**：仓库只允许无凭据模板（`.env.example`）；真实连接配置、账号密码、token、
   开发语料、样例库导出一律不得提交。`.env` 已被忽略。
4. **安装形态稳定**：目录名等于 `SKILL.md` 的 `name`；`description` 必填；`assets/`、
   `references/`、`scripts/` 结构完整。`verify_offline.py` 会检查，不要为省事删目录或改名。
5. **单源维护**：同一条规则只写一处，别处链接过去。改 `references/` 后跑 `--changed`；
   `tests/README.md` 的职责表必须登记每个 `tests/test_*.py`。
6. **文件规模棘轮**：新代码文件不超过 400 行；存量超限文件见
   `tests/test_file_size_ratchet.py` 的冻结清单，只允许缩小，不允许变大。
7. **不提交生成物**：`__pycache__/`、`.pytest_cache/` 已在 `.gitignore`，不要手工加回。

## 常用入口

```bash
python scripts/check.py --changed           # 快测：按 git 改动缩圈，目标 20 秒内
python scripts/check.py --changed --dry-run # 只看会跑哪些测试
python scripts/check.py --full              # 全量：根 tests + pg 技能契约测试
python scripts/check.py --gate              # 门禁：全量 + 两个技能 verify_offline
```

Python 3.10+ 即可，无第三方依赖。CI 在 Linux 3.10/3.12 与 Windows 3.12 上跑 `--gate`；
本地门禁绿了再推。

## 提交前自查

- `git status --short` 干净：没有探针脚本、临时 SQL、导出的语料或 `__pycache__`。
- 改动落在测试射程内：`python scripts/check.py --changed --dry-run` 能看到命中的模块。
- 碰了规则文本、技能脚本或文档契约：`python scripts/check.py --gate` 必须绿。
- 碰了版本相关文件：`SKILL.md` frontmatter、`CHANGELOG.md`、README 技能表、封面 SVG 四处一起改，
  并逐级判断 PATCH/MINOR/MAJOR。
- 新增 `.py` 文件：≤400 行、只用标准库、测试不写仓库、不留 TODO 注释。

## 开发约定（yabo-dev）

- 快测：`python scripts/check.py --changed`
- 重测：`python scripts/check.py --full`
- 门禁：`python scripts/check.py --gate`
- 高风险：`skills/*/scripts/`、`skills/*/references/`、`skills/*/SKILL.md`、`skills/*/CHANGELOG.md`、`README.md`、`assets/`、`.github/workflows/`
- 禁改：`**/__pycache__/**`、`.pytest_cache/**`
- 文件上限：`400`

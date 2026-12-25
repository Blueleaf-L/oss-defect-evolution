# 基于 Git 底层对象的 Python 开源库缺陷修复演化分析

《开源软件基础》课程大作业（2026）。用 Python + git 命令行，对 Flask 和 requests 两个流行 Python 开源库的完整提交历史做定量分析：**修复类提交占比怎么变、一个缺陷被改了多久才修好、bug 爱扎堆在哪些文件、修复力量有多集中、发版后是否出现修复高峰**。

- 课程：开源软件基础
- 指导教师：任志磊
- 姓名：李兢业　班级：软件2408　学号：20242081549
- 组员：李兢业（仅此一人）
- 仓库：<https://github.com/Blueleaf-L/oss-defect-evolution>
- 数据来源：<https://github.com/pallets/flask>、<https://github.com/psf/requests>（仅用于本地分析，未复制其源码进本仓库）

## 一、数据模型与存储

核心实体为 `src/model.py` 中的不可变数据类 `CommitRecord`（仓库名、提交哈希、作者、日期、时间戳、提交说明、是否修复提交、所改源码文件）；存储模块 `src/storage.py` 将全部提交记录写入 SQLite 数据库 `data/commits.db` 的 `commits` 表，以 `(repo, commit_hash)` 为联合主键。数据库由流水线首次运行 `collect` 步骤时生成（8717 行），可随时重建。

## 二、目录结构

```
oss_assignment/
├── src/                    # 分析器源码
│   ├── model.py            # 提交记录实体 CommitRecord
│   ├── classify.py         # 修复提交判定规则（关键词 + 噪声词 + 源码路径）
│   ├── git_reader.py       # subprocess 调 git log/for-each-ref；icontract 契约
│   ├── blame_analysis.py   # git diff + git blame 回溯缺陷引入时间
│   ├── metrics.py          # 修复占比、热点文件、作者集中度、发版窗口、潜伏时长汇总
│   ├── storage.py          # SQLite 存储（表 commits）
│   ├── plotting.py         # matplotlib 生成 5 张图
│   ├── config.py           # 路径与仓库配置
│   └── pipeline.py         # 命令行入口 collect → blame → analyze
├── tests/test_oss_miner.py # 20 个 unittest 用例（含临时玩具仓库夹具）
├── figures/                # fig1 ~ fig5 论文插图
├── data/                   # commits.db、指标 CSV、summary.json、覆盖率报告
├── requirements.txt
└── README.md
```

## 三、指标口径（大白话）

1. **修复提交**：同时满足三条——提交说明首行含 `fix/bug/crash/regression/hotfix`、不含 `typo/docs/lint/typing/build/ci/test` 等噪声词、且改动里至少有一个源码根目录下的 `.py` 文件（Flask：`flask/` 与 `src/flask/`；requests：`requests/` 与 `src/requests/`）；`tests/`、`testsuite/` 目录与 `test_*.py` 属于测试文件，不算源码。只统计非合并提交（`--no-merges`）。
2. **逐年修复占比**：某年修复提交数 ÷ 该年非合并提交总数。
3. **发版后 30 天修复强度**：对每个版本标签 t，统计 `[t, t+30天)` 内的修复提交；倍数 =（窗口内日均修复数）÷（全期日均修复数）。标签较密时窗口会重叠，因此总命中数只作参考，主要看倍数。
4. **缺陷潜伏时长**：对每条修复提交，用 `git diff -U0` 找出被删/改掉的旧代码行，用 `git blame --line-porcelain` 在父提交上回查这些行“上一次被改”的时间和提交 → 潜伏天数 = 修复提交时间 − 来源提交时间。每条修复提交先取其所改行的中位数，再对全部修复提交取中位数。这是对“缺陷何时引入”的**下界近似**（行被重构过时会归到重构提交）。
5. **热点文件**：修复提交改动次数最多的源码文件；把 Flask/requests 历史迁到 `src/` 布局前的旧路径去掉 `src/` 前缀合并统计。
6. **作者集中度**：修复提交按作者计数，Top1/Top5 占比；总线因子 = 累计覆盖 50% 修复提交所需的最少作者数。

## 四、怎么运行

```bash
python -m venv pyenv
pyenv/Scripts/python -m pip install -r requirements.txt
# 先把两个仓库完整历史克隆到 repos/（不能用 --depth 浅克隆）
git clone https://github.com/pallets/flask.git repos/flask
git clone https://github.com/psf/requests.git repos/requests
# 一键跑完整流水线（约 1 分钟）
pyenv/Scripts/python -m src.pipeline all
# 跑测试 + 覆盖率
pyenv/Scripts/python -m coverage run --source=src -m unittest discover -s tests
pyenv/Scripts/python -m coverage report -m
```

## 五、当前实测结果（2026-12-16，真实运行产出）

### 数据规模
| 仓库 | 时间范围 | 非合并提交 | 修复提交 | 修复占比 |
|---|---:|---:|---:|---:|
| Flask | 2010-04-06 ~ 2026-10-30 | 3832 | 159 | 4.15% |
| requests | 2011-02-13 ~ 2026-12-03 | 4885 | 291 | 5.96% |

### 主要指标
| 指标 | Flask | requests |
|---|---:|---:|
| 发版后 30 天修复强度（均值 / 中位数，相对全期） | 2.13× / 1.25×（69 个标签） | 2.80× / 2.24×（162 个标签） |
| 每条修复提交的中位潜伏时长（天） | 170.6（Q1 12.8，Q3 618.4） | 37.7（Q1 0.9，Q3 241.6） |
| 进入潜伏统计的修复提交 / 缺陷行样本 | 144 条 / 615 行 | 258 条 / 1701 行 |
| 修复作者数 / Top1 占比 / 总线因子 | 72 人 / 34.0%（Armin Ronacher） / 4 人 | 137 人 / 25.4%（Kenneth Reitz） / 11 人 |
| 第一热点文件（被修复提交改动次数，占比） | `flask/app.py` 51 次（32.1%） | `requests/models.py` 113 次（38.8%） |

### 质量保障（真实运行数字）
- 单元测试：20 个用例全部通过（`unittest`）。
- 覆盖率（`coverage`）：总计 76%；核心模块 91%–100%（`classify`、`model`、`storage` 100%，`metrics` 98%，`plotting` 99%）；`pipeline.py` 命令行胶水层 0%，由端到端运行验证。
- blame 回溯：Flask 289 次调用、requests 657 次调用，失败 0 次。

## 六、课程工具对应

| 课程内容 | 本项目用法 |
|---|---|
| `git log` / 分支合并 / `cat-file` 等 Git 底层 | `subprocess.run` 调 `git log --numstat`、`git rev-list --parents`、`git diff -U0`、`git blame --line-porcelain`、`git for-each-ref` |
| `icontract` 契约 | `git_reader.run_git`、`read_commits`、`read_tags`、`blame_analysis.blame_origins` 等函数用 `@require/@ensure` 写明前置/后置条件 |
| `unittest` + 自写 `testloader` 的思路 | `tests/` 用 `unittest` 组织 20 个用例；仿 `populate.sh` 造一个提交时间已知的玩具仓库作为测试夹具 |
| `coverage` | 实测覆盖率并留存报告 `data/coverage_report.txt` |
| `matplotlib` / `jupyter` / 可视化 | 5 张论文插图；数据以 CSV/JSON 落盘可复查（可视化在 notebook/报告阶段使用） |

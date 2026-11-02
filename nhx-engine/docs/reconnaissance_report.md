# Reconnaissance Report — NHX Research Engine Foundation (Milestone 01)

> 生成：2026-11-02 · 分支 `main` @ `3e3d0d9` · 只读盘点（未改写任何源资产）

## 1. 仓库现状

- **分支/提交**：`main`，HEAD `3e3d0d9`（v20.3/v20.4 盲法闭环 + DeepSeek 执行档对照提交）。
- **语言/运行时**：Python 3.12.9；工具链已具备 `pydantic 2.13.5`、`jsonschema 4.26.0`、`pytest 7.4.3`（均可直接用于 Milestone 01）。
- **无既有工程框架**：全仓无 `pyproject.toml`/`setup.py`/`pytest.ini`/`conftest.py`；评估口径散落在各 `blind法对照实验/*/harness/score_*.py`（ad-hoc 脚本，无共享包、无契约测试）。

## 2. 版本分叉矩阵（Skill 目录 = 历史快照，全部视为只读）

| 目录 | 状态 |
|---|---|
| `doubao-acupuncture-diagnosis/` | 现行（v20.2 条文态；含 v20.3/v20.4 回滚变更记录） |
| `doubao-acupuncture-diagnosis_v10` … `_v14r7`（10 个） | 历史 Skill 快照，冻结 |
| `_backup/`、`_archive/`、`_blind_bundle_out/` | 快照/生成物（`_blind_bundle_out/` 已 gitignore） |

**版本真源（source-of-truth）**：`doubao-acupuncture-diagnosis/SKILL.md` 为现行条文；各 `_gold_results*.pkl` 为金标准真源；`_blind93v14r5_results.json` 为历史 as-run 真源。

## 3. 现有 schema / 数据模型 / 导入 / 评估 / 测试

- **数据模型**：无统一 Pydantic/JSON Schema；五类核心实体（Case / KnowledgeItem / Evidence / ReasoningResult / RunManifest）尚未形式化。
- **导入脚本**：各 harness 的 `build_harness*.py` 是"构建盲法包"（复制 Skill + 逐案渲染 prompt），**不是**标准化资产导入器。
- **评估脚本**：`score_blind_runs.py` / `score_v20_4.py` / `score_deepseek_four_batch.py` / `score_group_hit.py`（口径一致：`benchmark_v2/canonical_scorer.py::normalize_units` + F1）。
- **测试**：无 pytest 套件；仅有脚本内 assert。

## 4. 冻结资产与敏感数据

- **冻结（默认只读，导入前后 SHA-256 必须不变）**：全部 Skill 快照目录、`_gold_results93v2.pkl`、`_blind93v14r5_results.json`、86 案 runs/、历次 score.txt、`canonical_scorer.py`。
- **敏感数据**：无个人患者标识；病例均为脱敏症状串。冻结数据集**不得**用于调参追分（§33 + handoff 约束 4）。

## 5. 最小实施计划与风险

**计划**（对应 `docs/implementation_plan.md` Stage 0–4）：
1. Stage 0：本报告 + SHA-256 清单（`data/manifests/legacy_assets.sha256`）+ `ADR-001`。
2. Stage 1：`src/nhx/domain/` 五类 Pydantic 模型 + JSON Schema（Draft 2020-12），稳定 ID + 来源层级 + 不确定性字段。
3. Stage 2：只读、dry-run 默认的 legacy 导入器（Markdown/JSON/pkl 三类实际格式），源文件绝不写回，幂等。
4. Stage 3：完整性审计器（重复 ID / 断链引用 / 枚举漂移 / 源哈希漂移），产 JSON + Markdown 报告。
5. Stage 4：pytest（正常/缺字段/重复 ID/断链/非法枚举/中文路径/重复导入 + 源文件不变证明）+ CLI（`nhx ...`）+ README。

**风险**：
- **中文路径**：仓库大量中文目录名（`blind法对照实验/…`）；导入器与测试须用 `pathlib` 全程 UTF-8，避免 shell 编码坑（既往 PowerShell `ConvertFrom-Json` 已多次踩坑）。
- **pkl 依赖内部 pickle 结构**：`_gold_results93v2.pkl` 的 schema（`case_ids`/`results`/`gold_members`）须在导入器内显式声明并版本化，不得假定。
- **不覆盖源**：一切写操作只进 `nhx-engine/data/normalized/` 等新目录，绝不动冻结目录。

**本阶段不改任何代码/数据**，仅登记 + 提交；迁移范围批准后（Stage 1 起）再动。

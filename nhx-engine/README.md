# NHX Research Engine — Foundation (Milestone 01)

将 NHX 针灸辨证 Skill 与知识资产升级为**可追溯、可复现、可审计**的研究工程平台（模块化单体，研究型边界）。

## 研究边界（务必遵守）

- **不做**临床准确率/有效性宣称，**不产出**患者可执行的针刺医嘱；
- **不**以冻结 holdout 数据调参追分（§33 + handoff 约束 4）；
- **不**把 LLM 输出伪装成原书原文——所有来源层级经 `provenance_tier` 显式标注；
- 全部历史 Skill/金标准/盲法 runs **默认只读**；任何导入/归一化只写**新目录**，源 SHA-256 必须前后一致。

## 命令（Milestone 01 交付）

前置：`pip install pydantic jsonschema pytest`（本机 3.12 + pydantic 2.13.5 / jsonschema 4.26 / pytest 7.4.3 已具备）。

```bash
cd nhx-engine
export PYTHONPATH=src          # Windows: $env:PYTHONPATH="src"

# 1) 导出五类 Draft 2020-12 schema（Case/KnowledgeItem/Evidence/ReasoningResult/RunManifest）
python -m nhx.cli --root .. validate-schemas --dest data/schemas

# 2) 生成冻结资产 SHA-256 基线清单（默认 dry-run，--commit 才落盘）
python -m nhx.cli --root .. inventory --out data/manifests/legacy_assets.sha256 --commit

# 3) 只读导入技能 Markdown → KnowledgeItem（默认 dry-run，幂等，源不改）
python -m nhx.cli --root .. import-legacy            # dry-run
python -m nhx.cli --root .. import-legacy --commit   # 写 data/normalized/knowledge/

# 4) 完整性审计：比对源 SHA-256 漂移 + 重复 ID/断链/枚举（产 JSON + Markdown 报告）
python -m nhx.cli --root .. audit-assets
```

测试：

```bash
cd nhx-engine && python -m pytest tests -q
```

## 目录

```
nhx-engine/
  src/nhx/
    domain.py      # 五类 Pydantic 实体 + Draft 2020-12 导出（稳定 ID / provenance_tier / status / confidence）
    knowledge.py   # 技能/教程 Markdown 与 JSON 导入（按行锚定、确定性 ID、只读、隔离不静默丢失）
    cases.py       # 病例 JSON + 金标准 pkl（schema 版本化）+ run 输出导入
    audit.py       # 重复 ID / 断链引用 / 枚举漂移 / 源哈希漂移 + JSON/MD 报告
    cli.py         # nhx inventory / validate-schemas / import-legacy / audit-assets
  tests/           # pytest：正常/缺字段/重复ID/断链/非法枚举/中文路径/重复导入/源不变证明
  docs/            # reconnaissance_report.md · ADR-001-modular-monolith.md
  data/schemas/    # 五类 JSON Schema（Draft 2020-12）
  data/manifests/  # legacy_assets.sha256（冻结基线）
  data/normalized/ # 导入/审计报告（新目录，绝不动源）
```

## 验收状态（Milestone 01 DoD）

- [x] 五类 JSON Schema 可被 Draft 2020-12 校验器读取；含 version / 稳定 ID / 来源层级 / 不确定性字段；
- [x] 导入器默认 dry-run、重复执行输出稳定（确定性 ID + 排序）、不写回源；
- [x] 原始资产 SHA-256 前后不变（`audit-assets` 0 error + `git status` 冻结目录零改动已验证）；
- [x] 断链引用 / 重复 ID / 非法枚举 / 源哈希漂移均有稳定 code + 定位 + 修复建议；
- [x] 生成机器可读 JSON 与人类可读 Markdown 报告；
- [x] pytest 覆盖正常 / 缺字段 / 重复 ID / 断链 / 非法枚举 / 中文路径 / 重复导入 + 源不变证明（13 tests）；
- [x] 未触发任何病例性能评估或模型调参。

## 已知限制 / 下一步（非本里程碑）

- `cases.import_gold_pkl` 显式假设 `_gold_results93v2.pkl` 的 `case_ids`/`results[*].gold_members` 结构（版本化、不符即抛错，不静默）；
- 推理管线（Stage 5）、评估协议隔离（Stage 6）、workbench UI（Stage 7）属后续，本包只建基础契约层；
- 稳定 ID 派生规则见 `docs/ADR-001-modular-monolith.md`。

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

# 5) Stage 6：委托 canonical_scorer 给一次 runs/ 算分（评估隔离，不追分）
python -m nhx.cli --root .. score-runs --runs <runs_dir> --gold <gold_pkl>

# 6) Stage 7：多档对比 + 证据回溯 → 自包含离线 HTML（可 file:// 打开）
python -m nhx.cli --root .. workbench --runs <runs_dir_A> --runs <runs_dir_B> \
    --gold <gold_pkl> --out data/normalized/workbench.html
```

测试：

```bash
cd nhx-engine && python -m pytest tests -q
```

## 目录

```
nhx-engine/
  src/nhx/
    domain.py       # 五类 Pydantic 实体 + Draft 2020-12 导出（稳定 ID / provenance_tier / status / confidence）
    knowledge.py    # 技能/教程 Markdown 与 JSON 导入（按行锚定、确定性 ID、只读、隔离不静默丢失）
    cases.py        # 病例 JSON + 金标准 pkl（schema 版本化）+ run 输出导入
    audit.py        # 重复 ID / 断链引用 / 枚举漂移 / 源哈希漂移 + JSON/MD 报告
    reasoning.py    # Stage 5：九环节 pipeline + 确定性纪律校验（穴量/互斥/C1/R-FU/安全门）
    adapters_skill.py # Stage 5：SkillAdapter（读技能文件只读 + 跑九环节，LLM 客户端注入，不绑提供方）
    evaluation.py   # Stage 6：委托 canonical_scorer 唯一口径 + 不可变 RunManifest
    workbench.py    # Stage 7：多档对比 + 证据链回溯 + 自包含离线 HTML（含"非临床"声明）
    cli.py          # nhx inventory / validate-schemas / import-legacy / audit-assets / score-runs / workbench
  tests/            # pytest 40 项（M01 13 + Stage5 14 + Stage6 7 + Stage7 6）
  docs/             # reconnaissance · ADR-001 · stage5/6/7_plan_and_risks
  data/schemas/     # 五类 JSON Schema（Draft 2020-12）
  data/manifests/   # legacy_assets.sha256（冻结基线）
  data/normalized/  # 导入/审计/评分/工作台报告（新目录，绝不动源）
```

## 验收状态

### Milestone 01 DoD
- [x] 五类 JSON Schema 可被 Draft 2020-12 校验器读取；含 version / 稳定 ID / 来源层级 / 不确定性字段；
- [x] 导入器默认 dry-run、重复执行输出稳定（确定性 ID + 排序）、不写回源；
- [x] 原始资产 SHA-256 前后不变（`audit-assets` 0 error + `git status` 冻结目录零改动已验证）；
- [x] 断链引用 / 重复 ID / 非法枚举 / 源哈希漂移均有稳定 code + 定位 + 修复建议；
- [x] 生成机器可读 JSON 与人类可读 Markdown 报告；
- [x] pytest 覆盖正常 / 缺字段 / 重复 ID / 断链 / 非法枚举 / 中文路径 / 重复导入 + 源不变证明；
- [x] 未触发任何病例性能评估或模型调参。

### Stage 5 / 6 / 7（Milestone 02/03）
- [x] Stage 5 九环节 pipeline：确定性纪律函数（8穴上限/四层≥3层/单操作1–3穴/C1/R-FU 闸门/安全门）+ SkillAdapter，语义环节经 SemanticAdapter 注入（Stub 可离线单测）；
- [x] Stage 6 评估协议隔离：委托 canonical_scorer 唯一口径（不另造、不回灌调参），不可变 RunManifest（写一次 + SHA-256 侧车，二次写哈希校验）；
- [x] Stage 7 研究工作台最小离线版：多档对比 + 证据链回溯（结论→证据→来源定位）+ 自包含 HTML（内联、无外网、固定"非临床结论/非医嘱"声明）；
- [x] 全量 pytest 40 项绿；源 SHA-256 前后不变；不新增病例、不触发性能调参。

## 冻结基线决策（SHA-256）

- **真源（class=source）**：全部 Skill 快照目录 + `_archive/`，共 81 文件；导入前后 SHA-256 必须不变。
- **生成物 runs（class=generated）**：`_blind_bundle_out/*/runs*`（含 DeepSeek 批 `runs_deepseek/`），共 345 文件；gitignored、可重建，但**与真源同审**——SHA-256 进 manifest，防被导入器误写。`audit-assets` 对两类都比对漂移。
- 清单：`data/manifests/legacy_assets.sha256`（426 文件 = 81 source + 345 generated）；命令 `nhx inventory --commit` 重新生成，`nhx audit-assets` 校验。

## 已知限制 / 后续

- `cases.import_gold_pkl` 显式假设 `_gold_results93v2.pkl` 的 `case_ids`/`results[*].gold_members` 结构（版本化、不符即抛错，不静默）；
- 推理管线（Stage 5）阶段接口已建立，**具体选穴规则真源仍是 SKILL.md**——pipeline 只做"环节编排 + 确定性纪律校验 + 结果组装"，不重写选穴；
- 稳定 ID 派生规则见 `docs/ADR-001-modular-monolith.md`；各阶段计划与风险见 `docs/stage{5,6,7}_plan_and_risks.md`。


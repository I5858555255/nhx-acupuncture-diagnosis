# ADR-001 — 模块化单体 + 只读资产迁移策略

**状态**：已接受（Milestone 01 基础决策）
**日期**：2026-11-02
**决策人**：NHX 实施 Agent（依 handoff 约束）

## 背景

将散落在多目录、多版本的历史 Skill 快照 + 金标准 + 盲法 runs 升级为**可追溯、可复现、可审计**的研究工程平台。目标为研究型（非临床产品），强调离线可复现、证据可回溯、资产不可被静默改写。

## 决策

1. **架构风格＝模块化单体（modular monolith）**。逻辑分层：
   - `domain`（类型化实体 + 不变量，零外部依赖）
   - `knowledge` / `cases`（导入/归一/校验，仅依赖 domain）
   - `reasoning`（检索接口 + 规则匹配，不依赖具体 LLM 提供方 SDK）
   - `evaluation`（消费不可变 runs 输出，绝不改写 gold/源病例）
   - `audit`（哈希/来源/完整性，不作出临床结论）
   - `cli`（入口；Milestone 01 以 CLI 为呈现层）
2. **技术栈＝Python + Pydantic v2 + JSON Schema（Draft 2020-12）+ pytest**。不引入微服务 / 向量库 / 图库 / K8s / 多 Agent。
3. **资产保护＝全部历史资产默认只读**。任何导入/归一化只写**新目录**（`nhx-engine/data/normalized/`、`data/manifests/`），源文件 SHA-256 必须前后一致（审计强制项）。
4. **数据契约＝五类实体**（Case / KnowledgeItem / Evidence / ReasoningResult / RunManifest），各自带：
   - `version`（schema 版本）
   - 稳定 ID（确定性派生，文档化）
   - 来源层级（`provenance_tier`：原书原文 / 技能条文 / LLM 派生 / 人工标注，**不得混淆**）
   - 不确定性表达（`confidence` / `status` / `nullable+unknown` 语义显式）
5. **迁移策略＝分阶段、小步、可审计**：Stage 0 侦察 → Stage 1 契约 → Stage 2 只读导入 → Stage 3 完整性审计 → Stage 4 测试/CLI。每阶段先提交计划与风险再改码；导入器默认 dry-run，写操作幂等。
6. **研究边界＝不做病例性能评估、不做模型调参、不产出患者可执行的针刺医嘱、不把 LLM 输出伪装成原书原文。**

## 后果

- 正：源资产不可逆性可被 SHA-256 审计证明；导入可重复执行；五类契约可被 Draft 2020-12 校验器独立读取。
- 负/代价：中文路径需在导入器与测试中全程 UTF-8 处理；pkl 内部结构需显式版本化；"模块化单体"意味着不提前拆分服务（符合当前研究规模）。

## 备选（否决）

- **微服务 + 向量库**：对单仓离线研究属过度设计，违背 handoff 约束 7。
- **为套目录模板机械重写既有 harness**：违背约束 10（复用等价实现、补测试而非重写）；既有 `canonical_scorer.py` 口径被保留为 evaluation 的真源。

## 稳定 ID 策略（文档化）

| 实体 | ID 派生 |
|---|---|
| Case | 源 `case_id`（如 `66_01`）；无显式 ID 时用 `sha1(source_path + 内容)` 前 12 位 |
| KnowledgeItem | 源条目行号锚（`知识条目 L1925`）→ `ki_<行号>`；技能条文 → `sk_<节名>` |
| Evidence | `sha1(来源路径 + 定位 + 原文哈希)` → `ev_<12>` |
| ReasoningResult | `rr_<run_id>_<case_id>` |
| RunManifest | `rm_<run_id>`（run_id = 确定性批次标识） |

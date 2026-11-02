# Stage 7 计划与风险 — 研究工作台（最小离线版，Milestone 03）

> 前置：Milestone 01（契约 + 只读导入 + 审计）+ Stage 5（九环节 pipeline + Skill adapter）
> + Stage 6（评估协议隔离 + 不可变 manifest）已交付。

## 目标

提供**最小离线**研究工作台，把 Stage 5/6 的能力串成可操作的对比与回溯工具：
1. **多档对比**：对同一批 case，跨多个执行档/规则版本（runs 目录）做 F1 / 分层 / 误差分类并排，
   复用 Stage 6 `score_run`（委托 canonical_scorer 唯一口径）；
2. **证据链回溯**：对任一 case，拉出其 ReasoningResult（Stage 5 产物）的"推理要点 + 主穴分层 +
   确定性校验发现（audit）"，并列出引用的 KnowledgeItem / Evidence（Stage 1 契约），
   形成"结论 → 证据 → 来源定位"可追溯链；
3. **离线 HTML 报告**：自包含（内联，无外网依赖、无前端框架），仅呈现**研究口径数字**
   （F1/命中/误差分布），**明确标注"非临床结论、非医嘱"**。

## 交付物

1. `src/nhx/workbench.py` — `compare_runs(runs_dirs: {label: path}, gold)` → 并排指标表；
   `case_evidence_trace(case_id, runs_dir, knowledge_items)` → 证据链；
   `render_html_report(comparison, traces, out_path)` → 自包含离线 HTML。
2. `tests/test_workbench.py` — 合成 fixture（不引用 86 案做调参）验证：
   对比表行列正确、证据链包含"结论→证据→来源定位"三段、HTML 含"非临床"标注、确定性（重复渲染一致）。
3. `docs/stage7_plan_and_risks.md`（本文件）。

## 关键设计决策

- **复用不重写**：指标全部来自 Stage 6 `score_run`；证据来自 Stage 1 契约实体 + Stage 5 `ReasoningResult.audit`。工作台**不产新口径、不碰 LLM**（纯离线装配 + 渲染）。
- **无前端框架/无外网**：单文件 HTML + 内联 CSS + 内联 JSON 数据；可用 file:// 打开，离线可复现。
- **研究边界硬标注**：报告页眉与脚注固定含"本研究工程产物，非临床诊断/医嘱/疗效宣称；数字为研究口径（F1/命中）"，满足 handoff 约束 5/6。
- **证据链三段式**：`ReasoningResult（结论：points/layers）→ 引用的 KnowledgeItem（条文来源）→ source_path + source_locator（行号锚）`，缺段则显式标"未提供"。

## 风险

- **R1：工作台被误用于临床结论** → 缓解：HTML 固定免责声明 + 页面不出现"建议/医嘱/疗效"字样（用"研究命中""误差分布"措辞）；测试断言免责声明存在。
- **R2：误触冻结 86 案数据做对比调参** → 缓解：`compare_runs` 只**读** runs 目录并委托 canonical_scorer 算分，**不回灌**任何调参；默认示例用合成 runs，不预置 86 案（要用 86 案对比属既有盲法批次的只读呈现，非调参）。
- **R3：证据链引用悬空** → 缓解：引用不到 KnowledgeItem 时显式标"未提供/断链"，不静默吞掉（复用 Stage 1 `Evidence` + Stage 3 审计口径）。
- **R4：HTML 不可离线复现** → 缓解：纯静态 + 内联，`render_html_report` 对同输入产同输出（测试证明确定性）。

## 验收

- `python -m pytest nhx-engine/tests/test_workbench.py` 全绿；
- 源 SHA-256 不变（`nhx audit-assets` 0 error）；
- 不新增病例、不触发任何性能调参、不产患者可执行医嘱；
- HTML 报告自包含、可离线打开、含研究边界标注；
- 小步提交：Stage 7 一个独立 commit。

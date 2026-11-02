# Stage 6 计划与风险 — 评估协议隔离 + 不可变 run manifest（Milestone 02）

> 前置：Milestone 01（五类契约 + 只读导入 + 审计）+ Stage 5（九环节 pipeline + Skill adapter + 确定性纪律校验）已交付。

## 目标

把"评估"与"推理"彻底隔离：
1. **评估协议隔离**：scorer / metrics / error_classifier 只在 `runs/`（LLM 派生输出）与 `gold`（人工标注）之间比对，**绝不读源病例、绝不触冻结数据做调参、绝不追分**；
2. **唯一口径**：F1 / 归一化一律委托给既有真源 `benchmark_v2/canonical_scorer.py`（`normalize_units` + `f1_score`），不另造口径（§33 纪律：不得静默改评分语义）；
3. **不可变 run manifest**：每次评估产 `RunManifest`（模型/技能版本/参数/输入输出哈希/case 清单），写一次性、带哈希、带时间戳，供复现与审计；
4. **指标报告**：机器可读 JSON + 人类可读 Markdown（含分层 单诊/复诊、逐案 F1、误差分类）。

## 交付物

1. `src/nhx/evaluation.py` — `score_run(runs_dir, gold)` → 聚合指标 + 逐案明细（委托 canonical_scorer 口径）；`error_classifier`（错/漏/多 分类）；`build_run_manifest(...)` 产 `RunManifest`。
2. `src/nhx/evaluation.py` 内 `write_manifest(run, out_json)` — 一次性写 + SHA-256 + 时间戳（不可变）。
3. `tests/test_evaluation.py` — 用**合成 runs + 合成 gold**（fixture，不引用 86 案冻结数据做调参；仅验证"比对逻辑 + 口径委托 + manifest 不可变性"），覆盖：正常评分、缺 runs、缺 gold 字段、manifest 写一次后再写哈希不变、error_classifier 分类。
4. `docs/stage6_plan_and_risks.md`（本文件）。

## 关键设计决策

- **口径委托，不重造**：`f1(pred, gold)` 与 `normalize_units` 从 `benchmark_v2.canonical_scorer` 直接 import（路径由 repo 发现定位，运行时只读调用）。若 canonical_scorer 不可用，显式抛错（不静默退化成自造口径）。
- **评估层只读 runs/ 与 gold**：runs 是 LLM 派生（Stage 5 pipeline 产物或既有盲法 runs），gold 是人工标注。`evaluation` 包不 import 任何 `cases`（源病例）/`knowledge`（源条文）——这是"隔离"的边界。
- **不可变 manifest**：`write_manifest` 写 JSON 后立刻计算其 SHA-256 写进同目录 `.sha256` 侧车文件；二次写入同 `run_id` 若哈希不同 → 抛错（防篡改），相同则幂等跳过。
- **误差分类**：逐案 `F1` + `FP`（多写的穴）/`FN`（漏的穴）/`exact`（整组命中）标记，供 Stage 7 工作台对比。

## 风险

- **R1：误触冻结数据做调参** → 缓解：测试全用合成 fixture；`score_run` 签名只接受 `runs_dir` + `gold`，不暴露任何"调参回灌"路径；文档明令"本层不追分"。
- **R2：canonical_scorer 路径漂移** → 缓解：repo 根发现（上溯找 `doubao-acupuncture-diagnosis`）；找不到则 `raise`，不静默换口径。
- **R3：manifest 可被静默改写** → 缓解：写一次 + 哈希侧车 + 二次写幂等/哈希校验；测试证明。
- **R4：与 Stage 5 pipeline 产物口径不一致** → 缓解：`run_pipeline` 产 `ReasoningResult`，`score_run` 接受"含 `主穴`/`points` 字段的 run 记录"——二者通过 `points` 字段对齐（ReasoningResult 已含 `points`），不依赖具体执行器。

## 验收

- `python -m pytest nhx-engine/tests/test_evaluation.py` 全绿；
- 源 SHA-256 不变（`nhx audit-assets` 0 error）；
- 不新增病例、不触发任何性能调参、不产患者医嘱；
- 小步提交：Stage 6 一个独立 commit。

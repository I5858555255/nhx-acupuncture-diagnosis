# NHX Research Engine — Agent Handoff Package

**目标：** 将现有 NHX 针灸辨证 Skill 与知识资产逐步升级为可追溯、可复现、可审计的研究工程平台。

**战略选择**
- 项目最终目标：A — 研究型项目。
- 下一阶段重点：C — 软件架构与整体系统能力。
- 当前里程碑：Milestone 01 — Foundation（数据契约、只读资产导入、完整性审计）。

## Agent 执行原则

1. 先检查仓库现状，再实施；不得假设目录、分支、版本或文件内容与本包完全一致。
2. 首轮只做架构盘点与实施计划，不要立即大规模改写旧文件。
3. 所有历史 Skill、冻结数据集、金标准、实验结果和审计报告默认只读。
4. 不新增病例、不要求用户补充数据、不以同批冻结数据调参追分。
5. 不得把研究结果表述为临床准确率、临床有效性或可直接执行的针刺医嘱。
6. 不得把 LLM 输出伪装成原书原文；所有来源层级必须明确标注。
7. 采用模块化单体，优先 Python + Pydantic + JSON Schema + pytest；不引入微服务、Neo4j、向量数据库或 Kubernetes。
8. 任何迁移必须可重复执行、可审计、不会覆盖源文件。
9. 每个阶段先提交计划与风险，再修改代码；小步提交，避免一次性大改。
10. 若仓库已有等价实现，优先复用并补齐测试，不要为符合目录模板而机械重写。

## 本包内容

- `docs/architecture.md`：目标架构、依赖方向、边界。
- `docs/governance.md`：资产保护、知识来源层级、版本与安全边界。
- `docs/data_dictionary.md`：核心实体字段定义。
- `docs/implementation_plan.md`：阶段计划、任务拆解、验收标准。
- `tasks/agent_execution_prompt.md`：可直接交给编码 Agent 的执行指令。
- `schemas/*.schema.json`：首版数据契约草案。实现时需校验并按实际仓库字段调整。
- `schemas/examples/`：最小合法示例。

## 推荐执行顺序

1. Repository reconnaissance：盘点现有结构、分支、测试、数据和版本冲突。
2. ADR + asset inventory：提交架构决策记录和只读资产清单。
3. Schema contract：定义并验证五类核心数据契约。
4. Read-only importer：导入旧资产到标准化表示，不写回源文件。
5. Integrity audit：校验路径、ID、来源引用、版本与哈希。
6. Tests + report：自动化测试与迁移审计报告。

## Definition of Done — Milestone 01

- 五类 JSON Schema 可被 Draft 2020-12 校验器读取。
- Schema 有版本字段、稳定 ID、来源与不确定性表达能力。
- 导入器对相同输入重复执行结果稳定；默认 dry-run。
- 原始资产 SHA-256 前后无变化。
- 每个导入失败项都有文件路径、记录定位和错误原因。
- 生成机器可读 JSON 报告及人类可读 Markdown 报告。
- pytest 覆盖正常、缺字段、重复 ID、断链引用、非法枚举、中文路径、重复导入等场景。
- 不触发任何病例性能评估或模型调参。

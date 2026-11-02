# Schema 一致性报告（handoff 草案 vs nhx-engine 导出）

> handoff README 明示 schema 为『首版草案，实现时按实际仓库字段调整』。
> 本报告登记差异，**不修改草案**（只读任务来源）；导出侧已按真实仓库字段
> （runs/ 主穴/主穴分层/症状文本、gold pkl case_ids/gold_members）落地。

## Case
- 草案 `$schema` 2020-12: True | 导出 2020-12: True
- 草案必填: ['case_id', 'missing_information', 'raw_text', 'schema_version']
- 导出必填: ['case_id']
- 仅草案字段: ['created_at', 'missing_information', 'normalized_fields', 'provenance', 'raw_text', 'source_ref']
- 仅导出字段: ['chain_group', 'confidence', 'created_utc', 'prev_case_id', 'provenance_tier', 'source_locator', 'source_path', 'status', 'symptoms', 'symptoms_text', 'visit_type']
- **结论**: 字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）

## KnowledgeItem
- 草案 `$schema` 2020-12: True | 导出 2020-12: True
- 草案必填: ['content', 'knowledge_id', 'knowledge_type', 'provenance_tier', 'schema_version', 'status', 'title']
- 导出必填: ['knowledge_id']
- 仅草案字段: ['aliases', 'applicable_conditions', 'content', 'exclusion_conditions', 'knowledge_type', 'source_refs', 'supersedes', 'version']
- 仅导出字段: ['body', 'body_sha256', 'confidence', 'point_names', 'source_locator', 'source_path']
- **结论**: 字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）

## Evidence
- 草案 `$schema` 2020-12: True | 导出 2020-12: True
- 草案必填: ['evidence_id', 'evidence_type', 'provenance_tier', 'schema_version', 'source_id', 'text', 'verification_status']
- 导出必填: ['evidence_id', 'refers_to']
- 仅草案字段: ['content_hash', 'evidence_type', 'source_id', 'source_location', 'text', 'verification_status']
- 仅导出字段: ['confidence', 'quote', 'refers_to', 'source_locator', 'source_path', 'source_sha256', 'status']
- **结论**: 字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）

## ReasoningResult
- 草案 `$schema` 2020-12: True | 导出 2020-12: True
- 草案必填: ['case_id', 'information_assessment', 'pattern_candidates', 'point_candidates', 'requires_professional_review', 'run_id', 'schema_version', 'uncertainties']
- 导出必填: ['case_id', 'result_id']
- 仅草案字段: ['evidence_refs', 'information_assessment', 'meridian_assessment', 'observations', 'pattern_candidates', 'point_candidates', 'requires_professional_review', 'selected_pattern', 'symptoms', 'treatment_principles', 'uncertainties', 'warnings']
- 仅导出字段: ['confidence', 'gate_check', 'layers', 'model', 'points', 'provenance_tier', 'reasoning_text', 'result_id', 'skill_version', 'status']
- **结论**: 字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）

## RunManifest
- 草案 `$schema` 2020-12: True | 导出 2020-12: True
- 草案必填: ['artifacts', 'created_at', 'pipeline_version', 'run_id', 'schema_version', 'status']
- 导出必填: ['run_id']
- 仅草案字段: ['artifacts', 'case_dataset_id', 'code_revision', 'created_at', 'dataset_hash', 'environment', 'evaluation_protocol', 'knowledge_version', 'model_name', 'model_parameters', 'model_provider', 'pipeline_version', 'prompt_hash']
- 仅导出字段: ['case_ids', 'confidence', 'input_hash', 'model', 'notes', 'output_hash', 'params', 'provenance_tier', 'skill_manifest_sha256', 'source_manifest_sha256', 'timestamp_utc']
- **结论**: 字段/必填有差异（草案 vs 实际仓库口径，合规：导出按真实字段调整）

## 总评
五类草案均为 Draft 2020-12；导出侧亦为 2020-12。字段层面导出按真实仓库 runs/ 与 gold pkl 口径落地（如 Case.symptoms_text 对应草案 raw_text 的仓库字段），必填集与属性集存在**预期内差异**——这是 handoff 明示的『按实际仓库字段调整』，**不是缺陷**。草案保留为任务来源只读；导出 schema 为工程实装真源。

# Agent execution prompt — NHX Research Engine Foundation

You are the implementation agent for the NHX acupuncture-diagnosis research repository.

## Strategic context
The project target is **A: research-oriented platform**. The immediate focus is **C: software architecture and whole-system engineering**.

The goal is not to increase diagnostic F1, add more acupuncture rules, or build a patient-facing medical product. Build the foundation for reproducible, traceable, auditable research.

## Required first response
Before editing files, inspect the repository and report:
1. branch, commit, language/runtime, directory tree;
2. current Skill/version files and version discrepancies;
3. existing schemas, data models, import scripts, evaluation scripts, and tests;
4. immutable/frozen assets and any potentially sensitive data;
5. proposed minimal implementation plan and risks.

Do not assume this handoff package exactly matches the live repository. Adapt to existing conventions and reuse working components.

## Execution constraints
- Do not request new case data or add new cases.
- Do not tune prompts/rules against frozen holdout data.
- Do not modify original Skill snapshots, gold labels, frozen datasets, historical reports, or audit records.
- Do not make claims of clinical validity or efficacy.
- Do not generate patient-ready treatment instructions.
- Do not introduce microservices, vector DB, graph DB, Kubernetes, or multi-agent orchestration.
- Do not silently change scoring semantics.
- Do not fabricate source citations, page numbers, model metadata, or timestamps.
- Do not commit secrets, tokens, private case identifiers, or unapproved personal data.

## Implementation order
1. Reconnaissance report and asset classification.
2. SHA-256 asset inventory and immutable baseline.
3. ADR-001.
4. Pydantic models + JSON Schema Draft 2020-12 for Case, KnowledgeItem, Evidence, ReasoningResult, RunManifest.
5. Read-only, dry-run-first legacy importer.
6. Integrity validator and JSON/Markdown reports.
7. pytest unit, contract, and integration tests.
8. CLI entry points and concise documentation.

## Engineering requirements
- Python package should use `src/` layout if compatible with repository.
- Keep domain models independent of provider SDKs.
- Use type hints and clear error types.
- Validate all imported records.
- Preserve original source text, source path, and source locator.
- Stable IDs must be deterministic and documented.
- Importer must be idempotent.
- Every audit finding must have a stable code, severity, location, and remediation hint.
- Default all import operations to dry-run.
- Any write operation must target a new output directory.
- Add tests proving source files are unchanged after import.

## Deliverables
- `docs/reconnaissance_report.md`
- `docs/ADR-001-modular-monolith.md`
- `data/manifests/legacy_assets.sha256` (or equivalent)
- five schemas and corresponding Pydantic models
- read-only legacy importer
- asset integrity auditor
- machine-readable and human-readable audit reports
- pytest suite
- CLI help and usage documentation

## Definition of Done
Milestone 01 is complete only when:
- all five schemas validate under Draft 2020-12;
- representative legacy assets can be imported without modifying originals;
- repeated imports produce stable normalized output;
- broken references and duplicate IDs are detected;
- all imported records either validate or are explicitly quarantined with reasons;
- source SHA-256 hashes remain unchanged;
- tests pass and reports are generated;
- README explains commands, limitations, and research-use boundary.

## Reporting format
At each checkpoint report:
- completed items;
- files changed/added;
- tests run and results;
- unresolved risks;
- deviations from this plan and reasons;
- next smallest safe step.

Do not claim completion based solely on code generation. Run tests and show actual results.

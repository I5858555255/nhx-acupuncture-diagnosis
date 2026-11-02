# Implementation plan — Milestone 01 and follow-on roadmap

## Stage 0 — Repository reconnaissance and freeze
Deliverables:
- repository structure and current branch/commit report;
- version/source-of-truth matrix;
- immutable asset inventory with SHA-256;
- list of tests, scripts, data formats, and existing schemas;
- ADR-001 describing modular monolith and migration strategy.

Acceptance:
- no source asset modified;
- conflicts and ambiguities documented;
- migration scope approved before code changes.

## Stage 1 — Data contracts
Implement Pydantic models and JSON Schema Draft 2020-12 for:
1. Case
2. KnowledgeItem
3. Evidence
4. ReasoningResult
5. RunManifest

Acceptance:
- schema validation tests;
- examples for valid and invalid records;
- stable ID policy and controlled enums documented;
- nullable/unknown semantics explicit.

## Stage 2 — Read-only importer
Implement importers for actual formats discovered in the repository (Markdown, JSON, CSV, etc.).
Requirements:
- dry-run default;
- source files never modified;
- deterministic output ordering;
- stable IDs derived from explicit IDs where available, otherwise documented deterministic mapping;
- preserve original text and source path;
- import warnings and errors retained;
- idempotent repeated imports.

Acceptance:
- fixture-based tests;
- repeat import yields same normalized output;
- no silent record loss;
- import report includes counts and per-record errors.

## Stage 3 — Integrity audit
Checks:
- duplicate IDs;
- broken knowledge/evidence references;
- missing or malformed source locations;
- invalid provenance tiers/status enums;
- missing files and path traversal;
- schema violations;
- source hash drift;
- version inconsistencies.

Acceptance:
- machine-readable JSON and human-readable Markdown reports;
- severity levels: error, warning, info;
- each finding includes stable code, path, record ID if applicable, and remediation hint.

## Stage 4 — Tests and CLI
CLI commands (names can adapt to existing conventions):
- `nhx inventory`
- `nhx import-legacy --dry-run`
- `nhx validate-schemas`
- `nhx audit-assets`
- `nhx export-normalized`

Acceptance:
- helpful `--help`;
- non-zero exit on errors;
- deterministic tests;
- CI runs unit/contract tests.

## Follow-on stages (not part of Milestone 01)
- Stage 5: modular reasoning pipeline and Skill adapter.
- Stage 6: evaluation protocol separation and immutable run manifests.
- Stage 7: research workbench and comparison UI.

## Suggested engineering targets
These are acceptance targets for the software, not current performance claims:
- source assets modified: 0;
- schema validation: 100% of normalized records;
- unresolved broken references: 0 errors (warnings explicitly classified);
- run manifest generation: 100% for completed runs;
- deterministic importer output: 100% across repeat runs;
- core domain/validation tests: >=80% coverage as a guide, not a substitute for behavior tests.

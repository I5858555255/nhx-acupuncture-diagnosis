# Architecture — NHX Research Engine

## 1. Architectural style

Use a **modular monolith**, offline-first, with pluggable model/Skill adapters. Keep domain logic independent of any LLM provider, UI framework, or storage backend.

Do not start with microservices. The current project is a research workflow, not a high-throughput production service.

## 2. Logical layers

1. **Domain** — typed entities and invariants: Case, KnowledgeItem, Evidence, ReasoningResult, RunManifest.
2. **Application services** — import, validation, retrieval, pipeline orchestration, evaluation, reporting.
3. **Adapters** — legacy Skill adapter, LLM provider adapters, filesystem/SQLite adapters.
4. **Presentation** — CLI first; existing HTML UI can remain; API/workbench later.
5. **Infrastructure** — filesystem, SQLite, hashing, schema validation, logging.

## 3. Proposed package layout

```text
src/nhx_acupuncture/
  domain/
    case.py
    knowledge.py
    evidence.py
    reasoning.py
    manifest.py
  knowledge/
    importer.py
    repository.py
    validator.py
    versioning.py
  cases/
    importer.py
    normalizer.py
    repository.py
  reasoning/
    pipeline.py
    stages/
      information_check.py
      symptom_extraction.py
      pattern_assessment.py
      meridian_assessment.py
      point_candidates.py
      consistency_check.py
  retrieval/
    keyword.py
    rule_matcher.py
    evidence_linker.py
  evaluation/
    scorer.py
    metrics.py
    error_classifier.py
    report.py
  audit/
    hashing.py
    manifest.py
    integrity.py
  adapters/
    skill/
    llm/
    storage/
  cli.py

data/
  raw/                 # immutable source copies or references
  normalized/
  schemas/
  manifests/

experiments/
  protocols/
  runs/
  reports/

tests/
  unit/
  integration/
  contract/
  fixtures/

docs/
apps/
```

This is a target layout, not a mandate to move all existing files immediately. Inspect current repository and adapt incrementally.

## 4. Dependency rules

- `domain` imports no application, adapter, UI, or provider code.
- `knowledge` and `cases` may depend on `domain`, not on LLM adapters.
- `reasoning` may depend on domain and retrieval interfaces; it must not directly depend on a specific provider SDK.
- `evaluation` consumes immutable run outputs; it must not mutate gold labels or source cases.
- `audit` records provenance and hashes; it does not decide clinical/diagnostic conclusions.
- UI and CLI call application services; they must not bypass validation or repository interfaces.

## 5. Reasoning pipeline

```text
Raw case
  -> normalization
  -> missing-information assessment
  -> symptom/observation extraction
  -> candidate pattern assessment
  -> evidence validation
  -> meridian/treatment-principle assessment
  -> knowledge retrieval
  -> point candidate generation
  -> consistency/safety checks
  -> structured result
  -> evidence links + run manifest
```

The pipeline is a research representation of the method, not an autonomous clinical decision system. Stages should be explicit and independently testable. Use deterministic code for validation and normalization; use LLMs only where semantic interpretation is needed.

## 6. First implementation boundary

Milestone 01 implements:
- core Pydantic models and JSON Schemas;
- read-only legacy asset inventory/import;
- stable IDs and evidence references;
- SHA-256 manifests;
- integrity checks and tests.

It does **not** implement:
- new diagnostic rules;
- new point-selection heuristics;
- automated rule learning;
- new dataset evaluation;
- patient-facing diagnosis or treatment recommendations;
- full web application.

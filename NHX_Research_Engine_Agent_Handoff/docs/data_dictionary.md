# Core data dictionary (v1 draft)

All entities should include `schema_version`. IDs are stable and never recycled. Unknown values must be represented explicitly rather than invented.

## Case
- `case_id`: stable pseudonymous identifier.
- `schema_version`: schema version.
- `source_ref`: source asset identifier/path and optional locator.
- `raw_text`: original case text or secure reference to it.
- `normalized_fields`: structured symptoms, observations, history, treatment context.
- `missing_information`: fields not supplied or not assessable.
- `created_at`: ISO-8601 timestamp if known.
- `provenance`: import source and transformation metadata.

## KnowledgeItem
- `knowledge_id`: stable identifier.
- `knowledge_type`: controlled type such as source_excerpt, symptom_signal, pattern, meridian, treatment_principle, acupoint, technique, rule.
- `title`, `aliases`, `content`.
- `source_refs`: one or more Evidence/source references.
- `provenance_tier`: L1, L2, or L3.
- `applicable_conditions`, `exclusion_conditions`.
- `status`: draft, verified, deprecated.
- `version`, `supersedes`.

## Evidence
- `evidence_id`: stable identifier.
- `source_id`: source asset ID.
- `source_location`: page/chapter/section/paragraph/line where available.
- `evidence_type`: direct_quote, paraphrase, interpretation, external_reference, case_observation.
- `text`: excerpt or concise evidence statement.
- `provenance_tier`: L1/L2/L3.
- `verification_status`: verified, unverified, unavailable.
- `content_hash`: hash of the referenced source or excerpt where appropriate.

## ReasoningResult
- `run_id`, `case_id`, `schema_version`.
- `information_assessment`: known, missing, ambiguous fields.
- `symptoms` and `observations`: extracted facts with source spans where available.
- `pattern_candidates`: candidates with supporting and contradicting evidence.
- `selected_pattern`: nullable, with explicit selection status and rationale.
- `meridian_assessment`, `treatment_principles`.
- `point_candidates`: candidate, selected, and excluded points kept distinct.
- `warnings`, `uncertainties`, `requires_professional_review`.
- `evidence_refs`: references to Evidence/KnowledgeItem IDs.

## RunManifest
- `run_id`, `created_at`, `status`.
- `case_dataset_id`, `dataset_hash`.
- `knowledge_version`, `skill_version`, `pipeline_version`.
- `prompt_hash`, `code_revision`.
- `model_provider`, `model_name`, `model_parameters`.
- `evaluation_protocol`.
- `environment`: Python/package versions where available.
- `artifacts`: output paths and hashes.
- Unknown provider metadata must be null/unknown, never guessed.

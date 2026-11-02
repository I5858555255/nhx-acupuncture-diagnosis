# Governance, provenance and safety

## 1. Immutable research assets

Treat existing Skill versions, frozen datasets, gold labels, experiment outputs, and audit reports as immutable source assets.

Before migration:
- inventory files and classify them;
- compute SHA-256 for every in-scope file;
- record repository commit and branch;
- mark authoritative, frozen, historical, draft, and deprecated assets;
- never edit in place during import.

Importer defaults to dry-run. Any export goes to a new destination.

## 2. Knowledge provenance tiers

- **L1 — Direct source**: explicitly stated in the cited source text.
- **L2 — Method-derived**: reasoned from the source method, but not directly stated.
- **L3 — External source**: other books, publications, standards, or modern references.

Never silently promote L2/L3 to L1. Preserve exact quotation separately from paraphrase and interpretation. Record page/chapter/section/line when available. If location is unknown, explicitly mark it unknown; do not fabricate citations.

## 3. Versioning

Version separately:
- application/pipeline version;
- Skill version;
- knowledge-base version;
- dataset version;
- evaluation protocol version;
- model/provider configuration.

A run is reproducible only to the extent that these inputs and provider details are known. Record unknown or unavailable provider metadata as unknown.

## 4. Evaluation freeze

Do not add cases or request new datasets as part of this milestone. Do not repeatedly tune on the frozen holdout. Engineering tests validate software behavior, not diagnostic validity.

Do not claim that schema validity, test coverage, or deterministic execution proves clinical accuracy or clinical effectiveness.

## 5. Research-use boundary

Outputs are for method research, historical case reconstruction, and qualified professional review. They must not be presented as patient-ready diagnosis or executable acupuncture instructions. Preserve uncertainty, missing information, contraindication flags, and review requirements.

## 6. Data handling

- Preserve original encoding and source text where possible.
- Avoid logging unnecessary personal identifiers.
- Use pseudonymous case IDs in generated reports.
- Do not upload private or sensitive case material to external model providers without explicit authorization and appropriate safeguards.

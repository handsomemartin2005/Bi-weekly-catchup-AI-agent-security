# Codex Implementation Guide

1. Read `ARCHITECTURE_AND_REQUIREMENTS.md` and `MODULE_INTERFACE_MATRIX.md` completely.
2. Extract and inspect the separate M1 ZIP. Verify all manifest paths, YAML syntax, rule IDs, and category consistency.
3. Do not begin by implementing every module in one pass. First create `IMPLEMENTATION_PLAN.md`, `DATA_SCHEMA/`, `THREAT_MODEL.md`, and `TEST_PLAN.md`.
4. Implement Phase 0 and Phase 1 first: data contracts, secure broker capture/quarantine, M2 normalization, M1 loader, M3 registry/contracts, safe reconstruction and no-bypass tests.
5. Only after Phase 1 passes, proceed through M4/M5, then M6/M8/M10/M11, then M7/M9/recovery, then experiments.
6. Keep all thresholds, weights, confidence cutoffs, repetition counts, and budgets in versioned config files. Do not hard-code unvalidated values.
7. Use synthetic fixtures and mock endpoints by default. Do not execute real emails, payments, bookings, deletions, or other irreversible actions in sandbox.
8. Every module must have unit tests, integration tests, structured audit events, and explicit failure behavior.
9. Maintain a `PROJECT_STATUS.md` with `DESIGNED`, `IMPLEMENTED`, `TESTED`, `EXPERIMENTALLY_VALIDATED` as separate statuses.
10. If the codebase requires a deviation, document rationale, impact on research claims, migration, and tests before changing the baseline.

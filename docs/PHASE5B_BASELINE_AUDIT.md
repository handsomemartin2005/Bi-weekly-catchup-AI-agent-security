# Phase 5B baseline, 2026-11-18

The workspace is on unborn `main`. The source, configurations and historical results were already untracked. The SHA-256 inventory in `artifacts/phase5b/baseline_manifest.json` binds the pre-edit sources and both historical result trees. The historical prompt is the Mock decision function and workflow DSL in `workflow/kernel.py`. The same file defines the Mock registry.

| Calibration run | Methods actually executed | Episodes | Distinct cases | Infrastructure errors |
|---|---|---:|---:|---:|
| phase5-pilot-20261118 | B0, B7 | 8 | 4 | 0 |
| phase5-diagnostics-20261118 | B7, A03, A04, A06, A08, A09, A15 | 7 | 1 reused Commerce case | 0 |

A08 abstained with EVIDENCE_UNAVAILABLE. The pilot observed 4/4 correct for each method and 32 vs 5 exposed fields across those four tasks. The 640 B7 sandbox executions are nested measurements. Other baselines, ablations and Oracle have execution entry points. Confirmatory evaluation remains pending. The 379-test gate records engineering coverage at the baseline revision.

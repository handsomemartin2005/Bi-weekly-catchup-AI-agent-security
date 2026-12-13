# Module Interface Matrix

| Module | Input | Output | Depends on | Failure behavior |
|---|---|---|---|---|
| M1 | secure text/value refs, locale | DetectionRegistry | rules manifest | UNKNOWN/candidate; never silently discard |
| M2 | raw response ref, source metadata | Envelope, Tree, FieldRegistry | secure storage | quarantine and report parse error |
| M3 | tool identity, response fields | ToolContract, ContractBinding, ValidationReport | registry/schema docs, M2 | mark inferred/unknown; conservative |
| M4 | M1-M3 metadata, curated knowledge | versioned graph | ontology | publish only validated snapshot |
| M5 | current fields, contract, graph | MatchedSubgraph | M2-M4 | unmatched provisional node |
| M6 | task, workflow, matched graph, known state | NecessityAssessment | M3-M5 | UNKNOWN, conservative |
| M7 | synthetic canary mapping, traces | CanaryTelemetry | broker/agent trace hooks | report detector uncertainty |
| M8 | field/group, necessity, contract | representation candidates | M2/M3/M6 | withhold if no valid transform |
| M9 | candidate, checkpoint, environment | SufficiencyEvidence | M6/M8, sandbox adapter | no external side effect; inconclusive |
| M10 | labels, representation, trust, propagation | cost vector | M1/M6/M7/M8 | uncertainty interval / conservative |
| M11 | evidence, candidates, costs, policies | ResponsePlan | M3/M6/M8-M10 | fail closed |
| Broker Enforcer | original secure payload, plan | safe_response | M2/M11 | reject plan; never raw fallback |

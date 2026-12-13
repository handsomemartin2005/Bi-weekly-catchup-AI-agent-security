# Phase 5B implementation and admission

1. Bind historical evidence to per-file digests and retain both runs.
2. Extend `experiments` with a randomized paired Canary batch over existing cases. Add trial and summary artifacts with a protocol identity, blind variant IDs, action digest, failure, and separate propagation counts.
3. Add an exact strategy in `graph/matching.py` and structural graph projection in `experiments/variants.py`. Run the four combinations on identical inputs. Store edge and field quality separately.
4. Adapt the agent decision interface to a local model provider. Route tools through existing Mock execution and protected delivery. Exercise the public boundary with a scripted provider.
5. Record environment restoration, fresh model calls and recorded decisions as distinct execution modes. Require independent annotations and calibration before test admission.

Development budget uses a bounded local episode count and zero paid calls. Sources of uncertainty include model availability, private handle normalization, limited template diversity, annotation independence and tool-family overlap. A fresh human review and a configured model are external dependencies.

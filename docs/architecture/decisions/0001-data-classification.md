# ADR-01 — Data classification and sensitive-data detection

**Status** — Proposed for review, 10 December 2026
**Feedback** — SR1-09 and TG-B3

## Context

TenderGuard handles public tender documents, personal data, commercially sensitive
company evidence and operational secrets. The [requirements](../../requirements/requirements.md#policy-definitions)
define classes C0–C3 and permitted routes. The [gateway contract](../contracts.md#gateway-decision-and-audit-contract)
applies those rules to the complete payload for every model call.

SEC-04 requires server-side classification and measured detection. SEC-05 through
SEC-08 require a gateway decision before dispatch and forbid a more permissive
retry. SEC-10 and SEC-12 constrain payloads and logs. NFR-03 and NFR-06 require
observable failures and measurements of elapsed time and resource use.

## Alternatives

| Approach | Fit against the criteria |
| --- | --- |
| Local rules plus source classification | Deterministic checks can run before any outbound request. Provenance and known identifier formats are easy to test in RU and KK. Rules alone have limited coverage for contextual names, addresses and commercial sensitivity. |
| Local NER plus project recognizers | A framework such as Presidio can combine supported RU/KK models with Kazakhstan-specific IIN/BIN recognizers. It needs labeled local evaluation, model and runtime maintenance, and measured latency. A missing or unsupported language model leaves gaps. |
| LLM-based classification | A local model could help with context-dependent labels, with additional cost, latency and reproducibility risks. Calling a hosted classifier would disclose the payload before the route was approved. |

## Decision

Start Foundation with local, deterministic checks and server-owned source
classification. A declaration is one input to the decision. Assign C0 only
where public provenance is confirmed. Treat unknown or unmarked company documents
as C2. Detected personal data makes a public source at least C1. Retain C2 for
commercially sensitive material that also contains personal data. C3 artifacts
such as credentials and mapping records are excluded from all model routes.
Derived artifacts inherit the highest class of their sources.

Before dispatch, combine source labels with checks on the exact assembled payload,
including request text and stage outputs. A mixed payload must meet the rules
for each restricted class it contains. Pseudonymization can satisfy a configured
C1 transformation requirement. Commercially sensitive context remains restricted.
Hosted processing requires both current organization policy and an approved route
with verified provider and legal conditions. Block requests when classification
or a permitted route cannot be established. Apply the same constraints to
embeddings, retries, repairs and evaluation.

Keep reasons and policy versions in the audit trail while excluding payloads,
detected values and mapping contents. Compare local NER against the rule-based
baseline on permitted, labeled RU/KK development fixtures before promoting it
into the dispatch path.

## Verification

- Check the source labels, missing declarations, mixed C1/C2 inputs and derived
  artifacts against labeled synthetic fixtures.
- Report precision and recall separately for RU and KK, with labels and sample
  counts, and measure local scan latency. Record false negatives and unsupported
  formats as limitations.
- Run AC-08 to AC-10 against a mock provider. A blocked payload must produce zero
  outbound requests, including on a retry or repair. Logs must exclude planted
  canaries and raw values.

# Archived first-predefence speaker notes

These notes preserve the speaking text from the earlier TG-R05 presentation draft.
The headings and presenter assignments follow that draft. The
[submitted PDF](tenderguard_presentation.pdf) has its own slide order and content.

[Original presentation draft](https://github.com/Tortuev/TenderGuard/blob/898e9e8/docs/predefence/presentation.md)

## Slide 1: TenderGuard

**Presenter:** All members

Official topic: Design and Implementation of a Privacy-Preserving Multi-Agent RAG Platform for Automated Tender and Compliance Analysis for SMEs. Supervisor recorded in the proposal: Almas Ospanov; formal details and approval remain to be confirmed. Introduce the committee to the target platform and clearly separate it from the currently implemented database and synthetic prototype.

## Slide 2: Problem and users

**Presenter:** Ramazan Talgatov

The initial context is Kazakhstan, Russian and Kazakh documents, with IT and office equipment as the provisional pilot. The records describe two tender specialists and a process organizer. Do not describe the transcripts as representative validation or invent interview timing, client agreement or quantified savings. Public records use P01–P03.

## Slide 3: Aim and expected outcomes

**Presenter:** Rassul Akhmetov

The expected engineering outcome is a core platform, not just a document summarizer. Research and requirements precede implementation. Corpus design, justified technology decisions, controlled experiments and an explainable interface are separate objectives with their own evidence.

## Slide 4: Core workflow

**Presenter:** Rassul Akhmetov

These are planned platform actions. The standalone UX simulates the interaction without backend or model calls. Ingestion is a technical processing stage and need not be an LLM agent. Profiles and sealed run inputs prevent later evidence from silently changing an earlier analysis.

## Slide 5: Findings and uncertainty

**Presenter:** Rassul Akhmetov

Synthetic example: delivery within 10 calendar days. An applicable 7-day commitment supports met; a documented minimum of 14 days supports unmet; no applicable commitment supports unknown. Both met and unmet require company citations plus the tender citation. Missing evidence is not proof of violation. Legal applicability is a separate field; unresolved applicability is legal_unknown.

## Slide 6: Requirements and scope

**Presenter:** Rassul Akhmetov

Must means required for the core diploma platform, not a finished application at first predefence. Exclusions include automatic submission, payments, signatures, award prediction and unrestricted legal advice. Ramazan supplies TG-T03: data classes, routes, isolation, retention/deletion and measurable operational targets.

## Slide 7: Research foundation

**Presenter:** Daniyar Kairatov

The review includes ReAct, MAST, LegalBench, RAGAs, RAG privacy/poisoning/injection studies, BGE-M3, Self-RAG, ALCE and Lost in the Middle. Do not transfer their scores to RU/KK tenders. The retained research module has fuller study-specific notes. Fine-tuning does not resolve missing evidence or authoritative-document ambiguity.

## Slide 8: Regional systems comparison

**Presenter:** Rassul Akhmetov

The complete five-by-ten matrix and primary sources remain in the comparison document. UZEX is a contextual transaction-platform comparator. Unspecified means not established by reviewed sources, not absent. Kontur still announces advanced rollout from 23 October 2026; paid operation has not been tested. BiCo recheck was restricted. These observations do not prove uniqueness or comparative accuracy.

## Slide 9: Technology decisions

**Presenter:** Daniyar Kairatov

The ML technology record compares alternatives for embeddings, pipeline structure and hosted/local generation, with further retrieval design discussion. Model properties are candidate specifications. Parsing, embeddings, vector indexes, stage schemas and generator adapters are not yet integrated into the backend. Hosted open-weight inference still sends context outside the operator boundary.

## Slide 10: Architecture and dependency direction

**Presenter:** Rassul Akhmetov

Use the linked context, use-case and component diagrams during questions. The API is modular; do not present every logical module as a microservice. The architecture also includes the ER view, sequence and deployment. Dependency direction complements runtime authorization and egress enforcement; it does not replace them. Current code implements migration tooling, not these future layers.

## Slide 11: Privacy boundary

**Presenter:** Ramazan Talgatov

TG-T03 is still incomplete in the repository. Confirm classification, permitted routes, derived-output restrictions, audit/secrets, retention/deletion and operational acceptance targets. The current SQL public/private class is not the prototype C3 vocabulary. Foreign keys prevent invalid references but do not implement read isolation. Use synthetic data until the runtime controls are implemented and verified.

## Slide 12: UX prototype

**Presenter:** Ramazan Talgatov

Follow the UX walkthrough in the repository rather than treating this slide as a working system demonstration. Resolve roadworks versus IT pilot, TXT acceptance, role labels, C3 classification and the proposed 25 MB limit. Record actual participant observations and accessibility checks after the session.

## Slide 13: Evaluation design

**Presenter:** Daniyar Kairatov

RQ1 concerns retrieval; RQ2 concerns supported documentary findings; RQ3 concerns privacy controls; RQ4 concerns user interpretation. Status scores do not apply to B0. The corpus and numeric targets are provisional plans. Three authored synthetic diagnostics exist; they are not held-out natural-document results. Count every B2 stage and retry, and report different compute or evidence scopes explicitly.

## Slide 14: Team and delivery stages

**Presenter:** Ramazan Talgatov

All members contribute UI for their workflow and review each other. Authentication, isolation and source contracts precede private-data integration. B1 and development measurements precede the staged comparison and final freeze. Main risks are unsupported findings, privacy disclosure, corpus imbalance/leakage, resource overruns and incomplete review evidence. Later dates require agreement.

## Slide 15: Current evidence and remaining work

**Presenter:** Rassul Akhmetov

The eleven-component checklist maps all M0 tasks to artifacts and gaps. Do not equate a merged document, a Notion status or passing database CI with accepted platform functionality. There is no measured model improvement or completed privacy enforcement. The shared package is prepared for review, not supervisor approved.

## Slide 16: Next steps

**Presenter:** All members

The team confirms completion of member contributions and agreement on this summary. New supervisor comments are excluded from the current assembly request. Known guidance concerns document storage and the supplied architecture; it does not establish formal approval. Retain any actual review and rehearsal evidence without inventing a session, approval or measurement. Preserve the accepted pre-defense-1 tag unchanged.

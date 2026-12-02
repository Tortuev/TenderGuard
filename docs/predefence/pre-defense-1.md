# Pre-defense 1 submission note

The first pre-defense was on 24 October 2026. This retrospective note was prepared
on 2 December 2026 from the Git history and the written R1/R2 record.

## Submitted snapshot

- [TenderGuard repository](https://github.com/Tortuev/TenderGuard)
- [`pre-defense-1` tag snapshot](https://github.com/Tortuev/TenderGuard/tree/pre-defense-1)
- [`5a28c52` tagged commit](https://github.com/Tortuev/TenderGuard/commit/5a28c52bca494e5fc22a099adb4bef6819290cbe), recorded on 24 October 2026 at 01:07 UTC+05:00

The repository was assembled between 17 and 24 October, with most of the work
recorded close to the pre-defense. The tag is lightweight. The tagged commit put
the supervisor record on `main` by direct push, with the team response fields
still blank. The acceptance and confirmation fields in the supervisor record
remain blank at this snapshot.

| Area | Material in the tag |
| --- | --- |
| Proposal and studies | [Proposal](../project-proposal/proposal.md), [literature review](../literature-review/literature-review.md), [system comparison](../system-comparison/existing-systems.md) and [technology comparison](../technology-comparison/ml-technologies.md) |
| Relevance | [Three team-supplied interview records](../relevance/expert-interviews.md) and [recommendations](../relevance/experts-recommendations.md) |
| Requirements and design | [Functional, security and non-functional requirements](../requirements/requirements.md), [architecture](../architecture/architecture.md), [integration contracts](../architecture/contracts.md) and SVG exports |
| Prototype and presentation | [Synthetic HTML prototype](../ux/TenderGuard.html), [walkthrough guide](../ux/walkthrough.md) and [presentation PDF](../presentation/tenderguard_presentation.pdf) |
| Evaluation and coordination | [Evaluation plan](../evaluation-plan/evaluation-plan.md), [dataset plan](../dataset/dataset-and-annotation.md), [project plan](../project-management/project-management.md) and [R1/R2 feedback record](../supervisor-feedback/supervisor-feedback.md) |
| Implemented code | [PostgreSQL schema, migrations and integration tests](../database/database.md) |

The working code covered the PostgreSQL schema and migration tooling. The
prototype used synthetic records. The application API, authentication and read
isolation, end-to-end ingestion, retrieval and model processing were still
planned.

## Unmet conditions at tagging

The [R2 verdict](../supervisor-feedback/supervisor-feedback.md#37-verdict) listed
five conditions that remained unmet at the submitted snapshot.

| Feedback | What was missing |
| --- | --- |
| SR2-01 | A reviewed PR for the feedback record and dated team responses with commit or PR links. |
| SR1-01 | Evidence of `main` and tag protection, plus a retrospective submission note. |
| SR1-06 | Interview metadata and confirmation of collection context and consent. P01–P03 were team-supplied records with provenance still pending. |
| SR1-16, SR2-03 | `.env.example`, README setup and test instructions, working documentation links and the submission note. |
| SR2-02 | Correct rendering of the Markdown requirement tables. |

## After the tag

On 2 December 2026, GitHub's `main` still pointed to `5a28c52`. Two post-tag fixes
were submitted for review on separate branches.

- A4, SR1-16. The local setup and test instructions and `.env.example` were restored.
  All 59 tests passed on a clean clone. [PR #16](https://github.com/Tortuev/TenderGuard/pull/16)
- A6, SR2-03. The component links were repaired and the archived speaker notes
  were recovered. [PR #17](https://github.com/Tortuev/TenderGuard/pull/17)

## Follow-up

The dates below are the original targets from the November action plan.
The [project tracker](../project-management/project-management.md) links to the
live schedule. The [R2 carry-over list](../supervisor-feedback/supervisor-feedback.md#4-items-carried-over-to-pre-defense-2)
gives the individual feedback items and reasons.

| Work | Owner | Original target |
| --- | --- | --- |
| A1, A2, A5, A8–A10. Repository rules, team responses, requirements tables, interview evidence, committee remarks and vocabulary | Ramazan Talgatov, with each owner contributing their own responses | 6 November 2026 |
| A3, A4, A6, A7. Submission note, local setup, documentation links and AI-assisted work disclosure | Rassul Akhmetov, with each author contributing their disclosure | 6 November 2026 |
| B1, B8. Literature and evaluation plan | Daniyar Kairatov, with literature contributions from the team | 13 November 2026 |
| B2, B4–B6, B10. Comparison, requirement verification, proposal, diagram exports and Git identity | Rassul Akhmetov, with Ramazan on security and non-functional requirements | 13 November 2026 |
| B3, B7, B9, B11. ADRs, external prototype walkthroughs and publication, project management, cost and accessibility requirements | Ramazan Talgatov | 13 November 2026 |

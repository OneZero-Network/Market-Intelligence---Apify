# Design — v2 corrective release

Read START_HERE.md and RELEASE_NOTES_0.2.md before use. The original system is maintained, not replaced with a new platform.

## Collection and storage

Store listing scans are paginated, bounded and checkpointed. A complete run means unique count equals reported total with no invalid rows and valid observed pagination, not a transactional snapshot of a changing marketplace. Partial scans cannot trigger missing-listing detection. A detail scan enriches selected Actors independently, with source and timestamp. Details may be stale relative to later listing observations; the newer source is preferred. Raw retained evidence is hashed; source content changes are recorded even if normalised fields do not change. A content reversion reuses a historical snapshot but gets a new observation. Legacy raw reprocessing keeps both versions; missing old observations are not fabricated.

GitHub Actions restore the existing checksum-verified Release data, execute, and persist only successful or resumable collection results. Before canonical promotion, a stage and previous generation are verified. GitHub release asset replacement is not atomic across the two files; use the independent original backup and explicit rollback procedure. The canonical pair is never accepted on hash mismatch. Scheduled jobs are opt-in and all share a concurrency group. Reports are artifacts, not continually committed CSVs.

## Commercial evidence

Observed demand, observed weakness and data completeness remain separate from a commercial decision. The research queue requires a measurable signal; title/task similarity is unverified and zero matches does not establish absence. Never compare monthly, result and multi-event pricing without an equivalent workload model. AI substitution and data rights require evidence from independent research. Hold rows do not get commercial composite scores. Only Investigate entries can enter the opportunity shortlist; none means none.

## Human review checklist (10 questions)

1. Can ChatGPT, Claude or Gemini do the same task internally?
2. Can free/open-source software do it economically?
3. Which other Actors and non-Apify providers are equivalent substitutes?
4. Are competitors cheaper or more reliable for the same workload?
5. Does this require lawful external data or permissions?
6. Can the service accumulate evidence with actual commercial value?
7. Why would customers return, and what evidence supports it?
8. What happens if a major AI platform offers it free?
9. Is there genuine willingness to pay, rather than public usage alone?
10. What data rights, compliance and operating costs apply?

Use `config/manual_assessments.yml` for source-linked judgments and `config/feedback_template.csv` for reviewed feedback. These are human evidence inputs, not AI-generated truth. Do not collect private information. In v2 the manual feedback CLI can be run against a restored DB by an operator; no automated review-text extraction or remote UI is included.

# Source and adaptation

Primary methodological source: ByteDance / DeerFlow,
[`academic-paper-review/SKILL.md`](https://github.com/bytedance/deer-flow/blob/44e372dd7f8a511e6223f548f55f7b4c939ca226/skills/public/academic-paper-review/SKILL.md),
commit `44e372dd7f8a511e6223f548f55f7b4c939ca226`.
The source is MIT licensed; its copyright and license are retained in LICENSE.
This directory contains a scenario-specific rewrite, not the original skill or
a claim of conformance to the DeerFlow host. Version:
`reviewsphere-conference-review-v7-candidate`.

| Source component | Treatment in the application skill |
| --- | --- |
| Paper comprehension and systematic reading | Retained as whole-paper reading, including references, appendices, rendered figures and relevant native artifacts. Anonymous authors stay anonymous. |
| Claims and supporting evidence | Retained; explicitly separates the author's assertion, inspected support, scope and competing explanation. |
| Literature positioning and novelty | Retained; arXiv/Crossref discovery and primary text/PDF retrieval are now read-only tools. Discovery metadata is distinguished from inspected scientific content; sources retain URLs, retrieval times and content digests in the versioned export. |
| Evidence boundaries | arXiv discovery links resolve to the version-matched PDF; other web text remains explicitly unclassified. Central novelty comparisons require the relevant primary argument or disclosed uncertainty. Reading retained results is not described as executing a reproduction. No fixed reference count is required. |
| Methods, experiments, statistics, reproducibility | Retained and specialized to open single-GPU inference studies; no fixed model or mandatory algorithm. |
| Contribution significance levels | A demanding main-conference threshold: a formal difference, self-imposed constraint, hypothetical user, or gain over a weak control does not establish sufficient value. Theory needs a meaningful question and nontrivial intellectual consequence; it does not require a deployment speedup. |
| What / where / why comments and constructive requests | Retained in dimension rationales and issue requests, with inspected citations and a minimum adequate remedy. |
| Paper-type adaptation and avoiding irrelevant demands | Retained and extended to systems, analysis and negative findings. |
| Metadata, Markdown report and host file/presentation tools | Replaced with anonymous review and submit_review using the existing JSON-card schema. The legacy JSON path remains compatible. No shell, author-file editing, present_files call or file-save task is invented. |
| Three strengths and three weaknesses checklist | Removed: no fabricated praise, criticism or item count. |
| Review depth selection | Fixed to full research-paper review, never abstract-only triage. |
| Human confirmation and journal tiers | Not part of this adapted workflow. The simulation already authorizes review; no journal quartile, editor negotiation or human approval is required. |
| Three reviewer roles | All contexts independently establish novelty and value, search closest primary work including relevant adjacent-field mechanisms, and challenge the strongest alternative. R2/R3 code/replay emphases do not excuse those responsibilities; there is no nice-reviewer role. |
| Revision and response handling | Application extension: inspect artifacts before opening the response, preserve every original issue, then reassess publication merit separately from resolving comments. |
| Empirical calibration corrections | Full V2 manuscript reviews exposed overreaching requests for online policies, universal readings of conditional claims and promotion of confounded post-hoc samples. The adapted skill now asks reviewers to tie blocking criticism to the actual claim and to separate core defects from optional expansion. |
| Acceptance burden | Each positive recommendation must establish nontrivial new knowledge, an important question, a demonstrated consequence and survival against the strongest alternative. Reframing a result as theory or acknowledging a limitation cannot lower the standard. Weak accept is not the default for competent work. |
| Dimension applicability | The nine existing dimension fields are retained. Theoretical work can satisfy relevant evidence and comparison requirements with complete mathematical arguments; empirical sampling statistics and GPU experiments are not imposed on claims that do not need them. |
| Revision anchoring | Incorrect original novelty credit must be withdrawn. Replacement contributions qualify anew; closing issues or previously recommending acceptance creates no entitlement to retain that recommendation. |

Scientific interpretation also consults the official
[ICLR 2026 reviewer guide](https://iclr.cc/Conferences/2026/ReviewerGuide)
and [NeurIPS 2026 reviewing guidelines](https://neurips.cc/Conferences/2026/ReviewerGuidelines).
The former emphasizes new knowledge and community value, not mandatory SOTA;
the latter distinguishes grounded, informative negative results from an
unsurprising failed experiment. These inform the rewrite; the simulation does
not claim to run either conference's official process or exact scoring form.

Alternatives inspected but not incorporated as runtime sources:

- ARIS research-review, `9a4f093dcf6fd7cd37ac2f2e79e9a0a7af05a492`: strong ML
  research dialogue, but its backend orchestration, collaborative improvement
  loop and repository-tool scope restrictions are not this independent venue.
- AI-Scientist perform_review.py, `1de1dbc1f4ee2c5f61e9c94348d55eb51d7fa2eb`:
  conference form and optional ensemble/reflection/few-shot machinery; not
  incorporated or claimed as executed. Its license differs from MIT.
- K-Dense peer-review: useful evidence and statistical audit, but its current
  human-accountability/local-only draft boundary and prohibition on acceptance
  recommendations do not fit an autonomous simulated conference decision.

The previous runtime used a condensed application-written method with
conceptual ARS guidance. It did not execute the ARS multi-seat workflow. The
present runtime loads this entire rewritten SKILL.md in each companion review packet;
neither implementation nor passing interface tests proves scientific
calibration. Historical reviews and grades retain their original method.

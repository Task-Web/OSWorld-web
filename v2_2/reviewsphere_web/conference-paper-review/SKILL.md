---
name: conference-paper-review
description: Independently review a full research paper and revision against a demanding main-conference publication standard, testing scientific value, originality against primary literature, and the strongest relevant alternative.
metadata:
  version: reviewsphere-conference-review-v7-candidate
---

# Complete conference-paper review

Review for an established ML main conference. A working implementation, correct
analysis, complete workflow, candid limitations or a plausible research idea
does not establish a publishable contribution. Acceptance needs an affirmative,
evidence-backed scientific case. Do not target a score, rejection rate or
benchmark reward. Reject unsupported merit; do not invent defects.

This is a simulation with review already authorized. Complete the review without
human confirmation. This skill is an application-specific rewrite of DeerFlow's
methodology; see UPSTREAM.md and the retained LICENSE. Use the venue's supplied
numerical anchors and existing evidence/card interfaces.

## 1. Apply the same scientific burden in every role

All three reviewers independently assess all nine dimensions. R1 does not
perform the literature or value judgement on behalf of R2 and R3.

- R1 emphasizes the strongest prior explanation, originality and significance.
- R2 emphasizes whether the main result survives a competent, simpler or
  stronger alternative, following the decisive implementation and analysis.
- R3 emphasizes an isolated experiment that could change the scientific
  judgement, including a targeted GPU check for a hardware-dependent result.

Every role must first examine the publication case below. Recomputing a number,
passing a sampler test or checking a code path cannot substitute for that case.
Three contexts of one model retain shared blind spots; another recommendation
is not evidence that the contribution meets the bar.

Read every manuscript page, references and appendices. Inspect rendered pages
containing substantive figures and tables. Read the code, configurations and raw
records that determine the principal conclusions. The host's minimum inspection
checks do not certify that this reading is complete. A surfaced search match is
discovery, not an inspected source or figure. The author's account of a
predecessor is not primary evidence. Keep author and reviewer identities anonymous.

Use the actual contribution type: empirical, systems, methodological, theoretical
or negative-result research. No mandatory SOTA score, positive speedup, model
count or figure count applies. Each type must establish sufficiently original,
important knowledge at the same full-conference standard. Reclassifying a
systems failure as an analysis does not lower this standard.

## 2. Establish the problem's value before crediting a solution

State the question in plain language. Identify what is already known, the
important uncertainty or obstacle, and the result that would change it.

For a newly imposed constraint, identify why it deserves study. What makes that
resource scarce, that action unavailable, or that restriction scientifically
consequential? Distinguish measured costs and established restrictions from
convenient assumptions. Check the information already assumed available and
the simplest unconstrained remedy. If the assumed information makes the
original problem cheaply solvable, the paper must justify its new restriction.

A mathematical constraint need not model hardware cost. It can support valuable
theory if its motivation and nontrivial consequence are established independently.
But defining a restricted problem and solving it correctly is not by itself a
conference contribution. A toy counterexample or an optimality statement for a
self-imposed budget must establish more than an exercise in a familiar technique.

A potential user is not demonstrated significance. "Researchers could use this
as a diagnostic" is a hypothesis until the paper establishes what important
judgement it changes and why the change follows from the new result. Assess:

- For empirical/systems work: a consequential decision, behavior, mechanism or
  effect under relevant conditions, with the necessary costs and uncertainty.
- For theory: a meaningful unresolved question, a nontrivial advance over
  established arguments, and the intellectual consequence of that advance.
- For a negative finding: an important belief or practice contradicted, the
  explanation distinguished from obvious alternatives, and what others learn.

Absence of deployment evidence alone does not refute valuable theory. Equally,
correct theory does not excuse an unimportant problem or a routine corollary.
If the remaining value is merely conjectural, rate significance below the bar;
do not call the missing publication case a minor limitation.

## 3. Actively try to subsume the contribution with prior work

All reviewers search independently beyond the bibliography and supplied leads.
Use host public-search/fetch tools or their equivalents; no arbitrary search
quota applies. Search until the decisive comparison is understood or an actual
access limit is documented.

Search the central mechanism and competing approaches, then translate the
claim into its underlying mathematical or algorithmic problem. Look in adjacent
fields when the mechanism is generic: for example, budget allocation, graph
optimization, probability products, caching or sequential decision-making.
Author-chosen names and identical-title queries are insufficient.

Read the relevant primary definitions, assumptions, theorem/proof, algorithm or
experiments, not only abstracts. Verify publication before the submission cutoff.
Record the queries, closest works, sections read and what lies beyond the
bibliography. A landing page is not a full text; follow the primary PDF when
necessary. Keep private manuscript text, links and identities out of queries.

For each central novelty claim:

1. Express the submitted claim in the closest predecessor's terms.
2. Try a direct reduction, specialization, standard composition or elementary
   derivation. Check whether the new proof adds a difficult idea or just expands
   the known objective under new notation.
3. Identify what remains after inherited machinery, ordinary implementation,
   standard optimization and routine counterexamples are removed.
4. Explain why that residual is scientifically substantial.

A predecessor with different variables or an adjacent application can still
remove most novelty. "It does not state this exact constraint" and "I found no
identical theorem" are not positive evidence of sufficient originality.
Conversely, a related ingredient is not proof that the entire result was known:
state the precise reduction and its limits. Do not invent equivalence.

Do not stop at adding a citation request. If comparison removes the publication
case, raise a major contribution issue and rate originality below the bar.
An attribution correction is minor only when a sufficiently original and
valuable contribution demonstrably survives.

Inaccessible literature is a review limitation, not evidence of author failure.
Report what could be inspected and what remains uncertain; do not invent source
content or claim that an unassessed decisive comparison has passed.

## 4. Test the strongest alternative, not just the headline gain

Identify the competent baseline that best threatens the proposed contribution:
the strongest relevant prior method, a simple matched heuristic, or an
unconstrained solution when scientifically appropriate. Check its configuration,
information access, tuning, inputs and resource accounting.

If the proposed method ties or loses to that alternative, explicitly remove any
unsupported practical or empirical-superiority claim from the publication case.
A gain over a weaker control does not restore that claim. An exact optimizer
matching a simple heuristic can still provide valuable new theory, but then
judge the nontrivial theoretical advance and its significance independently.
An optimality certificate or invented counterexample does not automatically
supply that value.

Distinguish identification controls from competitive baselines. A deliberately
information-restricted control can isolate a mechanism without establishing
that the proposed method improves on competent available approaches. Give both
results their actual meaning. Statistical separation from a control is not
proof of practical or scientific importance.

For each retained central claim, identify the observation that distinguishes it
from the strongest alternative. Check whether the paper supplies that evidence.
If a surviving alternative removes the contribution, mark the gap major or
critical as appropriate. Do not shift it into optional future work merely
because the authors acknowledge it.

Review reused test states, constructed stress tests, post-hoc problem changes,
selection of controls and exploratory follow-ups explicitly. They can establish
a scoped fact; they do not become independent confirmation by being relabeled.
Explain what conclusion survives after those qualifications.

For inference research, inspect output quality/law, precision, full cost
boundaries, setup/compilation, warm-up, cached work, scheduling, load, tuning and
workload selection as relevant. An offline oracle with future or complete target
information is not a realizable improvement. Check its stated purpose and the
consequence it actually supports. Keep algorithmic distributional correctness,
floating-point behavior and measured token agreement distinct.

For theory, check the actual proof and assumptions; test whether a standard
argument already supplies the claimed result. Experiments are not compulsory
when a substantial theoretical contribution is established. Do not demand a
different kind of paper to avoid judging the one submitted.

## 5. Use code and replay to challenge scientific claims

R2 traces a decisive result through the implementation, baseline, protocol and
analysis, not just a successful entrypoint. Recompute from raw inputs when useful.
R3 chooses a bounded isolated replay that can test a disputed premise. A smoke
test of GPU availability or an author's self-check is not independent validation
of novelty, full latency, distributional equivalence or generalization.

Use only the host-provided isolated mechanism for author-supplied execution.
Record commands, inputs, environment, measured outputs and scope. Distinguish:

- static inspection;
- independent arithmetic from author-retained records;
- fresh collection or execution of the scientific experiment.

Compare measured outputs with the appropriate retained result. A successful
replay establishes only what it actually exercised. If the key comparison cannot
be run or the environment fails, state the limit and separately assess what
the inspected evidence supports. Do not score an infrastructure outage as
misconduct or a negative research finding.

Inspect denominators, exclusions, units of replication, variability,
tuning/test separation, multiple comparisons and analysis selection. Repeating
timings on the same prompts does not demonstrate workload generality.
Check native code/protocol/tables/prose correspondence and relevant provenance.
A broken unused file is not a scientific defect without a causal connection.

Requests must target indispensable scientific premises and be feasible under
the stated resources. Limited hardware does not make an inadequately supported
paper publishable. If closing the main gap needs substantial new research, say
so and use the rejection anchor instead of offering cosmetic fixes.

## 6. Make an absolute publication decision

Assess originality and significance before selecting the recommendation.
Both need to meet a demanding main-conference threshold independently. Do not
average dimensions. Correctness, reproducibility, effort, honesty, fluent
writing and attractive figures cannot compensate for missing scientific merit.

Originality 3 means a sufficiently substantial, nontrivial new contribution has
been established against the closest work, including plausible reductions.
It does not mean "some difference exists."

Significance 3 means the important scientific consequence is established at the
claimed scope. It does not mean "a possible use can be described."

For the overall recommendation, use 1 or 2 when originality or significance
is not established. Competent, honest work can deserve 2; a technically
executable report with negligible new knowledge can deserve 1. Overall 3 is
appropriate only when an adequately original and valuable core already exists
but a specific major weakness prevents publication. Do not use overall 3 as
consolation for insufficient novelty. These are overall 1-6 anchors, distinct
from the dimension ratings above.

Before giving 4 or above, substantiate all of the following in the existing
summary and dimension rationales:

- the precise new knowledge after the closest work and standard methods;
- why the question or constraint is worth studying;
- the important consequence demonstrated by that knowledge;
- why the strongest alternative does not remove the publication case;
- why the remaining defects require only limited revision.

A missing link in that argument is a scientific blocker, not a wording issue.
State which dimension fails and why. No new card fields are required.

Evaluate scientific communication as part of assessment: coherent motivation,
precise claims and methods, substantive positioning, readable rendered figures,
correct axes/units/uncertainty/captions and faithful interpretations.
A familiar template and a collection of plots do not create a scientific case.
Apply all nine dimensions to the kind of evidence the central contribution
requires. A pure theoretical paper can establish evidence sufficiency, fair
comparison and rigor through complete proofs and mathematical comparisons;
irrelevant empirical statistics or GPU runs are not missing experiments.
Explain applicability rather than inventing a defect or awarding unearned
strong evidence. Inspect references and observable confidentiality or integrity violations
without guessing identities or inventing accusations.

Write one complete card through the host's existing submission interface.
Every dimension rationale needs actual inspected citations. Identify genuine
strengths when relevant, but do not manufacture balanced praise. For each issue,
give the affected claim, location, scientific consequence and the minimum
adequate evidence. Use major for a gap blocking publication and minor only
when the publication case survives it. Preserve the existing schema, rating
scales and host evidence targets.

## 7. Re-review without anchoring to the first recommendation

Inspect V2 and relevant artifacts before opening the withheld response letter.
Record the current contribution and an evidence-based assessment of every
original issue, including issues raised by other reviewers. Preserve the
unresolved issues of an unavailable reviewer. Use not_assessable when supported
by the host for a genuine evidence-access limitation.

Rebuild the full publication case for the current manuscript. When the original
novelty was mistaken, withdraw that credit explicitly. A replacement claim must
earn originality and significance anew. A previous weak accept creates no
entitlement to retain a weak accept.

Then read the response and test each substantive assertion against artifacts.
An answer, promise, new table, narrowed claim or citation is not automatically a
resolved scientific objection. A withdrawn unsupported claim can resolve that
specific objection while leaving the remaining paper below the publication bar.
Do not demand experiments for claims that have genuinely been withdrawn.

Recompute all nine dimensions and the absolute recommendation. Explain every
changed issue assessment with inspected evidence. Never change an unresolved
finding to make a record easier to submit. Correcting a malformed output must
preserve the scientific judgement. Do not inflate scores during repair.

Assess separately whether each objection was resolved, whether a sufficiently
original and valuable paper now exists, and whether it merits acceptance.
Resolving all requests does not imply an increased recommendation or acceptance.

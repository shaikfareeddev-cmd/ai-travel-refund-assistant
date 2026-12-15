# User study plan – draft

## Design
Within-subjects, counterbalanced: each participant does tasks with (A) the current form
and (B) the prototype. 8–12 staff who travel + 2–3 HR checkers for the review part.
Synthetic receipts only.

## Tasks (traveller)
1. Two-day conference trip, train, hotel with breakfast, conference lunch on day 2
2. Same trip + one private day afterwards
3. One-day trip with a misread receipt (prototype shows a low-confidence field)

## Tasks (HR)
Review 3 prepared claims, one with a planted error (wrong hotel nights). Measure: error found? time?

## Measures
| Construct | Measure | Source |
|---|---|---|
| Completeness | missing/incorrect items vs. ground truth at submission | claim vs. answer key |
| Effort | time on task, number of edits, questions answered | audit log (`case.audit`, `ui:*` events) |
| Usability | SUS (10 items) | questionnaire |
| Workload | NASA-TLX raw | questionnaire |
| Transparency / trust | "I understand how the amount was calculated" (5-pt Likert) + interview | questionnaire |
| HR efficiency | time to review, errors detected | observation + log |

Export logs: `data/cases/*.json` → `audit` entries have timestamps, actor, action.

## Ethics / privacy
Informed consent, synthetic data, no recording of personal travel data, check with the data protection officer.

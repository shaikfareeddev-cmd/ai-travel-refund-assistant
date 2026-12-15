# Process model: as-is and to-be

> **The as-is model is a hypothesis.** It follows a typical expense process (application, approval, claim, checks, reimbursement). It must be validated and refined in workshops with the HR travel team before use. Mermaid diagrams are used here. Model them in BPMN 2.0 (e.g. Camunda Modeler or bpmn.io) for the final documentation.

## As-is (hypothesis)

![as-is](images/process_asis.png)

```mermaid
flowchart TD
  A([Trip needed]) --> B[Traveller fills travel application]
  B --> C{Manager / HR approve?}
  C -- no --> X([Trip not approved])
  C -- yes --> D[Trip takes place]
  D --> E[Traveller fills claim form, attaches receipts]
  E --> F[HR checks form against receipts and rules]
  F --> G{Complete and correct?}
  G -- no --> H[HR asks traveller: missing receipt, times, meals, private days]
  H --> I[Traveller answers / resubmits]
  I --> F
  G -- yes --> J[HR calculates / confirms amounts]
  J --> K[Payment via finance system]
  K --> L([Archived])
```

**Pain points to verify with HR (assumptions):**
- Loop F→G→H→I: how often, and how long does each round take?
- Manual matching of receipts to days, and of meals to per-diem deductions.
- Private extensions, which are hard to spot.
- Missing times and missing receipts.

**Measures to collect from HR (baseline for H2a/H2b):**
- Share of claims needing at least one clarification round.
- Mean number of rounds.
- Lead time from submission to payment.
- HR minutes per claim.
- The most frequent clarification reasons.

## To-be (prototype scope)

![to-be](images/process_tobe.png)

```mermaid
flowchart TD
  A([Trip done]) --> B[Traveller uploads receipts + application data]
  B --> C[[System: OCR → masking → hybrid extraction → timeline → rules]]
  C --> D[Traveller checks flagged fields, answers targeted questions]
  D --> E{Blocking issues left?}
  E -- yes --> D
  E -- no --> F[Traveller submits]
  F --> G[HR reviews draft: points to check, evidence, citations, audit log]
  G --> H{OK?}
  H -- no, with note --> D
  H -- yes --> I[HR marks as checked]
  I --> J[Payment via existing finance system - unchanged]
```

**What changes:**
- Clarifications move **before** submission, into the targeted dialogue.
- HR starts from a draft with evidence instead of raw forms.
- Payment and approval stay exactly where they are (out of scope; no automation).

## Simulated effect (synthetic data, E4)

The end-to-end simulation is an input for later process simulation, not a result about real users.

| Scan quality | Claims complete before → after dialogue | Questions per claim | Claim total correct |
|---|---|---|---|
| clean | 90 % → 100 % | 1.3 | 100 % |
| bad (level 3) | 0 % → 93 % | 7.8 | 10 % |

**Implication for the HR review design:** a complete claim is not necessarily a correct one. The HR view must show low-confidence and ungrounded values prominently, and HR should check samples against the receipt images.

## Next steps

1. Run as-is workshops with HR. Shadow 3–5 real claims (anonymised) and measure the baseline numbers above.
2. Validate and redraw both models in BPMN, and agree the priority cases (e.g. domestic conference trip, day trip, trip with private extension).
3. Run a process simulation (e.g. BIMP or Camunda) with the baseline vs to-be parameters (rounds, times). The to-be parameters come from the user study (`docs/user_study.md`).

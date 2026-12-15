# Research design

## 1. Framing

The project follows **Design Science Research** (Hevner et al., 2004). There are three cycles:

- **Relevance:** HR's actual problem, which is incomplete claims and manual checking.
- **Design:** build the artefact iteratively and evaluate it.
- **Rigor:** grounded in IR, document AI, calibration and human–AI interaction literature.

The artefact is the prototype in this repository. It produces two kinds of contribution:

- **Part A:** a hybrid architecture plus its evaluation.
- **Part B:** a workflow design plus its evaluation.

## 2. Research questions and hypotheses

### Part A – Document AI and hybrid architecture

**RQ1.1** Does a hybrid pipeline (local LLM + deterministic rules + grounding in the OCR text) extract claim-relevant fields more reliably than an LLM-only baseline?
- **H1a:** Hybrid has higher field accuracy than LLM-only on the same receipts. Tested with McNemar on paired fields; effect size reported as difference with 95 % CI.
- **H1b:** Hybrid is more reproducible across runs. Measured as identical outputs over *k* runs.

**RQ1.2** Are the pipeline's confidence scores informative enough to direct human attention?
- **H1c:** Wrong fields get lower confidence than correct ones (AUROC > 0.5, and clearly above for practical use).
- **H1d:** Hybrid confidence is better calibrated than the LLM-only nominal confidence (lower ECE).

**RQ1.3** How does accuracy degrade with scan quality, and which component limits it?
- Robustness curve over controlled degradation levels 0–3.
- Ablations: OCR pre-processing, Tesseract page-segmentation mode, text-only vs vision model.

**RQ1.4** Can a retrieval-augmented assistant answer traveller questions from the organisation's guidelines with valid citations, and abstain when the guidelines don't cover a question?
- **H1e:** Hybrid retrieval (BM25 + multilingual embeddings, RRF) improves Hit@1 over BM25 alone, especially for German questions.
- **H1f:** Abstention keeps out-of-scope answers below *x* % with false abstention below *y* %. *x* and *y* are agreed with HR beforehand.

### Part B – Workflow and user evaluation

**RQ2.1** Does the targeted-question workflow increase submission completeness compared with the current form-based process?

**RQ2.2** How does it affect user effort (time, edits, questions) and perceived transparency and trust?

**RQ2.3** What do HR checkers need from a draft (evidence, citations, flags) to review faster without missing errors?

- **H2a:** More claims reach HR without missing information (complete on first submission).
- **H2b:** Time on task is lower or equal and SUS is higher than with the current forms.
- **H2c:** HR finds a planted error at least as often and in less time with the evidence view.

## 3. What the prototype already supports

| Need | Where |
|---|---|
| Switchable modes for ablation (rules_only / ai_only / hybrid / mock) | `EXTRACTION_MODE`, `app/extraction/pipeline.py` |
| Per-field confidence + evidence snippet + provenance | `Receipt.evidence` |
| Deterministic, versioned rules with rule ids → citations | `config/rules.yaml`, `app/rules/engine.py` |
| Controlled degradation of scans | `eval/degrade.py` |
| Field metrics, CIs, McNemar, ECE, AUROC, robustness figure | `eval/experiments.py`, `eval/stats.py` |
| End-to-end simulation with an oracle traveller | `eval/experiments.py` (E4) |
| RAG benchmark: dev/test split, ablations, abstention, per language | `eval/kb_eval.py`, `eval/kb/questions.jsonl` |
| OCR configuration ablation | `eval/ocr_ablation.py` |
| Interaction logging for the user study | `case.audit`, `ui:*` events |
| Reproducibility: seeds, code hash, environment in every report | `eval/results/REPORT.md` |

## 4. Experimental protocol (part A)

### 4.1 Data
- **D-syn:** the synthetic generator with fixed seeds, used for development and as a sanity check only.
- **D-real:** about 150–300 anonymised receipts from past claims, approved by HR and the data protection officer. Two annotators label the gold fields.
  - Report inter-annotator agreement.
  - Freeze the set before the final runs.
  - Split it into development and test sets. The test set is touched only once at the end.
- **D-qa:** 60–100 real traveller questions collected with HR, plus out-of-scope questions. Gold sections are labelled by HR.

### 4.2 Systems
- Local LLMs: e.g. Qwen2.5-7B-Instruct and Llama-3.1-8B-Instruct for text; Qwen2.5-VL-7B for vision.
- Fixed temperature 0 and seed; model versions pinned by tag/digest.
- OCR: Tesseract 5. Optional comparison: PaddleOCR, or a vision LLM without OCR.

### 4.3 Metrics
- **Extraction:** field accuracy and receipt exact match, with cluster-bootstrap 95 % CIs that resample receipts, because fields of one receipt are not independent.
- **Confidence:** ECE (Pakdaman Naeini et al., 2015; Guo et al., 2017) and AUROC for error detection.
- **Flagging:** error-flag recall and false-flag rate at the UI threshold.
- **Reproducibility:** share of receipts with identical output over 5 runs.
- **Speed:** seconds per receipt on stated hardware.
- **Retrieval:** Hit@1, Hit@3, MRR; abstention accuracy and false abstention (Kamath et al., 2020, selective QA).
- **Generated answers:** citation validity and citation correctness (cites a gold section). Optionally RAGAS-style faithfulness (Es et al., 2024) with a local judge model, reported as an approximation.

### 4.4 Statistics
- Paired comparisons on the same items use the exact McNemar test (McNemar, 1947; Dietterich, 1998).
- Report effect sizes and CIs, not only p-values. Correct for multiple comparisons (Holm) when testing several models.

## 5. Protocol (part B)

- Within-subjects user study, counterbalanced: current form vs prototype. Details in `docs/user_study.md`.
- Measures:
  - completeness against an answer key
  - time on task
  - edits and questions answered (from the audit log)
  - SUS (Brooke, 1996)
  - NASA-TLX (Hart & Staveland, 1988)
  - a transparency/trust scale
  - an HR error-detection task
- Process modelling: as-is and to-be BPMN (Dumas et al., 2018) with HR. Simulated throughput uses the E4 interaction counts as input.
- Design guidelines checked against Amershi et al. (2019). Automation-bias risks (Parasuraman & Riley, 1997) are addressed by the flags, the evidence view and the absence of auto-approval.

## 6. Preliminary results on synthetic data (development only)

See `eval/results/REPORT.md` and `eval/results/kb_eval.md`, regenerated by `make experiments kb-eval`. Current observations:

All numbers below come from 30 synthetic trips (621 fields) with seed 2027, using the rules-only mode. The LLM modes require Ollama and have not been run yet.

1. **OCR is the bottleneck under degradation.**
   - Field accuracy by scan level, with 95 % cluster-bootstrap CIs: 98.7 % [97.8, 99.5] at level 0, 95.3 % [93.4, 97.0] at level 1, 25.6 % [22.6, 28.8] at level 2 and 0.8 % at level 3.
   - Level-2 scans are still easy for a human to read.
2. **Classic pre-processing is a negative result.**
   - Upscaling, median filtering and Otsu binarisation did not help Tesseract and made degraded scans worse.
   - On level 2, the total was read correctly on 7/28 receipts raw and 1/28 with upscaling plus median filtering (`eval/ocr_ablation.py`).
   - This motivates testing a vision model under H1. OCR-free document models were proposed precisely because OCR errors propagate into later processing steps (Kim et al., 2022).
3. **Silent errors: the main argument for the hybrid design.**
   - Rule confidence is constant for every value found, so it cannot separate correct from misread values: AUROC 0.50 on clean scans.
   - It only "detects" fields that are missing entirely (AUROC 0.86 at level 2).
   - End-to-end (E4), the simulated dialogue raises completeness on level-3 scans from 0 % to 93 % of claims, but only 10 % [0, 23] of totals are correct (mean absolute error €61). Misread values are never questioned.
   - Completeness without correctness is the failure mode the grounding and agreement checks in hybrid mode target (RQ1.2, H1c).
4. **Keyword retrieval works within a language, not across languages.**
   - Synonyms and compound splitting raise Hit@1 from 55 % to 85 % (test split).
   - English questions reach 100 % Hit@1 with 0 % false abstention. German questions over the English placeholder guideline reach 73 % Hit@1 with 45 % false abstention.
   - This is the gap H1e targets with multilingual embeddings (bge-m3; Chen et al., 2024). The real guideline will be German, so all retrieval numbers must be re-measured on D-real.

## 7. Threats to validity

- **Construct:** the synthetic receipts and placeholder rules are not the organisation's. Accuracy on them is an upper bound. The questions were written by the same people who wrote the guideline, which favours keyword overlap.
- **Internal:** extractor development used the same templates as the evaluation. On D-real, freeze the development set and the code before evaluating on the test set.
- **External:** one organisation, German domestic trips, and one OCR engine. Model behaviour depends on version and hardware.
- **Conclusion:** small samples give wide CIs (already visible in the KB benchmark). Use paired tests and report CIs.
- **Simulation (E4):** the oracle traveller always answers correctly. Real users make mistakes and get tired, which only the user study can measure.

## 8. Ethics and data protection

Only synthetic or approved anonymised data is used. Masking, pseudonymisation, retention and data-subject rights are described in `docs/gdpr.md`. The user study requires informed consent and must be cleared with the data protection officer and the staff council (Personalrat).

## References

*Entries marked ✓ were checked against the publisher, ACL Anthology, arXiv or DBLP record on 14 Dec 2026, and DOIs and pages were added. Unmarked entries are standard references not yet checked; verify them before citing.*

- Amershi, S., Weld, D., Vorvoreanu, M., et al. (2019). Guidelines for human-AI interaction. *CHI 2019*.
- Brooke, J. (1996). SUS: A "quick and dirty" usability scale. In *Usability Evaluation in Industry*. Taylor & Francis.
- ✓ Chen, J., Xiao, S., Zhang, P., Luo, K., Lian, D., & Liu, Z. (2024). BGE M3-Embedding: Multi-lingual, multi-functionality, multi-granularity text embeddings through self-knowledge distillation. *arXiv:2402.03216*. https://doi.org/10.48550/arXiv.2402.03216
- ✓ Cormack, G. V., Clarke, C. L. A., & Büttcher, S. (2009). Reciprocal rank fusion outperforms Condorcet and individual rank learning methods. *Proc. SIGIR 2009*, 758–759. https://doi.org/10.1145/1571941.1572114
- ✓ Dietterich, T. G. (1998). Approximate statistical tests for comparing supervised classification learning algorithms. *Neural Computation, 10*(7), 1895–1923. https://doi.org/10.1162/089976698300017197
- Dumas, M., La Rosa, M., Mendling, J., & Reijers, H. A. (2018). *Fundamentals of Business Process Management* (2nd ed.). Springer.
- Efron, B., & Tibshirani, R. J. (1993). *An Introduction to the Bootstrap*. Chapman & Hall.
- ✓ Es, S., James, J., Espinosa-Anke, L., & Schockaert, S. (2024). RAGAs: Automated evaluation of retrieval augmented generation. *Proc. EACL 2024: System Demonstrations*, 150–158. https://doi.org/10.18653/v1/2024.eacl-demo.16
- Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. (2017). On calibration of modern neural networks. *ICML 2017*.
- Hart, S. G., & Staveland, L. E. (1988). Development of NASA-TLX. In *Human Mental Workload*. North-Holland.
- Hevner, A. R., March, S. T., Park, J., & Ram, S. (2004). Design science in information systems research. *MIS Quarterly, 28*(1).
- ✓ Huang, Z., Chen, K., He, J., Bai, X., Karatzas, D., Lu, S., & Jawahar, C. V. (2019). ICDAR2019 competition on scanned receipt OCR and information extraction. *ICDAR 2019*. https://doi.org/10.1109/ICDAR.2019.00244
- ✓ Kamath, A., Jia, R., & Liang, P. (2020). Selective question answering under domain shift. *Proc. ACL 2020*, 5684–5696. https://doi.org/10.18653/v1/2020.acl-main.503
- ✓ Kim, G., Hong, T., Yim, M., Nam, J., Park, J., Yim, J., Hwang, W., Yun, S., Han, D., & Park, S. (2022). OCR-free document understanding transformer. *ECCV 2022*, LNCS, 498–517. https://doi.org/10.1007/978-3-031-19815-1_29
- Lewis, P., Perez, E., Piktus, A., et al. (2020). Retrieval-augmented generation for knowledge-intensive NLP tasks. *NeurIPS 2020*.
- McNemar, Q. (1947). Note on the sampling error of the difference between correlated proportions or percentages. *Psychometrika, 12*(2).
- ✓ Pakdaman Naeini, M., Cooper, G. F., & Hauskrecht, M. (2015). Obtaining well calibrated probabilities using Bayesian binning. *Proc. AAAI 2015*, 2901–2907. https://doi.org/10.1609/aaai.v29i1.9602
- Parasuraman, R., & Riley, V. (1997). Humans and automation: Use, misuse, disuse, abuse. *Human Factors, 39*(2).
- ✓ Park, S., Shin, S., Lee, B., Lee, J., Surh, J., Seo, M., & Lee, H. (2019). CORD: A consolidated receipt dataset for post-OCR parsing. *Document Intelligence Workshop at NeurIPS 2019*.
- Robertson, S., & Zaragoza, H. (2009). The probabilistic relevance framework: BM25 and beyond. *Foundations and Trends in Information Retrieval, 3*(4).
- Smith, R. (2007). An overview of the Tesseract OCR engine. *ICDAR 2007*.
- Xu, Y., Li, M., Cui, L., et al. (2020). LayoutLM: Pre-training of text and layout for document image understanding. *KDD 2020*.
- Regulation (EU) 2016/679 (General Data Protection Regulation).
- Regulation (EU) 2024/1689 (Artificial Intelligence Act).

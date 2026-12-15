# Experiment report

Generated 2026-12-15T00:14:45 · code `2071b2e38b1f` · seed 2027 · 30 synthetic trips
Python 3.13.18 · tesseract 5.3.4 · OCR pre-processing off · LLM `qwen2.5:7b-instruct` NOT available · PII masking on

> Synthetic data only. The rule extractor was developed against these templates, so its accuracy
> on clean renders is an upper bound, not a realistic estimate. Real anonymised real receipts are required
> for real results. `mock` (if shown) is a stand-in for the LLM and says nothing about LLM quality.

## E1 Extraction accuracy by scan quality

| Mode | Level | Fields | Field accuracy % [95 % CI] | Receipt exact % [95 % CI] | s/receipt |
|---|---|---|---|---|---|
| rules_only | 0 | 621 | 98.7 [97.8, 99.5] | 94.4 [90.1, 97.9] | 0.001 |
| rules_only | 1 | 621 | 95.3 [93.4, 97.0] | 83.1 [76.1, 88.7] | 0.001 |
| rules_only | 2 | 621 | 25.6 [22.6, 28.8] | 1.4 [0.0, 3.5] | 0.001 |
| rules_only | 3 | 621 | 0.8 [0.2, 1.6] | 0.0 [0.0, 0.0] | 0.000 |

![robustness](fig_robustness.png)

## E2 Paired comparison (exact McNemar test)

Only one mode was run – no paired comparison. Start Ollama to compare rules_only / ai_only / hybrid.

## E3 Confidence quality

Does a low confidence score actually mean a likely error? (UI flags fields below 0.6.)

| Mode | Level | ECE ↓ | AUROC error detection ↑ | Error-flag recall ↑ | False-flag rate ↓ |
|---|---|---|---|---|---|
| rules_only | 0 | 0.243 | 0.496 | 0.000 | 0.008 |
| rules_only | 1 | 0.218 | 0.616 | 0.241 | 0.008 |
| rules_only | 2 | 0.090 | 0.855 | 0.742 | 0.031 |
| rules_only | 3 | 0.013 | 0.497 | 0.994 | 1.000 |

![reliability](fig_reliability.png)

## E4 End-to-end claims with a simulated traveller

Receipts → extraction → questions answered by an oracle from ground truth → claim, compared with the claim
computed from ground-truth receipts. Measures how far the pipeline + dialogue get to a correct claim and how
much interaction it costs. It is a simulation, not evidence about real users.

| Level | Mode | Claims | Total exact % [CI] | MAE € | Questions / claim | Corrections / claim | Complete before → after dialogue % |
|---|---|---|---|---|---|---|---|
| 0 | rules_only | 30 | 100.0 [100.0, 100.0] | 0.00 | 1.3 | 0.0 | 90 → 100 |
| 3 | rules_only | 30 | 10.0 [0.0, 23.3] | 60.51 | 7.8 | 4.7 | 0 → 93 |

## E5 Per-field accuracy (error analysis)

**rules_only, level 0:** amount 100 % (n=142), category 100 % (n=142), doc_date 100 % (n=57), end 100 % (n=85), meals.breakfast 100 % (n=25), nights 100 % (n=25), start 100 % (n=85), to_location 87 % (n=60)

**rules_only, level 1:** amount 98 % (n=142), category 100 % (n=142), doc_date 96 % (n=57), end 95 % (n=85), meals.breakfast 92 % (n=25), nights 100 % (n=25), start 94 % (n=85), to_location 78 % (n=60)

**rules_only, level 2:** amount 24 % (n=142), category 68 % (n=142), doc_date 16 % (n=57), end 1 % (n=85), meals.breakfast 48 % (n=25), nights 12 % (n=25), start 5 % (n=85), to_location 0 % (n=60)

**rules_only, level 3:** amount 0 % (n=142), category 0 % (n=142), doc_date 0 % (n=57), end 0 % (n=85), meals.breakfast 20 % (n=25), nights 0 % (n=25), start 0 % (n=85), to_location 0 % (n=60)

## Reproduce

```
python -m eval.experiments --trips 30 --seed 2027 --levels 0 1 2 3 --modes rules_only hybrid ai_only
```

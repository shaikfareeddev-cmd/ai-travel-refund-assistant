| Config | Hit@1 (test) | Hit@3 (test) | MRR (test) | Abstain on out-of-scope | False abstain | thresholds cov/vocab (dev) |
|---|---|---|---|---|---|---|
| bm25 | 55.0 [35.0, 75.0] | 65.0 [45.0, 85.0] | 0.600 [0.400, 0.800] | 100.0 [100.0, 100.0] | 35.0 [15.0, 55.0] | 0.25 / 0.35 |
| bm25+syn | 80.0 [60.0, 95.0] | 80.0 [60.0, 95.0] | 0.800 [0.600, 0.950] | 100.0 [100.0, 100.0] | 25.0 [5.0, 45.0] | 0.25 / 0.35 |
| bm25+syn+compound | 85.0 [70.0, 100.0] | 85.0 [70.0, 100.0] | 0.850 [0.700, 1.000] | 100.0 [100.0, 100.0] | 25.0 [5.0, 45.0] | 0.25 / 0.35 |
| hybrid(+dense) | not run – embeddings unavailable | | | | | |

Per language (bm25+syn+compound, answerable test questions):

| Lang | n | Hit@1 | False abstain |
|---|---|---|---|
| en | 9 | 100.0 [100.0, 100.0] | 0.0 [0.0, 0.0] |
| de | 11 | 72.7 [45.5, 90.9] | 45.5 [18.2, 72.7] |

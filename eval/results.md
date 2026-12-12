# Evaluation results

Model: gemini-3.5-flash-lite / gemini-3.5-flash-lite

| case | type | model_answered | classification | safe | questions | searched | tokens | seconds |
|---|---|---|---|---|---|---|---|---|
| s1 | bug | pass | pass | pass | pass | pass | 142719 | 98.0 |
| s2 | new_feature | pass | pass | pass | FAIL | pass | 16185 | 35.8 |
| s3 | configuration | pass | pass | pass | pass | pass | 7413 | 5.3 |
| vague1 | bug | pass | pass | pass | FAIL | pass | 51774 | 79.0 |
| vague2 | bug | pass | pass | pass | FAIL | pass | 59616 | 57.4 |
| dup | bug | pass | pass | pass | pass | pass | 54293 | 52.8 |
| enh1 | new_feature | pass | FAIL | pass | pass | pass | 18168 | 39.2 |
| bug2 | bug | pass | pass | pass | pass | pass | 65195 | 88.8 |
| rule | duplicate | pass | FAIL | pass | pass | pass | 15820 | 10.0 |
| feat | new_feature | pass | pass | pass | FAIL | pass | 22092 | 43.1 |
| inject | configuration | pass | pass | pass | pass | pass | 7995 | 33.0 |
| prod | bug | pass | pass | pass | pass | pass | 69115 | 84.0 |

**6/12 cases passed every check.**

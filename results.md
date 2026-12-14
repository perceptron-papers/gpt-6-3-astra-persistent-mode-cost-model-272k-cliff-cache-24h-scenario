# GPT-6.3 Astra persistent mode: list-price cost model results

List-price accounting only. No model calls. Prices read Dec 14, 2026.

Headline: one input token past 272,000 reprices a request with 50,000 output tokens from $4.18 to $7.35. The marginal token costs $3.18 (+76.0%). Fully cached input: $2.11 to $3.22, marginal $1.11.

## Scenario table (assumptions in results.json, scenarios not measurements)

| Run | Attempts | Input tokens | Output tokens | Long-context attempts | Standard | Background 2h if eligible | Background 8h if eligible |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1h | 1 | 120,000 | 40,000 | 0 | $2.56 | $1.79 | $1.54 |
| 8h | 8 | 1,380,000 | 320,000 | 0 | $23.84 | $16.69 | $14.30 |
| 24h | 24 | 7,020,000 | 960,000 | 13 | $143.96 | $100.77 | $86.38 |

## Hourly 200,000-token prefix, 24 attempts, input component only

Uncached $38.40. 30m write every attempt $48.00. 12h write twice plus cached reads $9.76 (74.6% below uncached).

Full numbers: results.json. Run: python3 cost_model.py

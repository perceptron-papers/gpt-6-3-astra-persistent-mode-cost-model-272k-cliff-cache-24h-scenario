#!/usr/bin/env python3
"""GPT-6.3 Astra persistent-mode list-price cost model.

List-price accounting only. No model calls, no OpenAI account.
Prices per 1M tokens, OpenAI model page and pricing page, read Dec 14, 2026:
  short context (input <= 272,000): input $8, cached $0.40,
    cache write 30m $10, cache write 12h $20, output $40
  long context (input > 272,000, rates apply to the entire request):
    input $16, cached $0.80, cache write 30m $20, cache write 12h $40,
    output $60
  Batch: half Standard. Fast: twice Standard.
  Background completion windows: 2h = 30% below Standard,
    8h = 40% below Standard, for eligible requests.
Context window 1,050,000; max input 922,000; max output 128,000.

Run: python3 cost_model.py
Writes results.json and results.md next to this script.
"""
import json
import os

M = 1_000_000
CLIFF = 272_000

SHORT = {"input": 8.0, "cached": 0.40, "write_30m": 10.0, "write_12h": 20.0, "output": 40.0}
LONG = {"input": 16.0, "cached": 0.80, "write_30m": 20.0, "write_12h": 40.0, "output": 60.0}


def rates(input_tokens):
    return LONG if input_tokens > CLIFF else SHORT


def request_cost(input_tokens, output_tokens, cached_tokens=0, write_tokens=0,
                 write_retention="30m", multiplier=1.0):
    """Price one request. Cached and write tokens are subsets of input_tokens.
    Remaining input tokens bill at the plain input rate."""
    r = rates(input_tokens)
    plain = input_tokens - cached_tokens - write_tokens
    assert plain >= 0
    cost = (plain * r["input"] + cached_tokens * r["cached"]
            + write_tokens * r[f"write_{write_retention}"]
            + output_tokens * r["output"]) / M
    return cost * multiplier


def cliff(output_tokens=50_000):
    at = request_cost(CLIFF, output_tokens)
    over = request_cost(CLIFF + 1, output_tokens)
    at_cached = request_cost(CLIFF, output_tokens, cached_tokens=CLIFF)
    over_cached = request_cost(CLIFF + 1, output_tokens, cached_tokens=CLIFF + 1)
    return {
        "output_tokens": output_tokens,
        "at_272000": round(at, 6),
        "at_272001": round(over, 6),
        "marginal_one_token": round(over - at, 6),
        "pct_increase": round(100 * (over - at) / at, 2),
        "fully_cached_at_272000": round(at_cached, 6),
        "fully_cached_at_272001": round(over_cached, 6),
        "fully_cached_marginal": round(over_cached - at_cached, 6),
    }


def cache_breakeven():
    """Serve k requests that each need the same 1M-token prefix.
    Uncached: k * input rate. Cached: one write, then k-1 cached reads.
    Assumption stated in the article: the write price replaces the plain
    input price for those tokens on the first request."""
    out = {}
    for label, r in (("short_context", SHORT), ("long_context", LONG)):
        entry = {}
        for retention in ("30m", "12h"):
            rows = []
            breakeven_k = None
            for k in range(1, 7):
                uncached = k * r["input"]
                cached = r[f"write_{retention}"] + (k - 1) * r["cached"]
                rows.append({"requests": k, "uncached_usd_per_1m_prefix": round(uncached, 2),
                             "cached_usd_per_1m_prefix": round(cached, 2)})
                if breakeven_k is None and cached < uncached:
                    breakeven_k = k
            entry[retention] = {"breakeven_requests": breakeven_k, "rows": rows}
        out[label] = entry
    return out


def hourly_prefix_24h(prefix_tokens=200_000, attempts=24):
    """One attempt per hour for 24 hours, same prefix every attempt.
    30m retention expires between attempts: a write on every attempt.
    12h retention: writes on attempt 1 and attempt 13, cached reads else."""
    r = SHORT  # 200k prefix alone stays under the cliff
    uncached = attempts * prefix_tokens * r["input"] / M
    write_30m = attempts * prefix_tokens * r["write_30m"] / M
    writes = 2
    write_12h = (writes * prefix_tokens * r["write_12h"]
                 + (attempts - writes) * prefix_tokens * r["cached"]) / M
    return {
        "prefix_tokens": prefix_tokens, "attempts": attempts,
        "uncached_usd": round(uncached, 2),
        "write_30m_every_attempt_usd": round(write_30m, 2),
        "write_12h_twice_usd": round(write_12h, 2),
        "saving_12h_vs_uncached_pct": round(100 * (1 - write_12h / uncached), 1),
    }


# Scenario assumptions, stated plainly. These are scenarios, not measurements.
# One attempt per hour. Attempt 1 input is 120,000 tokens. Each attempt adds
# 15,000 tokens of history and tool results to the next attempt input.
# Each attempt generates 40,000 output tokens (reasoning plus visible).
# Input bills uncached at Standard rates in the base column.
SCENARIO = {"start_input": 120_000, "growth_per_attempt": 15_000,
            "output_per_attempt": 40_000, "attempts_per_hour": 1}


def scenario(hours):
    attempts = hours * SCENARIO["attempts_per_hour"]
    total = 0.0
    long_attempts = 0
    first_long = None
    input_tokens = 0
    output_tokens = 0
    for i in range(attempts):
        inp = SCENARIO["start_input"] + i * SCENARIO["growth_per_attempt"]
        input_tokens += inp
        output_tokens += SCENARIO["output_per_attempt"]
        if inp > CLIFF:
            long_attempts += 1
            if first_long is None:
                first_long = i + 1
        total += request_cost(inp, SCENARIO["output_per_attempt"])
    return {
        "hours": hours, "attempts": attempts,
        "input_tokens_total": input_tokens, "output_tokens_total": output_tokens,
        "final_attempt_input": SCENARIO["start_input"] + (attempts - 1) * SCENARIO["growth_per_attempt"],
        "long_context_attempts": long_attempts, "first_long_context_attempt": first_long,
        "standard_usd": round(total, 2),
        "background_2h_if_eligible_usd": round(total * 0.70, 2),
        "background_8h_if_eligible_usd": round(total * 0.60, 2),
        "fast_2x_usd": round(total * 2, 2),
    }


def fixed_max():
    """One fixed-effort max request at the 128,000 output ceiling."""
    return {
        "input_120000_output_128000_usd": round(request_cost(120_000, 128_000), 2),
        "input_272000_output_128000_usd": round(request_cost(CLIFF, 128_000), 2),
        "input_272001_output_128000_usd": round(request_cost(CLIFF + 1, 128_000), 2),
    }


def budget_caps():
    day = scenario(24)
    per_attempt = day["standard_usd"] / day["attempts"]
    out = {"scenario_24h_usd": day["standard_usd"],
           "scenario_avg_usd_per_attempt": round(per_attempt, 2)}
    for cap in (100, 500, 1000):
        out[f"attempts_under_${cap}"] = int(cap // per_attempt)
        out[f"runs_24h_under_${cap}"] = round(cap / day["standard_usd"], 2)
    # Output-only ceiling under a dollar cap, input priced at zero.
    out["output_tokens_per_$100_short"] = int(100 / SHORT["output"] * M)
    out["output_tokens_per_$100_long"] = int(100 / LONG["output"] * M)
    out["scenario_24h_vs_fixed_max_120k_ratio"] = round(
        day["standard_usd"] / request_cost(120_000, 128_000), 1)
    return out


def main():
    results = {
        "prices_per_1m": {"short_context": SHORT, "long_context": LONG, "cliff_input_tokens": CLIFF},
        "cliff": cliff(),
        "cache_breakeven": cache_breakeven(),
        "hourly_prefix_24h": hourly_prefix_24h(),
        "scenario_assumptions": SCENARIO,
        "scenarios": [scenario(h) for h in (1, 8, 24)],
        "fixed_effort_max_single_request": fixed_max(),
        "budget_caps": budget_caps(),
    }
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "results.json"), "w") as f:
        json.dump(results, f, indent=2)

    c = results["cliff"]
    lines = [
        "# GPT-6.3 Astra persistent mode: list-price cost model results",
        "",
        "List-price accounting only. No model calls. Prices read Dec 14, 2026.",
        "",
        f"Headline: one input token past 272,000 reprices a request with "
        f"{c['output_tokens']:,} output tokens from ${c['at_272000']:.2f} to "
        f"${c['at_272001']:.2f}. The marginal token costs ${c['marginal_one_token']:.2f} "
        f"(+{c['pct_increase']:.1f}%). Fully cached input: ${c['fully_cached_at_272000']:.2f} "
        f"to ${c['fully_cached_at_272001']:.2f}, marginal ${c['fully_cached_marginal']:.2f}.",
        "",
        "## Scenario table (assumptions in results.json, scenarios not measurements)",
        "",
        "| Run | Attempts | Input tokens | Output tokens | Long-context attempts | Standard | Background 2h if eligible | Background 8h if eligible |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for s in results["scenarios"]:
        lines.append(
            f"| {s['hours']}h | {s['attempts']} | {s['input_tokens_total']:,} | "
            f"{s['output_tokens_total']:,} | {s['long_context_attempts']} | "
            f"${s['standard_usd']:.2f} | ${s['background_2h_if_eligible_usd']:.2f} | "
            f"${s['background_8h_if_eligible_usd']:.2f} |")
    h = results["hourly_prefix_24h"]
    lines += [
        "",
        "## Hourly 200,000-token prefix, 24 attempts, input component only",
        "",
        f"Uncached ${h['uncached_usd']:.2f}. 30m write every attempt "
        f"${h['write_30m_every_attempt_usd']:.2f}. 12h write twice plus cached reads "
        f"${h['write_12h_twice_usd']:.2f} ({h['saving_12h_vs_uncached_pct']:.1f}% below uncached).",
        "",
        "Full numbers: results.json. Run: python3 cost_model.py",
        "",
    ]
    with open(os.path.join(here, "results.md"), "w") as f:
        f.write("\n".join(lines))
    print("\n".join(lines))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()

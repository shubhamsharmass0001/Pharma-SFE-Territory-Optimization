"""Deterministic executive summary generator with optional opt-in LLM enhancement.

- Works 100% offline with NO API key.
- External LLM calls are strictly opt-in (SFE_ENABLE_AI_SUMMARY=true + OPENAI_API_KEY).
- Only aggregate computed metrics are ever passed (never raw records, names, or secrets).
- Falls back cleanly to deterministic summary on timeout or missing credentials.
"""

from __future__ import annotations

import os
from typing import Any, Dict


def build_deterministic_summary(baseline_kpis: Dict[str, Any], scenario_kpis: Dict[str, Any] | None = None) -> str:
    """Create an accurate, deterministic narrative strictly from computed KPI dictionaries."""
    lines = [
        f"**Baseline ({baseline_kpis.get('scenario_id', 'BASELINE')}) — Evaluation Date: {baseline_kpis.get('evaluation_date')}** *(Synthetic Demo)*",
        f"- Active reps: **{baseline_kpis.get('active_reps')}** (zero-capacity: **{baseline_kpis.get('zero_capacity_reps')}**) | "
        f"Eligible HCPs: **{baseline_kpis.get('eligible_hcps')}** (coverage: **{baseline_kpis.get('hcp_coverage_pct')}%**).",
        f"- Mean workload: **{baseline_kpis.get('workload_mean')} hrs/qtr** | Population CV: **{baseline_kpis.get('workload_cv')}** | "
        f"p90–p10 gap: **{baseline_kpis.get('workload_p90_p10_gap')} hrs**.",
        f"- Overloaded reps: **{baseline_kpis.get('overloaded_reps')}** | Underloaded reps: **{baseline_kpis.get('underloaded_reps')}** | "
        f"Unassigned HCPs: **{baseline_kpis.get('unassigned_hcps')}**.",
        f"- Total service hours: **{baseline_kpis.get('total_service_hours')} h** | Estimated travel: **{baseline_kpis.get('total_estimated_travel_hours')} h** "
        f"(observed travel unavailable).",
    ]

    if scenario_kpis is not None:
        r4 = scenario_kpis.get("r4_disruption", {})
        cv_b = baseline_kpis.get("workload_cv")
        cv_s = scenario_kpis.get("workload_cv")
        cv_delta = round(cv_s - cv_b, 4) if (cv_b is not None and cv_s is not None) else None
        lines.extend(
            [
                "",
                f"**Scenario Comparison ({scenario_kpis.get('scenario_id')})**",
                f"- Workload CV: **{cv_s}** (delta vs baseline: **{cv_delta:+.4f}**)" if cv_delta is not None else f"- Workload CV: **{cv_s}**",
                f"- Overloaded: **{scenario_kpis.get('overloaded_reps')}** | Underloaded: **{scenario_kpis.get('underloaded_reps')}** | "
                f"Unassigned HCPs: **{scenario_kpis.get('unassigned_hcps')}** | Missed R4 visits: **{scenario_kpis.get('missed_r4_visits')}**.",
                f"- R4 disruption: **{r4.get('affected_r4_pairs')}/{r4.get('baseline_r4_pairs')}** pairs (**{r4.get('r4_disruption_rate_pct')}%**) | "
                f"Repeat switches: **{r4.get('repeat_switch_pairs')}** | Forced: **{r4.get('forced_moves')}**, Avoidable: **{r4.get('avoidable_moves')}**.",
            ]
        )
    return "\n".join(lines)


def generate_summary(
    baseline_kpis: Dict[str, Any],
    scenario_kpis: Dict[str, Any] | None = None,
    enable_ai: bool | None = None,
) -> Dict[str, Any]:
    """Return deterministic summary by default; only call external LLM if explicitly opted in."""
    det = build_deterministic_summary(baseline_kpis, scenario_kpis)
    opt_in = (
        enable_ai
        if enable_ai is not None
        else os.getenv("SFE_ENABLE_AI_SUMMARY", "false").lower() == "true"
    )
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not opt_in or not api_key:
        return {
            "mode": "deterministic",
            "summary": det,
            "note": "Offline deterministic summary (no API key or opt-in disabled).",
        }

    # Optional external call placeholder — only aggregate KPIs allowed, never raw data
    try:
        import httpx

        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        timeout = float(os.getenv("SFE_AI_TIMEOUT_SECONDS", "10"))
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "Summarize these aggregate synthetic pharma SFE metrics in 3 bullet points. Do not invent numbers.",
                },
                {"role": "user", "content": det},
            ],
            "temperature": 0.1,
        }
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=timeout,
        )
        resp.raise_for_status()
        text = resp.json()["choices"][0]["message"]["content"]
        return {"mode": "llm", "summary": text, "note": f"Generated with {model} from aggregate metrics only."}
    except Exception as exc:
        return {
            "mode": "deterministic_fallback",
            "summary": det,
            "note": f"Fallback to deterministic summary ({type(exc).__name__}).",
        }


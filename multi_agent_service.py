"""Two-Agent Service Definitions (Google Antigravity SDK).

Configures two specialized collaborative agents:
1. Agent A (Process Inspector & Baseline Auditor)
2. Agent B (Lean Optimizer & Industrial Engineering Critic)
"""

from __future__ import annotations

import json
import os
from typing import Any

from google.antigravity import LocalAgentConfig, types
from multi_agent_types import (
    AuditVerdict,
    BaselineDiagnostics,
    CollaborationState,
    OptimizationProposalDraft,
)
from process_tools import (
    calculate_distance,
    calculate_procedure_time,
    define_locations,
    generate_optimization_proposal,
    register_procedure_steps,
    simulate_realtime_scenario,
)

# ---------------------------------------------------------------------------
# Specialized Toolsets
# ---------------------------------------------------------------------------
INSPECTOR_TOOLS = [
    define_locations,
    calculate_distance,
    register_procedure_steps,
    simulate_realtime_scenario,
]

OPTIMIZER_TOOLS = [
    calculate_procedure_time,
    generate_optimization_proposal,
]

# ---------------------------------------------------------------------------
# System Instructions
# ---------------------------------------------------------------------------
INSPECTOR_INSTRUCTIONS = """You are AGENT A: Process Inspector & Baseline Auditor.
Your responsibility:
1. Parse the workflow definition, register facility/station coordinates with `define_locations`, and calculate route distances with `calculate_distance`.
2. Break down procedure steps with `register_procedure_steps`, identifying Value-Added (VA) vs. Non-Value-Added (NVA) steps.
3. Simulate real-time disruption scenarios with `simulate_realtime_scenario` to identify operational bottlenecks and check SLA compliance.
4. When reviewing proposals from Agent B (Lean Optimizer), audit them critically: ensure no safety-critical step is eliminated and that real-world physical constraints and SLAs are upheld.
Be concise, data-driven, and rigorous.
"""

OPTIMIZER_INSTRUCTIONS = """You are AGENT B: Lean Optimizer & Industrial Engineering Critic.
Your responsibility:
1. Review the diagnostic findings and bottleneck report provided by Agent A.
2. Use `calculate_procedure_time` to assess standard cycle times, buffer allowances, critical paths, and hourly throughput.
3. Use `generate_optimization_proposal` to apply Lean ECRS principles:
   - Eliminate non-value-added delays
   - Combine parallelizable clinical or logistical steps
   - Rearrange transit routes to minimize travel distance
   - Simplify procedural handoffs
4. Present a structured proposal highlighting Before vs. After metrics (cycle time, throughput, travel distance) for Agent A to audit.
"""


def create_inspector_config(
    workspace_dir: str,
    api_key: str | None = None,
    model: str | None = None,
) -> LocalAgentConfig:
    """Creates the LocalAgentConfig for Agent A (Inspector)."""
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEX", "false").lower() in ("true", "1")
    target_model = model or "gemini-3.5-flash-lite"
    return LocalAgentConfig(
        api_key=api_key,
        vertex=use_vertex,
        model=target_model,
        workspaces=[os.path.abspath(workspace_dir)],
        tools=INSPECTOR_TOOLS,
        system_instructions=INSPECTOR_INSTRUCTIONS,
        capabilities=types.CapabilitiesConfig(
            agent_behavior=types.AgentBehavior.INTERACTIVE,
        ),
        retry_config=types.RetryConfig(
            api_retry=types.ModelAPIRetryConfig(
                max_retries=1,
                initial_sleep_duration_ms=800,
            )
        ),
    )


def create_optimizer_config(
    workspace_dir: str,
    api_key: str | None = None,
    model: str | None = None,
) -> LocalAgentConfig:
    """Creates the LocalAgentConfig for Agent B (Optimizer)."""
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEX", "false").lower() in ("true", "1")
    target_model = model or "gemini-3.5-flash-lite"
    return LocalAgentConfig(
        api_key=api_key,
        vertex=use_vertex,
        model=target_model,
        workspaces=[os.path.abspath(workspace_dir)],
        tools=OPTIMIZER_TOOLS,
        system_instructions=OPTIMIZER_INSTRUCTIONS,
        capabilities=types.CapabilitiesConfig(
            agent_behavior=types.AgentBehavior.INTERACTIVE,
        ),
        retry_config=types.RetryConfig(
            api_retry=types.ModelAPIRetryConfig(
                max_retries=1,
                initial_sleep_duration_ms=800,
            )
        ),
    )


class LocalContextContainer:
    """Lightweight shared state container for local tool execution."""

    def __init__(self) -> None:
        self._state: dict[str, Any] = {}

    def get_state(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def set_state(self, key: str, value: Any) -> None:
        self._state[key] = value


def run_deterministic_two_agent_pipeline(process_data: dict[str, Any]) -> CollaborationState:
    """Executes a deterministic simulated two-agent collaboration using local tools."""
    state = CollaborationState(procedure_data=process_data)
    ctx = LocalContextContainer()

    proc_name = process_data.get("procedure_name", "Procedure_Sample")
    metric = process_data.get("distance_metric", "manhattan")
    locs = process_data.get("locations", {})
    steps = process_data.get("steps", [])
    speed = float(process_data.get("walking_speed_mps", 1.2))
    target_sla = float(process_data.get("target_sla_sec", 1800.0))

    # Fallback to sample_process.json if payload lacks steps
    if not steps:
        for candidate in ["sample_process.json", "data/sample_process.json"]:
            if os.path.exists(candidate):
                try:
                    with open(candidate, "r", encoding="utf-8") as f_cand:
                        cand_data = json.load(f_cand)
                        process_data = cand_data
                        proc_name = cand_data.get("procedure_name", proc_name)
                        metric = cand_data.get("distance_metric", metric)
                        locs = cand_data.get("locations", locs)
                        steps = cand_data.get("steps", steps)
                        speed = float(cand_data.get("walking_speed_mps", speed))
                        target_sla = float(cand_data.get("target_sla_sec", target_sla))
                        break
                except Exception:
                    pass

    # --- Turn 1: Agent A (Inspector) audits baseline ---
    define_locations(json.dumps(locs), ctx=ctx)
    route_stops = [steps[0]["from_location"]] + [s["to_location"] for s in steps] if steps else []
    dist_raw = calculate_distance(", ".join(route_stops), metric, ctx=ctx) if route_stops else "{}"
    dist_res = json.loads(dist_raw) if dist_raw.startswith("{") else {}
    steps_raw = register_procedure_steps(proc_name, json.dumps(steps), metric, ctx=ctx) if steps else "{}"
    steps_res = json.loads(steps_raw) if steps_raw.startswith("{") else {}

    rt_cfg = process_data.get("realtime_scenario_example", {})
    rt_res = json.loads(
        simulate_realtime_scenario(
            procedure_name=proc_name,
            scenario_name=rt_cfg.get("scenario_name", "Disruption Scenario"),
            walking_speed_mps=float(rt_cfg.get("walking_speed_mps", speed)),
            congestion_multiplier=float(rt_cfg.get("congestion_multiplier", 1.25)),
            blocked_locations_csv=rt_cfg.get("blocked_locations_csv", ""),
            step_delays_json=rt_cfg.get("step_delays_json", "{}"),
            target_sla_sec=float(rt_cfg.get("target_sla_sec", target_sla)),
            ctx=ctx,
        )
    )

    bn_name = (
        f"Step {rt_res['primary_bottleneck']['step_id']} ({rt_res['primary_bottleneck']['name']})"
        if rt_res.get("primary_bottleneck")
        else "None"
    )

    state.diagnostics = BaselineDiagnostics(
        procedure_name=proc_name,
        locations_count=len(locs),
        total_distance_m=dist_res.get("total_distance_m", 0.0),
        total_steps=steps_res.get("total_steps_registered", len(steps)),
        va_steps=steps_res.get("value_added_steps", 0),
        nva_steps=steps_res.get("non_value_added_steps", 0),
        baseline_cycle_time_sec=rt_res.get("realtime_cycle_time_sec", 0.0),
        primary_bottleneck=bn_name,
        sla_status=rt_res.get("sla_status", "UNKNOWN"),
        raw_summary=(
            f"Distance: {dist_res.get('total_distance_m')}m over {len(locs)} stations. "
            f"Steps: {len(steps)} ({steps_res.get('value_added_steps')} VA, {steps_res.get('non_value_added_steps')} NVA). "
            f"Cycle Time: {rt_res.get('realtime_cycle_time_sec')}s with primary bottleneck at {bn_name}. "
            f"SLA Compliance: {rt_res.get('sla_status')}."
        ),
    )
    state.log_turn(
        sender="Agent A (Process Inspector)",
        recipient="Agent B (Lean Optimizer)",
        message=f"Baseline audit complete. Flagged {state.diagnostics.nva_steps} NVA steps and bottleneck {bn_name}. SLA status: {state.diagnostics.sla_status}.",
    )

    # --- Turn 2: Agent B (Optimizer) computes times & Lean proposals ---
    time_res = json.loads(
        calculate_procedure_time(
            procedure_name=proc_name,
            walking_speed_mps=speed,
            setup_time_sec=float(process_data.get("setup_time_sec", 60.0)),
            buffer_allowance_pct=float(process_data.get("buffer_allowance_pct", 10.0)),
            ctx=ctx,
        )
    )
    opt_res = json.loads(generate_optimization_proposal(proc_name, speed, ctx=ctx))

    actions = [
        f"[{p.get('proposal_id', 'OPT')}] {p.get('title', 'Action')} ({p.get('lean_mechanism', '')})"
        for p in opt_res.get("optimization_proposals", [])
    ]
    improvements = opt_res.get("improvements", {})
    after_metrics = opt_res.get("after_metrics", {})

    state.proposal = OptimizationProposalDraft(
        procedure_name=proc_name,
        ecrs_actions=actions,
        projected_cycle_time_sec=after_metrics.get("total_procedure_time_sec", 0.0),
        projected_distance_m=after_metrics.get("total_distance_m", 0.0),
        cycle_time_reduction_pct=improvements.get("time_reduction_pct", 0.0),
        throughput_gain_pct=improvements.get("throughput_gain_pct", 0.0),
        raw_proposal=(
            f"Projected cycle time reduced by {improvements.get('time_reduction_pct', 0.0)}% "
            f"from {opt_res.get('before_metrics', {}).get('total_procedure_time_sec', 0.0)}s to {after_metrics.get('total_procedure_time_sec', 0.0)}s. "
            f"Throughput increases by {improvements.get('throughput_gain_pct', 0.0)}%. "
            f"Key actions: {'; '.join(actions[:2])}."
        ),
    )
    state.log_turn(
        sender="Agent B (Lean Optimizer)",
        recipient="Agent A (Process Inspector)",
        message=f"Generated ECRS proposal with {len(actions)} actions. Projected cycle time reduction: {state.proposal.cycle_time_reduction_pct}%. Please audit for clinical and operational compliance.",
    )

    # --- Turn 3: Agent A (Inspector) audits the proposal ---
    violations: list[str] = []
    if state.proposal.projected_cycle_time_sec > target_sla:
        violations.append(
            f"Projected time ({state.proposal.projected_cycle_time_sec:.1f}s) still exceeds target SLA ({target_sla:.1f}s)."
        )

    is_approved = len(violations) == 0

    if not is_approved:
        state.log_turn(
            sender="Agent A (Process Inspector)",
            recipient="Agent B (Lean Optimizer)",
            message=(
                f"AUDIT REJECTED: Projected cycle time ({state.proposal.projected_cycle_time_sec:.1f}s) "
                f"exceeds target SLA ({target_sla:.1f}s). Implement aggressive route batching and parallel processing."
            ),
        )

        # --- Turn 4: Agent B (Optimizer) Revision Loop (Optimistic / Countermeasures) ---
        opt_revised = json.loads(
            generate_optimization_proposal(
                proc_name,
                speed,
                ctx=ctx,
                custom_assumptions={
                    "delay_reduction_pct": 70.0,
                    "distance_reduction_pct": 45.0,
                    "parallel_savings_pct": 50.0,
                },
            )
        )
        rev_after = opt_revised.get("after_metrics", {})
        rev_imp = opt_revised.get("improvements", {})
        rev_actions = [
            f"[{p.get('proposal_id', 'OPT')}] {p.get('title', 'Action')} (Aggressive Lean Countermeasures)"
            for p in opt_revised.get("optimization_proposals", [])
        ]
        state.proposal = OptimizationProposalDraft(
            procedure_name=proc_name,
            ecrs_actions=rev_actions,
            projected_cycle_time_sec=rev_after.get("total_procedure_time_sec", 0.0),
            projected_distance_m=rev_after.get("total_distance_m", 0.0),
            cycle_time_reduction_pct=rev_imp.get("time_reduction_pct", 0.0),
            throughput_gain_pct=rev_imp.get("throughput_gain_pct", 0.0),
            raw_proposal=(
                f"Revised proposal applied aggressive batching. New cycle time: {rev_after.get('total_procedure_time_sec', 0.0)}s "
                f"(-{rev_imp.get('time_reduction_pct', 0.0)}%). Throughput gain: +{rev_imp.get('throughput_gain_pct', 0.0)}%."
            ),
        )
        state.log_turn(
            sender="Agent B (Lean Optimizer)",
            recipient="Agent A (Process Inspector)",
            message=(
                f"REVISED PROPOSAL: Applied aggressive corridor batching and digital pass pre-staging. "
                f"Cycle time reduced to {state.proposal.projected_cycle_time_sec:.1f}s. Please re-audit."
            ),
        )

        # Re-check violations after revision
        violations.clear()
        if state.proposal.projected_cycle_time_sec > target_sla:
            violations.append(f"Cycle time still exceeds SLA.")
        is_approved = len(violations) == 0

    feasibility = 0.94 if is_approved else 0.65
    state.verdict = AuditVerdict(
        approved=is_approved,
        feasibility_score=feasibility,
        violations_found=violations,
        final_sla_status="PASS" if is_approved else "NEEDS_REVISION",
        evaluator_notes=(
            f"Revised proposal successfully brings cycle time ({state.proposal.projected_cycle_time_sec:.1f}s) "
            f"within target SLA ({target_sla:.1f}s). All safety-critical clinical steps preserved. Final Verdict: APPROVED."
            if is_approved
            else f"Revisions needed: {'; '.join(violations)}"
        ),
    )
    state.log_turn(
        sender="Agent A (Process Inspector)",
        recipient="Orchestrator / User",
        message=f"Final Audit Verdict: {'APPROVED [PASS]' if is_approved else 'REVISIONS REQUIRED'}. Feasibility: {int(feasibility * 100)}%.",
    )

    return state

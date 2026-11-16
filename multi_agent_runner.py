"""Two-Agent Orchestrator CLI Runner (Google Antigravity SDK).

Orchestrates collaboration between:
- Agent A: Process Inspector & Baseline Auditor
- Agent B: Lean Optimizer & Critic
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any
from dotenv import load_dotenv

from google.antigravity import Agent, types
from multi_agent_service import (
    create_inspector_config,
    create_optimizer_config,
    run_deterministic_two_agent_pipeline,
)
from multi_agent_types import CollaborationState


def sanitize_api_key(raw_value: str | None) -> str:
    """Removes invalid characters and returns clean API key."""
    if not raw_value:
        return ""
    import re
    cleaned = re.sub(r"[\x00-\x20\x7f-\xff\"'`]", "", raw_value)
    match_aiza = re.search(r"(AIza[A-Za-z0-9_\-]{20,})", cleaned)
    if match_aiza:
        return match_aiza.group(1)
    match_aq = re.search(r"(AQ\.[A-Za-z0-9_\-\.]{20,})", cleaned)
    if match_aq:
        return match_aq.group(1)
    if "=" in cleaned:
        cleaned = cleaned.split("=", 1)[-1]
    return cleaned


async def stream_agent_turn(agent: Agent, prompt: str, label: str) -> str:
    """Streams an agent turn with styled console output and returns full accumulated text."""
    print(f"\n{'=' * 76}")
    print(f" >>> [TRANSIT] Prompting {label}")
    print(f"{'=' * 76}")
    accumulated_text = []

    try:
        response = await agent.chat(prompt)
        current_mode = None

        async for chunk in response.chunks:
            chunk_type = type(chunk).__name__
            if chunk_type == "Thought":
                if current_mode != "thought":
                    print(f"\n[{label} Thinking] ", end="", flush=True)
                    current_mode = "thought"
                print(chunk.text, end="", flush=True)
            elif chunk_type == "ToolCall":
                print(f"\n[{label} Tool] -> {chunk.name}()", flush=True)
                current_mode = "tool"
            elif chunk_type == "Text":
                if current_mode != "text":
                    print(f"\n{label}:\n", end="", flush=True)
                    current_mode = "text"
                print(chunk.text, end="", flush=True)
                accumulated_text.append(chunk.text)
        print()
        return "".join(accumulated_text)
    except Exception as exc:
        print(f"\n[!] Error during {label} turn: {exc}", file=sys.stderr)
        raise


def display_state_summary(state: CollaborationState) -> None:
    """Prints a styled visual dossier of the two-agent collaboration."""
    print("\n" + "#" * 76)
    print("           TWO-AGENT COLLABORATION DOSSIER & FINAL VERDICT")
    print("#" * 76)

    print("\n1. AGENT A (INSPECTOR) - BASELINE AUDIT:")
    d = state.diagnostics
    print(f"   * Procedure: {d.procedure_name} ({d.locations_count} stations, {d.total_steps} steps)")
    print(f"   * Total Route Distance: {d.total_distance_m:.1f} m")
    print(f"   * ASME Breakdown: {d.va_steps} Value-Added (VA), {d.nva_steps} Non-Value-Added (NVA)")
    print(f"   * Simulated Cycle Time: {d.baseline_cycle_time_sec:.1f} s")
    print(f"   * Bottleneck Identified: {d.primary_bottleneck}")
    print(f"   * Initial SLA Compliance: {d.sla_status}")

    print("\n2. AGENT B (OPTIMIZER) - LEAN ECRS PROPOSAL:")
    p = state.proposal
    print(f"   * Projected Cycle Time: {p.projected_cycle_time_sec:.1f} s (-{p.cycle_time_reduction_pct:.1f}%)")
    print(f"   * Projected Route Distance: {p.projected_distance_m:.1f} m")
    print(f"   * Throughput Gain: +{p.throughput_gain_pct:.1f}%")
    print("   * Key ECRS Actions:")
    for action in p.ecrs_actions[:4]:
        print(f"     - {action}")

    print("\n3. AGENT A (INSPECTOR) - FINAL AUDIT VERDICT:")
    v = state.verdict
    status_str = "APPROVED [PASS]" if v.approved else "REVISIONS REQUIRED [FAIL]"
    print(f"   * Status: {status_str}")
    print(f"   * Feasibility Score: {int(v.feasibility_score * 100)}%")
    print(f"   * Final SLA Status: {v.final_sla_status}")
    print(f"   * Evaluator Notes: {v.evaluator_notes}")

    print("\n4. INTER-AGENT DIALOGUE LOG:")
    for idx, turn in enumerate(state.turn_log, 1):
        print(f"   [{idx}] {turn['sender']} -> {turn['recipient']}:")
        print(f"       \"{turn['message']}\"")
    print("#" * 76 + "\n")


async def run_live_collaboration(
    process_file: str,
    api_key: str,
    model: str | None = None,
    workspace_dir: str = ".",
) -> None:
    """Executes the live online collaboration loop between Agent A and Agent B."""
    abs_file = os.path.abspath(process_file)
    with open(abs_file, "r", encoding="utf-8") as f:
        process_data = json.load(f)

    inspector_cfg = create_inspector_config(workspace_dir, api_key=api_key, model=model)
    optimizer_cfg = create_optimizer_config(workspace_dir, api_key=api_key, model=model)

    print("\n[Initializing Agent A (Process Inspector) and Agent B (Lean Optimizer)...]")
    async with Agent(inspector_cfg) as agent_a, Agent(optimizer_cfg) as agent_b:
        # Round 1: Agent A audits baseline
        prompt_round_1 = (
            f"Read the workflow in `{process_file}`. Register the locations, calculate the total route distance, "
            "break down procedure steps (VA vs NVA), and simulate the real-time scenario. "
            "Provide a concise summary of distances, cycle time, bottlenecks, and SLA compliance."
        )
        report_a = await stream_agent_turn(agent_a, prompt_round_1, "Agent A (Inspector)")

        # Round 2: Agent B designs Lean proposal based on Agent A's report
        prompt_round_2 = (
            f"Agent A has completed the baseline audit of `{process_file}` with the following findings:\n\n"
            f"{report_a}\n\n"
            "Using your tools (`calculate_procedure_time` and `generate_optimization_proposal`), formulate a Lean ECRS "
            "optimization plan. Detail the projected cycle time reduction, throughput gain, and specific actions."
        )
        report_b = await stream_agent_turn(agent_b, prompt_round_2, "Agent B (Optimizer)")

        # Round 3: Agent A audits Agent B's proposal
        prompt_round_3 = (
            "Agent B has proposed the following Lean optimization plan:\n\n"
            f"{report_b}\n\n"
            "Audit this proposal: Verify whether it violates clinical safety or real-world physical constraints, "
            "and determine whether it satisfies the target SLA. Issue a final APPROVED or REVISIONS REQUIRED verdict."
        )
        await stream_agent_turn(agent_a, prompt_round_3, "Agent A (Inspector Verification)")


def main() -> None:
    load_dotenv(override=True)
    parser = argparse.ArgumentParser(description="Two-Agent Collaborative Process Optimization")
    parser.add_argument("--file", default="sample_process.json", help="Path to JSON process file")
    parser.add_argument("--offline", action="store_true", help="Force deterministic local execution")
    parser.add_argument("--model", default="gemini-3.5-flash-lite", help="Model name for agents")
    parser.add_argument("--workspace", default=os.getcwd(), help="Workspace directory")
    args = parser.parse_args()

    if not os.path.exists(args.file):
        print(f"Error: Process file not found at {args.file}", file=sys.stderr)
        sys.exit(1)

    with open(args.file, "r", encoding="utf-8") as f:
        process_data = json.load(f)

    api_key = sanitize_api_key(os.environ.get("GEMINI_API_KEY"))

    if args.offline or not api_key:
        print("\n[Two-Agent System] Running in Deterministic Local Collaboration Mode...")
        state = run_deterministic_two_agent_pipeline(process_data)
        display_state_summary(state)
        return

    try:
        asyncio.run(
            run_live_collaboration(
                process_file=args.file,
                api_key=api_key,
                model=args.model,
                workspace_dir=args.workspace,
            )
        )
    except Exception as exc:
        print(f"\n[!] Live agent run encountered an issue ({exc}). Falling back to local deterministic pipeline:")
        state = run_deterministic_two_agent_pipeline(process_data)
        display_state_summary(state)


if __name__ == "__main__":
    main()

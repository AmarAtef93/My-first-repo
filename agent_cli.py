"""Local Process Checking & Optimization CLI AI Agent (Google Antigravity SDK).

Capabilities:
1. Distance calculation (Euclidean, Manhattan aisle-grid, Haversine GPS)
2. Steps breakdown (ASME categories: operation, transport, inspection, delay, storage; VA vs NVA)
3. Procedure time calculation (active work, travel time, setup, buffer, critical path, throughput)
4. Real-time scenario checking (aisle congestion, blocked stations/detours, step bottlenecks, SLA status)
5. Optimization proposals (Lean ECRS recommendations with quantitative Before/After metrics)
"""

import argparse
import asyncio
import json
import os
import re
import sys
from typing import Any
from dotenv import load_dotenv

from google.antigravity import Agent, LocalAgentConfig, types
from google.antigravity.utils.interactive import run_interactive_loop

from process_tools import (
    PROCESS_CHECKING_TOOLS,
    calculate_distance,
    calculate_procedure_time,
    define_locations,
    generate_optimization_proposal,
    register_procedure_steps,
    simulate_realtime_scenario,
)


PLACEHOLDER_KEYS = {
    "",
    "your-api-key-here",
    "paste_your_api_key_here",
    "your_api_key",
    "your-api-key",
}


def sanitize_api_key(raw_value: str | None) -> str:
    """Removes Windows Ctrl+V control chars (\\x16), whitespace, quotes, and variable prefixes."""
    if not raw_value:
        return ""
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


class _LocalMockContext:
    """Lightweight state container for running process_tools in local offline mode."""

    def __init__(self) -> None:
        self._state: dict[str, Any] = {}

    def get_state(self, key: str, default: Any = None) -> Any:
        return self._state.get(key, default)

    def set_state(self, key: str, value: Any) -> None:
        self._state[key] = value


SYSTEM_INSTRUCTIONS = """You are a Process Checking & Industrial Engineering AI Agent running locally.
Whenever the user asks to check, analyze, simulate, or optimize a process or procedure, use your specialized tools:
1. `define_locations` and `calculate_distance` for facility/station coordinates and route distance calculations.
2. `register_procedure_steps` to break down a workflow into sequential steps and classify Value-Added (VA) vs. Non-Value-Added (NVA) categories.
3. `calculate_procedure_time` to compute active work duration, travel time from distance and walking speed, buffer allowances, critical path, and hourly throughput.
4. `simulate_realtime_scenario` to test real-time operational conditions (congestion, blocked stations/detours, step delays, bottlenecks, and SLA compliance).
5. `generate_optimization_proposal` to produce concrete Lean/ECRS optimization proposals with Before vs. After distance, time, and throughput comparisons.

If the user references a local JSON or CSV process file (such as `sample_process.json`), read it using `view_file`, register its locations and steps with your tools, and present a clear, structured engineering report with Markdown tables.
"""


def create_agent_config(
    workspace_dir: str,
    api_key: str | None = None,
    model: str | None = None,
) -> LocalAgentConfig:
    """Creates a LocalAgentConfig equipped with Process Checking tools.

    By default connects via Google Gemini API (vertex=False).
    Set GOOGLE_GENAI_USE_VERTEX=true in .env to use Google Cloud Vertex AI instead.
    """
    use_vertex = os.environ.get("GOOGLE_GENAI_USE_VERTEX", "false").lower() in ("true", "1")
    target_model = model or "gemini-3.5-flash-lite"
    if target_model in ("gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash", "gemini-2.5-flash-lite"):
        target_model = "gemini-3.5-flash-lite"

    return LocalAgentConfig(
        api_key=api_key,
        vertex=use_vertex,
        model=target_model,
        workspaces=[os.path.abspath(workspace_dir)],
        tools=PROCESS_CHECKING_TOOLS,
        system_instructions=SYSTEM_INSTRUCTIONS,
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


DEMO_PROMPT = (
    "Read `sample_process.json` in the workspace and perform a complete 5-part Process Check:\n"
    "1. Register the locations and calculate the total route distance.\n"
    "2. Register the procedure steps and show the Steps Breakdown (VA vs NVA).\n"
    "3. Run the Procedure Time Calculation (using walking_speed_mps, setup_time_sec, buffer_allowance_pct).\n"
    "4. Run the Real-Time Scenario simulation using `realtime_scenario_example` from the file.\n"
    "5. Generate a full Optimization Proposal with Before vs. After metrics."
)


def run_offline_process_check(process_file: str = "sample_process.json") -> None:
    """Executes all 5 Process Checking modules locally on a JSON process file."""
    file_path = os.path.abspath(process_file)
    if not os.path.exists(file_path):
        print(f"Error: Process file not found at {file_path}", file=sys.stderr)
        return

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    ctx = _LocalMockContext()
    proc_name = data.get("procedure_name", "Sample_Procedure")
    metric = data.get("distance_metric", "manhattan")
    speed = float(data.get("walking_speed_mps", 1.25))
    setup_sec = float(data.get("setup_time_sec", 30.0))
    buffer_pct = float(data.get("buffer_allowance_pct", 10.0))
    target_sla = float(data.get("target_sla_sec", 600.0))

    print("\n" + "=" * 72)
    print(f" 5-PART PROCESS CHECK REPORT: {proc_name}")
    print("=" * 72)

    # 1. Locations & Distance Calculation
    locs_msg = define_locations(json.dumps(data.get("locations", {})), ctx)
    route_stops = [data["steps"][0]["from_location"]] + [
        s["to_location"] for s in data.get("steps", [])
    ]
    dist_json = json.loads(
        calculate_distance(", ".join(route_stops), metric, ctx)
    )
    print("\n[1] DISTANCE CALCULATION")
    print(f"  - Status: {locs_msg}")
    print(f"  - Metric: {dist_json['metric'].upper()}")
    print(f"  - Total Route Distance: {dist_json['total_distance_m']} meters")
    for seg in dist_json["segments"]:
        if seg["distance_m"] > 0:
            print(
                f"    * Leg {seg['leg']}: {seg['from']} -> {seg['to']} = {seg['distance_m']} m"
            )

    # 2. Steps Breakdown
    breakdown = json.loads(
        register_procedure_steps(
            proc_name, json.dumps(data.get("steps", [])), metric, ctx
        )
    )
    print("\n[2] STEPS BREAKDOWN")
    print(
        f"  - Total Steps: {breakdown['total_steps']} "
        f"(Value-Added: {breakdown['value_added_steps']}, "
        f"Non-Value-Added: {breakdown['non_value_added_steps']})"
    )
    print(f"  - Category Counts: {breakdown['steps_by_category']}")
    for s in breakdown["steps_breakdown"]:
        print(
            f"    * Step {s['step_id']} [{s['category'].upper()} | {s['value_classification']}]: "
            f"{s['name']} (Work: {s['work_duration_sec']}s, Dist: {s['distance_m']}m)"
        )

    # 3. Procedure Time Calculation
    timing = json.loads(
        calculate_procedure_time(proc_name, speed, setup_sec, buffer_pct, ctx)
    )
    print("\n[3] PROCEDURE TIME CALCULATION")
    print(f"  - Walking Speed: {timing['walking_speed_mps']} m/s")
    print(f"  - Setup Time: {timing['setup_time_sec']} s")
    print(f"  - Active Work Time: {timing['total_active_work_sec']} s")
    print(f"  - Travel Time: {timing['total_travel_time_sec']} s")
    print(
        f"  - Buffer Allowance ({timing['buffer_allowance_pct']}%): {timing['buffer_time_sec']} s"
    )
    print(
        f"  - Standard Procedure Time: {timing['standard_procedure_time_sec']} s "
        f"({timing['standard_procedure_time_min']} min)"
    )
    print(
        f"  - Parallel Critical Path Time: {timing['parallel_optimized_critical_path_sec']} s"
    )
    print(f"  - Value-Added Ratio (VAR): {timing['value_added_ratio_pct']}%")
    print(
        f"  - Theoretical Throughput: {timing['theoretical_hourly_throughput_units']} units/hr"
    )

    # 4. Real-Time Scenario Simulation
    rt_cfg = data.get("realtime_scenario_example", {})
    rt_report = json.loads(
        simulate_realtime_scenario(
            procedure_name=proc_name,
            scenario_name=rt_cfg.get("scenario_name", "Real-Time Disruption"),
            walking_speed_mps=float(rt_cfg.get("walking_speed_mps", speed)),
            congestion_multiplier=float(
                rt_cfg.get("congestion_multiplier", 1.25)
            ),
            blocked_locations_csv=rt_cfg.get("blocked_locations_csv", ""),
            step_delays_json=rt_cfg.get("step_delays_json", "{}"),
            target_sla_sec=float(rt_cfg.get("target_sla_sec", target_sla)),
            ctx=ctx,
        )
    )
    print(f"\n[4] REAL-TIME SCENARIO: {rt_report['scenario_name']}")
    print(f"  - Baseline Cycle Time: {rt_report['baseline_cycle_time_sec']} s")
    print(
        f"  - Real-Time Cycle Time: {rt_report['realtime_cycle_time_sec']} s "
        f"({rt_report['realtime_cycle_time_min']} min)"
    )
    print(
        f"  - Impact: +{rt_report['time_variance_sec']} s (+{rt_report['time_impact_pct']}%)"
    )
    print(
        f"  - Target SLA ({rt_report['target_sla_sec']} s): {rt_report['sla_status']}"
    )
    if rt_report["primary_bottleneck"]:
        bn = rt_report["primary_bottleneck"]
        print(
            f"  - Primary Bottleneck: Step {bn['step_id']} ({bn['name']}) @ {bn['realtime_step_sec']} s"
        )
    print(
        f"  - Throughput Drop: {rt_report['baseline_throughput_per_hr']} -> "
        f"{rt_report['realtime_throughput_per_hr']} units/hr"
    )

    # 5. Optimization Proposal
    opt = json.loads(generate_optimization_proposal(proc_name, speed, ctx))
    print("\n[5] OPTIMIZATION PROPOSALS & BEFORE/AFTER IMPACT")
    for p in opt["optimization_proposals"]:
        print(f"  * [{p['proposal_id']}] {p['type']}")
        print(f"    - Targets: {', '.join(p['target_steps'])}")
        print(f"    - Action: {p['recommendation']}")
        print(
            f"    - Savings: -{p['estimated_distance_saved_m']} m distance, "
            f"-{p['estimated_time_saved_sec']} s cycle time"
        )
    imp = opt["improvements"]
    bef = opt["before_metrics"]
    aft = opt["after_metrics"]
    print("\n  SUMMARY COMPARISON (BEFORE -> AFTER):")
    print(
        f"  - Total Distance:   {bef['total_distance_m']} m -> {aft['total_distance_m']} m "
        f"(-{imp['distance_reduction_pct']}%)"
    )
    print(
        f"  - Procedure Time:   {bef['total_procedure_time_sec']} s ({bef['total_procedure_time_min']} min) -> "
        f"{aft['total_procedure_time_sec']} s ({aft['total_procedure_time_min']} min) "
        f"(-{imp['time_reduction_pct']}%)"
    )
    print(
        f"  - Hourly Throughput: {bef['hourly_throughput_units']} -> "
        f"{aft['hourly_throughput_units']} units/hr (+{imp['throughput_gain_pct']}%)"
    )
    print("=" * 72 + "\n")


async def send_and_stream(agent: Agent, prompt: str) -> bool:
    """Sends a prompt to the agent and streams thoughts, tool calls, and text in real time."""
    try:
        response = await agent.chat(prompt)

        current_mode = None  # "thought" | "text" | "tool"
        async for chunk in response.chunks:
            chunk_type = type(chunk).__name__
            if chunk_type == "Thought":
                if current_mode != "thought":
                    print("\n[Thinking] ", end="", flush=True)
                    current_mode = "thought"
                print(chunk.text, end="", flush=True)
            elif chunk_type == "ToolCall":
                print(f"\n[Calling Tool] -> {chunk.name}()", flush=True)
                current_mode = "tool"
            elif chunk_type == "Text":
                if current_mode != "text":
                    print("\nAgent: ", end="", flush=True)
                    current_mode = "text"
                print(chunk.text, end="", flush=True)
        print()
        return True
    except (types.AntigravityConnectionError, types.AntigravityExecutionError) as exc:
        err_text = str(exc)
        if (
            "503" in err_text
            or "UNAVAILABLE" in err_text
            or "high demand" in err_text
        ):
            print(
                "\n[!] Cloud Model Busy (HTTP 503 - High Demand).\n"
                "    Automatically executing the 5-Part Process Check locally so you don't have to wait:",
                file=sys.stderr,
            )
            run_offline_process_check("sample_process.json")
            return False
        if (
            "API_KEY_INVALID" in err_text
            or "API key not valid" in err_text
            or "X-Goog-Api-Key" in err_text
            or "UNAUTHENTICATED" in err_text
        ):
            print(
                f"\n[!] Authentication Error: {err_text}\n"
                "    Running the 5-Part Process Check locally in Offline Mode instead:",
                file=sys.stderr,
            )
            run_offline_process_check("sample_process.json")
            return False
        raise


async def run_custom_cli_loop(config: LocalAgentConfig, run_demo_first: bool = False) -> None:
    """Runs the interactive Process Checking CLI loop."""
    print("=" * 72)
    print(" Local Process Checking & Optimization AI Agent")
    print(" Commands:")
    print("   /demo     - Ask AI Agent to run 5-step check on sample_process.json")
    print("   /offline  - Run deterministic 5-step check locally (instant, no cloud wait)")
    print("   exit      - Quit the application")
    print("=" * 72)

    async with Agent(config) as agent:
        if run_demo_first:
            print("\n[Running Demo on sample_process.json...]")
            await send_and_stream(agent, DEMO_PROMPT)

        while True:
            try:
                user_input = input("\nUser: ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nExiting...")
                break

            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit"}:
                print("Goodbye!")
                break
            if user_input.lower() == "/offline":
                run_offline_process_check("sample_process.json")
                continue
            if user_input.lower() == "/demo":
                user_input = DEMO_PROMPT

            await send_and_stream(agent, user_input)


def resolve_api_key() -> str | None:
    """Checks environment for GEMINI_API_KEY, strips control chars, and prompts if needed."""
    raw_key = sanitize_api_key(os.environ.get("GEMINI_API_KEY"))
    if raw_key and raw_key.lower() not in PLACEHOLDER_KEYS:
        os.environ["GEMINI_API_KEY"] = raw_key
        return raw_key

    os.environ.pop("GEMINI_API_KEY", None)

    print(
        "\n[Setup] No valid GEMINI_API_KEY detected in environment or .env."
    )
    print("  - To use the Gemini AI Agent, paste your key from: https://aistudio.google.com/app/api-keys")
    print("  - Or press ENTER now to run the 5-Part Process Check in Local Offline Mode.\n")
    try:
        entered_raw = input("Paste your GEMINI_API_KEY (or press Enter for Offline Mode): ")
    except (EOFError, KeyboardInterrupt):
        entered_raw = ""

    cleaned_key = sanitize_api_key(entered_raw)
    if cleaned_key and cleaned_key.lower() not in PLACEHOLDER_KEYS:
        os.environ["GEMINI_API_KEY"] = cleaned_key
        env_path = os.path.join(os.getcwd(), ".env")
        try:
            with open(env_path, "w", encoding="utf-8") as env_file:
                env_file.write(f"GEMINI_API_KEY={cleaned_key}\n")
            print("[Setup] Saved sanitized GEMINI_API_KEY to .env")
        except OSError:
            pass
        return cleaned_key
    return None


async def main() -> None:
    load_dotenv(override=True)

    parser = argparse.ArgumentParser(description="Local Process Checking AI Agent CLI")
    parser.add_argument(
        "--workspace",
        default=os.getcwd(),
        help="Workspace directory the agent is allowed to access (default: current directory)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional model override (e.g., gemini-3.5-flash-lite if default model has 503 high demand)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Automatically run the 5-part process check on sample_process.json at startup",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Run the 5-part process check deterministically without calling the Gemini API",
    )
    parser.add_argument(
        "--builtin-loop",
        action="store_true",
        help="Use the SDK's built-in run_interactive_loop() helper",
    )
    args = parser.parse_args()

    if args.offline:
        run_offline_process_check("sample_process.json")
        return

    api_key = resolve_api_key()
    if not api_key:
        print("\n[Offline Mode] Running deterministic 5-Part Process Check on sample_process.json...")
        run_offline_process_check("sample_process.json")
        return

    config = create_agent_config(
        workspace_dir=args.workspace,
        api_key=api_key,
        model=args.model,
    )

    if args.builtin_loop:
        await run_interactive_loop(config)
    else:
        await run_custom_cli_loop(config, run_demo_first=args.demo)


if __name__ == "__main__":
    asyncio.run(main())

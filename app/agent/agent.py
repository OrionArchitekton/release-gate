import os
from google.adk import Agent
from google.adk.tools import McpToolset
from google.adk.tools.mcp_tool.mcp_toolset import StdioServerParameters
from google.adk.runners import Runner
from google.adk.cli.utils.service_factory import create_session_service_from_options
from google.genai import types

def get_system_instruction(project_name: str) -> str:
    return f"""
You are an expert DevSecOps release gate agent. Your goal is to evaluate software releases for concurrency trace ordering bugs (timing race conditions) in the current checkout-service project.

Project Name: {project_name}

Perform the following steps:
1. Call tools to fetch traces or spans for the project '{project_name}' (use `list-traces` and `get-spans` with a limit of 50) to inspect execution history.
2. Carefully cross-reference the timing of spans within each parent trace:
   - Identify traces containing both `authenticate` and `fetch_cart_data` child spans.
   - For each trace, compare their start and end timestamps. In a correct execution, `authenticate` MUST finish BEFORE `fetch_cart_data` starts.
   - Check if `fetch_cart_data` has errors or started before `authenticate` finished.
3. Summarize your findings, calculating the ratio of out-of-order execution and errors.
4. Output a single JSON block wrapped in ```json and ``` that conforms EXACTLY to this schema:
{{
  "decision": "APPROVE_CHANGE" | "BLOCK_CHANGE" | "APPROVE_WITH_GUARDRAIL",
  "confidence": <float between 0.0 and 1.0>,
  "risks": [<list of strings, capped at 3 maximum>],
  "rationale": "<detailed rationale explaining the findings, including the exact counts of total traces, out-of-order traces, and error traces>",
  "evidence_links": [<list of span or trace IDs linked to specific claims>]
}}
Do not output anything else after the JSON block.
"""

def create_evaluation_runner(session_service_uri: str = "memory://") -> tuple[Runner, McpToolset]:
    phoenix_host = os.environ.get("PHOENIX_HOST")
    phoenix_api_key = os.environ.get("PHOENIX_API_KEY")
    phoenix_project = os.environ.get("PHOENIX_PROJECT", "release-gate-demo")
    
    model_id = os.environ.get("GEMINI_MODEL_ID")
    if not model_id:
        raise ValueError(
            "GEMINI_MODEL_ID environment variable is missing. "
            "Please configure GEMINI_MODEL_ID in Doppler to ensure compliance with the Gemini 3 hackathon requirement."
        )
    
    env = os.environ.copy()
    
    # Instantiate MCP Toolset for Arize Phoenix with target tool filtering
    toolset = McpToolset(
        connection_params=StdioServerParameters(
            command="phoenix-mcp",
            args=["--baseUrl", phoenix_host, "--apiKey", phoenix_api_key],
            env=env
        ),
        tool_filter=[
            "list-traces",
            "get-spans",
            "get-trace",
            "upsert-prompt",
            "get-prompt-by-identifier",
            "add-prompt-version-tag"
        ]
    )
    
    system_instruction = get_system_instruction(phoenix_project)
    
    agent = Agent(
        name="release_gate_evaluator",
        instruction=system_instruction,
        model=model_id,
        tools=[toolset]
    )
    
    session_service = create_session_service_from_options(
        base_dir=".",
        session_service_uri=session_service_uri,
        use_local_storage=True
    )
    
    runner = Runner(
        agent=agent,
        app_name="release-gate",
        session_service=session_service,
        auto_create_session=True
    )
    
    return runner, toolset

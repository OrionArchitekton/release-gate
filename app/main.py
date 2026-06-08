import os
import json
import asyncio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from unittest.mock import MagicMock

from app.agent.agent import create_evaluation_runner
from google.adk.tools import McpToolset
from google.adk.tools.mcp_tool.mcp_toolset import StdioServerParameters

app = FastAPI(
    title="Agentic Release Gate",
    description="DevSecOps Release Gate powered by Gemini 3 and Arize Phoenix MCP",
    version="1.0.0"
)

# Enable CORS for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class GateApprovalRequest(BaseModel):
    decision: str
    override_notes: str
    rationale: str
    risks: list[str] = []

@app.get("/run_sse")
async def run_sse():
    """
    Streams the agentic evaluation execution step-by-step using Server-Sent Events (SSE).
    """
    async def event_generator():
        runner, toolset = create_evaluation_runner()
        try:
            from google.genai import types
            new_message = types.Content(
                role="user",
                parts=[types.Part(text="Please evaluate the release candidate traces in the project and give your verdict.")]
            )
            
            # Start running the agent asynchronously
            events_gen = runner.run_async(
                user_id="web_user",
                session_id="web_session",
                new_message=new_message
            )
            
            async for event in events_gen:
                sse_data = None
                
                # Check for final output / verdict
                if hasattr(event, "output") and event.output:
                    # Find and parse JSON verdict block
                    text = event.output
                    json_start = text.find("```json")
                    json_end = text.rfind("```")
                    
                    if json_start != -1 and json_end != -1:
                        json_str = text[json_start+7:json_end].strip()
                        try:
                            verdict_json = json.loads(json_str)
                            sse_data = {
                                "type": "verdict",
                                "data": verdict_json
                            }
                        except Exception as parse_err:
                            sse_data = {
                                "type": "error",
                                "message": f"Error parsing verdict JSON: {parse_err}",
                                "raw": text
                            }
                    else:
                        sse_data = {
                            "type": "verdict_text",
                            "text": text
                        }
                
                # Check for active thought/reasoning chunks
                elif hasattr(event, "content") and event.content:
                    for part in getattr(event.content, "parts", []):
                        if getattr(part, "thought", None):
                            # Yield a thought chunk
                            sse_data = {
                                "type": "thought",
                                "text": part.text if hasattr(part, "text") and part.text else "Reasoning..."
                            }
                        elif getattr(part, "text", None):
                            sse_data = {
                                "type": "text",
                                "text": part.text
                            }
                
                # Check for active tool calls
                elif hasattr(event, "tool_calls") and event.tool_calls:
                    calls = []
                    for tc in event.tool_calls:
                        calls.append({
                            "name": getattr(tc, "name", "unknown"),
                            "args": getattr(tc, "args", {})
                        })
                    sse_data = {
                        "type": "tool_call",
                        "calls": calls
                    }
                
                # Check for tool execution responses
                elif hasattr(event, "tool_response") and event.tool_response:
                    sse_data = {
                        "type": "tool_response",
                        "response": str(event.tool_response)
                    }
                
                if sse_data:
                    yield f"data: {json.dumps(sse_data)}\n\n"
                    # Small sleep to prevent swamping the event loop
                    await asyncio.sleep(0.01)
            
            yield f"data: {json.dumps({'type': 'done'})}\n\n"
            
        except Exception as e:
            err_data = {"type": "error", "message": str(e)}
            yield f"data: {json.dumps(err_data)}\n\n"
        finally:
            # Crucial: Clean up MCP toolset process connection
            await toolset.close()
            
    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/approve-gate")
async def approve_gate(req: GateApprovalRequest):
    """
    POST endpoint representing our human checkpoint gate.
    Performs the idempotent write-back auditing to Arize Phoenix.
    """
    phoenix_host = os.environ.get("PHOENIX_HOST")
    phoenix_api_key = os.environ.get("PHOENIX_API_KEY")
    prompt_name = "releasegate"
    
    env = os.environ.copy()
    
    # Initialize the Phoenix MCP Toolset
    toolset = McpToolset(
        connection_params=StdioServerParameters(
            command="phoenix-mcp",
            args=["--baseUrl", phoenix_host, "--apiKey", phoenix_api_key],
            env=env
        )
    )
    
    try:
        tools = await toolset.get_tools()
        tools_dict = {t.name: tool for t in tools for tool in [t]}
        dummy_context = MagicMock()
        
        # Build our audit data structure
        audit_data = {
            "decision": req.decision,
            "override_notes": req.override_notes,
            "rationale": req.rationale,
            "risks": req.risks,
            "auditor": "Human operator via Release Gate UI",
            "timestamp": "2026-06-08T02:00:00Z" # Or dynamic time if preferred
        }
        
        # Step 1: Upsert the prompt (Idempotent update by overwriting the 'releasegate' name)
        if "upsert-prompt" not in tools_dict:
            raise HTTPException(status_code=500, detail="MCP upsert-prompt tool not found")
            
        res_upsert = await tools_dict["upsert-prompt"].run_async(
            args={
                "name": prompt_name,
                "description": "Agentic Release Gate Decision and Audit Log",
                "template": json.dumps(audit_data, indent=2),
                "model_provider": "GOOGLE",
                "model_name": "gemini-2.5-flash"
            },
            tool_context=dummy_context
        )
        
        # Step 2: Get the latest prompt version to fetch the prompt version ID
        res_get = await tools_dict["get-prompt-by-identifier"].run_async(
            args={
                "prompt_identifier": prompt_name
            },
            tool_context=dummy_context
        )
        
        text_content = res_get["content"][0]["text"]
        json_start = text_content.find("{")
        if json_start == -1:
            raise HTTPException(status_code=500, detail="Failed to parse latest prompt version JSON response")
            
        prompt_version_info = json.loads(text_content[json_start:])
        version_id = prompt_version_info["id"]
        
        # Step 3: Add the 'production' tag to this new version
        res_tag = await tools_dict["add-prompt-version-tag"].run_async(
            args={
                "prompt_version_id": version_id,
                "name": "production",
                "description": "Tagging our audited release decision"
            },
            tool_context=dummy_context
        )
        
        return {
            "status": "success",
            "message": f"Successfully recorded and audited decision. Tagged prompt version: {version_id}",
            "prompt_name": prompt_name,
            "prompt_version_id": version_id,
            "audit_record": audit_data
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error performing write-back: {str(e)}")
    finally:
        await toolset.close()

# Mount Static Files for the Single Page Dashboard
# Make sure to create the app/web directory before mounting!
os.makedirs("app/web", exist_ok=True)
app.mount("/", StaticFiles(directory="app/web", html=True), name="web")

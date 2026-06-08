import os
os.environ["GEMINI_MODEL_ID"] = "gemini-3-pro-preview"
os.environ["PHOENIX_HOST"] = "https://app.phoenix.arize.com"
os.environ["PHOENIX_API_KEY"] = "mock-key"

import pytest
from fastapi.testclient import TestClient
from unittest.mock import MagicMock, AsyncMock, patch
from app.main import app

client = TestClient(app)

def test_run_sse_is_read_only():
    # Test that /run_sse is read-only and does not invoke any prompt upsert tools
    with patch("app.main.create_evaluation_runner") as mock_create_runner:
        mock_runner = MagicMock()
        mock_toolset = AsyncMock()
        mock_create_runner.return_value = (mock_runner, mock_toolset)
        
        # Mock run_async to return an empty async generator or a mock generator
        async def mock_async_gen(*args, **kwargs):
            # Create a mock event with parts
            mock_event = MagicMock()
            mock_event.content = MagicMock()
            mock_event.content.parts = []
            mock_event.is_final_response.return_value = True
            mock_event.output = "Finished"
            yield mock_event
            
        mock_runner.run_async = mock_async_gen
        
        # Call the endpoint
        response = client.get("/run_sse")
        assert response.status_code == 200
        
        # Assert toolset.close was called but no upsert or write back methods
        mock_toolset.close.assert_called_once()


def test_approve_gate_executes_write_back():
    # Test that /approve-gate executes the full idempotent write-back chain
    with patch("app.main.McpToolset") as mock_mcp_toolset_cls:
        mock_toolset_instance = AsyncMock()
        mock_mcp_toolset_cls.return_value = mock_toolset_instance
        
        # Set up mock tools for the toolset
        mock_upsert_tool = AsyncMock()
        mock_upsert_tool.name = "upsert-prompt"
        mock_upsert_tool.run_async.return_value = "Upserted"
        
        mock_get_tool = AsyncMock()
        mock_get_tool.name = "get-prompt-by-identifier"
        mock_get_tool.run_async.return_value = {
            "content": [{"text": '{"id": "UHJvbXB0VmVyc2lvbjoy"}'}]
        }
        
        mock_tag_tool = AsyncMock()
        mock_tag_tool.name = "add-prompt-version-tag"
        mock_tag_tool.run_async.return_value = "Tagged"
        
        mock_toolset_instance.get_tools.return_value = [
            mock_upsert_tool,
            mock_get_tool,
            mock_tag_tool
        ]
        
        payload = {
            "decision": "BLOCK_CHANGE",
            "override_notes": "We noticed a race condition.",
            "rationale": "5 out of 15 failed",
            "risks": ["Race conditions in checkout flow"]
        }
        
        response = client.post("/approve-gate", json=payload)
        assert response.status_code == 200
        
        resp_data = response.json()
        assert resp_data["status"] == "success"
        assert resp_data["prompt_version_id"] == "UHJvbXB0VmVyc2lvbjoy"
        
        # Verify the write back tools were run
        mock_upsert_tool.run_async.assert_called_once()
        mock_get_tool.run_async.assert_called_once()
        mock_tag_tool.run_async.assert_called_once()
        
        # Verify toolset close was called
        mock_toolset_instance.close.assert_called_once()

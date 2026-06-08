import pytest
from pydantic import ValidationError
from app.agent.verdict import Verdict

def test_valid_verdict():
    # Test valid structured verdict output
    data = {
        "decision": "APPROVE_WITH_GUARDRAIL",
        "confidence": 0.85,
        "risks": ["Auth latency spike during token refresh"],
        "rationale": "The integration tests passed, but there was a minor latency spike during authentication token refresh.",
        "evidence_links": ["span-123", "trace-456"]
    }
    verdict = Verdict(**data)
    assert verdict.decision == "APPROVE_WITH_GUARDRAIL"
    assert verdict.confidence == 0.85
    assert len(verdict.risks) == 1

def test_invalid_decision():
    # Test that invalid decision raises ValidationError
    with pytest.raises(ValidationError):
        Verdict(
            decision="GO_CHANGE", # Invalid enum value
            confidence=0.9,
            risks=[],
            rationale="Rationale",
            evidence_links=[]
        )

def test_invalid_confidence():
    # Test that confidence out of bounds raises ValidationError
    with pytest.raises(ValidationError):
        Verdict(
            decision="APPROVE_CHANGE",
            confidence=1.5, # Out of range ge=0.0, le=1.0
            risks=[],
            rationale="Rationale",
            evidence_links=[]
        )

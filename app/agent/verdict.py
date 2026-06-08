from pydantic import BaseModel, Field
from typing import Literal, List

class Verdict(BaseModel):
    decision: Literal["APPROVE_CHANGE", "BLOCK_CHANGE", "APPROVE_WITH_GUARDRAIL"]
    confidence: float = Field(..., description="Confidence score between 0.0 and 1.0", ge=0.0, le=1.0)
    risks: List[str] = Field(..., description="Risks identified (capped at 3 maximum)")
    rationale: str = Field(..., description="Detailed explanation of the reasoning and findings")
    evidence_links: List[str] = Field(..., description="Query, span, or trace IDs linked to specific claims")

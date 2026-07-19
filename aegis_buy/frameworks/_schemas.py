"""Shared pydantic input schemas (pydantic only — no framework deps)."""
from pydantic import BaseModel, Field


class DiscoverInput(BaseModel):
    query: str = Field(description="capability keywords, e.g. 'crypto prices' or 'game deals'")
    category: str = Field(default="", description="optional category filter")
    min_trust: int = Field(default=35, description="minimum trust score 0-100 (35=provisional, 60=verified, 80=trusted)")


class TrustCheckInput(BaseModel):
    url: str = Field(description="full URL of the x402 service to evaluate")


class PaidGetInput(BaseModel):
    url: str = Field(description="full URL of the paid x402 endpoint, including query params")


class ProcureInput(BaseModel):
    need: str = Field(description="what you need, in natural language")
    budget: float = Field(description="maximum spend in USD for this task")

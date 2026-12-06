"""Response schema for freshness analyses (contract approved in NEXT_IMPLEMENTATION_PLAN.md §8)."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Probabilities(BaseModel):
    """Model class probabilities. Keys are the model's own class names (Mild = Semi-Fresh)."""

    Fresh: float = Field(ge=0, le=1)
    Mild: float = Field(ge=0, le=1)
    Rotten: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _sums_to_one(self):
        if abs(self.Fresh + self.Mild + self.Rotten - 1) > 0.01:
            raise ValueError("probabilities must sum to 1")
        return self


class FreshnessAnalysisOut(BaseModel):
    model_config = ConfigDict(json_schema_extra={"description": (
        "A saved freshness check. `confidence` is the highest class probability as output by the model; it is NOT "
        "the probability that the prediction is correct. `freshness_score` is an experimental heuristic "
        "(100*P(Fresh) + 50*P(Mild)), not a measurement. `suggested_product` covers only the products the model "
        "was trained to identify, and the model cannot reject unsupported produce."
    )})

    id: int
    created_at: datetime = Field(description="UTC time the analysis was saved")
    product_id: int | None = Field(description="Product selected by the user, if any")
    product_name: str | None
    batch_id: int | None = Field(None, description="Stock batch photographed, if the user linked one")
    condition: Literal["Fresh", "Mild", "Rotten"] = Field(description="Model class name")
    display_condition: Literal["Fresh", "Semi-Fresh", "Rotten"]
    confidence: float = Field(ge=0, le=1, description="Highest class probability; not a probability of being correct")
    probabilities: Probabilities
    freshness_score: float = Field(ge=0, le=100, description="Experimental heuristic score, not a measurement")
    score_band: str
    score_method: str
    model_version: str
    suggested_product: str | None = Field(description="Model's product guess (limited to supported products)")
    product_confidence: float | None = Field(default=None, ge=0, le=1)
    image_sha256: str = Field(min_length=64, max_length=64)
    image_size_bytes: int = Field(gt=0)
    limitations: list[str]

    @field_validator("created_at")
    @classmethod
    def _assume_utc(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

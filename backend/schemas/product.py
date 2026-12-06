"""Product list schema used by the dashboard."""

from typing import Literal

from pydantic import BaseModel, Field


class ProductOut(BaseModel):
    id: int
    name: str
    category: str
    unit: str
    type: Literal["fresh", "packaged"] = Field(description="'fresh' for fruit/vegetable categories")
    is_active: bool
    model_supported: bool | None = Field(
        description="True if the loaded freshness model can identify this product; null if no model is loaded"
    )

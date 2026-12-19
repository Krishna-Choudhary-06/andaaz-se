"""Strict Pydantic v2 schemas for structured recipe generation."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

ConfidenceLevel = Literal["high", "medium", "low"]


class Ingredient(BaseModel):
    """Single recipe ingredient with optional quantity and confidence level."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=120)
    quantity: Optional[str] = Field(default=None, max_length=120)
    confidence: ConfidenceLevel

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Ingredient name must not be empty.")
        return cleaned


class RecipeStep(BaseModel):
    """Ordered cooking instruction grounded in timestamp and visual cue."""

    model_config = ConfigDict(extra="forbid")

    step: int = Field(..., ge=1)
    instruction: str = Field(..., min_length=1, max_length=1000)
    timestamp: Optional[str] = Field(default=None, max_length=16)
    visual_cue: Optional[str] = Field(default=None, max_length=300)
    confidence: ConfidenceLevel

    @field_validator("instruction")
    @classmethod
    def _strip_instruction(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Step instruction must not be empty.")
        return cleaned


class Recipe(BaseModel):
    """Top-level validated recipe output."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=200)
    ingredients: list[Ingredient] = Field(..., min_length=1)
    steps: list[RecipeStep] = Field(..., min_length=1)
    uncertain_details: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Recipe title must not be empty.")
        return cleaned

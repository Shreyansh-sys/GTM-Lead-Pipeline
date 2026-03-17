"""Pydantic models for pipeline data shapes.

These models validate and normalize API responses from the mock server so the
rest of the pipeline can rely on canonical fields and types.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


class FirmBasic(BaseModel):
    id: int | str
    name: Optional[str] = None
    domain: Optional[str] = None

    model_config = {
        "extra": "allow",
    }


class Firmographic(BaseModel):
    # Canonical field for number of lawyers in the firm
    num_lawyers: Optional[int] = None
    practice_areas: Optional[List[str]] = None

    # Allow extra fields from the mock API (we don't want to drop unknown keys)
    model_config = {
        "extra": "allow",
    }

    @model_validator(mode="before")
    def normalize_keys(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        # Accept either 'num_lawyers' or 'lawyer_count' from the API and
        # normalize to the canonical 'num_lawyers' integer field.
        if not isinstance(data, dict):
            return data

        # prefer explicit 'num_lawyers' if present, otherwise use 'lawyer_count'
        if "num_lawyers" not in data and "lawyer_count" in data:
            data["num_lawyers"] = data.pop("lawyer_count")

        # Coerce numeric strings to int when possible
        if "num_lawyers" in data and data["num_lawyers"] is not None:
            try:
                data["num_lawyers"] = int(data["num_lawyers"])
            except (ValueError, TypeError):
                # leave as-is (validation will catch non-int if needed)
                pass

        return data


class Contact(BaseModel):
    name: Optional[str] = None
    title: Optional[str] = None
    email: Optional[str] = None
    linkedin: Optional[str] = Field(default=None, alias="linkedIn")

    model_config = {
        "extra": "allow",
        "populate_by_name": True,
    }

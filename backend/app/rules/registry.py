"""Loads `field_registry.yaml` and checks values against it."""

import math
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel

REGISTRY_PATH = Path(__file__).parent / "field_registry.yaml"

FieldType = Literal["integer", "number", "boolean", "enum", "string", "date"]


class FieldSpec(BaseModel):
    name: str
    type: FieldType
    unit: str | None = None
    min: float | None = None
    max: float | None = None
    values: list[str] | None = None
    provided_by: list[str] = []
    derived_from: str | None = None
    description: str | None = None

    @property
    def is_numeric(self) -> bool:
        return self.type in ("integer", "number")

    def accepts(self, value: Any) -> bool:
        """Is `value` the right type (and, for enums, an allowed value) for this field?"""
        if self.type == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if self.type == "number":
            return (
                isinstance(value, int | float)
                and not isinstance(value, bool)
                and math.isfinite(value)
            )
        if self.type == "boolean":
            return isinstance(value, bool)
        if self.type == "enum":
            return isinstance(value, str) and value in (self.values or [])
        if self.type == "date":
            return isinstance(value, date)
        return isinstance(value, str) and bool(value.strip()) and len(value.strip()) <= 200

    def in_range(self, value: float) -> bool:
        """Sanity range check (validation layer 3)."""
        if not math.isfinite(value):
            return False
        if self.min is not None and value < self.min:
            return False
        return not (self.max is not None and value > self.max)


class FieldRegistry(BaseModel):
    version: int
    fields: dict[str, FieldSpec]

    def get(self, name: str) -> FieldSpec | None:
        return self.fields.get(name)

    def fields_for_document(self, doc_type: str) -> list[str]:
        return [n for n, f in self.fields.items() if doc_type in f.provided_by]


@lru_cache
def load_registry(path: Path = REGISTRY_PATH) -> FieldRegistry:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    fields = {name: FieldSpec(name=name, **spec) for name, spec in raw["fields"].items()}
    return FieldRegistry(version=raw["version"], fields=fields)

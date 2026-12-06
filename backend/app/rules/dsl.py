"""Rule DSL (SPEC §4): a scheme's eligibility rules as JSON data, not code.

A scheme's `criteria` is a tree:

    condition  {"id": "r1", "field": "category", "op": "in", "value": ["SC"], "source": {...}}
    all        {"id": "g1", "all": [ ...nodes... ]}    every child must pass
    any        {"id": "g2", "any": [ ...nodes... ]}    at least one child must pass
    not        {"id": "g3", "not": node}               child must fail

Adding a new scheme means adding JSON, never changing code, so it scales to 1000+.
Unknown official values are written as TODO_VERIFY_FROM_GR (CLAUDE.md rule 2).
"""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TODO = "TODO_VERIFY_FROM_GR"

Operator = Literal["==", "!=", "<", "<=", ">", ">=", "in", "not_in", "between", "exists"]
NUMERIC_OPS: set[str] = {"<", "<=", ">", ">=", "between"}

SchemeStatus = Literal["draft", "needs_review", "approved", "published", "archived"]

# A rule value: a number, text, boolean, a list of those, or the TODO marker.
Scalar = int | float | str | bool
RuleValue = Scalar | list[Scalar] | None


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceRef(_Strict):
    """Where a rule comes from in the official GR (shown in the decision trace)."""

    doc_id: str
    page: int | None = None
    quote: str


class Condition(_Strict):
    id: str
    field: str
    op: Operator
    value: RuleValue = None
    source: SourceRef | None = None
    description: str | None = None

    @model_validator(mode="after")
    def _check_value_shape(self) -> "Condition":
        if self.value == TODO:
            return self  # unknown official value: allowed in drafts only
        if self.op in ("in", "not_in") and not isinstance(self.value, list):
            raise ValueError(f"{self.id}: '{self.op}' needs a list value")
        if self.op == "between" and not (isinstance(self.value, list) and len(self.value) == 2):
            raise ValueError(f"{self.id}: 'between' needs [low, high]")
        if self.op == "exists" and not isinstance(self.value, bool):
            raise ValueError(f"{self.id}: 'exists' needs true/false")
        return self


class AllGroup(_Strict):
    id: str | None = None
    all: list["Node"]


class AnyGroup(_Strict):
    id: str | None = None
    any: list["Node"]


class NotGroup(_Strict):
    id: str | None = None
    not_: "Node" = Field(alias="not")

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


# Pydantic tries each shape; extra="forbid" makes sure only one fits.
Node = Annotated[Condition | AllGroup | AnyGroup | NotGroup, Field(union_mode="left_to_right")]
for _model in (AllGroup, AnyGroup, NotGroup):
    _model.model_rebuild()


class LocalizedText(_Strict):
    en: str
    mr: str | None = None
    hi: str | None = None


class Benefit(_Strict):
    description: LocalizedText
    amount: int | float | str | None = None  # INR per year; TODO allowed
    amount_verified: bool = False


class ApplicationWindow(_Strict):
    start: date | str | None = None
    end: date | str | None = None


class DocumentValidity(_Strict):
    # "current_or_previous" = certificate FY is the current or previous financial year.
    financial_year: Literal["current", "current_or_previous", "any"] | None = None
    must_not_be_expired: bool = True


class RequiredDocument(_Strict):
    type: str
    mandatory: bool = True
    validity: DocumentValidity | None = None
    note: str | None = None


class UnmappedCondition(_Strict):
    """A GR condition that no registry field can express. Shown as "Check manually"."""

    text: str
    reason: str
    source: SourceRef | None = None


class SchemeSource(_Strict):
    doc_id: str
    url: str | None = None
    title: str | None = None
    sha256: str | None = None
    fetched_at: str | None = None


class ExtractionInfo(_Strict):
    method: Literal["llm", "manual"]
    model: str | None = None
    prompt_version: int | None = None
    confidence: float | None = None


class SchemeDSL(_Strict):
    scheme_id: str = Field(pattern=r"^[a-z0-9_]{3,80}$")
    version: int = 1
    status: SchemeStatus = "draft"
    # True for made-up demo/test schemes. The UI labels them clearly.
    synthetic: bool = False
    name: LocalizedText
    department: str | None = None
    state: str = "MH"
    beneficiary_type: list[str] = ["student"]
    benefit: Benefit
    application_window: ApplicationWindow = ApplicationWindow()
    criteria: Node
    required_documents: list[RequiredDocument] = []
    unmapped_conditions: list[UnmappedCondition] = []
    sources: list[SchemeSource] = []
    extraction: ExtractionInfo = ExtractionInfo(method="manual")
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    official_link: str | None = None


def iter_conditions(node: Any) -> list[Condition]:
    """All leaf conditions in a criteria tree, in order."""
    if isinstance(node, Condition):
        return [node]
    if isinstance(node, AllGroup):
        return [c for child in node.all for c in iter_conditions(child)]
    if isinstance(node, AnyGroup):
        return [c for child in node.any for c in iter_conditions(child)]
    if isinstance(node, NotGroup):
        return iter_conditions(node.not_)
    return []

"""Layered application form maps (journey v2, Step 7 and section 2A).

A scheme's form = its portal's base map (MahaDBT applicant profile or NSP One Time
Registration) + the scheme's own researched additions (form_maps.yaml) + the fields of
its eligibility rules that are not already there. So every published scheme has a form
without writing 69 maps by hand.

Each field says how sure we are that the official form has it (`verification`):
only `official_source` and `owner_confirmed_on_portal` may ever be auto-filled (J5);
`unknown` fields are listed under "You enter this on the portal". Sensitive fields
(full Aadhaar number, bank account number, OTP/CAPTCHA/password, signature,
declarations) are listed so the student knows to enter them, but they never have a
value, are never stored and are never asked.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, model_validator

from app.rules.dsl import SchemeDSL, iter_conditions
from app.rules.registry import load_registry

FORM_MAPS_PATH = Path(__file__).parent / "form_maps.yaml"

Verification = Literal["official_source", "owner_confirmed_on_portal", "unknown"]
ACCOUNT_SOURCES = ("account.full_name", "account.email")


class FormField(BaseModel):
    key: str  # the field on the official form
    section: str
    from_: str | None = None  # where our value comes from (see form_maps.yaml)
    sensitive: bool = False
    verification: Verification = "unknown"
    source_url: str | None = None
    basis: str | None = None  # what the official page says, in short
    map_id: str = ""  # which map the field came from

    @model_validator(mode="after")
    def _honest(self) -> "FormField":
        # No field is marked verified without a source (J4 acceptance criterion).
        if self.verification != "unknown" and not (self.source_url and self.basis):
            raise ValueError(f"{self.key}: {self.verification} needs source_url and basis")
        # A sensitive field has nowhere to come from: we never hold the value.
        if self.sensitive and self.from_ is not None:
            raise ValueError(f"{self.key}: a sensitive field must not have a source")
        return self

    @property
    def on_portal(self) -> bool:
        """Listed under "You enter this on the portal" (never auto-filled)."""
        return self.sensitive or self.verification == "unknown"


class FormMap(BaseModel):
    map_id: str
    portal: str | None = None
    base: str | None = None
    research: str | None = None
    fields: list[FormField]


def _field(raw: dict[str, object], map_id: str, source_url: str | None) -> FormField:
    data = dict(raw)
    data["from_"] = data.pop("from", None)
    if data.get("verification", "unknown") != "unknown":
        data.setdefault("source_url", source_url)
    return FormField(map_id=map_id, **data)


@lru_cache
def load_form_maps(path: Path = FORM_MAPS_PATH) -> dict[str, FormMap]:
    """All maps by id: the base maps and the per-scheme additions (id = scheme_id)."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    maps: dict[str, FormMap] = {}
    for kind in ("base_maps", "schemes"):
        for map_id, body in raw[kind].items():
            maps[map_id] = FormMap(
                map_id=map_id,
                portal=body.get("portal"),
                base=body.get("base"),
                research=body.get("research"),
                fields=[_field(f, map_id, body.get("source_url")) for f in body["fields"]],
            )
    return maps


BASE_FOR_PORTAL = {"MahaDBT": "mahadbt_base_profile", "NSP": "nsp_otr_base"}


def form_for(scheme: SchemeDSL) -> list[FormField]:
    """The scheme's whole form, in order: base map, researched additions, rule fields.

    When the scheme's own research names a field that the base map also has, the
    scheme's entry wins (it may carry an official source).
    """
    maps = load_form_maps()
    registry = load_registry()
    own = maps.get(scheme.scheme_id)
    portal = scheme.catalogue.portal if scheme.catalogue else None
    base_id = own.base if own and own.base else BASE_FOR_PORTAL.get(portal or "")
    base = maps[base_id].fields if base_id else []
    extra = own.fields if own else []

    by_key = {f.key: f for f in extra}
    form: list[FormField] = [by_key.get(f.key, f) for f in base]
    seen = {f.key for f in form}
    form += [f for f in extra if f.key not in seen]
    seen |= {f.key for f in extra}
    sourced = {f.from_ for f in form}

    # The rule fields of this scheme (what the engine checks) that the maps do not
    # cover yet. Derived fields (age from date of birth) are not on a form.
    for cond in iter_conditions(scheme.criteria):
        spec = registry.get(cond.field)
        if spec is None or spec.derived_from or cond.field in sourced:
            continue
        form.append(FormField(key=cond.field, section="scheme", from_=cond.field, map_id="rules"))
        sourced.add(cond.field)
    return form


def map_ids_for(scheme: SchemeDSL) -> list[str]:
    """Which maps a scheme's form is built from (shown on the sheet)."""
    maps = load_form_maps()
    own = maps.get(scheme.scheme_id)
    portal = scheme.catalogue.portal if scheme.catalogue else None
    base_id = own.base if own and own.base else BASE_FOR_PORTAL.get(portal or "")
    ids = [i for i in (base_id, own.map_id if own else None) if i]
    return [*ids, "rules"]

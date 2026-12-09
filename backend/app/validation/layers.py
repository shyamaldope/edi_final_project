"""The 7 validation layers for AI-extracted rules (SPEC §5).

Each layer is a plain function that returns a list of `Flag`s. A flag points at a
rule id (or "scheme" for the whole scheme) and is either:
  * error: the rule must not be published as it is,
  * warn:  a reviewer should look closely.
`validate_scheme()` runs all layers, then computes a confidence score per rule and
per scheme. The reviewer still decides (CLAUDE.md rule 3).

  1 schema        the DSL parses (Pydantic, strict)
  2 registry      field exists; operator and value type fit the field
  3 sanity        numbers inside the field's sane range; between low <= high
  4 grounding     quote found in the GR (fuzzy >= 90) and the value appears in the quote
  5 consistency   a second, independent extraction agrees
  6 logic         contradictions, duplicates, empty criteria
  7 boundary      limit-1 / limit / limit+1 probes flip as expected
"""

import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import ValidationError
from rapidfuzz import fuzz

from app.rules.boundary import run_boundary_tests
from app.rules.dsl import TODO, AllGroup, Condition, SchemeDSL, iter_conditions
from app.rules.registry import FieldRegistry, load_registry
from app.validation.keys import RuleKey, keyed_conditions

LAYERS = ("schema", "registry", "sanity", "grounding", "consistency", "logic", "boundary")
GROUNDING_THRESHOLD = 90
NUMERIC_OPS = {"<", "<=", ">", ">=", "between"}
SET_OPS = {"in", "not_in"}

Severity = Literal["error", "warn"]


@dataclass(frozen=True)
class Flag:
    layer: str
    rule_id: str  # "scheme" when it is about the whole scheme
    severity: Severity
    message: str


@dataclass
class ValidationReport:
    flags: list[Flag]
    rule_confidence: dict[str, float]
    scheme_confidence: float
    layers_run: list[str]
    dsl: SchemeDSL | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[Flag]:
        return [f for f in self.flags if f.severity == "error"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def to_json(self) -> dict[str, Any]:
        return {
            "flags": [asdict(f) for f in self.flags],
            "rule_confidence": self.rule_confidence,
            "scheme_confidence": self.scheme_confidence,
            "layers_run": self.layers_run,
            "passed": self.passed,
        }


def as_list(value: Any) -> list[Any]:
    return list(value) if isinstance(value, list) else [value]


# ------------------------------------------------------------------ layer 1: schema

_RULE_ID_IN_MSG = re.compile(r"\b([A-Za-z0-9_]+): '")


def layer_schema(data: dict[str, Any]) -> tuple[SchemeDSL | None, list[Flag]]:
    """Parse the DSL. Pydantic reports one error per union branch it tried, so we keep
    the errors that name a rule (our validators prefix messages with the rule id) and
    fall back to the first error for the whole scheme."""
    try:
        return SchemeDSL.model_validate(data), []
    except ValidationError as exc:
        named: dict[str, Flag] = {}
        for err in exc.errors():
            match = _RULE_ID_IN_MSG.search(str(err.get("msg", "")))
            if match and match.group(1) not in named:
                named[match.group(1)] = Flag("schema", match.group(1), "error", str(err["msg"]))
        if named:
            return None, list(named.values())
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", ()))
        return None, [Flag("schema", "scheme", "error", f"{where}: {first.get('msg')}")]


# ------------------------------------------------------------------ layer 2: registry


def layer_registry(dsl: SchemeDSL, registry: FieldRegistry) -> list[Flag]:
    flags = []
    for cond in iter_conditions(dsl.criteria):
        spec = registry.get(cond.field)
        if spec is None:
            flags.append(Flag("registry", cond.id, "error", f"unknown field '{cond.field}'"))
            continue
        if cond.value == TODO or cond.op == "exists":
            continue
        if cond.op in NUMERIC_OPS and not spec.is_numeric:
            flags.append(
                Flag(
                    "registry",
                    cond.id,
                    "error",
                    f"'{cond.op}' needs a numeric field; {cond.field} is {spec.type}",
                )
            )
            continue
        values = as_list(cond.value)
        if spec.type == "number":  # integers are fine for number fields
            bad = [v for v in values if not spec.accepts(v)]
        else:
            bad = [v for v in values if not spec.accepts(v)]
        if bad:
            flags.append(
                Flag(
                    "registry",
                    cond.id,
                    "error",
                    f"value {bad} is not a valid {spec.type} for {cond.field}",
                )
            )
    return flags


# ------------------------------------------------------------------ layer 3: sanity


def layer_sanity(dsl: SchemeDSL, registry: FieldRegistry) -> list[Flag]:
    flags = []
    for cond in iter_conditions(dsl.criteria):
        spec = registry.get(cond.field)
        if spec is None or not spec.is_numeric or cond.value == TODO:
            continue
        values = as_list(cond.value)
        numbers = [v for v in values if isinstance(v, int | float) and not isinstance(v, bool)]
        for v in numbers:
            if not spec.in_range(v):
                flags.append(
                    Flag(
                        "sanity",
                        cond.id,
                        "error",
                        f"{v} is outside the sane range {spec.min}..{spec.max} "
                        f"for {cond.field}",
                    )
                )
        if cond.op == "between" and len(numbers) == 2 and numbers[0] > numbers[1]:
            flags.append(Flag("sanity", cond.id, "error", f"between {numbers}: low > high"))
    return flags


# ------------------------------------------------------------------ layer 4: grounding

# Words a GR may use for an enum value. Used only to check that a value is really
# written in its quote; these are generic vocabularies, not official scheme values.
VALUE_WORDS: dict[str, dict[str, list[str]]] = {
    "category": {
        "SC": ["sc", "scheduled caste"], "ST": ["st", "scheduled tribe"],
        "OBC": ["obc", "other backward"], "VJNT": ["vjnt", "vimukta", "nomadic"],
        "SBC": ["sbc", "special backward"], "SEBC": ["sebc"],
        "EWS": ["ews", "economically weaker"], "OPEN": ["open", "general"],
    },
    "gender": {"female": ["female", "girl", "women", "woman"], "male": ["male", "boy"],
               "transgender": ["transgender"]},
    "domicile_state": {"MH": ["maharashtra", "महाराष्ट्र"], "OTHER": ["other state", "outside"]},
    "course_level": {
        "ssc": ["ssc", "10th", "secondary school"], "hsc": ["hsc", "12th", "higher secondary"],
        "diploma": ["diploma"], "ug": ["undergraduate", "degree", "bachelor"],
        "pg": ["postgraduate", "master"], "phd": ["ph.d", "phd", "doctoral"],
    },
    "admission_type": {"cap": ["centralised", "centralized", "cap"],
                       "institute_level": ["institute level", "institute-level"],
                       "management": ["management"]},
    "is_hosteller": {"true": ["hostel"], "false": ["hostel"]},
    "has_caste_validity": {"true": ["validity"], "false": ["validity"]},
}  # fmt: skip
ORDINALS = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}


def normalise(text: str) -> str:
    return " ".join(text.split())


def quote_grounded(quote: str, source_text: str) -> float:
    """Best fuzzy match (0-100) of the quote anywhere inside the source text."""
    return float(fuzz.partial_ratio(normalise(quote).lower(), source_text.lower()))


def number_in_text(value: float, text: str) -> bool:
    digits = re.sub(r"(?<=\d),(?=\d)", "", text)  # 2,50,000 -> 250000
    numbers = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", digits)]
    if value in numbers:
        return True
    # Indian notation used in GRs: "Rs. 8.00 lakh", "2.5 lac", "1 crore".
    for amount, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?)\b", digits.lower()):
        scale = 10_000_000 if unit.startswith("crore") else 100_000
        if round(float(amount) * scale) == value:
            return True
    return (
        float(value).is_integer()
        and int(value) in ORDINALS
        and ORDINALS[int(value)] in text.lower()
    )


def value_in_quote(cond: Condition, quote: str) -> tuple[bool, bool]:
    """(found, is_number). Numbers must appear literally; enum words via VALUE_WORDS."""
    values = as_list(cond.value)
    low = quote.lower()
    is_number = all(isinstance(v, int | float) and not isinstance(v, bool) for v in values)
    if is_number:
        return all(number_in_text(float(v), quote) for v in values), True
    words = VALUE_WORDS.get(cond.field, {})
    for v in values:
        key = str(v).lower() if isinstance(v, bool) else str(v)
        options = words.get(key, [str(v).lower()])
        if not any(re.search(rf"(?<![a-z]){re.escape(w)}s?(?![a-z])", low) for w in options):
            return False, False
    return True, False


def layer_grounding(dsl: SchemeDSL, source_text: str | None) -> list[Flag]:
    flags = []
    text = normalise(source_text) if source_text else None
    for cond in iter_conditions(dsl.criteria):
        if cond.source is None or not cond.source.quote.strip():
            flags.append(Flag("grounding", cond.id, "error", "no GR quote for this rule"))
            continue
        if text is not None:
            score = quote_grounded(cond.source.quote, text)
            if score < GROUNDING_THRESHOLD:
                flags.append(
                    Flag(
                        "grounding",
                        cond.id,
                        "error",
                        f"quote not found in the GR (best match {score:.0f}%)",
                    )
                )
                continue
        if cond.value == TODO or cond.op == "exists":
            continue
        found, is_number = value_in_quote(cond, cond.source.quote)
        if not found:
            # A number that is not in the quote may be invented: block it. A category
            # or course word may just be phrased differently: let a person check.
            flags.append(
                Flag(
                    "grounding",
                    cond.id,
                    "error" if is_number else "warn",
                    f"value {cond.value!r} does not appear in its quote",
                )
            )
    return flags


# ------------------------------------------------------------------ layer 5: consistency


def layer_consistency(dsl: SchemeDSL, second: list[RuleKey] | None) -> list[Flag]:
    """Compare with a second, independent extraction of the same GR."""
    if second is None:
        return []
    flags = []
    remaining = list(second)
    for cond, key in keyed_conditions(dsl.criteria):
        if key in remaining:
            remaining.remove(key)
        else:
            flags.append(
                Flag(
                    "consistency",
                    cond.id,
                    "warn",
                    "the second extraction did not produce this rule",
                )
            )
    for key in remaining:
        flags.append(
            Flag(
                "consistency",
                "scheme",
                "warn",
                f"the second extraction found a rule not in this draft: {key[0]} "
                f"{key[1]} {sorted(key[2]) if isinstance(key[2], frozenset) else key[2]}",
            )
        )
    return flags


# ------------------------------------------------------------------ layer 6: logic


def _interval(cond: Condition) -> tuple[float, float] | None:
    v = cond.value
    if cond.op == "between" and isinstance(v, list) and len(v) == 2:
        return float(v[0]), float(v[1])
    if not isinstance(v, int | float) or isinstance(v, bool):
        return None
    inf, eps = float("inf"), 1e-9
    return {
        "<": (-inf, v - eps), "<=": (-inf, v), ">": (v + eps, inf), ">=": (v, inf),
        "==": (v, v),
    }.get(cond.op)  # fmt: skip


def layer_logic(dsl: SchemeDSL) -> list[Flag]:
    flags: list[Flag] = []
    pairs = keyed_conditions(dsl.criteria)
    if not pairs:
        return [Flag("logic", "scheme", "error", "the scheme has no criteria")]
    seen: dict[RuleKey, str] = {}
    for cond, key in pairs:
        if key in seen:
            flags.append(Flag("logic", cond.id, "error", f"duplicate of rule {seen[key]}"))
        else:
            seen[key] = cond.id

    # Contradictions: only between conditions that must ALL hold (top-level `all`,
    # not inside any/not groups).
    top = dsl.criteria.all if isinstance(dsl.criteria, AllGroup) else [dsl.criteria]
    must = [n for n in top if isinstance(n, Condition) and n.value != TODO]
    by_field: dict[str, list[Condition]] = {}
    for cond in must:
        by_field.setdefault(cond.field, []).append(cond)
    for fname, conds in by_field.items():
        if len(conds) < 2:
            continue
        intervals = [(c, _interval(c)) for c in conds]
        numeric = [(c, iv) for c, iv in intervals if iv is not None]
        if len(numeric) >= 2:
            low = max(iv[0] for _, iv in numeric)
            high = min(iv[1] for _, iv in numeric)
            if low > high:
                for c, _ in numeric[1:]:
                    flags.append(
                        Flag(
                            "logic",
                            c.id,
                            "error",
                            f"contradicts other {fname} rules: no value can pass all",
                        )
                    )
        allowed: set[str] | None = None
        for c in conds:
            if c.op in ("==", "in"):
                listed = as_list(c.value)
                vals = {str(v) for v in listed}
                allowed = vals if allowed is None else allowed & vals
                if not allowed:
                    flags.append(
                        Flag(
                            "logic",
                            c.id,
                            "error",
                            f"contradicts other {fname} rules: no value allowed",
                        )
                    )
    for node in top:
        if hasattr(node, "any") and len(node.any) == 1:
            flags.append(Flag("logic", node.id or "scheme", "warn", "'any' group with one rule"))
    return flags


# ------------------------------------------------------------------ layer 7: boundary


def layer_boundary(dsl: SchemeDSL, registry: FieldRegistry, as_of: date | None) -> list[Flag]:
    _, failures = run_boundary_tests(dsl, as_of, registry)
    flags = {}
    for failure in failures:
        probe = failure.probe
        flags[probe.rule_id] = Flag(
            "boundary",
            probe.rule_id,
            "error",
            f"{probe.field}={probe.value}: expected {probe.expected}, "
            f"engine said {failure.got}",
        )
    return list(flags.values())


# ------------------------------------------------------------------ all layers + confidence


def confidence(dsl: SchemeDSL | None, flags: list[Flag]) -> tuple[dict[str, float], float]:
    """1.0 per rule, 0 if it has an error, minus 0.25 per warning (floor 0.1).
    The scheme score is the mean rule score, or 0 if anything has an error."""
    if dsl is None:
        return {}, 0.0
    scores: dict[str, float] = {}
    for cond in iter_conditions(dsl.criteria):
        mine = [f for f in flags if f.rule_id == cond.id]
        if any(f.severity == "error" for f in mine):
            scores[cond.id] = 0.0
        else:
            scores[cond.id] = max(0.1, 1.0 - 0.25 * len(mine))
    scheme_errors = any(f.severity == "error" for f in flags)
    scheme_warns = sum(1 for f in flags if f.rule_id == "scheme")
    mean = sum(scores.values()) / len(scores) if scores else 0.0
    overall = 0.0 if scheme_errors else max(0.0, mean - 0.1 * scheme_warns)
    return scores, round(overall, 3)


def validate_scheme(
    data: dict[str, Any],
    *,
    source_text: str | None = None,
    second_extraction: list[RuleKey] | None = None,
    as_of: date | None = None,
    layers: tuple[str, ...] = LAYERS,
    registry: FieldRegistry | None = None,
) -> ValidationReport:
    reg = registry or load_registry()
    flags: list[Flag] = []
    dsl: SchemeDSL | None = None
    if "schema" in layers:
        dsl, schema_flags = layer_schema(data)
        flags += schema_flags
    else:
        try:
            dsl = SchemeDSL.model_validate(data)
        except ValidationError:
            dsl = None  # without layer 1 nothing else can run on a broken shape
    if dsl is not None:
        if "registry" in layers:
            flags += layer_registry(dsl, reg)
        if "sanity" in layers:
            flags += layer_sanity(dsl, reg)
        if "grounding" in layers:
            flags += layer_grounding(dsl, source_text)
        if "consistency" in layers:
            flags += layer_consistency(dsl, second_extraction)
        if "logic" in layers:
            flags += layer_logic(dsl)
        if "boundary" in layers:
            flags += layer_boundary(dsl, reg, as_of)
    rule_scores, scheme_score = confidence(dsl, flags)
    return ValidationReport(flags, rule_scores, scheme_score, list(layers), dsl)

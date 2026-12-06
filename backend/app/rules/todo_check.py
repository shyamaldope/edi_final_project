"""Find every TODO_VERIFY_FROM_GR in scheme data (SPEC §4: "a startup check lists them").

A scheme containing any TODO can never be published.
"""

from typing import Any

from app.rules.dsl import TODO, SchemeDSL


def find_todos(scheme: SchemeDSL) -> list[str]:
    """JSON paths (e.g. 'criteria.all[1].value') whose value is the TODO marker."""
    found: list[str] = []

    def walk(obj: Any, path: str) -> None:
        if isinstance(obj, dict):
            for key, value in obj.items():
                walk(value, f"{path}.{key}" if path else key)
        elif isinstance(obj, list):
            for i, value in enumerate(obj):
                walk(value, f"{path}[{i}]")
        elif obj == TODO:
            found.append(path)

    walk(scheme.model_dump(mode="json", by_alias=True), "")
    return found

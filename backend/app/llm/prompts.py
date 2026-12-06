"""Versioned prompt files (CLAUDE.md: prompts live in backend/app/llm/prompts/).

File name format:  <name>.v<version>.md     e.g.  smoke_test.v1.md

File body format:

    # system
    ...system prompt text...
    # user
    ...user prompt text with $placeholders...

Placeholders use Python's string.Template syntax ($name or ${name}), so JSON
braces { } in prompts never need escaping.

To change a prompt, add a new file with a higher version instead of editing the
old one. Every LLM call logs the version it used.
"""

import re
from dataclasses import dataclass
from pathlib import Path
from string import Template

PROMPTS_DIR = Path(__file__).parent / "prompts"
_FILE_RE = re.compile(r"^(?P<name>[a-z0-9_]+)\.v(?P<version>\d+)\.md$")
_SECTION_RE = re.compile(r"^# (system|user)\s*$", re.MULTILINE)


class PromptNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    system: str
    user: str

    def render(self, variables: dict[str, str]) -> tuple[str, str]:
        """Fill placeholders. Raises KeyError if a placeholder has no value."""
        return (
            Template(self.system).substitute(variables),
            Template(self.user).substitute(variables),
        )


def available_versions(name: str, directory: Path = PROMPTS_DIR) -> list[int]:
    versions = []
    for path in directory.glob(f"{name}.v*.md"):
        match = _FILE_RE.match(path.name)
        if match and match.group("name") == name:
            versions.append(int(match.group("version")))
    return sorted(versions)


def load_prompt(name: str, version: int | None = None, directory: Path = PROMPTS_DIR) -> Prompt:
    """Load a prompt by name. Without `version`, the highest version is used."""
    versions = available_versions(name, directory)
    if not versions:
        raise PromptNotFoundError(name)
    chosen = version if version is not None else versions[-1]
    if chosen not in versions:
        raise PromptNotFoundError(f"{name} v{chosen}")
    text = (directory / f"{name}.v{chosen}.md").read_text(encoding="utf-8")

    # Split the file into its "# system" and "# user" sections.
    parts = _SECTION_RE.split(text)
    sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    if "system" not in sections or "user" not in sections:
        raise PromptNotFoundError(f"{name} v{chosen}: needs '# system' and '# user' sections")
    return Prompt(name=name, version=chosen, system=sections["system"], user=sections["user"])

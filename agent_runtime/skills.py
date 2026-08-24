"""Skill resolution for the bind-mounted skills folder.

Skills are plain Markdown files (``<name>.md``) in a host folder that is
bind-mounted read-only into runtime containers at ``RUNTIME_SKILLS_DIR``
(default ``/app/skills``).  **The agent reads those files directly from the
mount** — the runtime only resolves *which* skills apply for a job.

A job requests skills by name via ``JobSpec.skills``; an empty request
resolves to every available skill.
"""

from __future__ import annotations

from pathlib import Path

from agent_runtime.config import SKILLS_DIR

# Non-skill files kept in the folder that must not be treated as skills.
_RESERVED_STEMS = frozenset({"README"})


def discover_skill_names(skills_dir: str | Path | None = None) -> list[str]:
    """Return the names of all skill files in ``skills_dir``.

    defaults to the configured ``SKILLS_DIR``.
    """
    base = Path(skills_dir if skills_dir is not None else SKILLS_DIR)
    if not base.is_dir():
        return []
    return sorted(p.stem for p in base.glob("*.md") if p.stem not in _RESERVED_STEMS)


def resolve_skills(
    names: list[str] | None = None,
    skills_dir: str | Path | None = None,
) -> list[str]:
    """Resolve requested skill names to the ones actually present.

    If ``names`` is empty or ``None``, **all** available skills are returned.
    """
    base = Path(skills_dir if skills_dir is not None else SKILLS_DIR)
    if not names:
        return discover_skill_names(base)
    return [name for name in names if (base / f"{name}.md").exists()]

"""Tests for skill resolution, including the empty -> all rule."""

from __future__ import annotations

from agent_runtime.skills import discover_skill_names, resolve_skills


def _write(dir_path, name, content="# skill"):
    (dir_path / f"{name}.md").write_text(content)


def test_discover_ignores_readme_and_non_md(tmp_path):
    _write(tmp_path, "momentum")
    _write(tmp_path, "mean_reversion")
    (tmp_path / "README.md").write_text("# readme")
    (tmp_path / "notes.txt").write_text("nope")
    assert discover_skill_names(tmp_path) == ["mean_reversion", "momentum"]


def test_empty_list_resolves_to_all_skills(tmp_path):
    _write(tmp_path, "momentum")
    _write(tmp_path, "mean_reversion")
    (tmp_path / "README.md").write_text("# readme")
    assert resolve_skills([], skills_dir=tmp_path) == ["mean_reversion", "momentum"]


def test_none_resolves_to_all_skills(tmp_path):
    _write(tmp_path, "momentum")
    assert resolve_skills(None, skills_dir=tmp_path) == ["momentum"]


def test_explicit_selection_returns_only_requested(tmp_path):
    _write(tmp_path, "momentum")
    _write(tmp_path, "mean_reversion")
    assert resolve_skills(["momentum"], skills_dir=tmp_path) == ["momentum"]


def test_unknown_requested_skill_is_dropped(tmp_path):
    _write(tmp_path, "momentum")
    assert resolve_skills(["momentum", "nope"], skills_dir=tmp_path) == ["momentum"]


def test_missing_dir_returns_empty(tmp_path):
    assert resolve_skills([], skills_dir=tmp_path / "nope") == []

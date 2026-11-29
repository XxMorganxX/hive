import pytest

from hive.agents.surface import Surface, SurfaceEntry


def test_every_status_needs_its_reason_except_expose():
    SurfaceEntry("compaction.enabled", "expose", "settings.json")
    SurfaceEntry("retry.maxRetries", "lock", "P12: every retry is a billed call")
    SurfaceEntry("theme", "irrelevant", "UI only in print mode")
    with pytest.raises(ValueError, match="reason"):
        SurfaceEntry("retry.maxRetries", "lock", "")
    with pytest.raises(ValueError, match="status"):
        SurfaceEntry("theme", "maybe", "x")


def test_a_lock_names_the_principle_it_serves():
    with pytest.raises(ValueError, match="principle"):
        SurfaceEntry("retry.maxRetries", "lock", "because")
    for reason in ("P3: model", "P12: spend", "isolation: host config", "run: experiment timeout"):
        SurfaceEntry("x", "lock", reason)


def test_names_must_be_unique():
    with pytest.raises(ValueError, match="twice"):
        Surface((SurfaceEntry("a", "expose", ""), SurfaceEntry("a", "irrelevant", "UI")))


def test_unclassified_lists_native_options_the_table_does_not_mention():
    surface = Surface((SurfaceEntry("a", "expose", ""), SurfaceEntry("b", "lock", "P3: model")))
    assert surface.unclassified(["b", "c", "a", "d"]) == ["c", "d"]
    assert surface.unclassified(["a"]) == []


def test_locks_render_as_markdown_bullets_with_their_reasons():
    surface = Surface((SurfaceEntry("a", "expose", ""), SurfaceEntry("retry", "lock", "P12: billed calls")))
    assert surface.render_locks() == "- `retry`: P12: billed calls\n"

"""The releases page: which of a project's tags are versions, and in what order."""

from functools import cmp_to_key

from semver import compare, parse_version


def release_overview(tags: list[str]) -> dict:
    """The project's version tags in precedence order, and the newest ones.

    Tags that are not valid SemVer 2.0.0 versions (see semver.parse_version) are ignored.
    Precedence follows semver.compare. Tags with the same precedence, which differ only in
    build metadata or the "v" prefix, keep the order they have in `tags`.

    Returns:
        {
            "ordered": the version tags from lowest to highest precedence, exactly as written,
            "latest": the tag with the highest precedence, pre-releases included,
            "latest_stable": the tag with the highest precedence among releases (no pre-release part),
        }
    When several tags share the highest precedence, the first of them in `tags` is named. A
    missing latest or latest_stable is None.
    """
    versions = [(tag, version) for tag in tags if (version := parse_version(tag)) is not None]
    ordered = sorted(versions, key=cmp_to_key(lambda left, right: compare(left[1], right[1])))
    return {
        "ordered": [tag for tag, _ in ordered],
        "latest": _first_highest(versions),
        "latest_stable": _first_highest([(tag, version) for tag, version in versions if not version.prerelease]),
    }


def _first_highest(versions: list[tuple[str, object]]) -> str | None:
    best = None
    for tag, version in versions:
        if best is None or compare(version, best[1]) > 0:
            best = (tag, version)
    return None if best is None else best[0]

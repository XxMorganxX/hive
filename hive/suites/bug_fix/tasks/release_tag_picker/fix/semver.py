"""Semantic Versioning 2.0.0 (https://semver.org): reading versions and comparing their precedence."""

import re
from dataclasses import dataclass

_IDENTIFIERS = r"[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*"
_VERSION = re.compile(
    rf"v?(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-({_IDENTIFIERS}))?(?:\+({_IDENTIFIERS}))?"
)


@dataclass(frozen=True)
class Version:
    major: int
    minor: int
    patch: int
    prerelease: tuple[str, ...]  # the dot-separated pre-release identifiers; empty for a release
    build: tuple[str, ...]  # build metadata identifiers; never affects precedence


def parse_version(tag: str) -> Version | None:
    """The version a tag names, or None if the tag is not a valid SemVer 2.0.0 version.

    A tag is a version such as "1.4.0", "2.0.0-rc.1" or "1.0.0-beta+exp.sha.5114f85", optionally
    prefixed with "v". As the specification requires, numeric identifiers in the pre-release
    part must not have leading zeros.
    """
    match = _VERSION.fullmatch(tag)
    if match is None:
        return None
    major, minor, patch, prerelease, build = match.groups()
    prerelease_ids = tuple(prerelease.split(".")) if prerelease else ()
    if any(part.isdigit() and len(part) > 1 and part.startswith("0") for part in prerelease_ids):
        return None
    return Version(int(major), int(minor), int(patch), prerelease_ids, tuple(build.split(".")) if build else ())


def compare(a: Version, b: Version) -> int:
    """-1, 0 or 1 as `a` has lower, the same or higher precedence than `b` (SemVer 2.0.0 section 11).

    - Major, minor and patch are compared numerically, in that order.
    - When they are equal, a pre-release version has lower precedence than the release itself.
    - Two pre-releases are compared identifier by identifier, from left to right, until one
      differs: identifiers made only of digits are compared numerically; other identifiers are
      compared lexically in ASCII order; a numeric identifier always has lower precedence than a
      non-numeric one. If every compared identifier is equal, the version with more identifiers
      has the higher precedence.
    - Build metadata is ignored.
    """
    core_a, core_b = (a.major, a.minor, a.patch), (b.major, b.minor, b.patch)
    if core_a != core_b:
        return -1 if core_a < core_b else 1
    return _compare_prerelease(a.prerelease, b.prerelease)


def _compare_prerelease(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    if a == b:
        return 0
    if not a:
        return 1  # a release outranks its own pre-releases
    if not b:
        return -1
    key_a, key_b = [_identifier_key(part) for part in a], [_identifier_key(part) for part in b]
    return -1 if key_a < key_b else 1


def _identifier_key(identifier: str) -> tuple[int, int, str]:
    # Numeric identifiers rank below all others and compare as numbers; the rest compare as text.
    # Comparing the raw strings would put "10" before "9", and mixing ints and strs raises TypeError.
    if identifier.isdigit():
        return (0, int(identifier), "")
    return (1, 0, identifier)

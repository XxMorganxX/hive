# How our builds resolve dependency versions

For each build in `workspace.toml`, the resolver collects every constraint that the build's
member packages place on a dependency and picks the **highest** release in the package index
(`index/`) that satisfies all of them at once. Members of other builds do not count.

## Releases the resolver never picks

- **Yanked** releases (`"yanked": true` in the index).
- **Pre-releases**: any version with a pre-release tag such as `a1`, `b1` or `rc1`. Our builds do
  not opt in to pre-releases, so no constraint makes one eligible.

## Comparing versions

Versions compare numerically, part by part: `1.10.0` is newer than `1.9.1`. A version with fewer
parts is padded with zeros, so `1.12` means exactly `1.12.0`, and `1.12.1` is newer than `1.12`.

## Constraint operators

Constraints separated by commas must all hold.

| Operator | Meaning |
|---|---|
| `>=V`, `>V`, `<=V`, `<V` | the usual comparisons with `V` |
| `==V` | exactly `V` |
| `!=V` | anything except `V` |
| `~=V` | compatible release: at least `V`, and the same version with its **last** part dropped as a prefix. `~=1.8` means `>=1.8, <2.0`; `~=1.8.2` means `>=1.8.2, <1.9` |

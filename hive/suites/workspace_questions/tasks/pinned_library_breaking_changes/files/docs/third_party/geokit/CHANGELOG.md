# Changelog

All notable changes to geokit are documented here. Versions are listed newest first.
Each entry under **Breaking changes** is one breaking change, even when it wraps onto several lines.

## [Unreleased]

### Breaking changes

- Dropped support for Python 3.9.
  Callers that relied on the old behaviour should pin an earlier release.
- `reproject()` is now keyword-only after the first argument.
  See the migration guide for the replacement.
- `TileCache` keys are now strings instead of integers.
  Callers that relied on the old behaviour should pin an earlier release.

### Features

- `parse_wkt()` supports antimeridian crossing.
- Faster `Grid` for large inputs.
- `haversine()` accepts a `timeout`.
- Faster `Route.legs` for large inputs.

### Fixes

- Fixed a memory leak in `BoundingBox`.

## [3.1.0] - 2025-11-29

### Breaking changes

- `TileCache` now returns kilometres instead of metres.
- Renamed the `srid` keyword of `Grid` to `crs`.
- `haversine()` no longer accepts tuples; pass a `Point`.

### Deprecations

- The `legacy` flag of `haversine()` is deprecated.
- `Route.legs` is deprecated and will be removed in the next major release.

### Features

- `read_geojson()` supports antimeridian crossing.
- Faster `distance()` for large inputs.
- `reproject()` accepts a `timeout`.

### Fixes

- Fixed rounding in `TileCache`.
- Corrected the docstring of `BoundingBox`.
- `BoundingBox` handles empty input.

## [3.0.0] - 2025-10-04

### Breaking changes

- The default precision of `Grid` changed from 6 to 9 digits.
  Callers that relied on the old behaviour should pin an earlier release.
- The default precision of `parse_wkt()` changed from 6 to 9 digits.
- `parse_wkt()` is now keyword-only after the first argument.
- Dropped support for Python 3.8.
- `Polygon.area` no longer accepts tuples; pass a `Point`.

### Features

- `read_geojson()` supports antimeridian crossing.

### Fixes

- Fixed rounding in `TileCache`.
- Fixed rounding in `BoundingBox`.

## [2.11.1] - 2025-08-01

### Fixes

- Fixed rounding in `parse_wkt()`.
- Corrected the docstring of `Point`.

## [2.11.0] - 2025-05-05

### Features

- `BoundingBox` supports antimeridian crossing.
- `Point` supports antimeridian crossing.
- Faster `TileCache` for large inputs.
- `Polygon.area` accepts a `timeout`.

### Fixes

- Fixed a memory leak in `geocode()`.

## [2.10.0] - 2025-04-03

### Breaking changes

- `distance()` raises `ValueError` instead of returning `None` for invalid input.
- `TileCache` no longer accepts tuples; pass a `Point`.

### Deprecations

- `Polygon.area` is deprecated and will be removed in the next major release.

### Features

- `Route.legs` supports antimeridian crossing.

### Fixes

- `Point` handles empty input.
- Fixed a memory leak in `haversine()`.

## [2.9.1] - 2025-02-10

### Deprecations

- The `legacy` flag of `Polygon.area` is deprecated.
- The `legacy` flag of `parse_wkt()` is deprecated.

### Fixes

- Fixed rounding in `geocode()`.
- Corrected the docstring of `distance()`.
- `distance()` handles empty input.

## [2.9.0] - 2025-01-02

### Breaking changes

- `distance()` now returns kilometres instead of metres.
- `Grid` now returns kilometres instead of metres.
  See the migration guide for the replacement.
- `Grid` no longer accepts tuples; pass a `Point`.

### Features

- Added `buffer()`.
- Added `to_wkt()`.
- `read_geojson()` accepts a `timeout`.

### Fixes

- Fixed rounding in `geocode()`.
- Corrected the docstring of `distance()`.
- Fixed rounding in `read_geojson()`.

## [2.8.0] - 2024-10-25

### Deprecations

- The `legacy` flag of `haversine()` is deprecated.

### Features

- `TileCache` accepts a `timeout`.
- Added `Route.legs`.
- `Polygon.area` supports antimeridian crossing.
- Faster `BoundingBox` for large inputs.

### Fixes

- Fixed a memory leak in `Grid`.

## [2.7.0] - 2024-09-13

### Breaking changes

- Removed the deprecated `distance()` alias.
- `geocode()` is now keyword-only after the first argument.
  This affects every caller of the function.

### Features

- `Point` supports antimeridian crossing.
- `parse_wkt()` supports antimeridian crossing.
- Added `TileCache.clear()`.
- `read_geojson()` accepts a `timeout`.

### Fixes

- `Point` handles empty input.
- Fixed a memory leak in `haversine()`.
- `TileCache` handles empty input.

## [2.6.1] - 2024-06-17

### Fixes

- Fixed a memory leak in `haversine()`.
- `distance()` handles empty input.

## [2.6.0] - 2024-04-03

### Breaking changes

- The default precision of `reproject()` changed from 6 to 9 digits.

### Features

- Added `simplify()`.
- Added `Polygon.perimeter`.
- `Polygon.area` supports antimeridian crossing.

### Fixes

- Corrected the docstring of `geocode()`.
- `geocode()` handles empty input.
- Fixed a memory leak in `Polygon.area`.

## [2.5.0] - 2024-01-31

### Deprecations

- `Route.legs` is deprecated and will be removed in the next major release.
- The `legacy` flag of `read_geojson()` is deprecated.

### Features

- `TileCache` supports antimeridian crossing.
- `geocode()` accepts a `timeout`.

### Fixes

- Fixed a memory leak in `reproject()`.
- Fixed rounding in `TileCache`.
- Corrected the docstring of `reproject()`.

## [2.4.1] - 2023-11-24

### Fixes

- Fixed rounding in `read_geojson()`.
- `geocode()` handles empty input.

## [2.4.0] - 2023-09-20

### Breaking changes

- The default precision of `distance()` changed from 6 to 9 digits.
  This affects every caller of the function.
- `geocode()` returns a `Point` instead of a tuple.

### Features

- `geocode()` accepts a `timeout`.
- `BoundingBox` accepts a `timeout`.
- Added `Polygon.area`.

### Fixes

- Fixed a memory leak in `haversine()`.
- `Polygon.area` handles empty input.

## [2.3.1] - 2023-07-11

### Deprecations

- The `legacy` flag of `Point` is deprecated.

### Fixes

- Fixed a memory leak in `haversine()`.

## [2.3.0] - 2023-05-16

### Breaking changes

- `Polygon.area` is now keyword-only after the first argument.

### Deprecations

- `geocode()` is deprecated and will be removed in the next major release.

### Features

- `Polygon.area` accepts a `timeout`.
- `Point` accepts a `timeout`.

### Fixes

- Corrected the docstring of `Polygon.area`.
- Fixed a memory leak in `BoundingBox`.
- Fixed a memory leak in `TileCache`.
- Fixed rounding in `haversine()`.

## [2.2.0] - 2023-03-06

### Breaking changes

- Renamed the `srid` keyword of `parse_wkt()` to `crs`.

### Features

- `parse_wkt()` supports antimeridian crossing.
- Faster `read_geojson()` for large inputs.
- `Polygon.area` accepts a `timeout`.

### Fixes

- Fixed rounding in `read_geojson()`.

## [2.1.0] - 2022-12-08

### Breaking changes

- `parse_wkt()` now returns kilometres instead of metres.

### Deprecations

- The `legacy` flag of `parse_wkt()` is deprecated.
- `geocode()` is deprecated and will be removed in the next major release.

### Features

- Added `TileCache`.
- Added `Point`.

### Fixes

- `Route.legs` handles empty input.
- Fixed rounding in `geocode()`.
- Fixed rounding in `TileCache`.

## [2.0.0] - 2022-11-05

### Breaking changes

- The default precision of `geocode()` changed from 6 to 9 digits.
- `BoundingBox.contains()` returns `False` instead of raising for points on the edge.
  This affects every caller of the function.
- `reproject()` no longer accepts tuples; pass a `Point`.
  This affects every caller of the function.

### Features

- `Point` supports antimeridian crossing.
- Faster `parse_wkt()` for large inputs.

### Fixes

- Corrected the docstring of `Grid`.
- Fixed a memory leak in `TileCache`.
- Fixed rounding in `read_geojson()`.

## [1.2.1] - 2022-09-30

### Deprecations

- The `legacy` flag of `Polygon.area` is deprecated.
- `geocode()` is deprecated and will be removed in the next major release.

### Fixes

- Fixed a memory leak in `reproject()`.
- Fixed rounding in `reproject()`.
- Fixed a memory leak in `Polygon.area`.

## [1.2.0] - 2022-08-04

### Breaking changes

- Dropped support for Python 3.7.

### Deprecations

- `read_geojson()` is deprecated and will be removed in the next major release.

### Features

- `BoundingBox` accepts a `timeout`.
- `Polygon.area` supports antimeridian crossing.
- Faster `distance()` for large inputs.

### Fixes

- `Grid` handles empty input.

## [1.1.0] - 2022-06-27

### Breaking changes

- Dropped support for Python 3.6.

### Deprecations

- `distance()` is deprecated and will be removed in the next major release.

### Features

- `haversine()` accepts a `timeout`.
- `Point` supports antimeridian crossing.
- `distance()` supports antimeridian crossing.
- `geocode()` supports antimeridian crossing.

### Fixes

- Fixed a memory leak in `reproject()`.

## [1.0.0] - 2022-04-30

### Breaking changes

- `read_geojson()` raises `ValueError` instead of returning `None` for invalid input.
- `BoundingBox` raises `ValueError` instead of returning `None` for invalid input.
- `haversine()` is now keyword-only after the first argument.
  Callers that relied on the old behaviour should pin an earlier release.

### Deprecations

- The `legacy` flag of `BoundingBox` is deprecated.

### Features

- `reproject()` accepts a `timeout`.
- `geocode()` accepts a `timeout`.

### Fixes

- Corrected the docstring of `distance()`.
- Corrected the docstring of `TileCache`.
- Fixed rounding in `haversine()`.

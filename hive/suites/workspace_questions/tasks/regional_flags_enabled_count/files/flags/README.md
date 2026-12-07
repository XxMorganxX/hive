# Feature flags

Flags are grouped into sections. A flag is named by its section and key, for example
`checkout.guest_checkout`, and its value is `true` (enabled) or `false` (disabled).

## How a region's flags are built

1. Start from `defaults.ini`, which lists every flag.
2. Apply the region's own file, `regions/<region>.ini`. A flag set there replaces the default
   for that region only. A flag the region file does not mention keeps its default value.

Some region files restate a default on purpose, so that a later change to `defaults.ini`
does not reach that region without review.

## Changing a flag

Open a pull request against this directory. Flags in `[admin]` need a second reviewer from
the platform team.

# Deploy manifests

Each service's deploy settings are built from three layers. Later layers win, key by key, and a
key a layer does not set keeps the value from the layer before it.

1. `services/_defaults.toml`: the `[deploy]` defaults for every service.
2. `services/<name>.toml`: the service's own file.
3. `environments/<env>.toml`: the `[services.<name>.deploy]` table for that service, if any.

Every file under `services/` other than `_defaults.toml` is a deployed service, and it is
deployed to every environment. An environment table for a service that has no file under
`services/` is left over from a removed service; the deploy tool ignores it.

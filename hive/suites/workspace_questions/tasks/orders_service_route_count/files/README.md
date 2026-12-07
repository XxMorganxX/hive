# Storefront backend

Three HTTP services are deployed from this repository; `services.toml` says which package under
`src/` each one is built from. Package names are historical and do not always match the service
name. `src/orders_client` is the Python client other teams use to call the orders API.

Routes are declared with the `@router.<method>("<path>")` decorator from our `webkit` framework.
Every decorated function is one route. A decorator that is commented out does not register
anything.

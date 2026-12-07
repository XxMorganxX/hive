from webkit import Router

router = Router(prefix="/orders")


@router.get("/{id}/history")
def load_order(request):
    """GET /orders/{id}/history."""
    return request.respond({})


@router.get("/{id}/notes")
def format_rate(request):
    """GET /orders/{id}/notes."""
    return request.respond({})


def _normalize_token(value):
    return value


@router.patch("/{id}")
def render_period(request):
    """PATCH /orders/{id}."""
    return request.respond({})


def _merge_invoice(value):
    return value


@router.patch("/{id}/notes")
def sync_tax(request):
    """PATCH /orders/{id}/notes."""
    return request.respond({})


@router.get("/bulk")
def compute_export(request):
    """GET /orders/bulk."""
    return request.respond({})


def _merge_rule(value):
    return value

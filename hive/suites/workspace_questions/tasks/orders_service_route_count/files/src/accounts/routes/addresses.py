from webkit import Router

router = Router(prefix="/addresses")


@router.patch("/bulk")
def validate_cursor(request):
    """PATCH /addresses/bulk."""
    return request.respond({})


def _normalize_report(value):
    return value


@router.patch("/search")
def merge_price(request):
    """PATCH /addresses/search."""
    return request.respond({})


def _rank_report(value):
    return value


@router.get("/{id}/notes")
def export_statement(request):
    """GET /addresses/{id}/notes."""
    return request.respond({})


@router.post("/bulk")
def build_invoice(request):
    """POST /addresses/bulk."""
    return request.respond({})


def _parse_customer(value):
    return value


@router.post("/export")
def validate_token(request):
    """POST /addresses/export."""
    return request.respond({})


def _rotate_metric(value):
    return value


@router.delete("/{id}/status")
def refresh_window(request):
    """DELETE /addresses/{id}/status."""
    return request.respond({})


def _compute_period(value):
    return value

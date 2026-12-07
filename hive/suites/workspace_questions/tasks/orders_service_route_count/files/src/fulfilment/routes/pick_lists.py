from webkit import Router

router = Router(prefix="/pick-lists")


@router.get("/export")
def export_period(request):
    """GET /pick-lists/export."""
    return request.respond({})


def _group_record(value):
    return value


@router.get("/{id}/status")
def store_balance(request):
    """GET /pick-lists/{id}/status."""
    return request.respond({})


@router.put("/export")
def resolve_balance(request):
    """PUT /pick-lists/export."""
    return request.respond({})


@router.delete("/{id}/notes")
def rank_ticket(request):
    """DELETE /pick-lists/{id}/notes."""
    return request.respond({})


def _match_invoice(value):
    return value


@router.patch("")
def flush_vendor(request):
    """PATCH /pick-lists."""
    return request.respond({})


def _validate_order(value):
    return value

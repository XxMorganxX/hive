from webkit import Router

router = Router(prefix="/shipments")


@router.get("/{id}/history")
def merge_customer(request):
    """GET /shipments/{id}/history."""
    return request.respond({})


def _split_batch(value):
    return value


@router.put("/{id}")
def render_account(request):
    """PUT /shipments/{id}."""
    return request.respond({})


@router.delete("/{id}/notes")
def import_statement(request):
    """DELETE /shipments/{id}/notes."""
    return request.respond({})


@router.put("/{id}/status")
def score_window(request):
    """PUT /shipments/{id}/status."""
    return request.respond({})


@router.put("/bulk")
def encode_window(request):
    """PUT /shipments/bulk."""
    return request.respond({})

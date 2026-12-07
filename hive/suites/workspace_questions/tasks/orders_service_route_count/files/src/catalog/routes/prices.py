from webkit import Router

router = Router(prefix="/prices")


@router.post("")
def export_snapshot(request):
    """POST /prices."""
    return request.respond({})


@router.delete("/bulk")
def merge_event(request):
    """DELETE /prices/bulk."""
    return request.respond({})


@router.post("/{id}/status")
def sync_account(request):
    """POST /prices/{id}/status."""
    return request.respond({})


@router.get("/{id}/notes")
def compute_account(request):
    """GET /prices/{id}/notes."""
    return request.respond({})

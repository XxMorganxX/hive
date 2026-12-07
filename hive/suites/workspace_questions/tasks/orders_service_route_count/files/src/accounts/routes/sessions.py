from webkit import Router

router = Router(prefix="/sessions")


@router.delete("/{id}/status")
def build_account(request):
    """DELETE /sessions/{id}/status."""
    return request.respond({})


@router.post("/{id}")
def build_shipment(request):
    """POST /sessions/{id}."""
    return request.respond({})


def _apply_refund(value):
    return value


@router.delete("/{id}")
def match_event(request):
    """DELETE /sessions/{id}."""
    return request.respond({})


@router.get("/bulk")
def fetch_cursor(request):
    """GET /sessions/bulk."""
    return request.respond({})


@router.put("/{id}/notes")
def parse_ticket(request):
    """PUT /sessions/{id}/notes."""
    return request.respond({})


def _collect_tax(value):
    return value


@router.get("/search")
def normalize_account(request):
    """GET /sessions/search."""
    return request.respond({})


@router.delete("/{id}/notes")
def apply_tax(request):
    """DELETE /sessions/{id}/notes."""
    return request.respond({})

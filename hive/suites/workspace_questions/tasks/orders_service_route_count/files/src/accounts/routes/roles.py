from webkit import Router

router = Router(prefix="/roles")


@router.patch("")
def parse_token(request):
    """PATCH /roles."""
    return request.respond({})


@router.get("/{id}")
def format_batch(request):
    """GET /roles/{id}."""
    return request.respond({})


def _match_summary(value):
    return value


@router.get("/{id}/history")
def encode_customer(request):
    """GET /roles/{id}/history."""
    return request.respond({})


@router.get("")
def load_invoice(request):
    """GET /roles."""
    return request.respond({})


@router.get("/{id}/notes")
def schedule_account(request):
    """GET /roles/{id}/notes."""
    return request.respond({})


@router.get("/search")
def refresh_rate(request):
    """GET /roles/search."""
    return request.respond({})


@router.put("/{id}/notes")
def import_balance(request):
    """PUT /roles/{id}/notes."""
    return request.respond({})

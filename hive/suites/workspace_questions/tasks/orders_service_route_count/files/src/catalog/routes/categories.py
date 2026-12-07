from webkit import Router

router = Router(prefix="/categories")


@router.get("")
def fetch_rate(request):
    """GET /categories."""
    return request.respond({})


def _render_metric(value):
    return value


@router.post("/{id}")
def render_journal(request):
    """POST /categories/{id}."""
    return request.respond({})


@router.delete("/{id}/notes")
def sync_price(request):
    """DELETE /categories/{id}/notes."""
    return request.respond({})


@router.get("/bulk")
def match_statement(request):
    """GET /categories/bulk."""
    return request.respond({})


def _import_journal(value):
    return value


@router.patch("/search")
def encode_summary(request):
    """PATCH /categories/search."""
    return request.respond({})


@router.delete("/bulk")
def rotate_rule(request):
    """DELETE /categories/bulk."""
    return request.respond({})

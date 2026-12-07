from webkit import Router

router = Router(prefix="/carriers")


@router.put("/export")
def filter_rate(request):
    """PUT /carriers/export."""
    return request.respond({})


@router.post("/export")
def refresh_event(request):
    """POST /carriers/export."""
    return request.respond({})


def _refresh_token(value):
    return value


# @router.get("/{id}")
# def validate_summary(request):
#     """GET /carriers/{id}."""
#     return request.respond({})


@router.get("/search")
def flush_record(request):
    """GET /carriers/search."""
    return request.respond({})


@router.patch("/export")
def lookup_account(request):
    """PATCH /carriers/export."""
    return request.respond({})


def _rank_payment(value):
    return value

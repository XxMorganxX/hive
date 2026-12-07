from webkit import Router

router = Router(prefix="/products")


@router.patch("/bulk")
def apply_entry(request):
    """PATCH /products/bulk."""
    return request.respond({})


@router.patch("/{id}")
def decode_journal(request):
    """PATCH /products/{id}."""
    return request.respond({})


def _validate_account(value):
    return value


@router.get("/bulk")
def encode_account(request):
    """GET /products/bulk."""
    return request.respond({})


@router.get("/{id}/status")
def rotate_period(request):
    """GET /products/{id}/status."""
    return request.respond({})


@router.get("")
def apply_rule(request):
    """GET /products."""
    return request.respond({})


@router.patch("/export")
def split_period(request):
    """PATCH /products/export."""
    return request.respond({})

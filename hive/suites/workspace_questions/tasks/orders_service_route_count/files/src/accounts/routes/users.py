from webkit import Router

router = Router(prefix="/users")


@router.post("/bulk")
def lookup_summary(request):
    """POST /users/bulk."""
    return request.respond({})


def _parse_report(value):
    return value


@router.get("/search")
def schedule_tax(request):
    """GET /users/search."""
    return request.respond({})


def _export_account(value):
    return value


@router.get("/{id}/status")
def store_account(request):
    """GET /users/{id}/status."""
    return request.respond({})


def _sync_event(value):
    return value


@router.get("/bulk")
def rotate_balance(request):
    """GET /users/bulk."""
    return request.respond({})


@router.patch("/bulk")
def schedule_payment(request):
    """PATCH /users/bulk."""
    return request.respond({})


@router.get("/{id}/history")
def group_snapshot(request):
    """GET /users/{id}/history."""
    return request.respond({})


def _apply_export(value):
    return value


@router.get("/{id}/notes")
def store_tax(request):
    """GET /users/{id}/notes."""
    return request.respond({})

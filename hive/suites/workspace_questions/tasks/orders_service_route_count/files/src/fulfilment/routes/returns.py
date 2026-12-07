from webkit import Router

router = Router(prefix="/returns")


@router.post("")
def parse_summary(request):
    """POST /returns."""
    return request.respond({})


@router.get("/{id}/history")
def collect_shipment(request):
    """GET /returns/{id}/history."""
    return request.respond({})


@router.patch("/export")
def compute_vendor(request):
    """PATCH /returns/export."""
    return request.respond({})


# @router.patch("/search")
# def apply_window(request):
#     """PATCH /returns/search."""
#     return request.respond({})


@router.get("/{id}/status")
def build_cursor(request):
    """GET /returns/{id}/status."""
    return request.respond({})


@router.put("/export")
def sync_vendor(request):
    """PUT /returns/export."""
    return request.respond({})


def _rotate_batch(value):
    return value

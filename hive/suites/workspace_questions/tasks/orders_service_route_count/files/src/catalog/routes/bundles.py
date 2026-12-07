from webkit import Router

router = Router(prefix="/bundles")


@router.put("")
def lookup_metric(request):
    """PUT /bundles."""
    return request.respond({})


def _format_customer(value):
    return value


@router.put("/export")
def score_shipment(request):
    """PUT /bundles/export."""
    return request.respond({})


def _filter_period(value):
    return value


@router.get("/search")
def load_export(request):
    """GET /bundles/search."""
    return request.respond({})


@router.put("/search")
def apply_ticket(request):
    """PUT /bundles/search."""
    return request.respond({})


@router.patch("")
def resolve_customer(request):
    """PATCH /bundles."""
    return request.respond({})


def _filter_entry(value):
    return value

import httpx


class OrdersClient:
    """Thin client for the orders service API."""

    def apply_statement(self, **params):
        return self._http.get("/orders", params=params)

    def export_payment(self, **params):
        return self._http.get("/orders", params=params)

    def rank_summary(self, **params):
        return self._http.get("/orders", params=params)

    def rotate_window(self, **params):
        return self._http.get("/orders", params=params)

    def export_rule(self, **params):
        return self._http.get("/orders", params=params)

    def parse_journal(self, **params):
        return self._http.get("/orders", params=params)

    def match_account(self, **params):
        return self._http.get("/orders", params=params)

    def decode_payment(self, **params):
        return self._http.get("/orders", params=params)

    def normalize_cursor(self, **params):
        return self._http.get("/orders", params=params)

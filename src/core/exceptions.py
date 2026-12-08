class OzonProfitGuardError(Exception):
    """Base domain error."""


class OzonApiError(OzonProfitGuardError):
    """Ozon Seller API returned an error response."""

    def __init__(self, message: str, *, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


class OzonAuthError(OzonApiError):
    """Ozon rejected credentials (401/403)."""


class ExcelParseError(OzonProfitGuardError):
    """COGS spreadsheet could not be parsed or validated."""


class BillingError(OzonProfitGuardError):
    """Payment / subscription flow failed."""


class SubscriptionExpiredError(OzonProfitGuardError):
    """Trial and paid subscription are both expired."""

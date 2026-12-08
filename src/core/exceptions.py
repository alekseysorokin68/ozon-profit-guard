class OzonProfitGuardError(Exception):
    """Base domain error."""


class OzonApiError(OzonProfitGuardError):
    """Ozon Seller API returned an error response."""


class OzonAuthError(OzonApiError):
    """Ozon rejected credentials (401/403)."""


class ExcelParseError(OzonProfitGuardError):
    """COGS spreadsheet could not be parsed or validated."""


class BillingError(OzonProfitGuardError):
    """Payment / subscription flow failed."""


class SubscriptionExpiredError(OzonProfitGuardError):
    """Trial and paid subscription are both expired."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

# Even locations can contain arbitrary dictionary keys or unexpected field names.
_FIELDS = frozenset("""
    email full_name password name company_id condition target_price is_active
    title message conversation_id symbol exchange days sector q sort_by sort_dir
    page page_size limit offset category news_id watchlist_id item_id alert_id
    min_market_cap min_pe max_pe min_roe min_div_yield
""".split())
_MESSAGES = {
    "missing": "This field is required.",
    "string_too_short": "This value is too short.",
    "string_too_long": "This value is too long.",
    "string_type": "Enter text.",
    "int_parsing": "Enter a whole number.",
    "int_type": "Enter a whole number.",
    "decimal_parsing": "Enter a number.",
    "json_invalid": "Malformed JSON body.",
    "extra_forbidden": "Unexpected field.",
    "greater_than": "Value is too small.",
    "greater_than_equal": "Value is too small.",
    "less_than": "Value is too large.",
    "less_than_equal": "Value is too large.",
}


async def safe_validation_error(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return field feedback without reflecting inputs, validator text or context."""
    detail = []
    for error in exc.errors():
        path = error.get("loc") or ()
        loc = []
        if path and path[0] in ("body", "query", "path", "header", "cookie"):
            loc.append(path[0])
        for part in path[1:]:
            if isinstance(part, str) and part in _FIELDS:
                loc.append(part)
        kind = error.get("type")
        message = _MESSAGES.get(kind, "Invalid value.")
        if loc and loc[-1] == "email":
            message = "Enter a valid email address."
        elif loc == ["body", "password"] and kind == "string_too_short":
            if request.url.path == "/api/auth/register":
                message = "Password must contain at least 8 characters."
            elif request.url.path == "/api/auth/login":
                message = "Enter your password."
        detail.append({"loc": loc, "msg": message})
    return JSONResponse(status_code=422, content={"detail": detail})

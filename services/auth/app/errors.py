"""Persian messages for request validation errors (pydantic 422s), so no English reaches the UI."""
from __future__ import annotations

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

FIELD_FA = {
    "email": "ایمیل", "phone": "شماره موبایل", "identifier": "ایمیل", "password": "رمز عبور",
    "new_password": "رمز جدید", "current_password": "رمز فعلی", "code": "کد تأیید", "full_name": "نام",
    "refresh_token": "نشست", "role": "نقش", "is_active": "وضعیت",
}


def _one(err: dict) -> str:
    loc = [str(x) for x in err.get("loc", []) if x not in ("body", "query", "path")]
    field = loc[-1] if loc else ""
    label = FIELD_FA.get(field, "یکی از فیلدها")
    typ = str(err.get("type", ""))
    ctx = err.get("ctx") or {}
    if field == "email" and ("email" in typ or "value_error" in typ):
        return "ایمیل معتبر نیست"
    if typ == "missing":
        return f"{label} الزامی است"
    if typ == "string_too_short":
        n = ctx.get("min_length")
        if "password" in field:
            return f"{label} باید حداقل {n} کاراکتر باشد" if n else f"{label} خیلی کوتاه است"
        return f"{label} الزامی است" if n in (None, 1) else f"{label} باید حداقل {n} کاراکتر باشد"
    if typ == "string_too_long":
        n = ctx.get("max_length")
        return f"{label} حداکثر {n} کاراکتر می‌تواند باشد" if n else f"{label} خیلی طولانی است"
    if typ in ("json_invalid", "model_attributes_type", "dict_type"):
        return "درخواست نامعتبر است"
    return f"{label} معتبر نیست"


def persian_validation_detail(errors: list[dict]) -> dict:
    msgs = [_one(e) for e in errors] or ["درخواست نامعتبر است"]
    fields = {}
    for e, m in zip(errors, msgs):
        loc = [str(x) for x in e.get("loc", []) if x not in ("body", "query", "path")]
        if loc:
            fields.setdefault(loc[-1], m)
    return {"message": msgs[0], "message_fa": msgs[0], "code": "validation_error", "fields": fields}


def install_error_handlers(app) -> None:
    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": persian_validation_detail(list(exc.errors()))})

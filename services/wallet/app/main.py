from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api_docs import docs_kwargs
from app.db import engine
from app.internal_auth import install as install_internal_guard
from app.finance_api import router as finance_router
from app.order_payments import router as order_payments_router
from app.offers import router as offers_router
from app.operations_api import router as operations_router
from app.branding import BRAND_NAME


app = FastAPI(title=f"{BRAND_NAME} Wallet Service", version="0.1.0", **docs_kwargs())
install_internal_guard(app)
app.include_router(finance_router)
app.include_router(order_payments_router)
app.include_router(offers_router)
app.include_router(operations_router)


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="Wallet database is unavailable") from exc
    return {"status": "ok", "service": "wallet"}

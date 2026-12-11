from fastapi import FastAPI
from sqlalchemy import text
from app.db import engine
from app.security import install_internal_guard
from app.points.api import router as points_router
from app.subscriptions import router as subscriptions_router
from app.admin import router as admin_router
from app.vendor_program import router as vendor_program_router
from app.affiliate import router as affiliate_router
from app.missions import router as missions_router
from app.points.rewards_api import router as rewards_router
from app.referrals import router as referrals_router
from app.branding import BRAND_NAME


app = FastAPI(title=f"{BRAND_NAME} Club", docs_url=None, redoc_url=None, openapi_url=None)
install_internal_guard(app)
app.include_router(points_router)
app.include_router(subscriptions_router)
app.include_router(admin_router)
app.include_router(vendor_program_router)
app.include_router(affiliate_router)
app.include_router(missions_router)
app.include_router(rewards_router)
app.include_router(referrals_router)



@app.get("/health")
def health():
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {"status": "ok", "service": "club"}

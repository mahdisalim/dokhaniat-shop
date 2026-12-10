from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.db import get_db
from app.points import core

router = APIRouter()


@router.get("/status")
def club_status(db: Session = Depends(get_db)):
    settings = core.get_settings(db)
    db.commit()
    if not settings.enabled:
        return {"enabled": False, "message_fa": "باشگاه فعال نیست"}
    return {"enabled": True}

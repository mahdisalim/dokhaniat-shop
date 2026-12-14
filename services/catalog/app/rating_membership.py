from datetime import datetime, timezone
from fastapi import APIRouter,Depends,HTTPException
from pydantic import AwareDatetime,BaseModel,Field
from sqlalchemy import or_,select
from sqlalchemy.orm import Session
from app.db import get_db
from app.models import Vendor,VendorMembership
from app.security import require_admin

router=APIRouter()


class MembershipEvidence(BaseModel):
    user_id:int=Field(gt=0)
    valid_from:AwareDatetime
    valid_until:AwareDatetime|None=None
    evidence:str=Field(min_length=1,max_length=240)


@router.post("/admin/vendors/{vid}/rating-memberships")
def record(vid:int,body:MembershipEvidence,db:Session=Depends(get_db),admin=Depends(require_admin)):
    if body.valid_until and body.valid_until<=body.valid_from: raise HTTPException(422)
    if not db.get(Vendor,vid): raise HTTPException(404)
    item=VendorMembership(vendor_id=vid,recorded_by=int(admin["sub"]),recorded_by_realm="admin",user_realm="seller",**body.model_dump())
    db.add(item);db.commit()
    return {"id":item.id}


def active_members(db,ids,stamp=None):
    query=select(VendorMembership.vendor_id,VendorMembership.user_id).where(
        VendorMembership.user_realm == "seller", VendorMembership.vendor_id.in_(ids),VendorMembership.valid_from<=(stamp or datetime.now(timezone.utc)),
        or_(VendorMembership.valid_until.is_(None), VendorMembership.valid_until>(stamp or datetime.now(timezone.utc))))
    result={}
    for vendor,member in db.execute(query): result.setdefault(vendor,set()).add(member)
    return {k:sorted(v) for k,v in result.items()}

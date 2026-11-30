import os
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel
from sqlalchemy import delete,select
from sqlalchemy.orm import Session
from app.creator_content import enabled
from app.db import get_db
from app.models import Article,Author,Product,ProductVideo,VideoPlacement
from app.blog import clean_blocks

router=APIRouter(dependencies=[Depends(enabled)])


class Projection(BaseModel):
    user_id:int
    revision_id:int
    title:str
    summary:str
    kind:str
    duration_ms:int
    width:int
    height:int
    primary_product_id:int
    tagged:list[int]


def card(v):
    base=os.getenv("MEDIA_PUBLIC_BASE_URL","/media/creator").rstrip("/")
    path=f"{base}/{v.id}/{v.revision_id}"
    return {"id":v.id,"revision_id":v.revision_id,"title":v.title,"summary":v.summary,"kind":v.kind,
            "duration_ms":v.duration_ms,"width":v.width,"height":v.height,"views":v.views,
            "published_at":v.published_at,"cover":path+"/poster","src":path+"/720p"}


def place(db,vid,target,ident,role,source):
    db.add(VideoPlacement(video_id=vid,target_type=target,target_id=ident,role=role,source=source))


def article_placements(db,article):
    db.execute(delete(VideoPlacement).where(VideoPlacement.target_type=="article",VideoPlacement.target_id==article.id))
    ids={b["video_id"] for b in clean_blocks(article.blocks_json) if b["type"]=="video"}
    for vid in db.scalars(select(ProductVideo.id).where(ProductVideo.id.in_(ids))):
        place(db,vid,"article",article.id,"embedded","article_block")


def targets(db,vid):
    result=[]
    for p in db.scalars(select(VideoPlacement).where(VideoPlacement.video_id==vid)):
        item={"target_type":p.target_type,"target_id":p.target_id,"role":p.role,"source":p.source}
        if p.target_type=="product":
            row=db.get(Product,p.target_id)
            if not row or row.deleted_at or not row.is_active:
                item.update(deleted=True,title="حذف شد",href=None)
            else: item.update(title=row.name_fa,href=f"/product/{row.id}")
        elif p.target_type=="article":
            row=db.get(Article,p.target_id)
            if not row or row.status!="published": continue
            item.update(title=row.title_fa,href="/guides/"+row.slug)
        else:
            row=db.get(Author,p.target_id);item.update(title=row.display_name_fa,href="/creators/"+row.slug)
        result.append(item)
    return result


@router.put("/internal/videos/{vid}")
def sync(vid:int,body:Projection,db:Session=Depends(get_db)):
    author=db.scalar(select(Author).where(Author.kind=="creator",Author.user_id==body.user_id,Author.is_active.is_(True)).with_for_update())
    if not author: raise HTTPException(409)
    row=db.get(ProductVideo,vid,with_for_update=True)
    if row and row.author_id!=author.id: raise HTTPException(409)
    if not row: row=ProductVideo(id=vid,author_id=author.id);db.add(row)
    for key,value in body.model_dump(exclude={"user_id","primary_product_id","tagged"}).items(): setattr(row,key,value)
    row.active=True;db.flush()
    db.execute(delete(VideoPlacement).where(VideoPlacement.video_id==vid,VideoPlacement.target_type!="article"))
    for pid in {body.primary_product_id,*body.tagged}:
        prod=db.get(Product,pid)
        if not prod or prod.deleted_at or not prod.is_active: raise HTTPException(422,"کالا در دسترس نیست")
        place(db,vid,"product",pid,"primary" if pid==body.primary_product_id else "tagged","creator")
    place(db,vid,"creator_profile",author.id,"profile","auto_profile")
    db.commit()
    return card(row)


@router.delete("/internal/videos/{vid}")
def hide(vid:int,db:Session=Depends(get_db)):
    v=db.get(ProductVideo,vid,with_for_update=True)
    if v: v.active=False;db.commit()
    return {"ok":True}


@router.get("/internal/videos/{vid}/placements")
def placements(vid:int,db:Session=Depends(get_db)): return targets(db,vid)


def public_query():
    return select(ProductVideo).join(Author).where(ProductVideo.active.is_(True),Author.is_active.is_(True))


def for_target(db,kind,target):
    q=public_query().join(VideoPlacement).where(VideoPlacement.target_type==kind,VideoPlacement.target_id==target)
    return [card(v) for v in db.scalars(q.order_by(ProductVideo.id.desc()))]


@router.get("/products/{pid}/videos")
def for_product(pid:int,db:Session=Depends(get_db)):
    p=db.get(Product,pid)
    if not p or p.deleted_at or not p.is_active: raise HTTPException(404)
    return for_target(db,"product",pid)


@router.get("/videos/{vid}")
def public(vid:int,db:Session=Depends(get_db)):
    v=db.scalar(public_query().where(ProductVideo.id==vid))
    if not v: raise HTTPException(404)
    return {**card(v),"placements":[p for p in targets(db,vid) if not p.get("deleted")]}

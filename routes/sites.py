"""CRUD routes for managing news sites."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from models.scraper import NewsSite
from schemas.scraper import NewsSiteCreate, NewsSiteResponse, NewsSiteUpdate
from utils.database import get_db

router = APIRouter(prefix="/sites", tags=["sites"])


@router.post("", response_model=NewsSiteResponse, status_code=status.HTTP_201_CREATED)
def create_site(payload: NewsSiteCreate, db: Session = Depends(get_db)):
    existing = db.query(NewsSite).filter(NewsSite.url == payload.url).first()
    if existing:
        raise HTTPException(status_code=400, detail="A site with this URL already exists.")
    site = NewsSite(**payload.model_dump())
    db.add(site)
    db.commit()
    db.refresh(site)
    return site


@router.get("", response_model=list[NewsSiteResponse])
def list_sites(db: Session = Depends(get_db)):
    return db.query(NewsSite).order_by(NewsSite.created_at.desc()).all()


@router.get("/{site_id}", response_model=NewsSiteResponse)
def get_site(site_id: int, db: Session = Depends(get_db)):
    site = db.query(NewsSite).filter(NewsSite.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found.")
    return site


@router.patch("/{site_id}", response_model=NewsSiteResponse)
def update_site(site_id: int, payload: NewsSiteUpdate, db: Session = Depends(get_db)):
    site = db.query(NewsSite).filter(NewsSite.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found.")
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(site, field, value)
    db.commit()
    db.refresh(site)
    return site


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site(site_id: int, db: Session = Depends(get_db)):
    site = db.query(NewsSite).filter(NewsSite.id == site_id).first()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found.")
    db.delete(site)
    db.commit()

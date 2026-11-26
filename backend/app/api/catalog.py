"""Accounts, opportunities, product catalog and blueprints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.models import RFP, Account, Blueprint, Opportunity, Product, Quote, Site, WorkflowExecution
from app.schemas.api import AccountOut, BlueprintOut, OpportunityOut, ProductOut, QuoteOut, RFPOut, WorkflowOut

router = APIRouter(prefix="/api", tags=["catalog"])


def _opp(o: Opportunity) -> OpportunityOut:
    out = OpportunityOut.model_validate(o)
    out.account_name = o.account.name
    return out


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(db: Session = Depends(get_db)):
    return db.scalars(select(Account).order_by(Account.name)).all()


@router.get("/accounts/{account_id}", response_model=AccountOut)
def get_account(account_id: str, db: Session = Depends(get_db)):
    a = db.get(Account, account_id)
    if not a:
        raise HTTPException(404, "Account not found")
    return a


@router.get("/opportunities", response_model=list[OpportunityOut])
def list_opportunities(db: Session = Depends(get_db)):
    return [_opp(o) for o in db.scalars(select(Opportunity).order_by(Opportunity.close_date)).all()]


@router.get("/opportunities/{opportunity_id}")
def get_opportunity(opportunity_id: str, db: Session = Depends(get_db)) -> dict:
    o = db.get(Opportunity, opportunity_id)
    if not o:
        raise HTTPException(404, "Opportunity not found")
    return {
        "opportunity": _opp(o),
        "account": AccountOut.model_validate(o.account),
        "rfps": [RFPOut.model_validate(r) for r in o.rfps],
        "sites": [{"id": s.id, "name": s.name, "location": s.location, "site_type": s.site_type, "rfp_id": s.rfp_id, "blueprint_id": s.blueprint_id}
                  for s in db.scalars(select(Site).where(Site.opportunity_id == o.id)).all()],
        "workflows": [WorkflowOut.model_validate(w) for w in db.scalars(select(WorkflowExecution).where(WorkflowExecution.opportunity_id == o.id)
                                                                       .order_by(WorkflowExecution.started_at.desc())).all()],
        "quotes": [QuoteOut.model_validate(q) for q in db.scalars(select(Quote).where(Quote.opportunity_id == o.id).order_by(Quote.created_at.desc())).all()],
    }


@router.get("/products", response_model=list[ProductOut])
def list_products(product_type: str | None = None, db: Session = Depends(get_db)):
    stmt = select(Product).order_by(Product.product_type, Product.rated_power_kw, Product.id)
    if product_type:
        stmt = stmt.where(Product.product_type == product_type)
    return db.scalars(stmt).all()


@router.get("/products/{product_id}", response_model=ProductOut)
def get_product(product_id: str, db: Session = Depends(get_db)):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(404, "Product not found")
    return p


@router.get("/blueprints", response_model=list[BlueprintOut])
def list_blueprints(db: Session = Depends(get_db)):
    return db.scalars(select(Blueprint).order_by(Blueprint.id)).all()


@router.get("/blueprints/{blueprint_id}", response_model=BlueprintOut)
def get_blueprint(blueprint_id: str, db: Session = Depends(get_db)):
    b = db.get(Blueprint, blueprint_id)
    if not b:
        raise HTTPException(404, "Blueprint not found")
    return b


@router.get("/rfps", response_model=list[RFPOut], tags=["rfps"])
def list_rfps(db: Session = Depends(get_db)):
    return db.scalars(select(RFP).order_by(RFP.uploaded_at.desc())).all()

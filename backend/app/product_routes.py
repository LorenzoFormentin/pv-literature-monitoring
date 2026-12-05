"""Settings > monitored products."""

from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import Product
from app.settings_common import Name, SuperAdmin, flush_unique, record_change

MAX_NAMES = 100
NAME_TAKEN = "A product with this active ingredient already exists"


def _unique(values: list[str]) -> list[str]:
    """Drop repetitions, ignoring case; the first spelling wins."""
    seen: dict[str, str] = {}
    for value in values:
        seen.setdefault(value.lower(), value)
    return list(seen.values())


Names = Annotated[list[Name], Field(max_length=MAX_NAMES), AfterValidator(_unique)]


class ProductInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    active_ingredient: Name
    brand_names: Names = []
    synonyms: Names = []


class ProductInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    active_ingredient: str
    brand_names: list[str]
    synonyms: list[str]


def _snapshot(product: Product) -> dict:
    return {field: getattr(product, field) for field in ProductInput.model_fields}


def _save(db: Session, product: Product, body: ProductInput) -> None:
    for field, value in body.model_dump().items():
        setattr(product, field, value)
    db.add(product)
    flush_unique(db, NAME_TAKEN)


def _locked(db: Session, product_id: int) -> Product:
    product = db.get(Product, product_id, with_for_update=True)
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


router = APIRouter(prefix="/products", tags=["products"])


@router.get("")
def list_products(session: SuperAdmin) -> list[ProductInfo]:
    with get_session() as db:
        rows = db.scalars(select(Product).order_by(func.lower(Product.active_ingredient)))
        return [ProductInfo.model_validate(row) for row in rows]


@router.post("", status_code=201)
def create_product(body: ProductInput, session: SuperAdmin) -> ProductInfo:
    with get_session() as db:
        product = Product()
        _save(db, product, body)
        record_change(db, session.role, "product.created", product.id, new=_snapshot(product))
        db.commit()
        return ProductInfo.model_validate(product)


@router.put("/{product_id}")
def update_product(product_id: int, body: ProductInput, session: SuperAdmin) -> ProductInfo:
    with get_session() as db:
        product = _locked(db, product_id)
        old = _snapshot(product)
        if body.model_dump() != old:
            _save(db, product, body)
            record_change(db, session.role, "product.updated", product.id, old, _snapshot(product))
            db.commit()
        return ProductInfo.model_validate(product)


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, session: SuperAdmin) -> None:
    with get_session() as db:
        product = _locked(db, product_id)
        record_change(db, session.role, "product.deleted", product.id, old=_snapshot(product))
        db.delete(product)
        db.commit()

"""Official routes: GET /api/categories and GET /api/departments."""

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from app.db import get_session
from app.models import Category, Department
from app.schemas import CategoryOut, DepartmentOut

router = APIRouter(prefix="/api", tags=["reference data"])


@router.get("/categories", response_model=list[CategoryOut], summary="Category master and policy flags")
def list_categories(
    sensitive: bool | None = None,
    auto_resolution_allowed: bool | None = None,
    category: str | None = None,
    session: Session = Depends(get_session),
):
    q = select(Category).order_by(Category.category_id)
    if sensitive is not None:
        q = q.where(Category.sensitive == sensitive)
    if auto_resolution_allowed is not None:
        q = q.where(Category.auto_resolution_allowed == auto_resolution_allowed)
    if category:
        q = q.where(Category.category.ilike(f"%{category}%"))
    return session.exec(q).all()


@router.get("/categories/{category_id}", response_model=CategoryOut)
def get_category(category_id: str, session: Session = Depends(get_session)):
    c = session.get(Category, category_id)
    if not c:
        raise HTTPException(404, f"Category {category_id} not found")
    return c


@router.get("/departments", response_model=list[DepartmentOut], summary="Department directory")
def list_departments(session: Session = Depends(get_session)):
    return session.exec(select(Department).order_by(Department.department_id)).all()


@router.get("/departments/{department_id}", response_model=DepartmentOut)
def get_department(department_id: str, session: Session = Depends(get_session)):
    d = session.get(Department, department_id)
    if not d:
        raise HTTPException(404, f"Department {department_id} not found")
    return d

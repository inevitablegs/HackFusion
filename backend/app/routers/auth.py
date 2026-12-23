"""Officer sign-in.

POST /api/auth/login   {username, password} -> bearer token for the officer console
GET  /api/auth/me      who is signed in
"""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import auth

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class LoginOut(BaseModel):
    token: str
    token_type: str = "bearer"
    expires_at: int
    username: str


@router.post("/login", response_model=LoginOut, summary="Officer sign-in",
             responses={401: {"description": "Wrong name or password"}, 429: {"description": "Too many failures"}})
def login(body: LoginIn, request: Request):
    if not auth.check_login(auth.client_address(request), body.username, body.password):
        raise HTTPException(401, "Wrong name or password.")
    token, exp = auth.issue_token(body.username)
    return LoginOut(token=token, expires_at=exp, username=body.username)


@router.get("/me", summary="The signed-in officer")
def me(officer: str = Depends(auth.require_officer)):
    return {"username": officer, "demo_account": auth.using_demo_accounts()}

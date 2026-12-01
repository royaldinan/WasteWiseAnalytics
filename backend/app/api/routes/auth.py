"""
Auth endpoints — proposal doesn't dedicate a section to auth explicitly,
but section 5.5 ("Security and Scalability") + the User/UserRole model
already defined in models.py imply DLH planners have individual accounts
rather than the dashboard being fully anonymous. OAuth2 password flow
(email + password -> JWT) matches FastAPI's standard interactive-docs
pattern so /docs "Authorize" works without extra client code.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, get_current_user, hash_password, require_role, verify_password
from app.db.models import User, UserRole
from app.db.session import get_db
from app.schemas import Token, UserCreate, UserLogin, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)) -> Token:
    """
    OAuth2PasswordRequestForm expects `username` + `password` fields (OAuth2
    spec naming) — the frontend should send the user's email in the
    `username` field. This is why UserLogin (email + password) exists as a
    separate schema: it documents the *semantic* contract for API
    consumers/docs even though the actual endpoint uses the form-encoded
    OAuth2 shape FastAPI's security utilities expect.
    """
    user = db.execute(select(User).where(User.email == form_data.username)).scalar_one_or_none()
    if user is None or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    token = create_access_token(subject=user.email)
    return Token(access_token=token)


@router.post("/login-json", response_model=Token)
def login_json(credentials: UserLogin, db: Session = Depends(get_db)) -> Token:
    """JSON-body alternative to /login for clients that don't want form-encoding (e.g. the React frontend)."""
    user = db.execute(select(User).where(User.email == credentials.email)).scalar_one_or_none()
    if user is None or not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    token = create_access_token(subject=user.email)
    return Token(access_token=token)


@router.get("/me", response_model=UserOut)
def read_current_user(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post("/users", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    body: UserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_role(UserRole.admin)),
) -> User:
    """Admin-only. Creates a DLH planner/viewer/admin account.

    Takes a UserCreate JSON body (not scalar params) so the password never
    lands in the URL — query params get written to server access logs,
    browser history, and proxy logs in plaintext, which a request body does
    not.
    """
    existing = db.execute(select(User).where(User.email == body.email)).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=body.email,
        hashed_password=hash_password(body.password),
        full_name=body.full_name,
        role=body.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from . import services
from .db import get_db
from .models import PaymentStatus
from .schemas import PaymentCreate, PaymentOut, UserCreate, UserOut


def run_migrations() -> None:
    """Applique les migrations Alembic sur la base configuree."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    backend_dir = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    command.upgrade(cfg, "head")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    run_migrations()
    yield


app = FastAPI(title="WACEPAY", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
    from sqlalchemy import select

    from .models import User

    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@app.post("/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, db: Session = Depends(get_db)) -> UserOut:
    return services.create_user(db, payload.name, payload.balance)


@app.get("/users/{user_id}", response_model=UserOut)
def get_user(user_id: uuid.UUID, db: Session = Depends(get_db)) -> UserOut:
    user = services.get_user(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return user


@app.get("/users/{user_id}/balance", response_model=UserOut)
def get_balance(user_id: uuid.UUID, db: Session = Depends(get_db)) -> UserOut:
    user = services.get_user(db, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return user


@app.get("/users/{user_id}/payments", response_model=list[PaymentOut])
def list_payments(
    user_id: uuid.UUID,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[PaymentOut]:
    if services.get_user(db, user_id) is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return services.list_payments(db, user_id, limit=limit, offset=offset)


@app.post("/payments", response_model=PaymentOut, status_code=201)
def create_payment(payload: PaymentCreate, db: Session = Depends(get_db)) -> PaymentOut:
    try:
        payment = services.execute_payment(
            db, payload.user_id, payload.amount, payload.reference
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except services.ReferenceConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if payment.status == PaymentStatus.REJECTED:
        raise HTTPException(
            status_code=402,
            detail={
                "message": "Le montant demande depasse votre solde disponible.",
                "solde_disponible": (
                    str(payment.user.balance) if payment.user is not None else None
                ),
                "payment": PaymentOut.model_validate(payment).model_dump(mode="json"),
            },
        )
    return payment


@app.get("/payments/{reference}", response_model=PaymentOut)
def get_payment(reference: str, db: Session = Depends(get_db)) -> PaymentOut:
    payment = services.get_payment_by_reference(db, reference)
    if payment is None:
        raise HTTPException(status_code=404, detail="Paiement introuvable")
    return payment


@app.get("/payments", response_model=list[PaymentOut])
def list_all_payments(
    status: PaymentStatus | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[PaymentOut]:
    from sqlalchemy import select

    from .models import Payment

    stmt = select(Payment).order_by(Payment.created_at.desc()).limit(limit)
    if status is not None:
        stmt = stmt.where(Payment.status == status)
    return list(db.scalars(stmt))

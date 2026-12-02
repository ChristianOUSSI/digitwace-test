"""Logique metier des paiements.

Garanties assurees :
- montants stockes en NUMERIC(18,2) et manipules en Decimal ;
- verrouillage de la ligne utilisateur (SELECT ... FOR UPDATE) pour serialiser
  les debits concurrents ;
- reference unique par paiement et verification d'idempotence : une meme
  reference ne peut jamais produire deux debits ;
- tout se deroule dans une seule transaction : en cas d'erreur, aucune ecriture
  partielle ne persiste.
"""

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import Payment, PaymentStatus, User, utcnow


class ReferenceConflictError(Exception):
    """Une reference deja utilisee avec un contenu different.

    L'idempotence suppose qu'une reference identifie une seule demande :
    reutiliser la meme reference avec un autre montant ou un autre
    utilisateur est une erreur du client et doit etre signalee.
    """


def _assert_same_request(payment: Payment, user_id: uuid.UUID, amount: Decimal) -> None:
    if payment.user_id != user_id or payment.amount != amount:
        raise ReferenceConflictError(
            f"La reference {payment.reference} est deja utilisee pour un autre paiement"
        )


def post_payment_hook(payment: Payment) -> None:
    """Point d'extension invoque apres l'enregistrement d'un paiement.

    Permet, par exemple, de brancher une notification externe. Toute exception
    levee ici provoque le rollback complet de la transaction.
    """


def create_user(db: Session, name: str, balance: Decimal = Decimal("0")) -> User:
    user = User(name=name, balance=balance)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_user(db: Session, user_id: uuid.UUID) -> User | None:
    return db.get(User, user_id)


def list_payments(db: Session, user_id: uuid.UUID, limit: int = 100, offset: int = 0) -> list[Payment]:
    stmt = (
        select(Payment)
        .where(Payment.user_id == user_id)
        .order_by(Payment.created_at.desc(), Payment.reference.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(db.scalars(stmt))


def get_payment_by_reference(db: Session, reference: str) -> Payment | None:
    return db.scalar(select(Payment).where(Payment.reference == reference))


def execute_payment(
    db: Session,
    user_id: uuid.UUID,
    amount: Decimal,
    reference: str | None = None,
) -> Payment:
    """Execute un paiement au debit du solde d'un utilisateur.

    Idempotent par reference : si une demande avec la meme reference a deja ete
    traitee, le paiement existant est retourne sans nouveau debit.
    """
    amount = Decimal(amount)
    reference = reference or f"PAY-{uuid.uuid4().hex[:16].upper()}"

    try:
        return _execute_payment(db, user_id, amount, reference)
    except IntegrityError:
        # Course sur la reference unique : une requete concurrente identique a
        # deja ete enregistree. On recharge et on la retourne.
        db.rollback()
        existing = get_payment_by_reference(db, reference)
        if existing is not None:
            _assert_same_request(existing, user_id, amount)
            return existing
        raise
    except Exception:
        # Toute erreur metier ou technique invalide la transaction complete.
        db.rollback()
        raise


def _execute_payment(
    db: Session, user_id: uuid.UUID, amount: Decimal, reference: str
) -> Payment:
    # Idempotence : verifier d'abord si la reference existe deja.
    existing = get_payment_by_reference(db, reference)
    if existing is not None:
        _assert_same_request(existing, user_id, amount)
        return existing

    # Verrou pessimiste sur l'utilisateur : serialise les debits concurrents.
    user = db.scalar(select(User).where(User.id == user_id).with_for_update())
    if user is None:
        raise LookupError(f"Utilisateur introuvable : {user_id}")

    payment = Payment(
        reference=reference,
        user_id=user_id,
        amount=amount,
        status=PaymentStatus.PENDING,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(payment)
    db.flush()

    if amount > user.balance:
        payment.status = PaymentStatus.REJECTED
        payment.updated_at = utcnow()
        db.commit()
        db.refresh(payment)
        return payment

    user.balance = user.balance - amount
    payment.status = PaymentStatus.PENDING
    db.flush()

    # Simule une etape de traitement externe ; une erreur ici fait echouer
    # toute la transaction (rollback) et ne laisse aucune donnee incoherente.
    post_payment_hook(payment)

    payment.status = PaymentStatus.COMPLETED
    payment.updated_at = utcnow()
    db.commit()
    db.refresh(payment)
    return payment

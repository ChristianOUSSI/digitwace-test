"""Tests des scenarios metier demandes.

A : paiement normal
B : solde insuffisant
C : demande repetee (idempotence par reference)
D : demandes simultanees
E : erreur pendant le traitement
"""

from decimal import Decimal
from threading import Thread

import pytest
from sqlalchemy import func, select

from app import services
from app.db import SessionLocal
from app.models import Payment, PaymentStatus, User


def _count_payments() -> int:
    session = SessionLocal()
    try:
        return session.scalar(select(func.count(Payment.id))) or 0
    finally:
        session.close()


def test_scenario_a_paiement_normal(client, db):
    user = services.create_user(db, "Alice", Decimal("100000"))

    response = client.post(
        "/payments",
        json={
            "user_id": str(user.id),
            "amount": "30000",
            "reference": "PAY-A-001",
        },
    )
    assert response.status_code == 201, response.text
    payment = response.json()
    assert payment["status"] == "COMPLETED"
    assert payment["reference"] == "PAY-A-001"
    assert Decimal(payment["amount"]) == Decimal("30000")

    balance = client.get(f"/users/{user.id}/balance").json()
    assert Decimal(balance["balance"]) == Decimal("70000")


def test_scenario_b_solde_insuffisant(client, db):
    user = services.create_user(db, "Bob", Decimal("20000"))

    response = client.post(
        "/payments",
        json={"user_id": str(user.id), "amount": "35000", "reference": "PAY-B-001"},
    )
    assert response.status_code == 402, response.text
    detail = response.json()["detail"]
    assert detail["payment"]["status"] == "REJECTED"

    balance = client.get(f"/users/{user.id}/balance").json()
    assert Decimal(balance["balance"]) == Decimal("20000")


def test_scenario_c_demande_repetee(client, db):
    user = services.create_user(db, "Chloe", Decimal("100000"))
    payload = {"user_id": str(user.id), "amount": "25000", "reference": "PAY-C-001"}

    first = client.post("/payments", json=payload)
    second = client.post("/payments", json=payload)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]

    # Un seul debit, un seul paiement enregistre.
    balance = client.get(f"/users/{user.id}/balance").json()
    assert Decimal(balance["balance"]) == Decimal("75000")

    payments = client.get(f"/users/{user.id}/payments").json()
    assert len(payments) == 1


def test_scenario_d_demandes_simultanees(db):
    user = services.create_user(db, "David", Decimal("100000"))
    results: list[PaymentStatus] = []
    errors: list[Exception] = []

    def worker(amount: str, reference: str) -> None:
        session = SessionLocal()
        try:
            payment = services.execute_payment(
                session, user.id, Decimal(amount), reference
            )
            results.append(payment.status)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            session.close()

    threads = [
        Thread(target=worker, args=("80000", "PAY-D-80")),
        Thread(target=worker, args=("50000", "PAY-D-50")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert sorted(s.value for s in results) == ["COMPLETED", "REJECTED"]

    session = SessionLocal()
    try:
        refreshed = session.get(User, user.id)
        assert refreshed is not None
        # Le solde final est coherent : 100000 - 80000 ou 100000 - 50000.
        assert refreshed.balance in (Decimal("20000"), Decimal("50000"))
        completed = session.scalar(
            select(func.count(Payment.id)).where(Payment.status == PaymentStatus.COMPLETED)
        )
        assert completed == 1
    finally:
        session.close()


def test_scenario_e_erreur_pendant_traitement(db, monkeypatch):
    user = services.create_user(db, "Eve", Decimal("100000"))
    count_before = _count_payments()

    def failing_hook(payment: Payment) -> None:
        raise RuntimeError("panne simulee du service externe")

    monkeypatch.setattr(services, "post_payment_hook", failing_hook)

    with pytest.raises(RuntimeError):
        services.execute_payment(db, user.id, Decimal("30000"), "PAY-E-001")

    # Aucune donnee partielle : ni paiement, ni debit.
    assert _count_payments() == count_before
    session = SessionLocal()
    try:
        refreshed = session.get(User, user.id)
        assert refreshed is not None
        assert refreshed.balance == Decimal("100000")
    finally:
        session.close()


def test_reference_generee_si_absente(client, db):
    user = services.create_user(db, "Fred", Decimal("50000"))
    response = client.post("/payments", json={"user_id": str(user.id), "amount": "1000"})
    assert response.status_code == 201
    assert response.json()["reference"].startswith("PAY-")


def test_reference_reutilisee_avec_un_autre_montant(client, db):
    user = services.create_user(db, "Hugo", Decimal("100000"))
    client.post(
        "/payments",
        json={"user_id": str(user.id), "amount": "10000", "reference": "PAY-G-001"},
    )

    # Meme reference, montant different : conflit, pas de second debit.
    response = client.post(
        "/payments",
        json={"user_id": str(user.id), "amount": "20000", "reference": "PAY-G-001"},
    )
    assert response.status_code == 409

    balance = client.get(f"/users/{user.id}/balance").json()
    assert Decimal(balance["balance"]) == Decimal("90000")


def test_reference_reutilisee_par_un_autre_utilisateur(client, db):
    alice = services.create_user(db, "Alice", Decimal("50000"))
    bob = services.create_user(db, "Bob", Decimal("50000"))
    client.post(
        "/payments",
        json={"user_id": str(alice.id), "amount": "10000", "reference": "PAY-H-001"},
    )

    response = client.post(
        "/payments",
        json={"user_id": str(bob.id), "amount": "10000", "reference": "PAY-H-001"},
    )
    assert response.status_code == 409

    solde_bob = client.get(f"/users/{bob.id}/balance").json()
    assert Decimal(solde_bob["balance"]) == Decimal("50000")


def test_paiement_egal_au_solde(client, db):
    user = services.create_user(db, "Iris", Decimal("50000"))
    response = client.post(
        "/payments",
        json={"user_id": str(user.id), "amount": "50000", "reference": "PAY-I-001"},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "COMPLETED"

    balance = client.get(f"/users/{user.id}/balance").json()
    assert Decimal(balance["balance"]) == Decimal("0")


def test_utilisateur_inexistant(client):
    response = client.post(
        "/payments",
        json={
            "user_id": "00000000-0000-0000-0000-000000000000",
            "amount": "1000",
            "reference": "PAY-J-001",
        },
    )
    assert response.status_code == 404


def test_montant_invalide(client, db):
    user = services.create_user(db, "Jack", Decimal("10000"))
    for montant in ("0", "-5", "0.001"):
        response = client.post(
            "/payments",
            json={"user_id": str(user.id), "amount": montant},
        )
        assert response.status_code == 422, montant


def test_historique_vide(client, db):
    user = services.create_user(db, "Kate", Decimal("1000"))
    response = client.get(f"/users/{user.id}/payments")
    assert response.status_code == 200
    assert response.json() == []


def test_demandes_simultanees_meme_reference(db):
    """Deux threads, meme reference, meme montant : un seul debit."""
    user = services.create_user(db, "Leo", Decimal("100000"))
    results: list[PaymentStatus] = []
    errors: list[Exception] = []

    def worker() -> None:
        session = SessionLocal()
        try:
            payment = services.execute_payment(
                session, user.id, Decimal("30000"), "PAY-K-001"
            )
            results.append(payment.status)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            session.close()

    threads = [Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors
    assert all(s == PaymentStatus.COMPLETED for s in results)

    session = SessionLocal()
    try:
        refreshed = session.get(User, user.id)
        assert refreshed is not None
        assert refreshed.balance == Decimal("70000")
        count = session.scalar(select(func.count(Payment.id))) or 0
        assert count == 1
    finally:
        session.close()


def test_consultation_par_reference(client, db):
    user = services.create_user(db, "Grace", Decimal("80000"))
    client.post(
        "/payments",
        json={"user_id": str(user.id), "amount": "15000", "reference": "PAY-F-001"},
    )
    response = client.get("/payments/PAY-F-001")
    assert response.status_code == 200
    assert response.json()["amount"] == "15000.00"

    assert client.get("/payments/INCONNU").status_code == 404

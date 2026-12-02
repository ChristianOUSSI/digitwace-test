"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";

interface User {
  id: string;
  name: string;
  balance: string;
  created_at: string;
}

interface Payment {
  id: string;
  reference: string;
  user_id: string;
  amount: string;
  status: "PENDING" | "COMPLETED" | "REJECTED" | "FAILED";
  created_at: string;
}

function messageErreur(status: number, body: { detail?: unknown }): string {
  const detail = body?.detail;
  const detailObjet =
    typeof detail === "object" && detail !== null
      ? (detail as { message?: string; solde_disponible?: string })
      : null;

  if (status === 402) {
    const base = detailObjet?.message ?? "Votre solde est insuffisant pour ce paiement.";
    const solde = detailObjet?.solde_disponible;
    return solde ? `${base} Solde disponible : ${solde} FCFA.` : base;
  }

  if (typeof detail === "string" && detail) {
    return detail;
  }

  switch (status) {
    case 404:
      return "L'element demande est introuvable. Verifiez la reference saisie.";
    case 409:
      return "Cette reference a deja ete utilisee pour un autre paiement.";
    case 422:
      return "Certaines informations sont invalides. Verifiez le montant et les champs saisis.";
    default:
      return "Une erreur est survenue. Reessayez dans un instant.";
  }
}

async function api<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...options?.headers },
    });
  } catch {
    throw new Error(
      "Impossible de joindre le serveur. Verifiez votre connexion puis reessayez."
    );
  }
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
  if (!response.ok) {
    throw new Error(messageErreur(response.status, body));
  }
  return body as T;
}

function formatMontant(valeur: string | number): string {
  const nombre = Number(valeur);
  if (Number.isNaN(nombre)) return String(valeur);
  return nombre.toLocaleString("fr-FR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });
}

export default function Home() {
  // Petit ecran d'accueil le temps que l'app se reveille.
  const [splash, setSplash] = useState(true);
  const [users, setUsers] = useState<User[]>([]);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [payments, setPayments] = useState<Payment[]>([]);
  const [lookup, setLookup] = useState<Payment | null>(null);
  const [message, setMessage] = useState<{ type: "error" | "success"; text: string } | null>(null);

  const [newName, setNewName] = useState("");
  const [newBalance, setNewBalance] = useState("100000");
  const [payAmount, setPayAmount] = useState("");
  const [payReference, setPayReference] = useState("");
  const [searchReference, setSearchReference] = useState("");

  const stats = useMemo(() => {
    const completes = payments.filter((p) => p.status === "COMPLETED");
    const total = completes.reduce((somme, p) => somme + Number(p.amount), 0);
    return { nombre: completes.length, total };
  }, [payments]);

  const refreshUsers = useCallback(async () => {
    const list = await api<User[]>("/users");
    setUsers(list);
    if (currentUser) {
      const fresh = list.find((u) => u.id === currentUser.id) ?? currentUser;
      setCurrentUser(fresh);
    }
  }, [currentUser]);

  const loadUserData = useCallback(async (user: User) => {
    setCurrentUser(user);
    const history = await api<Payment[]>(`/users/${user.id}/payments`);
    setPayments(history);
  }, []);

  useEffect(() => {
    const minuteur = setTimeout(() => setSplash(false), 1600);
    return () => clearTimeout(minuteur);
  }, []);

  useEffect(() => {
    api<User[]>("/users").then(setUsers).catch(() => undefined);
    const stored = localStorage.getItem("currentUserId");
    if (!stored) return;
    api<User>(`/users/${stored}`)
      .then((user) => {
        setCurrentUser(user);
        return api<Payment[]>(`/users/${user.id}/payments`);
      })
      .then(setPayments)
      .catch(() => localStorage.removeItem("currentUserId"));
  }, []);

  async function handleCreateUser(event: React.FormEvent) {
    event.preventDefault();
    setMessage(null);
    try {
      const user = await api<User>("/users", {
        method: "POST",
        body: JSON.stringify({ name: newName, balance: newBalance }),
      });
      localStorage.setItem("currentUserId", user.id);
      setNewName("");
      await refreshUsers();
      await loadUserData(user);
      setMessage({ type: "success", text: `Utilisateur ${user.name} cree.` });
    } catch (error) {
      setMessage({ type: "error", text: error instanceof Error ? error.message : "Erreur" });
    }
  }

  async function handlePayment(event: React.FormEvent) {
    event.preventDefault();
    if (!currentUser) return;
    setMessage(null);
    try {
      const payment = await api<Payment>("/payments", {
        method: "POST",
        body: JSON.stringify({
          user_id: currentUser.id,
          amount: payAmount,
          reference: payReference || null,
        }),
      });
      setPayAmount("");
      setPayReference("");
      const fresh = await api<User>(`/users/${currentUser.id}`);
      setCurrentUser(fresh);
      const history = await api<Payment[]>(`/users/${currentUser.id}/payments`);
      setPayments(history);
      api<User[]>("/users").then(setUsers).catch(() => undefined);
      setMessage({
        type: payment.status === "COMPLETED" ? "success" : "error",
        text: `Paiement ${payment.reference} : ${payment.status} (${formatMontant(payment.amount)} FCFA)`,
      });
    } catch (error) {
      setMessage({ type: "error", text: error instanceof Error ? error.message : "Erreur" });
      const fresh = await api<User>(`/users/${currentUser.id}`);
      setCurrentUser(fresh);
    }
  }

  async function handleLookup(event: React.FormEvent) {
    event.preventDefault();
    setMessage(null);
    try {
      const payment = await api<Payment>(`/payments/${encodeURIComponent(searchReference)}`);
      setLookup(payment);
    } catch (error) {
      setLookup(null);
      setMessage({ type: "error", text: error instanceof Error ? error.message : "Erreur" });
    }
  }

  return (
    <>
      {splash && (
        <div className="splash">
          <div className="splash-logo">W</div>
          <div className="splash-nom">WACEPAY</div>
          <div className="splash-slogan">Vos paiements, en toute simplicite</div>
          <div className="splash-barre" />
        </div>
      )}

      <header className="entete">
        <div className="entete-interieur">
          <div className="logo">W</div>
          <div>
            <h1>WACEPAY</h1>
            <p>Effectuez vos paiements en toute confiance, en FCFA</p>
          </div>
        </div>
      </header>

      <main className="container">
        {message && <div className={`message ${message.type}`}>{message.text}</div>}

        <section className="card">
          <h2>Creer un utilisateur</h2>
          <form onSubmit={handleCreateUser} className="row">
            <div className="field">
              <label htmlFor="name">Nom</label>
              <input
                id="name"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Ex : Awa Diallo"
                required
              />
            </div>
            <div className="field">
              <label htmlFor="balance">Solde initial (FCFA)</label>
              <input
                id="balance"
                type="number"
                min="0"
                step="0.01"
                value={newBalance}
                onChange={(e) => setNewBalance(e.target.value)}
                required
              />
            </div>
            <button type="submit">Creer</button>
          </form>
        </section>

        {currentUser && (
          <>
            <section className="card solde">
              <h2>Solde disponible</h2>
              <p className="solde-montant">
                {formatMontant(currentUser.balance)}
                <small>FCFA</small>
              </p>
              <p className="solde-nom">
                {currentUser.name} <span className="mono">({currentUser.id.slice(0, 8)})</span>
              </p>
            </section>

            <div className="stats">
              <div className="stat">
                <div className="stat-valeur">{stats.nombre}</div>
                <div className="stat-label">Paiements reussis</div>
              </div>
              <div className="stat">
                <div className="stat-valeur">{formatMontant(stats.total)}</div>
                <div className="stat-label">Total paye (FCFA)</div>
              </div>
              <div className="stat">
                <div className="stat-valeur">{payments.length}</div>
                <div className="stat-label">Operations</div>
              </div>
            </div>

            <section className="card">
              <h2>Effectuer un paiement</h2>
              <form onSubmit={handlePayment} className="row">
                <div className="field">
                  <label htmlFor="amount">Montant (FCFA)</label>
                  <input
                    id="amount"
                    type="number"
                    min="0.01"
                    step="0.01"
                    value={payAmount}
                    onChange={(e) => setPayAmount(e.target.value)}
                    placeholder="Ex : 30000"
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="reference">
                    Reference <span style={{ textTransform: "none", fontWeight: 400 }}>(optionnel)</span>
                  </label>
                  <input
                    id="reference"
                    value={payReference}
                    onChange={(e) => setPayReference(e.target.value)}
                    placeholder="Ex : CMD-2026-001"
                  />
                </div>
                <button type="submit" className="accent">
                  Payer
                </button>
              </form>
            </section>

            <section className="card">
              <h2>Historique des paiements</h2>
              {payments.length === 0 ? (
                <p className="vide">Aucun paiement pour le moment.</p>
              ) : (
                <div className="tableau-conteneur">
                  <table>
                    <thead>
                      <tr>
                        <th>Reference</th>
                        <th>Montant</th>
                        <th>Statut</th>
                        <th>Date</th>
                      </tr>
                    </thead>
                    <tbody>
                      {payments.map((payment) => (
                        <tr key={payment.id}>
                          <td className="mono">{payment.reference}</td>
                          <td>{formatMontant(payment.amount)} FCFA</td>
                          <td>
                            <span className={`badge ${payment.status}`}>{payment.status}</span>
                          </td>
                          <td>{new Date(payment.created_at).toLocaleString("fr-FR")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </>
        )}

        <section className="card">
          <h2>Consulter un paiement</h2>
          <form onSubmit={handleLookup} className="row">
            <div className="field">
              <label htmlFor="search">Reference du paiement</label>
              <input
                id="search"
                value={searchReference}
                onChange={(e) => setSearchReference(e.target.value)}
                placeholder="Ex : DEMO-001"
                required
              />
            </div>
            <button type="submit" className="secondary">
              Rechercher
            </button>
          </form>
          {lookup && (
            <dl className="detail-liste" style={{ marginTop: 18 }}>
              <dt>Reference</dt>
              <dd className="mono">{lookup.reference}</dd>
              <dt>Montant</dt>
              <dd>{formatMontant(lookup.amount)} FCFA</dd>
              <dt>Statut</dt>
              <dd>
                <span className={`badge ${lookup.status}`}>{lookup.status}</span>
              </dd>
              <dt>Date</dt>
              <dd>{new Date(lookup.created_at).toLocaleString("fr-FR")}</dd>
            </dl>
          )}
        </section>

        <section className="card">
          <h2>Utilisateurs</h2>
          {users.length === 0 ? (
            <p className="vide">Aucun utilisateur.</p>
          ) : (
            <div className="tableau-conteneur">
              <table>
                <thead>
                  <tr>
                    <th>Nom</th>
                    <th>Solde</th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((user) => (
                    <tr key={user.id}>
                      <td>{user.name}</td>
                      <td>{formatMontant(user.balance)} FCFA</td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          className="secondary"
                          onClick={async () => {
                            localStorage.setItem("currentUserId", user.id);
                            await loadUserData(user);
                          }}
                        >
                          Selectionner
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </main>
    </>
  );
}

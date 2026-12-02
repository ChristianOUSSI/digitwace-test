# WACEPAY - Service de paiement

WACEPAY est une application web permettant a des utilisateurs disposant
d'un compte et d'un solde d'initier des paiements, de consulter le detail
d'un paiement par sa reference, de suivre l'historique des paiements et
de consulter le solde disponible. Les montants sont geres en FCFA.

## Architecture

```
paiement-system/
├── backend/             API REST Python (FastAPI + SQLAlchemy)
│   ├── app/             code source (routes, modeles, services)
│   ├── migrations/      migrations Alembic
│   ├── tests/           tests automatises (pytest)
│   ├── alembic.ini      configuration Alembic
│   └── requirements.txt dependances Python
├── frontend/            interface web Next.js (React + TypeScript)
│   └── app/             pages et styles (ecran WACEPAY, splash)
├── docs/                documentation technique
├── lancer.bat           demarrage Windows (API + interface)
├── lancer.sh            demarrage Linux / macOS
├── docker-compose.yml   demarrage optionnel de PostgreSQL
└── .env.example         exemples de configuration
```

- **Backend** : API REST exposee par FastAPI sur le port **8001**,
  persistance PostgreSQL via SQLAlchemy. Les montants sont stockes en
  `NUMERIC(18,2)` et manipules en `Decimal` cote Python.
- **Frontend** : application Next.js (App Router) sur le port **3000**,
  consommant l'API REST. Ecran d'accueil WACEPAY, interface en francais,
  messages d'erreur explicites et courtois (jamais de code HTTP affiche).
- **Base de donnees** : PostgreSQL 15 ou superieur, schema gere par
  **Alembic** (applique automatiquement au demarrage de l'API).

## Prerequis

- Python 3.10 ou superieur
- Node.js 18 ou superieur
- PostgreSQL 15 ou superieur (ou Docker)

## Installation

### Base de donnees

Avec Docker :

```bash
docker compose up -d
```

Sans Docker, creer les bases manuellement :

```bash
createdb paiement        # base de l'application
createdb paiement_test   # base des tests
```

### Lancement rapide

```bash
lancer.bat    # Windows
./lancer.sh   # Linux / macOS
```

### Backend (installation manuelle)

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# Linux / macOS
source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env   # adapter DATABASE_URL si necessaire
```

Lancer l'API :

```bash
uvicorn app.main:app --reload --port 8001
```

- Documentation interactive : `http://localhost:8001/docs`
- Healthcheck : `http://localhost:8001/health`

Le schema est cree et mis a jour par les migrations Alembic, appliquees
automatiquement au demarrage. Commandes utiles :

```bash
cd backend
alembic upgrade head                             # appliquer les migrations
alembic revision --autogenerate -m "description" # generer une migration
alembic downgrade -1                             # revenir en arriere
```

### Frontend

```bash
cd frontend
npm install
copy .env.local.example .env.local   # adapter NEXT_PUBLIC_API_URL si necessaire
npm run dev
```

L'application est accessible sur `http://localhost:3000`.

## Tests

La suite `backend/tests/` verifie les scenarii demandes et les cas
limites, contre une vraie base PostgreSQL (`paiement_test`) :

- paiement normal (100 000 FCFA, paiement de 30 000 FCFA)
- solde insuffisant (20 000 FCFA, paiement de 35 000 FCFA)
- demande repetee (idempotence par reference)
- demandes simultanees (80 000 + 50 000 sur 100 000 FCFA)
- erreur pendant le traitement (rollback complet)
- conflit de reference (meme reference, autre montant ou utilisateur)
- paiement egal au solde, utilisateur inconnu, montants invalides
- historique vide, consultation par reference

```bash
cd backend
.venv\Scripts\python -m pytest tests/ -v   # Windows
# ou, venv active : pytest tests/ -v
```

Si l'environnement ne permet pas d'installer les dependances, un
interpreteur Python disposant deja de FastAPI, SQLAlchemy, Alembic et
psycopg2 peut executer la suite directement :

```bash
cd backend
<python> -m pytest tests/ -v
```

La chaine de connexion de test se configure via `DATABASE_URL_TEST`
(par defaut : `paiement_test` sur `localhost`).

## Documentation

Voir [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) pour le fonctionnement
general, les regles de gestion, les endpoints et les choix techniques.

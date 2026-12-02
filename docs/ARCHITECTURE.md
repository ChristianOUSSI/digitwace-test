# WACEPAY - Documentation technique

## Fonctionnement general

WACEPAY est decoupe en trois niveaux :

- une **interface web** (frontend Next.js) qui presente les ecrans et
  collecte les saisies ;
- une **API REST** (backend FastAPI) qui contient toute la logique
  metier et la persistance ;
- une **base PostgreSQL** qui garantit les contraintes et la coherence
  sous concurrence.

Le frontend ne contient aucune logique financiere : chaque operation est
validee et executee cote serveur. Les messages d'erreur affiches a
l'utilisateur sont explicites et courtois, sans jamais exposer de code
HTTP ni de detail technique.

## Structure du projet

```
backend/
├── app/
│   ├── main.py        routes FastAPI, CORS, lifespan (migrations)
│   ├── models.py      tables users et payments (SQLAlchemy)
│   ├── schemas.py     validation des requetes/reponses (Pydantic)
│   ├── services.py    logique metier (paiements, idempotence, verrous)
│   ├── db.py          engine et session SQLAlchemy
│   └── config.py      configuration (DATABASE_URL)
├── migrations/        migrations Alembic (versions/0001)
├── tests/             tests d'integration pytest
└── alembic.ini        configuration Alembic

frontend/
└── app/
    ├── page.tsx       ecran unique WACEPAY (client)
    ├── layout.tsx     métadonnées et structure HTML
    ├── globals.css    charte graphique bleu/orange
    └── icon.svg       favicon WACEPAY
```

## Modele de donnees

### Table `users`

| Colonne      | Type          | Description                     |
| ------------ | ------------- | ------------------------------- |
| id           | UUID          | Cle primaire                    |
| name         | VARCHAR(120)  | Nom de l'utilisateur            |
| balance      | NUMERIC(18,2) | Solde disponible                |
| created_at   | TIMESTAMPTZ   | Date de creation                |

### Table `payments`

| Colonne      | Type          | Description                                        |
| ------------ | ------------- | -------------------------------------------------- |
| id           | UUID          | Cle primaire                                       |
| reference    | VARCHAR(64)   | Reference **unique** du paiement (index unique)    |
| user_id      | UUID (FK)     | Utilisateur a l'origine du paiement                |
| amount       | NUMERIC(18,2) | Montant du paiement                                |
| status       | ENUM          | `PENDING`, `COMPLETED`, `REJECTED`, `FAILED`       |
| created_at   | TIMESTAMPTZ   | Date de creation                                   |
| updated_at   | TIMESTAMPTZ   | Date de derniere mise a jour                       |

Les montants utilisent `NUMERIC(18,2)` en base et `Decimal` en Python :
aucune valeur flottante n'est utilisee, ce qui evite les erreurs
d'arrondi propres aux operations financieres.

## Regles de gestion et leur implementation

### Paiement impossible superieur au solde

La verification `amount > user.balance` est effectuee dans
`services.execute_payment` apres verrouillage de la ligne utilisateur.
Le paiement est alors enregistre avec le statut `REJECTED` et l'API
repond en `402 Payment Required`. Le solde n'est jamais modifie et ne
peut pas devenir negatif.

### Reference unique

La colonne `payments.reference` porte une contrainte `UNIQUE`. Si le
client ne fournit pas de reference, le serveur en genere une
(`PAY-<uuid>`).

### Idempotence (demande repetee)

La reference joue le role de cle d'idempotence :

1. `execute_payment` recherche d'abord un paiement existant avec cette
   reference ; s'il existe, il est retourne tel quel, sans nouveau
   debit.
2. En cas de requetes strictement simultanees portant la meme
   reference, la contrainte `UNIQUE` provoque une `IntegrityError` sur
   la seconde transaction ; celle-ci est annulee puis le paiement
   existant est recharge et retourne.

Une meme demande de paiement ne peut donc jamais entrainer plusieurs
debits. L'idempotence verifie aussi la coherence de la requete :
reutiliser une reference deja enregistree avec un montant ou un
utilisateur different est rejete en `409 Conflict`, car une reference
identifie une seule et meme demande.

### Demandes simultanees

Chaque paiement s'execute dans une transaction qui commence par un
`SELECT ... FOR UPDATE` sur la ligne de l'utilisateur
(`with_for_update()`). Les debits concurrents sur un meme utilisateur
sont ainsi serialises par le moteur PostgreSQL : le second debit voit
forcément le solde deja mis a jour par le premier. Deux paiements de
80 000 et 50 000 FCFA sur un solde de 100 000 FCFA ne peuvent pas tous
les deux aboutir.

### Atomicite en cas d'erreur

Tout le traitement (creation du paiement, mise a jour du solde, passage
du statut a `COMPLETED`) se deroule dans une seule transaction. Toute
exception provoque un `rollback` complet : aucune ecriture partielle ne
persiste. Le point d'extension `post_payment_hook` permet de simuler ou
d'integrer une etape externe fallible ; son echec invalide la
transaction entiere.

### Suivi du statut

Chaque paiement traverse `PENDING` puis `COMPLETED` (ou `REJECTED` /
`FAILED` en cas d'echec). Le statut est interrogeable via
`GET /payments/{reference}`.

## Endpoints de l'API

| Methode | Route                        | Description                          |
| ------- | ---------------------------- | ------------------------------------ |
| GET     | `/health`                    | Healthcheck de l'API                 |
| POST    | `/users`                     | Creer un utilisateur avec un solde   |
| GET     | `/users`                     | Lister les utilisateurs              |
| GET     | `/users/{id}`                | Details d'un utilisateur             |
| GET     | `/users/{id}/balance`        | Solde disponible                     |
| GET     | `/users/{id}/payments`       | Historique des paiements             |
| POST    | `/payments`                  | Initier un paiement                  |
| GET     | `/payments/{reference}`      | Consulter un paiement par reference  |
| GET     | `/payments?status=...`       | Lister les paiements (filtres)       |

### Exemple de paiement

```bash
curl -X POST http://localhost:8001/payments \
  -H "Content-Type: application/json" \
  -d '{"user_id": "<uuid>", "amount": "30000", "reference": "CMD-001"}'
```

Reponse `201` :

```json
{
  "id": "...",
  "reference": "CMD-001",
  "user_id": "...",
  "amount": "30000.00",
  "status": "COMPLETED",
  "created_at": "...",
  "updated_at": "..."
}
```

En cas de solde insuffisant, la reponse est `402` : le corps contient
le paiement au statut `REJECTED`, un message explicite
(« Le montant demande depasse votre solde disponible. ») et le champ
`solde_disponible` pour alimenter l'affichage cote client. Une
reference reutilisee avec un contenu different est rejetee en
`409 Conflict`.

## Messages utilisateur

Le frontend traduit chaque reponse en un message clair et courtois,
sans exposer de code HTTP :

- solde insuffisant : « Le montant demande depasse votre solde
  disponible. Solde disponible : X FCFA. »
- serveur injoignable : « Impossible de joindre le serveur. Verifiez
  votre connexion puis reessayez. »
- reference inconnue : « L'element demande est introuvable. Verifiez
  la reference saisie. »
- reference deja utilisee : « Cette reference a deja ete utilisee pour
  un autre paiement. »
- donnees invalides : « Certaines informations sont invalides.
  Verifiez le montant et les champs saisis. »
- erreur inattendue : « Une erreur est survenue. Reessayez dans un
  instant. »

## Choix techniques

- **FastAPI** : framework Python moderne, validation des requetes par
  Pydantic, documentation OpenAPI automatique.
- **SQLAlchemy 2** : ORM mature, support natif de `SELECT FOR UPDATE`
  et des types `NUMERIC`/`UUID`.
- **PostgreSQL** : SGBD relationnel robuste, contraintes d'unicite et
  verrous de lignes garantissant la coherence sous concurrence.
- **Decimal** : type numerique exact pour les montants (jamais de
  `float`).
- **Alembic** : migrations de schema versionnees, appliquees
  automatiquement au demarrage de l'API (`alembic upgrade head`).
- **Next.js** : framework React avec rendu cote serveur, interface
  simple en TypeScript.
- **pytest + TestClient** : tests d'integration executes contre une
  vraie base PostgreSQL, y compris un test de concurrence reelle avec
  threads.

## Points d'extension

- `services.post_payment_hook` : point d'injection pour une notification
  ou un appel vers un prestataire externe apres enregistrement du
  paiement.
- `PaymentStatus.FAILED` : statut prevu pour les erreurs techniques
  detectees apres commit partiel ou par un traitement externe.

# OmniAI Studio

A prototype governed knowledge assistant. **All AI outputs, token counts, indexing and costs are simulations. Use fictional data only.** No external AI provider is contacted.

## Architecture

`Browser (React) → Nginx → Django REST Framework → PostgreSQL`

The local development setup below may use SQLite; PostgreSQL is required for the container deployment. A workspace contains memberships and owns projects, datasets, documents, chunks, prompts, assistants, workflows, runs, reviews, evaluations and audit records. An assistant links a prompt and dataset; a workflow links an assistant and project. A run stores the workflow revision, and a review references a run. Publishing requires the latest review for the current revision to be approved; a later rejection revokes publication. Changing a workflow or its project, assistant, prompt or documents returns it to draft and increments the revision. Re-indexing also increments the revision. The evaluation records its tested revision.

Access is scoped to workspace membership on the server. Admins manage members and publish, builders configure and run workflows, reviewers record decisions and evaluate, and end users can run published workflows and see their own runs. Workspace creation is restricted to Django staff. Roles are workspace-specific; accounts must already exist before they can be added to a workspace.

## Local setup (Windows PowerShell)

Prerequisites: Python 3.12+, Node 20+, npm. For production use PostgreSQL and Linux.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd install
$env:DEBUG = "1"
.\.venv\Scripts\python.exe manage.py migrate
$env:DEMO_PASSWORD = "choose-a-demo-password-at-least-12-characters"
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

In another PowerShell terminal:

```powershell
npm.cmd run dev
```

Open `http://127.0.0.1:5173`. Log in as `demo_admin`, `demo_builder`, `demo_reviewer` or `demo_user`, using the value of `DEMO_PASSWORD` used when creating the accounts. Seeding does not change existing passwords. To create additional accounts locally use `manage.py createsuperuser` or Django's admin; do not use demo accounts in production.

The initial demo workspace includes an indexed dataset, prompt, assistant and draft workflow. To demonstrate the complete flow: create a workspace and project, create a dataset and upload a UTF-8 `.txt` or `.md` file, index it, create a prompt and assistant, create a workflow, run it, sign in as a reviewer to approve the run, then sign in as admin to publish. Create and run an evaluation. Select a record to inspect persisted details; refresh the page to verify persistence.

## Docker / PostgreSQL

Copy `.env.example` to `.env` and replace **both** placeholder secrets with unique random values. Start Docker Desktop or a Linux Docker daemon:

```sh
docker compose up --build -d
docker compose exec -e DEMO_PASSWORD='choose-a-demo-password-at-least-12-characters' api python manage.py seed_demo
```

Open `http://localhost:8080`. PostgreSQL persists in the `postgres_data` volume. The sample Compose setup is bound to localhost and uses `DEBUG=1`; it is not an internet-facing deployment. `docker compose down` stops containers without deleting the database volume.

For Linux production, place the application behind an HTTPS-terminating Nginx reverse proxy with a valid certificate; forward `/api/` to the Django service and serve the frontend build with SPA fallback. Restrict direct access to Django and the database, and forward `X-Forwarded-Proto` only from a trusted proxy. Set `DEBUG=0`, `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (e.g. `https://studio.example.com`) and all PostgreSQL variables. Secure cookies are enabled when `DEBUG=0`. Provision real user accounts separately, run migrations, and do not run the demo seed in production. The supplied Nginx file is HTTP-only for local use and must not be exposed as-is.

### Existing Ubuntu app4 instance (HTTP assessment only)

The OmniAI Studio deployment on the shared EC2 instance uses public Nginx port
`8004`, Gunicorn on `127.0.0.1:9004`, and its own PostgreSQL role/database
`omniai4`. Its app4 systemd and Nginx configuration are independent of the
other hosted applications. Build the frontend locally with `npm run build`;
serve `dist/` from `/var/www/app4` and proxy `/api/`, `/admin/`, `/static/`,
and `/media/` to the app4 backend. Configure `DEBUG=0`, a unique
`DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and the
`POSTGRES_*` variables in a root-owned environment file. `SECURE_COOKIES=0`
is only required when testing over plain HTTP; credentials and session cookies
are then unencrypted in transit. Use HTTPS and omit this override before
handling sensitive data. Do not run `seed_demo` on a public server because it
uses a known demo password; provision a real administrator separately.

## API and testing

OpenAPI schema: `/api/v1/schema/`; interactive documentation: `/api/v1/docs/`. Health check: `/api/v1/health/`. Lists support `?search=...`, `?workspace=ID`, `?page=2` and documented filters. The API uses session cookies and CSRF tokens: GET `/api/v1/csrf/`, then POST credentials to `/api/v1/login/` with `X-CSRFToken`; GET `/api/v1/me/` and POST `/api/v1/logout/`.

Examples (with an authenticated session and CSRF header):

```text
POST /api/v1/workspaces/                    {"name":"My workspace","description":"Demo"}
POST /api/v1/datasets/                     {"workspace":1,"name":"Handbook"}
POST /api/v1/datasets/1/index/             {}
GET  /api/v1/datasets/1/search/?q=support
POST /api/v1/workflows/1/run/              {"question":"When is support available?"}
POST /api/v1/reviews/                      {"workspace":1,"run":1,"decision":"approved","comment":"Reviewed"}
POST /api/v1/workflows/1/publish/          {}
POST /api/v1/evaluations/1/evaluate/       {}
```

Run tests and build:

```powershell
$env:DEBUG = "1"
.\.venv\Scripts\python.exe manage.py test studio
npm.cmd run build
```

## Known limitations

- Search is a basic case-insensitive keyword match, not embeddings or a vector database. Files are limited to UTF-8 text/Markdown and 100 KB. The workflow canvas is a form-based configuration, not a drag-and-drop editor.
- Responses and evaluations are deterministic simulations, not model-generated answers; evaluation is a substring check. Token usage is estimated and cost is always zero.
- Audit entries store only actor, action, resource and ID. Common key/value and bearer-token patterns are redacted from run records, but redaction cannot guarantee removal of every secret. Never upload secrets or real customer data.
- No self-service account registration, password reset, email integration, screenshots, hosted deployment or walkthrough recording is included. Production HTTPS/certificate provisioning is not automated. SQLite is for local development only.

# DevMind

AI Software Reliability and Engineering Platform.

DevMind combines repository intelligence, static analysis, retrieval-augmented
AI assistance and human-approved engineering workflows.

## Capabilities

- Authenticated workspaces and repository management
- GitHub and ZIP repository imports
- Static Python analysis and architecture visualization
- Hybrid lexical and semantic repository retrieval
- Evidence-linked AI conversations
- AI-assisted code reviews and debugging
- Security findings and OSV dependency advisories
- AI patch generation, validation and selective change approval
- Persistent engineering memory and documentation
- Read-only GitHub Explorer
- Operational monitoring and incident history

## Architecture

Browser (HTML, CSS, vanilla JavaScript)
    -> FastAPI REST API
    -> Authentication and workspace authorization
    -> Repository analysis and retrieval services
    -> PostgreSQL
    -> Optional AI providers and local ONNX embeddings

## Technology

Python 3.12, FastAPI, SQLAlchemy, PostgreSQL, Alembic,
HTTPX, ONNX Runtime, NumPy, HTML, CSS and vanilla JavaScript.

## Local development

Configure a private .env file and separate PostgreSQL development
and test databases. Never commit credentials.

Install requirements in a Python 3.12 virtual environment.

Apply migrations:

    python -m alembic upgrade head

Start on Windows:

    powershell -ExecutionPolicy Bypass -File scripts/run.ps1

Open http://127.0.0.1:8000

Development API documentation is available at /docs.

## Testing

    python -m pytest -q
    python -m ruff check backend tests

The previously verified regression baseline is 1266 passing tests.
Run the suite again after modifications.

## AI safety and limitations

Cloud engineering requests require explicit consent.
The shared engineering AI allowance is limited.
Source citations verify source locations, not every generated claim.
Static findings are not proof of runtime exploitability.
Generated patches are not automatically applied or executed.

## Operations

Monitoring is restricted to the configured operator account.
Operational sampling runs every five minutes.
Persistent monitoring history has bounded retention.

Create a database backup on Windows:

    python -m scripts.backup_database

Backups contain private application data. Protect them from disclosure.
Archive inspection is not equivalent to a successful restore.

## Deployment preparation

Docker configuration is supplied for a single application worker.
Provision PostgreSQL separately using the required application database
and role. Configure .env.production with private credentials.

Run migrations before starting the application container.

Use a TLS reverse proxy for public access.
Review authentication cookies, host restrictions, resource limits,
database TLS, backup restoration and provider configuration before launch.

Docker execution and public deployment require separate validation.

## Release limitations

GitHub Explorer is read-only. Automatic repository synchronization
and dedicated AI pull request review are not yet implemented.
Provider token streaming and upstream cancellation remain pending.

# NEXORA CLIPFORGE™

*Imagine. Refine. Create. Sell.*

A private production studio by **Nexus Legacy Holdings LLC** that turns
AI-generated clipart into packaged digital products for Pristify, Etsy,
Gumroad, Payhip and Shopify.

Import sheets → detect and separate illustrations → remove backgrounds →
refine → enhance → quality control → stickers, seamless patterns and digital
papers → promotional previews → validated ZIP packages → listing drafts →
owner approval.

## Stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Lucide icons (`frontend/`)
- **Backend:** FastAPI, SQLAlchemy 2 + Alembic, Pillow, OpenCV, NumPy, RemBG on ONNX Runtime (`backend/`)
- **Database:** SQLite for development, PostgreSQL for production
- **Deploy:** Dockerfile, `docker-compose.yml`, `render.yaml`

## Quick start

```bash
cd backend && pip install -r requirements.txt -r requirements-dev.txt
CLIPFORGE_OWNER_EMAIL=you@example.com CLIPFORGE_OWNER_PASSWORD='a-long-passphrase' \
  uvicorn app.main:app --reload --port 8000

cd frontend && npm ci && npm run dev    # http://localhost:5173
```

Or with Docker: `cp .env.example .env`, fill it in, `docker compose up --build`.

## Documentation

- [BUILD_STATUS.md](BUILD_STATUS.md): what is done, test results, limitations, next steps
- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): local dev, migrations, Docker, Render, CPU/memory, backups
- [docs/AGENT_API.md](docs/AGENT_API.md): API keys, scopes and endpoints for automation agents
- Live API reference: `/api/docs` (Swagger) and `/api/redoc` when the server is running

## Principles

- Statistics come from the database; nothing is fabricated.
- Upscaled files are labeled as interpolated or AI-upscaled, never as native resolution.
- Watermarks go only on promotional previews; packages refuse watermarked files.
- The default license does not claim exclusive copyright in AI-generated artwork.
- Nothing is published to a marketplace. Listings are drafts the owner exports.
- No public registration and no billing during the private MVP.

The previous unrelated "Untangle" static page is kept in `legacy/untangle/`.

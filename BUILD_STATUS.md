# Build status — Nexora ClipForge™

Last updated: 2026-12-14. Branch: `claude/sleepy-meitner-o2roxy`.

## Summary

Phases 1–3 (MVP, production tools, agent API) are implemented and tested.
Phase 4 has groundwork only (multi-tenant data model, usage tracking, admin
overview). No billing and no public registration, as required for the private
MVP. No artwork has been processed yet: the starter project's 5 collections are
empty and waiting for source files.

## Completed

**Platform**
- FastAPI backend with OpenAPI docs at `/api/docs`; SQLAlchemy models and an
  Alembic migration; SQLite (dev) and PostgreSQL (prod, verified on PG 16).
- Owner login (bcrypt, httpOnly SameSite=Strict session cookie, CSRF header
  check), password change, CLI for owner creation/reset.
- Scoped API keys for agents (hashed, revocable, per-key rate limits), 9 role
  presets, audit log, usage events, tenant isolation on every query.
- Persistent jobs (queued/processing/completed/needs review/failed/approved/
  exported) with retry, cancel and recovery of jobs interrupted by a restart.
- Upload validation: format whitelist, real image decode, pixel limit
  (decompression bombs), size and count limits, storage quota. Storage keys are
  generated server-side; path traversal is rejected. Structured JSON logs with
  request IDs, security headers, retention for packages and failed jobs.
- Starter project "The Gilded Christmas: Victorian Clipart Collection" with
  5 collections (Toys, Decorations, Village, Fashion, Tea and Treats), target
  10 each, palette burgundy / antique gold / ivory / emerald.

**Studio (all controls wired to the API)**
- Dashboard with real counts, workflow progress per collection, activity.
- Projects and collections: create/edit/delete, seasons, palettes, license
  text, file prefix, manual workflow stage override.
- Import Studio: drag-and-drop multi-upload, previews, resolution, size,
  transparency, exact (SHA-256) and near (perceptual hash) duplicate detection,
  originals preserved.
- Separation: auto detection (color distance, edges, connected components,
  grid), sensitivity, SVG region editor (select, move, resize, draw, split,
  merge, delete, rename), padding, extraction, batch.
- Background: AI (RemBG u2net / u2netp / isnet), solid color (contiguous or
  global), edge choke, feather, color-spill cleanup, island removal,
  erase/restore brush, before/after slider, checkerboard and color backdrops,
  batch, approve/reject.
- Enhance: 1024/2048/3000/4096/custom presets, fit modes, transparent
  padding, brightness/contrast/saturation, sharpen, denoise, 300 DPI, live
  preview. Native vs interpolated/AI-upscaled is stored and shown everywhere.
- Stickers: white or colored outline, thickness, shadow, single PNGs, Letter
  and A4 sheets as PNG and PDF.
- Patterns: straight, half-drop, brick, scatter, mirrored; spacing, rotation,
  scale, background; live tiled preview with seam check; PNG/JPEG,
  3600/6000 presets.
- Papers: solid, stripes, polka dots, gingham, diamond, damask-style motifs
  in the collection palette, with optional seamless paper/linen/watercolor
  textures; custom size, variations, naming, batch.
- Previews: grid sheets and covers with title, counts, formats, dimensions,
  brand colors, optional watermark (preview files only).
- Packages: ZIP with numbered PNGs (e.g. `gilded-christmas-001-rocking-horse.png`),
  optional stickers/sheets/patterns/papers/previews, README, editable license,
  `manifest.json`; validated after writing (CRC, checksum, dimensions);
  watermarked files are refused; problems reported.
- Listings: Pristify, Etsy, Gumroad, Payhip, Shopify drafts with title,
  description, tags/keywords, price suggestion, category, specs, AI disclosure,
  social captions; marketplace length/tag limits checked; JSON/CSV export.
- Quality control: low resolution, unwanted background, missing transparency,
  cropped edges, excess padding, duplicates, wrong dimensions, corrupted or
  missing files; heuristic checks labeled as such; manual approve/reject.
- Approvals (owner only), Jobs, Agents & API, Settings (password, config,
  tenants, usage, retention).

## Test results

| Check | Result |
|---|---|
| `pytest` (backend) | **70 passed**: 49 imaging (incl. real RemBG u2netp), 21 API |
| `ruff check` / `ruff format --check` | clean |
| `tsc -b`, `eslint --max-warnings=0` | clean |
| `npm run build` | OK (~407 KB JS, ~122 KB gzip) |
| PostgreSQL 16 end-to-end (migrate → upload → separate → remove bg → package) | passed |
| Browser run with Playwright against the built app (login → import → detect/edit regions → extract → bg removal + brush → enhance → stickers + sheet → pattern → papers → preview → QC → package → listing → approval → API key; mobile layout) | passed |

Tests use synthetic images with known ground truth (separation IoU, alpha
coverage, seam continuity, sheet layout, ZIP contents). API tests cover upload
validation, auth, CSRF, rate limits, scopes, key revocation, agents unable to
approve, job retry and restart recovery, missing files, path traversal.

## Known limitations

- **Docker image build not verified here.** Docker Hub rate-limited the
  sandbox and other registries were blocked. The Dockerfile follows the
  tested local setup; build it once locally or on Render before relying on it.
- Solid-color removal in "contiguous" mode keeps enclosed background-colored
  areas (e.g. the inside of a ribbon loop). Turn off "contiguous" or use the
  erase brush, or use AI removal.
- Detection is heuristic. Touching or overlapping illustrations may need
  manual split/merge in the region editor.
- AI upscaling needs an ONNX model you supply (`CLIPFORGE_UPSCALE_PROVIDER=onnx`);
  the provider is implemented but not tested with a real model. Default is
  Lanczos, which is labeled "interpolated" and adds no detail.
- Jobs and rate limits are in-process: run one instance / one worker.
- Listing text is template-based (no paid AI API). Price suggestions are a
  simple heuristic, not market data. Pristify's exact listing format is not
  public to me; the Pristify template uses generic fields and should be
  checked against their uploader.
- No marketplace publishing integration (by design).
- Phase 4 (customer dashboards, subscriptions, admin controls for multiple
  customers) is not built beyond the tenant model, usage events and admin
  overview.

## Technical decisions

- Single deployable service: FastAPI serves the built React app, so cookies
  stay same-origin and no secrets reach the frontend.
- Session cookie instead of tokens in JS; API keys only for automation.
- CPU-first: RemBG on ONNX Runtime; GPU works by swapping in `onnxruntime-gpu`.
- Background is estimated from the image border median in Lab space, which
  handles off-white "paper" backgrounds and uneven spacing; no grid is assumed
  unless chosen.
- Upscale metadata (`native_width/height`, `upscaled`, `upscale_method`) is
  stored per asset so listings and QC never overstate resolution.
- Every derived file is a new asset linked to its parent; originals are never
  overwritten.

## Deployment requirements

- Python 3.12+, Node 22+ for building; PostgreSQL 14+ in production.
- 1 GB RAM minimum with `u2netp`; 2 GB+ for `u2net`/`isnet` (see
  `docs/DEPLOYMENT.md` for measurements). Persistent disk for `/data`.
- Secrets: `CLIPFORGE_SECRET_KEY`, owner email/password, database URL. None
  are committed.

## Next steps

1. Owner: set secrets, choose and approve hosting plans, build the Docker image.
2. Upload the Gilded Christmas source sheets and process the 50 illustrations.
3. Tune detection sensitivity and the RemBG model on real artwork.
4. Optionally add an ONNX super-resolution model and test it.
5. Before scaling out: external job worker and Redis-backed rate limiting.
6. Phase 4 (only when approved): customer accounts, dashboards, subscriptions.

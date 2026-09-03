# Development Plan — ROADMAP Stages 5–9

## Summary

Expand stages 5–9 in `ROADMAP.md` into implementation checklists with explicit
acceptance criteria. Each stage ends with complete functional, integration,
concurrency, lint, type, security, dependency, Docker, and smoke verification. The
matching AI-log entry must use the existing format, and each stage receives an isolated
commit only after every gate passes.

Restaurant likes are authoritative; references to review likes in
`docs/concurrency.md` will be corrected. The system remains single-node and uses demo
identity selection, explicitly not real authentication.

## Public API and data changes

### Stage 5

- `GET /users/by-username/{username}` for demo login lookup.
- `POST /follow` with `follower_id` and `followee_id`; returns 201 when created and 200
  when already present, 404 for missing users, and 409 for self-follow.
- `POST /restaurants/{id}/like` with `user_id`; idempotently returns whether the like
  was created and the current counter.
- `GET /users/{id}/feed?limit=20&offset=0`; includes reviews from followed users and the
  requesting user, ordered by `created_at DESC, id DESC`.
- Add an indexed, non-negative `restaurants.like_count`. A like insertion and its
  atomic counter increment occur in one transaction.

### Stage 7

- Add optional `users.home_neighborhood` and `restaurants.neighborhood`.
- Add stored recommendations, processing records, and transactional outbox events.
- `GET /recommendations?user_id={id}&limit=20` returns status, generation timestamp,
  ranked restaurants, total scores, six factor scores, weighted contributions, and an
  explanation.
- Restaurants already reviewed by the user are excluded.

## Stage 5 — Follow, like, and feed

- Add the migration, indexes, schemas, relationships, and social router.
- Make follow and like creation idempotent while retaining database constraints as the
  final concurrency authority.
- Keep like insertion and counter increment in one transaction.
- Build the feed as one joined, paginated query to avoid N+1 queries.
- Handle delete-versus-insert races with rollback and controlled HTTP responses.
- Test duplicate/self follow, missing resources, concurrent likes from the same and
  distinct users, feed membership, ordering, pagination, and empty states.
- Update architecture/concurrency documentation and create
  `ai-log/05-social-follow-like-feed.md`.

## Stage 6 — Minimum Next.js frontend

- Scaffold a TypeScript Next.js App Router application with a committed lockfile.
- Use Server Components for reads and Server Actions for mutations; Client Components
  are limited to interactive forms.
- Implement demo login/signup, an HttpOnly SameSite demo identity cookie, restaurant
  list/detail and review form, like action, follow-by-username, feed, and all loading,
  empty, validation, API-error, and not-found states.
- Keep FastAPI access server-to-server through an internal URL.
- Provide an accessible functional UI and Dockerize it using standalone output and a
  non-root image.
- Add component tests and Playwright flows, then create
  `ai-log/06-frontend-minimo.md`.

## Stage 7 — Deterministic recommendation engine

Implement normalized factors from 0 to 1:

- 30% cuisine compatibility: the user's normalized mean score for the cuisine.
- 25% similar-user ratings: weighted ratings from users with at least two restaurants
  in common.
- 20% history similarity: the top three matches to positively rated restaurants using
  60% cuisine, 25% price proximity, and 15% neighborhood.
- 10% location: normalized neighborhood match.
- 10% price: proximity to the user's rating-weighted preferred price range.
- 5% popularity: Bayesian rating using global mean and `m=5` minimum votes.

Use `0.5` as the neutral fallback for unavailable personal signals. Cold-start users
therefore receive popularity-led results.

- Write each review and an outbox event in the same PostgreSQL transaction.
- Relay outbox events to a Redis Stream and consume them with a separate Python worker
  using at-least-once delivery, persistent job IDs, idempotent processing, ACK after
  commit, four concurrent jobs by default, five retries, and a dead-letter stream.
- Recompute the top 20 stored recommendations for every user after a review.
- Test every factor, cold start, sparse data, missing location, deterministic ordering,
  exclusions, duplicate delivery, retries, dead-letter behavior, and eventual results.
- Add the worker and recommendations frontend page, then create
  `ai-log/07-recommendation-engine.md`.

## Stage 8 — Concurrency demonstration

- Put unsafe code in a separate demo-only FastAPI service enabled by an explicit Compose
  profile and bound to `127.0.0.1`; never register it in the normal backend.
- Implement reproducible two-phase read-modify-write and compare it with the production
  atomic endpoint using distinct seeded users in Locust.
- Capture expected/actual counters, unique rows, failures, throughput, and p50/p95/p99.
- Require the unsafe run to exhibit a lost update and the safe run to finish with exactly
  `N` rows and `like_count == N`.
- Record only measured results in `docs/concurrency.md` and create
  `ai-log/08-concorrencia-likes.md`.

## Stage 9 — Load testing and closure

- Cover create/identify user, review, follow/like, feed, and recommendations in Locust.
- Run 10 users for 30 seconds, 50 users for 3 minutes, and 100 users for 5 minutes.
- Independently verify database counters, aggregates, uniqueness, deadlocks, 5xx errors,
  pending jobs, and dead-letter jobs after every run.
- Acceptance for the 100-user local run: zero inconsistencies or unexpected 5xx errors,
  API p95 below one second, and precomputed recommendation-read p95 below 500 ms.
- Record p99 and throughput honestly, rerun after fixes, review all documentation, and
  create `ai-log/09-carga-fechamento.md`.

## Cumulative verification and CI

Create reproducible `make` targets and GitHub Actions jobs. After every stage, run the
complete applicable gate:

- Backend: Ruff lint/format, mypy, Alembic upgrade/check, full pytest, integration, and
  concurrency tests.
- Frontend: ESLint, TypeScript, unit/component tests, production build, and Playwright
  MVP smoke flow.
- Security: Bandit, `pip-audit`, production `npm audit` at high severity, secret
  scanning, Docker/Compose scanning, and manual review of validation, SQL, mass
  assignment, races, logs, and exposed ports.
- Infrastructure: Compose validation, clean image builds, health checks, migrations on
  a fresh database, and end-to-end smoke tests.

Block completion on failing checks or high/critical findings unless the exception is
justified in the corresponding AI log. CI runs PostgreSQL and Redis, normal verification
jobs, and a small Locust smoke test; full load profiles remain an explicit Stage 9 job.

## AI-log rules

Every log retains `Objetivo`, `Prompt`, `Resposta / decisões`, `Alterações`,
`Justificativa`, `Teste`, `Resultado`, and `Aprendizado`. Record actual commands,
observed results, accepted/rejected suggestions, bugs, and fixes. Never record planned
or fabricated results as measured outcomes.

## Assumptions

- Demo username identity remains unauthenticated and local-only.
- Feed includes followed users and self.
- Likes apply to restaurants.
- All six recommendation factors use explicit neutral fallbacks.
- PostgreSQL and Redis remain authoritative; a transactional outbox prevents a committed
  review from losing its recommendation event.
- Multi-node deployment, production authentication, comments, shared lists, and
  fault-tolerant distributed deployment remain outside Entrega 1.

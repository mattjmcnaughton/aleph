fe_dir := "src/aleph/web/frontend"

# Prefer the private Node that `.agents/setup` installs for `.nvmrc`, when present.
# Orb base images ship a newer Node whose fetch rejects jsdom's AbortSignal, which
# fails every frontend test that streams or aborts a request; a shell-profile PATH
# hook does not survive orb snapshots, so the recipes pin it themselves.
export PATH := `node_bin="$HOME/.local/share/aleph-node/$(cat .nvmrc)/bin"; if [ -x "$node_bin/node" ]; then printf '%s:%s' "$node_bin" "$PATH"; else printf '%s' "$PATH"; fi`

# Check formatting (backend + frontend)
fmt: fmt-be fmt-fe

# Check backend formatting
fmt-be:
    uv run ruff format --check .

# Check frontend formatting
fmt-fe:
    cd {{fe_dir}} && pnpm run fmt

# Fix formatting (backend + frontend)
fmt-fix: fmt-fix-be fmt-fix-fe

# Fix backend formatting
fmt-fix-be:
    uv run ruff format .

# Fix frontend formatting
fmt-fix-fe:
    cd {{fe_dir}} && pnpm run fmt-fix

# Check linting (backend + frontend)
lint: lint-be lint-fe

# Check backend linting
lint-be:
    uv run ruff check .

# Check frontend linting
lint-fe:
    cd {{fe_dir}} && pnpm run lint

# Fix linting (backend + frontend)
lint-fix: lint-fix-be lint-fix-fe

# Fix backend linting
lint-fix-be:
    uv run ruff check --fix .

# Fix frontend linting
lint-fix-fe:
    cd {{fe_dir}} && pnpm run lint-fix

# Run type checker (backend + frontend)
typecheck: typecheck-be typecheck-fe

# Run backend type checker
typecheck-be:
    uv run ty check

# Run frontend type checker
typecheck-fe:
    cd {{fe_dir}} && pnpm run typecheck

# Run all tests
test-all: test-unit test-integration test-e2e

# Run unit tests (backend + frontend)
test-unit: test-unit-be test-unit-fe

# Run backend unit tests
test-unit-be:
    uv run pytest tests/unit

# Run frontend unit tests
test-unit-fe:
    cd {{fe_dir}} && pnpm run test

# Run integration tests
test-integration:
    uv run pytest -n auto --durations=20 tests/integration

# Run e2e tests (Playwright browser suite, phone viewport — TDD §12)
test-e2e:
    #!/usr/bin/env bash
    set -euo pipefail
    mkdir -p .artifacts/test-results
    # Local runs (no E2E_DATABASE_URL, not CI): create the ephemeral e2e database
    # the Playwright webServer migrates + boots the stub backend against, and
    # point Playwright at the machine's preinstalled chromium (the managed
    # download may be a different build). CI sets E2E_DATABASE_URL to its
    # Postgres service (already created) and installs its own matching browser.
    # The W1-W8 journeys sign in through the real dev realm (TDD §12), so
    # Keycloak has to be up before Playwright starts. Fail here with the fix
    # rather than 30s later inside the browser.
    issuer="${OIDC_ISSUER:-http://127.0.0.1:18080/realms/aleph}"
    if command -v curl >/dev/null 2>&1; then
        if ! curl -fsS -o /dev/null "${issuer}/.well-known/openid-configuration"; then
            echo "e2e needs Keycloak at ${issuer} — run \`just compose-keycloak-up\`" >&2
            exit 1
        fi
    fi
    if [ -z "${E2E_DATABASE_URL:-}" ] && [ -z "${CI:-}" ]; then
        PGPASSWORD="${PGPASSWORD:-postgres}" psql -h localhost -U "${PGUSER:-postgres}" \
            -c 'CREATE DATABASE aleph_e2e' 2>/dev/null || true
        # Pin the e2e backend to its own database so a DATABASE_URL exported for
        # the integration suite (e.g. during `just gate-expensive`) never leaks
        # into the browser suite's backend.
        export E2E_DATABASE_URL="postgresql+asyncpg://${PGUSER:-postgres}:${PGPASSWORD:-postgres}@localhost:5432/aleph_e2e"
        if [ -z "${PW_CHROMIUM_PATH:-}" ] && [ -x /opt/pw-browsers/chromium ]; then
            export PW_CHROMIUM_PATH=/opt/pw-browsers/chromium
        fi
    fi
    cd {{fe_dir}} && pnpm exec playwright test

# Recapture the README screenshots (docs/screenshots/readme/) from demo data; no backend needed
screenshots:
    cd {{fe_dir}} && pnpm exec playwright test -c tests/screenshots/playwright.config.ts

# Run tests that hit external services
test-external:
    uv run pytest -m external

# Fast pre-push check (backend + frontend)
gate: gate-be gate-fe

# Backend gate
gate-be: fmt-be lint-be typecheck-be test-unit-be

# Frontend gate
gate-fe: fmt-fe lint-fe typecheck-fe test-unit-fe

# Full check
gate-expensive: gate test-integration test-e2e

# Everything including external
gate-external: gate-expensive test-external

# Start backend dev server
dev-be:
    uv run uvicorn aleph.app:app --reload

# Start frontend dev server
dev-fe:
    cd {{fe_dir}} && pnpm run dev

# Start the Storybook design sandbox (docs/storybook.md)
storybook:
    cd {{fe_dir}} && pnpm run storybook

# Start both dev servers
dev:
    #!/usr/bin/env bash
    just dev-be &
    just dev-fe &
    wait

# Start Compose Postgres for native app development (backing service on localhost:5432)
compose-db-up:
    docker compose up -d --wait db

# Start Compose Keycloak with the checked-in aleph dev realm (issuer on localhost:18080)
compose-keycloak-up:
    docker compose up -d --wait keycloak

# Build the production image and smoke the Compose stack over HTTP (docs/deploy.md)
compose-smoke:
    #!/usr/bin/env bash
    set -euo pipefail
    # Only the app port is published, and it is overridable because a `just
    # dev-be` may be holding 8000. The smoke's database (`smoke-db`) publishes no
    # host port at all — it is reached over the Compose network — so the
    # machine's own Postgres on 5432 is never involved.
    export ALEPH_APP_PORT="${ALEPH_APP_PORT:-8000}"
    base="http://127.0.0.1:${ALEPH_APP_PORT}"
    smoke_services=(smoke-db migrate app)
    teardown() {
        # Scoped to the smoke's own containers and their *anonymous* volumes. A
        # project-wide `docker compose down -v` would also delete the `pgdata`
        # named volume the dev `db` service keeps a developer's local database
        # in — running the smoke must never cost someone their dev data.
        docker compose rm --stop --force --volumes "${smoke_services[@]}" \
            >/dev/null 2>&1 || true
    }
    stream_headers="$(mktemp)"
    stream_body="$(mktemp)"
    cleanup() {
        # Both services, because a failed migration is otherwise invisible: the
        # app never starts, so app-only logs would show nothing at all.
        docker compose logs --no-color --tail 50 migrate app || true
        rm -f "$stream_headers" "$stream_body"
        teardown
    }
    # Registered *before* `up`, so a failure during build, migrate, or startup
    # still prints logs and still tears the stack down.
    trap cleanup EXIT
    teardown
    # `app` pulls in `smoke-db` and the one-shot `migrate` via depends_on;
    # keycloak stays down (the smoke asserts unauthenticated surfaces only).
    # `--wait` blocks until `migrate` has exited 0 and the app's healthcheck
    # passes, so readiness is the compose file's business, not a polling loop's.
    docker compose up --build -d --wait --wait-timeout 300 app
    # Liveness, readiness (a real query against the migrated database), the SPA
    # shell served by the same process, and the auth boundary in both directions.
    curl -fsS "$base/healthz" | grep -q '"status":"ok"'
    curl -fsS "$base/readyz" | grep -q '"status":"ready"'
    curl -fsS "$base/" | grep -q '<div id="root">'
    curl -fsSI "$base/manifest.webmanifest" | grep -qi 'content-type: application/manifest+json'
    curl -fsSI "$base/sw.js" | grep -qi 'cache-control: no-cache'
    curl -fsS "$base/manifest.webmanifest" | grep -q '"display": "standalone"'
    for icon in icon-192.png icon-512.png icon-maskable-512.png apple-touch-icon.png; do
        curl -fsSI "$base/icons/$icon" | grep -qi 'content-type: image/png'
    done
    for missing in missing.webmanifest missing-sw.js icons/missing.png; do
        test "$(curl -sS -o /dev/null -w '%{http_code}' "$base/$missing")" = 404
    done
    # A deep link into a client-side route (a refresh or a shared link) must
    # reach the SPA shell, not the JSON error envelope. Only the production
    # image serves dist/ — the dev/e2e vite server's own history fallback hides
    # this — so this is the one place the real mount gets exercised.
    curl -fsS "$base/paths/e185b126-b796-4e2d-96cb-f09f0944875b" | grep -q '<div id="root">'
    # ...while the backend's own 404s and missing assets stay real 404s.
    curl -sS "$base/api/v1/nonexistent" | grep -q '"code":"not_found"'
    curl -sS "$base/assets/stale-deadbeef.js" | grep -q '"code":"not_found"'
    curl -fsS "$base/api/v1/auth/session" | grep -q '"authenticated":false'
    curl -sS "$base/api/v1/paths" | grep -q '"code":"unauthenticated"'
    # --- the tutor's streamed send, through the real image (Phase 2 §12) ------
    #
    # Streaming is Phase 2's headline operational risk: a buffering proxy or a
    # stripped header turns progressive rendering back into blocking JSON with no
    # error to show for it. Everything below the HTTP boundary is covered by the
    # integration suite; what only the image can prove is that
    # `text/event-stream`, the no-store/no-buffering headers and a *flushed*
    # event survive uvicorn and the port publish.
    #
    # This is the smoke's one authenticated check, so it seeds its own account
    # and signs the session cookie itself (Keycloak stays down — bringing an
    # identity provider up to test a transport would be a much bigger stack for
    # no more signal). The seed runs inside the container, through the app's own
    # models, so it cannot drift from the schema the image ships.
    seed="$(docker compose exec -T app python - <<'PY' | tr -d '\r'
    import asyncio, base64, json

    from itsdangerous import TimestampSigner

    from aleph import db
    from aleph.config import settings
    from cryptography.fernet import Fernet

    from aleph.models import (
        Lesson, LessonGenerationState, Level, Path, QuickCheck, Unit, User,
        UserModelKey,
    )


    async def seed() -> None:
        async with db.async_session() as session:
            user = User(
                issuer="https://smoke.invalid", subject="compose-smoke",
                username="smoke", display_name="Smoke", email="smoke@example.com",
            )
            session.add(user)
            await session.flush()
            # A fake own key, so the send is admitted (no shared key exists)
            # and OpenRouter refuses it: the stream opens, nothing is spent.
            fake_key = b"sk-or-v1-compose-smoke-not-a-real-key"
            session.add(UserModelKey(
                user_id=user.id, source="own", hint="-key",
                ciphertext=Fernet(settings.model_key_encryption_key.encode())
                .encrypt(fake_key).decode(),
            ))
            path = Path(user_id=user.id, topic="Rust ownership", level=Level.SOME_EXPERIENCE)
            session.add(path)
            await session.flush()
            unit = Unit(path=path, position=1, title="Foundations", summary="s")
            session.add(unit)
            await session.flush()
            lesson = Lesson(
                unit=unit, path=path, position_in_path=1, position_in_unit=1,
                title="What ownership is",
                generation_state=LessonGenerationState.GENERATED,
                read_passage="## Lesson 1: the core concepts\n\nOwnership is Rust's memory model.",
            )
            session.add(lesson)
            await session.flush()
            session.add(QuickCheck(
                lesson_id=lesson.id, stem="Which binding owns the value?",
                options=["The first", "The second", "Both"], correct_index=1,
                explanation="A move transfers ownership.",
            ))
            await session.commit()
            # The same signed cookie Starlette's SessionMiddleware would set: a
            # base64 JSON payload carrying only the local user id.
            payload = base64.b64encode(json.dumps({"user_id": str(user.id)}).encode())
            cookie = TimestampSigner(settings.session_secret_key).sign(payload).decode()
            print(path.id)
            print(lesson.id)
            print(cookie)


    asyncio.run(seed())
    PY
    )"
    tutor_path="$(printf '%s\n' "$seed" | sed -n 1p)"
    tutor_lesson="$(printf '%s\n' "$seed" | sed -n 2p)"
    tutor_cookie="$(printf '%s\n' "$seed" | sed -n 3p)"
    curl -sS -N --max-time 60 -D "$stream_headers" -o "$stream_body" \
        -H "Cookie: session=${tutor_cookie}" \
        -H 'Content-Type: application/json' \
        -d "{\"lesson_id\":\"${tutor_lesson}\",\"content\":\"Why does a move invalidate the source?\"}" \
        "$base/api/v1/paths/${tutor_path}/conversation/messages"
    grep -qi '^HTTP/1.1 200' "$stream_headers"
    grep -qi '^content-type: text/event-stream' "$stream_headers"
    grep -qi '^cache-control: no-store' "$stream_headers"
    grep -qi '^x-accel-buffering: no' "$stream_headers"
    # Chunked, and therefore *not* a buffered whole-body response with a length:
    # the one header pair that tells a buffering regression from a healthy stream.
    grep -qi '^transfer-encoding: chunked' "$stream_headers"
    ! grep -qi '^content-length:' "$stream_headers"
    # A real, well-formed SSE frame arrived. Today it is an `error` frame — the
    # smoke ships no OpenRouter credential and `ENV=production` forbids the
    # deterministic stub, so the model call fails at once — and that a terminal
    # error still reaches the learner as a *stream event* is precisely §5.6's
    # promise: never a dead stream. The assertion stays on the frame's shape so
    # it keeps holding if the stack ever gains a real model.
    head -n 1 "$stream_body" | grep -q '^event: '
    grep -q '^data: {' "$stream_body"
    echo "compose smoke OK"

# Stop Compose services
compose-down:
    docker compose down

# Generate a local VAPID key pair (prints private material; do not save in logs)
vapid-keys:
    uv run python -m scripts.vapid_keys

#!/usr/bin/env bash
# Smoke test for the Docker setup: build, start, check both services, sign up, prepare a plan.
# Usage: scripts/docker-smoke.sh   (needs Docker with compose v2)
set -euo pipefail
cd "$(dirname "$0")/.."

cleanup() { docker compose down -v --remove-orphans >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker compose up --build -d

echo "waiting for backend health..."
for i in $(seq 1 60); do
  if curl -fsS http://localhost:8000/health >/dev/null 2>&1; then break; fi
  sleep 2
  if [ "$i" = 60 ]; then docker compose logs backend; echo "backend never became healthy"; exit 1; fi
done

echo "checking frontend..."
for i in $(seq 1 30); do
  if curl -fsS http://localhost:3000/ | grep -q "Callback"; then break; fi
  sleep 2
  if [ "$i" = 30 ]; then docker compose logs frontend; echo "frontend not serving the app"; exit 1; fi
done
curl -fsS -o /dev/null http://localhost:3000/some/deep/link   # SPA fallback

echo "sign up + authenticated prepare..."
TOKEN=$(curl -fsS -X POST http://localhost:8000/api/auth/signup \
  -H "Content-Type: application/json" \
  -d '{"email":"smoke@callback.test","password":"smoke-test-pass"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")
curl -fsS -X POST http://localhost:8000/api/sessions/prepare -H "Authorization: Bearer $TOKEN" \
  -F "jd_text=Senior Backend Engineer. Python, Redis." \
  -F "resume_text=Alex - Built a Python service with Redis caching." | grep -q '"plan_id"'

echo "CORS allows the frontend origin..."
curl -fsS -o /dev/null -D - -X OPTIONS http://localhost:8000/api/auth/me \
  -H "Origin: http://localhost:3000" -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: authorization" | grep -qi "access-control-allow-origin: http://localhost:3000"

echo "data survives a backend restart..."
docker compose restart backend >/dev/null
for i in $(seq 1 30); do curl -fsS http://localhost:8000/health >/dev/null 2>&1 && break; sleep 2; done
curl -fsS -X POST http://localhost:8000/api/auth/login -H "Content-Type: application/json" \
  -d '{"email":"smoke@callback.test","password":"smoke-test-pass"}' | grep -q '"token"'

echo "docker smoke test passed"

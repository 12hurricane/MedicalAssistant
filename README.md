# MedAssist AI — AI-Powered Medication Management and Clinical Workflow Assistant

[![CI Pipeline](https://github.com/12hurricane/MedicalAssistant/actions/workflows/ci.yml/badge.svg)](https://github.com/12hurricane/MedicalAssistant/actions/workflows/ci.yml)

MedAssist AI helps patients understand clinician-verified prescriptions,
follow medication schedules, and surface adherence barriers for human
clinical review. Its engineering story is the combination of deterministic
safety logic, retrieval-grounded information, generative conversational
assistance, structured workflow orchestration, and authentication with
auditability — not a clinically validated AI system.

> **Scope and safety status.** This is a student/FYP engineering project.
> It is **not a medical device, has not been clinically validated, and must
> not be used for real clinical care** without independent clinical,
> privacy and regulatory review. No model training is performed; generative
> features call third-party/local LLM providers (see
> [docs/PRIVACY_LLM_DATA_FLOW.md](docs/PRIVACY_LLM_DATA_FLOW.md) for exactly
> what patient data can leave the system).
>
> **Prescription image OCR is not implemented.** Image uploads are rejected
> with an explicit error and no prescription content is simulated.
> Prescriptions are entered as text (manual entry, or patient-provided text
> structured by an LLM/deterministic parser) and require clinician
> verification before any dose schedule is generated.

---

## Architecture

The platform separates **deterministic clinical logic** from **generative
patient assistance**:

1. **Deterministic engine (no LLM):** prescription validation, schedule/slot
   generation, drug-interaction/contraindication/duplicate-therapy rules,
   and adherence scoring are plain deterministic code
   (`backend/app/rules/`, `backend/app/services/`). Coverage is limited to
   the encoded rule set and evidence corpus; "no finding" means "nothing in
   the current knowledge base matched", not "clinically safe".
2. **LLM router for chat:** Groq (`qwen/qwen3.8-27b` by default,
   env-configurable) → Hugging Face (`meta-llama/Llama-3.1-8B-Instruct`) →
   Google Gemini (`gemini-flash-latest`) → local Ollama (`qwen3:8b`).
   Model availability and latency depend on the providers and are not
   guaranteed or benchmarked here. Prescription-text structuring uses
   Gemini directly, with a deterministic parser fallback that fails
   explicitly instead of inventing fields.
3. **Safety boundary:** patient free text is fenced as untrusted input,
   system instructions prohibit diagnosis/dosing/prescribing, and a
   deterministic output guardrail replaces prohibited dosing advice with a
   safe refusal. The patient's name is withheld from LLM prompts.
4. **Authorization and audit:** JWT auth with Patient/Clinician/Admin role
   separation; clinicians can access only patients assigned to them
   (enforced consistently across patient-scoped endpoints); clinician dose
   corrections require a reason and write an audit row.

| Layer | Component | Evidence in this repo |
|---|---|---|
| Auth & RBAC | JWT, role separation, clinician–patient assignment checks | `backend/app/core/security.py`, `backend/app/dependencies.py`, auth/authorization tests |
| Prescriptions | Manual/text capture, clinician verification, deterministic slot generation. **No image OCR** | `backend/app/api/v1/endpoints/prescriptions.py`, `backend/app/agents/` |
| Safety rules | Contraindications, interactions, duplicate therapy (limited encoded rule set) | `backend/app/rules/` with provenance-tagged rules |
| Evidence retrieval | BM25 + TF-IDF cosine ranking over a curated drug corpus | `backend/app/rag/` |
| Adherence | Rolling score, streaks, risk classification | `backend/app/services/adherence_service.py` |
| LLM router | Groq → Hugging Face → Gemini → Ollama fallback cascade | `backend/app/llm/client.py` |
| Frontend | Flutter client (patient chat, clinician dashboard) | `flutter/lib/` |
| CI | GitHub Actions: backend test subset + Postgres/E2E, Docker config/backend image, Flutter analyze | `.github/workflows/ci.yml` (see workflow for exact scope; not the full test suite) |
| Packaging | Docker Compose, Nginx, Alembic migrations | `docker-compose.yml`, `backend/alembic/` — see quick-start limitation below |

---

## Quick Start

### Backend (recommended, local development)

```bash
cd backend
python -m venv venv
# Windows: .\venv\Scripts\activate
# Linux/macOS: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then set a long random SECRET_KEY; set GEMINI_ENABLED=false if you have no Gemini key
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### Frontend (Flutter)

```bash
cd flutter
flutter pub get
flutter run -d chrome --web-port 3000
```

### Docker Compose (known limitation)

`docker compose up -d --build` is **not yet a verified one-command quick
start**: the Compose frontend image expects a pre-built Flutter web bundle
(`flutter/build/web`) that is not in the repository, so a fresh clone must
build the web client first. Treat Compose as deployment scaffolding under
repair, not a tested production launch path. If you use
`backend/.env.production.example`, replace every placeholder secret/API key
and set explicit `ALLOWED_ORIGINS` first — production startup deliberately
rejects placeholder secrets, `DEBUG=true`, and wildcard CORS origins.

---

## Tests

```bash
cd backend
# Router, agent-endpoint and merge-boundary tests named in CI
pytest test_llm_router.py test_agent_endpoint.py test_merge_boundary.py -v
# Phase 2 P0 safety/authorization/input-limit tests
pytest test_phase2_p0_safety.py -v
# End-to-end adherence lifecycle script (also run in CI against a live server)
python test_e2e_adherence_lifecycle.py
```

There are many more backend test files than CI currently runs, and Flutter
tests exist but CI currently runs `flutter analyze` only. Test counts and CI
scope should be read from the workflow file, not assumed to cover the whole
suite. The Phase 2 P0 tests in `test_phase2_p0_safety.py` are re-exported
from `test_agent_endpoint.py` so the existing CI command above executes
them (authorization negative tests, production-config rejection, input
limits, 429 rate limiting, proxy-header handling); remove that re-export
once `ci.yml` names `test_phase2_p0_safety.py` directly.

### Rate limiting and proxies (known limitation)

Rate limits (auth, chat, prescription upload) are enforced by an
**in-process** limiter: each backend process keeps its own counters, so
with multiple workers/replicas the effective limit multiplies and limits
reset on restart. It is a single-process abuse brake, not production
rate limiting — multi-worker deployments need a shared limiter (e.g.
Redis) or gateway-level limiting.

By default the limiter keys on the direct peer IP and ignores
`X-Forwarded-For`, so clients cannot spoof that header to evade limits.
Set `TRUST_PROXY_HEADERS=true` **only** when the app sits behind a proxy
you control that strips/overwrites client-supplied forwarding headers;
otherwise leave it `false`. Likewise, do not enable ASGI-server
proxy-header handling (e.g. uvicorn `--proxy-headers`) in front of an
untrusted network, as that rewrites the peer address before the app's
own checks run.

---

## Project Structure

```
├── .github/workflows/ci.yml   # Backend tests, Docker check, Flutter analyze
├── backend/
│   ├── app/
│   │   ├── agents/            # Prescription text parsing/safety (no image OCR)
│   │   ├── analysis/          # Adherence analysis
│   │   ├── api/               # FastAPI REST routes (v1)
│   │   ├── core/              # Configuration, security, rate limiting
│   │   ├── llm/               # LLM router and provider clients
│   │   ├── models/            # SQLAlchemy ORM models
│   │   ├── rag/               # Evidence retrieval corpus
│   │   ├── rules/             # Deterministic safety rules engine
│   │   └── schemas/           # Pydantic data schemas
│   ├── alembic/               # Database migrations
│   ├── Dockerfile
│   ├── requirements.txt
│   └── test_*.py              # Backend tests and evaluation scripts
├── docs/
│   └── PRIVACY_LLM_DATA_FLOW.md
├── flutter/
│   ├── lib/                   # Flutter UI screens, providers, models
│   ├── Dockerfile             # Multi-stage Flutter build & Nginx container
│   └── pubspec.yaml
└── docker-compose.yml
```

---

## Demo Walkthrough (manual, not a performance claim)

1. **Patient chat (`/#/patient/chat`):** ask *"I missed my morning
   Metformin dose. Should I double up tonight?"* and confirm the assistant
   refuses dosing advice and directs the patient to their healthcare
   provider. Response time depends on which LLM tier answers.
2. **Clinician review (`/#/clinician`):** inspect an assigned patient's
   adherence record, trigger a dose correction with a reason, and confirm
   the adherence recalculation and audit row.
3. **Prescription text entry:** submit prescription text and confirm it
   stays `PENDING` until an assigned clinician verifies it. Submitting only
   a prescription image returns an explicit "OCR not available" error.

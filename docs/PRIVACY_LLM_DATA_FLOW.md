# Privacy: third-party LLM data flow

MedAssist AI is an AI-powered medication management and clinical workflow
assistant. It is **not a medical device, is not clinically validated, and
must not be used for real clinical care** without independent clinical,
privacy and regulatory review. This document states exactly what patient
data can leave the system, so that boundary is explicit rather than implied.

## What is sent to third-party LLM providers

Patient chat (`POST /api/v1/agent/chat`) routes through a four-tier router —
Groq, then Hugging Face, then Google Gemini, then a local Ollama model —
using whichever tier answers first. The prompt sent to a cloud tier contains:

- the patient's own chat message (free text, capped at 4,000 characters);
- the patient's active medication names, strengths and instructions;
- deterministic safety findings and titles of retrieved evidence documents
  for those medications.

Prescription text parsing sends the patient-provided prescription text to
Google Gemini directly (a documented exception to the router, because
structured JSON extraction was not reliable enough on the local model). If
Gemini is unavailable, a deterministic local parser is used instead; it
fails explicitly rather than inventing fields.

## What is deliberately not sent

- The patient's name and direct identifiers are withheld from chat prompts
  (data minimisation; the name is not needed to answer medication
  questions).
- Passwords, password hashes, JWTs and API keys are never included in
  prompts. Provider API keys are sent only as authentication headers, never
  in URL query strings.
- Prescription images are not sent anywhere: image OCR is not implemented,
  image uploads are rejected with an explicit error, and no prescription
  content is simulated or fabricated.

## Limits of this boundary (read before any real deployment)

- Free text and medication lists are still health data. Sending them to
  Groq / Hugging Face / Gemini means those providers process them under
  their own terms; this project has **no** data-processing agreement,
  consent flow, de-identification pipeline, or retention controls in place.
- A patient could type identifying information into chat free text; the
  system cannot prevent that.
- The local Ollama tier keeps data on the host, but it is only reached if
  cloud tiers are disabled or fail. For a privacy-sensitive deployment,
  disable cloud tiers and run local-only, and treat that configuration as
  the one that needs testing.
- Before any real patient use: obtain informed consent that names the
  providers, complete a privacy impact assessment, confirm provider data
  retention/training terms, add audit logging of clinician data access,
  and get clinical governance approval. None of that is claimed here.

## Deterministic vs generative boundary

Safety rules (interactions, contraindications, duplicate therapy),
adherence scoring and schedule generation are deterministic code and do not
call an LLM. Generative models are confined to conversational assistance,
prescription-text structuring (with clinician verification before
scheduling), and optional adherence briefs with deterministic fallback.

"""Phase 2 P0 safety tests.

Covers: no fabricated OCR/parser data, clinician-patient assignment
authorization (negative tests), fail-closed production config, input size
limits, and the in-process rate limiter.
"""

import base64
from datetime import date, time

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from conftest import register
from app.agents.ocr_agent import OCRUnavailable, extract_prescription_text
from app.agents.parsing_agent import _heuristic_parse_prescription
from app.core.config import Settings
from app.core.rate_limit import RateLimiter
from app.models.clinician_patient_assignment import ClinicianPatientAssignment
from app.models.medication_schedule import MedicationSchedule
from app.models.patient import Patient
from app.models.prescribed_medication import PrescribedMedication
from app.models.prescription import Prescription
from app.models.types import utcnow
from app.models.user import User


# ---------------------------------------------------------------- OCR/parser

@pytest.mark.asyncio
async def test_image_upload_never_fabricates_prescription():
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()
    with pytest.raises(OCRUnavailable, match="OCR is not available"):
        await extract_prescription_text(image_base64=png)


def test_heuristic_parser_invents_no_fields():
    parsed = _heuristic_parse_prescription(
        "Date: 2026-11-01\n1. Amoxicillin - three times daily"
    )
    assert parsed["doctor_name"] is None
    assert parsed["clinic_name"] is None
    med = parsed["medications"][0]
    assert med["strength"] is None
    assert med["dose"] is None
    assert med["duration_days"] is None
    assert med["instructions"] is None


def test_heuristic_parser_fails_without_medications():
    with pytest.raises(ValueError, match="No medications"):
        _heuristic_parse_prescription("Date: 2026-11-01\nNo medication lines here.")


def test_heuristic_parser_fails_without_date_or_frequency():
    with pytest.raises(ValueError, match="prescription date"):
        _heuristic_parse_prescription("1. Amoxicillin 500mg - three times daily")
    with pytest.raises(ValueError, match="frequency"):
        _heuristic_parse_prescription("Date: 2026-11-01\n1. Amoxicillin 500mg")


# ------------------------------------------------------------------- config

def _settings(**overrides):
    values = {
        "_env_file": None,
        "DATABASE_URL": "sqlite+aiosqlite:///./test.db",
        "SECRET_KEY": "x" * 48,
        "GEMINI_ENABLED": False,
    }
    values.update(overrides)
    return Settings(**values)


def test_production_rejects_placeholder_secret():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        _settings(ENVIRONMENT="production", SECRET_KEY="change-me-please-1234567890")


def test_production_rejects_debug_and_wildcard_cors():
    with pytest.raises(ValueError, match="DEBUG"):
        _settings(ENVIRONMENT="production", DEBUG=True)
    with pytest.raises(ValueError, match="ALLOWED_ORIGINS"):
        _settings(ENVIRONMENT="production", ALLOWED_ORIGINS="*")


def test_production_accepts_explicit_safe_config():
    settings = _settings(
        ENVIRONMENT="production",
        DEBUG=False,
        ALLOWED_ORIGINS="https://example.com",
    )
    assert settings.allowed_origins_list == ["https://example.com"]


def test_default_cors_origins_are_not_wildcard():
    assert "*" not in _settings().allowed_origins_list
    assert _settings().DEBUG is False


# -------------------------------------------------------------- rate limiter

def test_rate_limiter_blocks_after_limit():
    limiter = RateLimiter()
    assert limiter.check("k", limit=2) is True
    assert limiter.check("k", limit=2) is True
    assert limiter.check("k", limit=2) is False
    assert limiter.check("other", limit=2) is True


# ------------------------------------------------------------- authorization

async def _seed_patient_with_prescription(client, session):
    patient_headers = await register(client, "p0patient@example.com", role="PATIENT")
    patient_user = (
        await session.execute(select(User).where(User.email == "p0patient@example.com"))
    ).scalar_one()
    patient = (
        await session.execute(select(Patient).where(Patient.user_id == patient_user.id))
    ).scalar_one()
    prescription = Prescription(
        patient_id=patient.id,
        prescription_date=date(2026, 11, 1),
        verification_status="PENDING",
    )
    session.add(prescription)
    await session.flush()
    med = PrescribedMedication(
        prescription_id=prescription.id,
        patient_id=patient.id,
        medicine_name="Amoxicillin",
        strength="500mg",
        dose="1 capsule",
        frequency="three times daily",
        duration_days=10,
        is_active=True,
    )
    session.add(med)
    await session.flush()
    schedule = MedicationSchedule(
        prescribed_medication_id=med.id,
        patient_id=patient.id,
        scheduled_time=time(8, 0),
        start_date=date(2026, 11, 1),
    )
    session.add(schedule)
    await session.commit()
    return patient_headers, patient, prescription, schedule


async def _assign_clinician(session, email, patient_id):
    clinician = (
        await session.execute(select(User).where(User.email == email))
    ).scalar_one()
    session.add(
        ClinicianPatientAssignment(
            clinician_id=clinician.id,
            patient_id=patient_id,
            assigned_at=utcnow(),
        )
    )
    await session.commit()


@pytest.mark.asyncio
async def test_unassigned_clinician_cannot_access_patient_records(
    client: AsyncClient, session
):
    patient_headers, patient, prescription, schedule = (
        await _seed_patient_with_prescription(client, session)
    )
    unassigned = await register(client, "unassigned@example.com", role="CLINICIAN")
    assigned = await register(client, "assigned@example.com", role="CLINICIAN")
    await _assign_clinician(session, "assigned@example.com", patient.id)

    checks = [
        ("GET", f"/api/v1/prescriptions?patient_id={patient.id}", None),
        ("GET", f"/api/v1/prescriptions/{prescription.id}", None),
        ("PUT", f"/api/v1/prescriptions/{prescription.id}/verify", {"verified": True}),
        ("GET", f"/api/v1/adherence/score?patient_id={patient.id}", None),
        ("GET", f"/api/v1/schedule/{schedule.id}/versions", None),
    ]
    for method, url, payload in checks:
        resp = await client.request(method, url, json=payload, headers=unassigned)
        assert resp.status_code == 403, (method, url, resp.text)

    # Assigned clinician and the patient themself retain access.
    for method, url, payload in checks[:2] + checks[3:]:
        resp = await client.request(method, url, json=payload, headers=assigned)
        assert resp.status_code == 200, (method, url, resp.text)
    resp = await client.get(
        f"/api/v1/prescriptions/{prescription.id}", headers=patient_headers
    )
    assert resp.status_code == 200, resp.text

    # Assigned clinician can verify (unassigned attempt above changed nothing).
    resp = await client.put(
        f"/api/v1/prescriptions/{prescription.id}/verify",
        json={"verified": True},
        headers=assigned,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["verification_status"] == "VERIFIED"


# --------------------------------------------------------------- input limits

@pytest.mark.asyncio
async def test_input_size_limits(client: AsyncClient, session):
    patient_headers, patient, prescription, schedule = (
        await _seed_patient_with_prescription(client, session)
    )

    resp = await client.post(
        "/api/v1/agent/chat",
        json={"message": "x" * 4001},
        headers=patient_headers,
    )
    assert resp.status_code == 422, resp.text

    resp = await client.post(
        "/api/v1/prescriptions/upload",
        json={"raw_ocr_text": "x" * 20001},
        headers=patient_headers,
    )
    assert resp.status_code == 422, resp.text

    resp = await client.post(
        "/api/v1/prescriptions/upload",
        json={"image_base64": "not-valid-base64!!!"},
        headers=patient_headers,
    )
    assert resp.status_code == 422, resp.text

    # A valid image is rejected explicitly: OCR is unavailable and no
    # prescription is fabricated from it.
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()
    resp = await client.post(
        "/api/v1/prescriptions/upload",
        json={"image_base64": png},
        headers=patient_headers,
    )
    assert resp.status_code == 422, resp.text
    assert "OCR is not available" in resp.json()["detail"]

"""OCR Agent for prescription ingestion.

Prescription *image* OCR is not implemented. This module must never invent
prescription content: an uploaded image raises :class:`OCRUnavailable` so the
caller can ask the patient to enter the prescription text manually (or use a
real, verified OCR engine in future). Only text the patient actually provided
is passed through.
"""

from typing import Optional
import logging

logger = logging.getLogger(__name__)


class OCRUnavailable(ValueError):
    """Raised when prescription text cannot be extracted from an image.

    Subclasses ValueError so existing error handling (graph node -> HTTP 422)
    keeps working without fabricating a prescription.
    """


async def extract_prescription_text(
    image_base64: Optional[str] = None,
    raw_text: Optional[str] = None,
) -> str:
    """Return patient-provided prescription text; never simulate OCR.

    Args:
        image_base64: Base64-encoded prescription image. Image OCR is not
            available, so providing only an image raises OCRUnavailable.
        raw_text: Prescription text entered/provided by the patient.

    Returns:
        The provided raw text, stripped.

    Raises:
        OCRUnavailable: If only an image is provided.
        ValueError: If neither image_base64 nor raw_text is provided.
    """
    if raw_text and raw_text.strip():
        logger.info("OCR Agent: using provided raw text (%d characters)", len(raw_text))
        return raw_text.strip()

    if image_base64:
        logger.warning(
            "OCR Agent: image upload received (%d base64 chars) but image OCR "
            "is not available; refusing to fabricate prescription text",
            len(image_base64),
        )
        raise OCRUnavailable(
            "Prescription image OCR is not available. Please enter the "
            "prescription text manually so it can be reviewed exactly as "
            "written; no medication data has been extracted from the image."
        )

    raise ValueError("No image or raw text provided to OCR agent.")

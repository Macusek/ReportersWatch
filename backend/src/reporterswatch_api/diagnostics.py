"""Translate media failures through an allowlist, never through exception text."""

from fastapi import HTTPException
from media_core.diagnostics import MediaErrorCode
from media_core.models import FAIL_SAFE_ADAPTER, is_fail_safe_mask

from .models import MediaJob

MESSAGES = {
    MediaErrorCode.INVALID_MEDIA: (
        "Nieobsługiwany lub uszkodzony materiał. Sprawdź format, kodeki i zakres danych."
    ),
    MediaErrorCode.OCR_ADAPTER_UNAVAILABLE: (
        "Rozpoznawanie tekstu jest niedostępne. Poproś administratora o włączenie OCR."
    ),
    MediaErrorCode.ASR_ADAPTER_UNAVAILABLE: (
        "Rozpoznawanie mowy jest niedostępne. Poproś administratora o włączenie ASR."
    ),
    MediaErrorCode.ASR_INFERENCE_FAILED: (
        "Model mowy uruchomił się, ale analiza dźwięku nie powiodła się. Wynik jest zablokowany."
    ),
    MediaErrorCode.WORKER_UNAVAILABLE: (
        "Worker jeszcze nie jest gotowy. Odczekaj chwilę i sprawdź dostępność funkcji."
    ),
    MediaErrorCode.REQUIRED_LOCAL_MEDIA_ADAPTER_UNAVAILABLE: (
        "Brakuje wymaganej funkcji przetwarzania. Skontaktuj się z administratorem."
    ),
    MediaErrorCode.UNSUPPORTED_VFR: (
        "Ten materiał ma zmienną częstotliwość klatek (VFR). "
        "Użyj kopii ze stałą liczbą klatek na sekundę."
    ),
    MediaErrorCode.RESOURCE_BUDGET_EXCEEDED: (
        "Przekroczono limit zasobów przetwarzania. "
        "Spróbuj z krótszym plikiem lub niższą rozdzielczością."
    ),
    MediaErrorCode.MEDIA_DECODE_FAILED: (
        "Nie udało się odczytać obrazu lub dźwięku. "
        "Sprawdź odtwarzanie i ponownie zapisz źródłowy plik."
    ),
    MediaErrorCode.FAIL_SAFE_MASK_PROTECTED: (
        "Maski bezpieczeństwa nie można zmienić. Skoryguj zwykłą maskę lub dodaj własną."
    ),
    MediaErrorCode.OFFLINE_PROCESSING_FAILED: (
        "Przetwarzanie nie powiodło się. Spróbuj ponownie lub skontaktuj się z administratorem."
    ),
}
LEGACY_REVIEW_MESSAGE = (
    "Ta wersja mogła zmienić maskę bezpieczeństwa. "
    "Zaimportuj oryginał ponownie lub przelicz wersję bez tej korekty."
)
LEGACY_MESSAGES = {
    "Kolejka jest niedostępna. Wynik jest zablokowany.",
    "Termin retencji upłynął przed przetwarzaniem.",
    "Termin retencji upłynął podczas przetwarzania.",
    "Retencja: nie udało się usunąć wszystkich danych.",
    "Integralność wyniku nie została potwierdzona.",
}


class MediaRequestError(HTTPException):
    def __init__(self, status_code: int, code: MediaErrorCode, message: str | None = None):
        super().__init__(status_code, message or MESSAGES[code])
        self.code = code


def stored_diagnostic(value: str | None) -> tuple[MediaErrorCode | None, str | None]:
    if value is None or value in LEGACY_MESSAGES:
        return None, value
    try:
        code = MediaErrorCode(value)
    except ValueError:
        code = MediaErrorCode.OFFLINE_PROCESSING_FAILED
    return code, MESSAGES[code]


def legacy_fail_safe_override(job: MediaJob) -> bool:
    """Block drafts that an older renderer may already have weakened."""
    return any(
        is_fail_safe_mask(mask.get("event_id")) for mask in job.mask_corrections or []
    ) or any(
        is_fail_safe_mask(event.get("id")) and event.get("adapter") != FAIL_SAFE_ADAPTER
        for event in (job.review_report or {}).get("events", [])
    )


def require_protected_draft(job: MediaJob) -> None:
    if legacy_fail_safe_override(job):
        raise MediaRequestError(409, MediaErrorCode.FAIL_SAFE_MASK_PROTECTED, LEGACY_REVIEW_MESSAGE)

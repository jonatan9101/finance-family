from backend.app.application.ports.ai_exceptions import (
    AIException,
    EmbeddingException,
    LLMAuthenticationException,
    LLMClientErrorException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)


class ApplicationException(Exception):
    """Base exception for application layer / use case errors."""

    pass


class UnauthorizedHouseholdAccessException(ApplicationException):
    """Raised when an authenticated user attempts to access a household they do not belong to."""

    pass


class AdminRoleRequiredException(UnauthorizedHouseholdAccessException):
    """Raised when a household member without ADMIN role attempts an administrative operation."""

    pass


class EntityNotFoundApplicationException(ApplicationException):
    """Raised when an expected domain entity does not exist."""

    pass


class HouseholdNotFoundException(EntityNotFoundApplicationException):
    """Raised when the specified household does not exist."""

    pass


class FinancialEntryNotFoundException(EntityNotFoundApplicationException):
    """Raised when the specified financial entry does not exist."""

    pass


class EvidenceNotFoundException(EntityNotFoundApplicationException):
    """Raised when a financial entry has no stored evidence file or the file cannot be located."""

    pass


class DuplicateImportApplicationException(ApplicationException):
    """Raised when an identical receipt/file or already-recorded voucher is uploaded again."""

    pass


class UnreadableReceiptApplicationException(ApplicationException):
    """Raised when an uploaded receipt or document cannot be read or contains an invalid format."""

    pass


def sanitize_import_error_summary(exc: Exception) -> str:
    """Builds a safe, jargon-free Spanish error summary without leaking raw LLM output or internal traces."""
    if isinstance(exc, LLMRateLimitException):
        return "Límite temporal de procesamiento alcanzado. Intenta cargar el archivo nuevamente en unos segundos."
    if isinstance(exc, LLMTimeoutException):
        return "El análisis del archivo tardó demasiado en responder. Puedes intentarlo nuevamente."
    if isinstance(exc, LLMAuthenticationException):
        return "El servicio de análisis no está disponible por un problema de configuración."
    if isinstance(exc, (LLMValidationException, LLMClientErrorException)):
        return "No fue posible interpretar automáticamente el contenido del archivo."
    if isinstance(exc, EmbeddingException):
        return "No fue posible completar el registro de búsqueda del archivo. Puedes volver a intentarlo."
    if isinstance(exc, AIException):
        return "El servicio de análisis no estuvo disponible temporalmente. Puedes volver a intentarlo."
    return "Ocurrió un inconveniente al procesar el archivo. Puedes volver a intentarlo."

class ApplicationException(Exception):
    """Base exception for application layer / use case errors."""
    pass


class UnauthorizedHouseholdAccessException(ApplicationException):
    """Raised when an authenticated user attempts to access a household they do not belong to."""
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


class DuplicateImportApplicationException(ApplicationException):
    """Raised when an identical receipt/file or already-recorded voucher is uploaded again."""
    pass


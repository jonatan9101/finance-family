class DomainException(Exception):
    """Base class for all domain layer exceptions."""
    pass


class InvalidMoneyException(DomainException):
    """Raised when money validation or currency mismatch fails."""
    pass


class InvalidCurrencyException(DomainException):
    """Raised when an unsupported currency code is supplied."""
    pass


class InvalidTransactionDateException(DomainException):
    """Raised when an invalid transaction date is supplied."""
    pass


class InvalidCategoryException(DomainException):
    """Raised when category validation fails."""
    pass


class InvalidSourceReferenceException(DomainException):
    """Raised when source reference validation fails."""
    pass


class InvariantViolationException(DomainException):
    """Raised when an aggregate invariant is violated."""
    pass


class ChannelAlreadyLinkedException(DomainException):
    """Raised when attempting to pair a messaging channel while one is already active or paused."""
    pass

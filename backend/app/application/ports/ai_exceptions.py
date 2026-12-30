class AIException(Exception):
    """Base exception for all AI provider operations."""

    pass


class LLMException(AIException):
    """Base exception for LLM operations."""

    pass


class LLMTimeoutException(LLMException):
    """Raised when an LLM API call times out."""

    pass


class LLMRateLimitException(LLMException):
    """Raised when LLM API rate limits/quota are exceeded."""

    pass


class LLMAuthenticationException(LLMException):
    """Raised when LLM API authentication fails."""

    pass


class LLMValidationException(LLMException):
    """Raised when LLM response does not match the expected JSON or domain schema."""

    pass


class LLMClientErrorException(LLMException):
    """Raised when LLM API rejects the request with a non-retryable 4xx client error."""

    pass


class EmbeddingException(AIException):
    """Base exception for embedding operations."""

    pass


class EmbeddingDimensionMismatchException(EmbeddingException):
    """Raised when embedding vector dimension does not match expected dimension."""

    pass


class EmbeddingClientErrorException(EmbeddingException):
    """Raised when Embedding API rejects the request with a non-retryable 4xx client error."""

    pass

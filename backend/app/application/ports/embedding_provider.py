from typing import List, Protocol


class EmbeddingProvider(Protocol):
    """Port for text embedding generation."""

    @property
    def dimension(self) -> int:
        """Vector dimension (e.g. 1536)."""
        ...

    @property
    def model_name(self) -> str:
        """Model identifier."""
        ...

    @property
    def model_version(self) -> str:
        """Model version."""
        ...

    async def embed(self, texts: List[str]) -> List[List[float]]:
        """Generate embedding vectors for a list of texts."""
        ...

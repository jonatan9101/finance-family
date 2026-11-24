from dataclasses import dataclass
from typing import ClassVar, Set
from backend.app.domain.shared.exceptions import InvalidCategoryException


@dataclass(frozen=True)
class Category:
    """Financial Category Value Object."""

    name: str

    DEFAULT_CATEGORIES: ClassVar[Set[str]] = {
        "Alimentación",
        "Servicios Públicos",
        "Educación",
        "Transporte",
        "Salud",
        "Vivienda",
        "Ocio y Entretenimiento",
        "Ropa y Calzado",
        "Salario e Ingresos",
        "Transferencia",
        "Otros Gastos",
        "Sin Categoría",
    }

    def __post_init__(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise InvalidCategoryException("Category name must be a non-empty string.")
        cleaned = self.name.strip()
        if len(cleaned) < 2 or len(cleaned) > 100:
            raise InvalidCategoryException(
                f"Category name length must be between 2 and 100 characters: '{self.name}'"
            )
        object.__setattr__(self, "name", cleaned)

    def __str__(self) -> str:
        return self.name

    @classmethod
    def uncategorized(cls) -> "Category":
        return cls("Sin Categoría")

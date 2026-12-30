"""Unit tests for RF-08 deterministic substantive message filter."""

import pytest
from backend.app.application.use_cases.channels.substantive_filter import is_substantive_message


@pytest.mark.parametrize(
    "chatter",
    [
        "",
        "   ",
        None,
        "Hola",
        "Hola 👍",
        "Ok",
        "Gracias!",
        "Muchas gracias por todo!! 😊",
        "Buenos días a todos ☀️",
        "Buenas noches familia 🙏",
        "Que descansen 😴",
        "👍👍👍🎉",
        "Sí",
        "<image omitted>",
        "imagen omitida",
        "Un abrazo",
    ],
)
def test_substantive_filter_discards_courtesy_emojis_and_noise(chatter) -> None:
    assert is_substantive_message(chatter) is False


@pytest.mark.parametrize(
    "meaningful",
    [
        "Quedamos en revisar los útiles escolares el sábado",
        "El viernes vence la factura del colegio",
        "Pagué 45.000 mercado",
        "Recibo luz 120000",
        "Comprar pan leche",
        "Revisar presupuesto familiar",
    ],
)
def test_substantive_filter_accepts_meaningful_messages(meaningful: str) -> None:
    assert is_substantive_message(meaningful) is True

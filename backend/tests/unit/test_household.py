import pytest
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import HouseholdStatus
from backend.app.domain.shared.exceptions import InvariantViolationException


def test_create_household() -> None:
    h = Household.create(name="Familia Pérez", creator_user_id="user-1")
    assert h.name == "Familia Pérez"
    assert h.is_member("user-1")
    assert not h.is_member("user-2")
    assert h.status == HouseholdStatus.ACTIVE
    assert h.default_currency.code == "COP"


def test_household_name_cannot_be_empty() -> None:
    with pytest.raises(InvariantViolationException, match="must be a non-empty string"):
        Household.create(name="", creator_user_id="user-1")

    with pytest.raises(InvariantViolationException, match="must be a non-empty string"):
        Household.create(name="   ", creator_user_id="user-1")


def test_add_and_remove_member() -> None:
    h = Household.create(name="Familia Gómez", creator_user_id="user-1")
    h.add_member("user-2")
    assert h.is_member("user-2")
    assert len(h.members) == 2

    h.remove_member("user-2")
    assert not h.is_member("user-2")
    assert len(h.members) == 1


def test_cannot_remove_last_member() -> None:
    h = Household.create(name="Familia Gómez", creator_user_id="user-1")
    with pytest.raises(InvariantViolationException, match="Cannot remove the last member"):
        h.remove_member("user-1")


def test_deactivate_and_activate_household() -> None:
    h = Household.create(name="Familia Ruiz", creator_user_id="user-1")
    h.deactivate()
    assert h.status == HouseholdStatus.INACTIVE

    with pytest.raises(InvariantViolationException, match="Cannot add members to an inactive household"):
        h.add_member("user-2")

    with pytest.raises(InvariantViolationException, match="already inactive"):
        h.deactivate()

    h.activate()
    assert h.status == HouseholdStatus.ACTIVE

"""Contracted block-power selection. No live Informatika call."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from custom_components.mojelektro.moj_elektro_api import select_casovni_bloki
from custom_components.mojelektro.sensor import _legacy_sensors


def _agreement(
    start: str,
    end: str,
    powers: tuple[str, str, str, str, str],
    *,
    method: str | None = "UPORABNIK",
    valid: bool = True,
) -> dict:
    payload: dict = {
        "datumOd": f"{start}T00:00:00Z",
        "datumDo": f"{end}T00:00:00Z",
        "veljavnost": valid,
    }
    if method is not None:
        payload["nacinDolocitve"] = method
    for index, power in enumerate(powers, start=1):
        payload[f"casovniBlok{index}"] = power
    return payload


_DECEMBER = _agreement(
    "2026-12-01",
    "2026-12-31",
    ("3.4", "3.4", "5.0", "5.0", "5.0"),
)
_NEXT_YEAR_ZEROS = _agreement(
    "2027-01-01",
    "2027-12-31",
    ("0.0", "0.0", "0.0", "0.0", "0.0"),
    method="DISTRIBUTER",
)
_SUMMER = _agreement(
    "2026-08-01",
    "2026-11-30",
    ("3.4", "3.4", "3.4", "5.0", "5.0"),
)


def _powers(records: list[dict], today: date) -> dict:
    return select_casovni_bloki(records, today)


def test_last_day_of_agreement_still_counts() -> None:
    powers = _powers([_SUMMER, _DECEMBER, _NEXT_YEAR_ZEROS], date(2026, 12, 31))
    assert powers["casovni_blok_1"] == "3.4"
    assert powers["casovni_blok_3"] == "5.0"


def test_day_after_agreement_keeps_last_positive_user_powers() -> None:
    powers = _powers([_SUMMER, _DECEMBER, _NEXT_YEAR_ZEROS], date(2027, 1, 1))
    assert powers["casovni_blok_1"] == "3.4"
    assert powers["casovni_blok_3"] == "5.0"


def test_new_positive_agreement_replaces_the_previous_one() -> None:
    next_year = _agreement(
        "2027-01-01",
        "2027-12-31",
        ("4.0", "4.0", "6.0", "6.0", "6.0"),
    )
    powers = _powers([_DECEMBER, next_year], date(2027, 1, 1))
    assert powers["casovni_blok_1"] == "4.0"
    assert powers["casovni_blok_3"] == "6.0"


def test_agreement_that_has_not_started_is_ignored() -> None:
    powers = _powers([_SUMMER, _DECEMBER], date(2026, 8, 15))
    assert powers["casovni_blok_3"] == "3.4"


def test_invalid_agreement_is_ignored() -> None:
    invalid = _agreement(
        "2026-12-01",
        "2026-12-31",
        ("9.0", "9.0", "9.0", "9.0", "9.0"),
        valid=False,
    )
    powers = _powers([invalid, _DECEMBER], date(2026, 12, 31))
    assert powers["casovni_blok_1"] == "3.4"


def test_missing_method_still_matches_on_the_last_day() -> None:
    current = _agreement(
        "2025-02-01",
        "2025-12-31",
        ("6.0", "6.0", "10.0", "13.0", "17.0"),
        method=None,
    )
    nxt = _agreement(
        "2026-01-01",
        "2026-12-31",
        ("5.2", "6.4", "9.4", "11.1", "11.1"),
        method=None,
    )
    assert _powers([current, nxt], date(2025, 12, 31))["casovni_blok_3"] == "10.0"
    assert _powers([current, nxt], date(2026, 1, 1))["casovni_blok_1"] == "5.2"


def test_positive_distributor_agreement_is_used_when_it_is_the_only_one() -> None:
    distributor = _agreement(
        "2026-01-01",
        "2026-12-31",
        ("2.0", "2.0", "4.0", "4.0", "4.0"),
        method="DISTRIBUTER",
    )
    powers = _powers([distributor], date(2026, 6, 1))
    assert powers["casovni_blok_1"] == "2.0"


def test_all_zero_agreements_publish_nothing() -> None:
    assert _powers([_NEXT_YEAR_ZEROS], date(2027, 6, 1)) == {}


def test_malformed_rows_are_skipped() -> None:
    assert select_casovni_bloki(None, date(2026, 12, 31)) == {}
    assert (
        select_casovni_bloki(
            [None, {"veljavnost": True, "datumOd": "not-a-date"}],
            date(2026, 12, 31),
        )
        == {}
    )


def test_latest_start_wins_when_two_agreements_cover_today() -> None:
    earlier = _agreement(
        "2026-01-01",
        "2026-12-31",
        ("1.0", "1.0", "1.0", "1.0", "1.0"),
    )
    later = _agreement(
        "2026-06-01",
        "2026-12-31",
        ("8.0", "8.0", "8.0", "8.0", "8.0"),
    )
    powers = _powers([earlier, later], date(2026, 7, 1))
    assert powers["casovni_blok_1"] == "8.0"


def test_legacy_sensors_include_block_powers_missing_from_the_payload() -> None:
    coordinator = MagicMock()
    coordinator.data = {"daily_input": "1.0"}
    hass = MagicMock()
    hass.states.async_entity_ids.return_value = []
    sensors = _legacy_sensors(coordinator, "entry-1", "12-345", hass)
    names = [sensor.measurement_name for sensor in sensors]
    assert names[0] == "daily_input"
    for index in range(1, 6):
        assert f"casovni_blok_{index}" in names


def test_block_sensor_keeps_last_power_when_the_payload_omits_it() -> None:
    coordinator = MagicMock()
    coordinator.data = {}
    hass = MagicMock()
    hass.states.async_entity_ids.return_value = []
    sensor = _legacy_sensors(
        MagicMock(data={"casovni_blok_2": "3.4"}),
        "entry-1",
        "12-345",
        hass,
    )[0]
    assert sensor.state == 3.4
    sensor.coordinator = coordinator
    assert sensor.state == 3.4

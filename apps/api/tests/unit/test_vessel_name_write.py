"""Vessel name writes keep the Hungarian search name canonical."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from duna.services.vessel_service import upsert_vessel_name


@pytest.mark.asyncio
async def test_hungarian_name_updates_search_name_and_generates_stable_slug():
    session = AsyncMock()
    existing_result = MagicMock()
    existing_result.first.return_value = None
    vessel_result = MagicMock()
    vessel_result.one.return_value = SimpleNamespace(id=7, slug=None, mmsi=123456789)
    session.execute.side_effect = [
        existing_result,
        MagicMock(),
        MagicMock(),
        vessel_result,
        MagicMock(),
    ]

    result = await upsert_vessel_name(session, 7, "hu", "Őrség Hajó")

    assert result.vessel_id == 7
    assert result.slug == "orseg-hajo"
    assert result.created is True
    assert session.execute.await_count == 5
    search_name_update = session.execute.await_args_list[2].args[0]
    assert "sort_name" in str(search_name_update)
    assert search_name_update.compile().params["sort_name"] == "orseg hajo"
    slug_update = session.execute.await_args_list[4].args[0]
    assert "slug" in str(slug_update)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_non_hungarian_name_does_not_change_search_name_or_slug():
    session = AsyncMock()
    existing_result = MagicMock()
    existing_result.first.return_value = SimpleNamespace(vessel_id=7)
    vessel_result = MagicMock()
    vessel_result.one.return_value = SimpleNamespace(id=7, slug="orseg-hajo", mmsi=123456789)
    session.execute.side_effect = [existing_result, MagicMock(), vessel_result]

    result = await upsert_vessel_name(session, 7, "en", "Orseg Ship")

    assert result.vessel_id == 7
    assert result.slug == "orseg-hajo"
    assert result.created is False
    assert session.execute.await_count == 3
    assert all("sort_name" not in str(call.args[0]) for call in session.execute.await_args_list)
    session.commit.assert_awaited_once()

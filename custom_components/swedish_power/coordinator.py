"""Read-only 15-minute Statnett data coordinator for Sweden."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from typing import Any

from aiohttp import ClientSession
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DOMAIN,
    FLOWS_PATH,
    PRODUCTION_PATH,
    REQUEST_TIMEOUT_SECONDS,
    SOURCE_URL,
    UPDATE_INTERVAL,
)
from .model import ProductionSnapshot, RawFlow, parse_flows, parse_production
from .quality import QualityAssessment, assess_production_quality

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SwedishPowerData:
    """Current national readings, plus optional raw flow diagnostics."""

    production: ProductionSnapshot
    raw_flows: tuple[RawFlow, ...]
    flow_error: str | None = None
    assessments: dict[str, QualityAssessment] = field(default_factory=dict)


class SwedishPowerCoordinator(DataUpdateCoordinator[SwedishPowerData]):
    """Fetch and normalize only Statnett's Sweden-relevant information."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self._session: ClientSession = async_get_clientsession(hass)
        self.last_attempt_at: datetime | None = None
        self.last_success_at: datetime | None = None
        self.last_error_kind: str | None = None
        self.last_trusted_measured_at: dict[str, datetime] = {}

    async def _async_get_json(self, path: str) -> Any:
        """Fetch a single JSON object/array with bounded timeout."""
        url = f"{SOURCE_URL}{path}"
        async with asyncio.timeout(REQUEST_TIMEOUT_SECONDS):
            async with self._session.get(
                url,
                headers={"Accept": "application/json", "User-Agent": "HA-SwedishPower/2026.11.0b2"},
            ) as response:
                response.raise_for_status()
                if "json" not in response.content_type.lower():
                    raise ValueError("Statnett response is not JSON")
                return await response.json()

    async def _async_update_data(self) -> SwedishPowerData:
        """Refresh country metrics; optional flow failure does not lose MW data."""
        self.last_attempt_at = datetime.now(timezone.utc)
        production_result, flows_result = await asyncio.gather(
            self._async_get_json(PRODUCTION_PATH),
            self._async_get_json(FLOWS_PATH),
            return_exceptions=True,
        )
        if isinstance(production_result, BaseException):
            if isinstance(production_result, asyncio.CancelledError):
                raise production_result
            self.last_error_kind = type(production_result).__name__
            raise UpdateFailed(
                f"Statnett production request failed: {type(production_result).__name__}"
            ) from production_result

        now = datetime.now(timezone.utc)
        try:
            production = parse_production(production_result, now=now)
        except (ValueError, TypeError) as err:
            self.last_error_kind = "UnexpectedProductionResponse"
            raise UpdateFailed("Unexpected Statnett production response") from err

        flows: tuple[RawFlow, ...] = ()
        flow_error: str | None = None
        if isinstance(flows_result, BaseException):
            if isinstance(flows_result, asyncio.CancelledError):
                raise flows_result
            flow_error = type(flows_result).__name__
        else:
            try:
                flows = parse_flows(flows_result, now=now)
            except (ValueError, TypeError) as err:
                flow_error = type(err).__name__
        if flow_error:
            _LOGGER.warning("Optional Statnett flow update unavailable (%s)", flow_error)

        prior = self.data
        assessments = assess_production_quality(
            production,
            prior.production if prior else None,
            prior.assessments if prior else None,
        )
        for key, reading in production.readings.items():
            if reading.quality == "valid" and reading.measured_at and not assessments[key].warnings:
                self.last_trusted_measured_at[key] = reading.measured_at
        self.last_success_at = now
        self.last_error_kind = None
        return SwedishPowerData(
            production=production,
            raw_flows=flows,
            flow_error=flow_error,
            assessments=assessments,
        )

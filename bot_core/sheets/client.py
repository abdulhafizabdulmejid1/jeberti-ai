from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote

import httpx

from bot_core.config.settings import Settings
from bot_core.sheets.parser import (
    TAB_PAYMENTS,
    TAB_REPORTS,
    TAB_STUDENTS,
    TAB_SUMMARY,
    parse_workbook_tabs,
)

logger = logging.getLogger(__name__)

ALL_TABS = [TAB_SUMMARY, TAB_STUDENTS, TAB_PAYMENTS, TAB_REPORTS]


class GoogleSheetsClient:
    """
    Live Google Sheets reader.
    Mode 1 (Preferred): Google Sheets API v4 with Service Account credentials.
    Mode 2 (Fallback):  Public read-only gviz CSV export for viewer-shared sheets.
    Never modifies the spreadsheet or overwrites formulas.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.sheet_id = settings.google_sheet_id
        self._creds = None
        self._auth_mode = "public_csv"
        self._init_credentials()

    def _init_credentials(self) -> None:
        try:
            from google.oauth2 import service_account  # type: ignore

            scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
            if self.settings.google_service_account_json:
                info = json.loads(self.settings.google_service_account_json)
                self._creds = service_account.Credentials.from_service_account_info(info, scopes=scopes)
                self._auth_mode = "service_account"
            elif self.settings.google_service_account_file:
                p = Path(self.settings.google_service_account_file)
                if p.exists():
                    self._creds = service_account.Credentials.from_service_account_file(str(p), scopes=scopes)
                    self._auth_mode = "service_account"
        except Exception as exc:
            logger.warning("Service account credentials not loaded (%s); using public CSV fallback.", exc)
            self._creds = None
            self._auth_mode = "public_csv"

    @property
    def auth_mode(self) -> str:
        return self._auth_mode

    def _get_access_token(self) -> str:
        from google.auth.transport.requests import Request  # type: ignore

        if not self._creds.valid:
            self._creds.refresh(Request())
        return str(self._creds.token)

    async def fetch_tab_values(self, client: httpx.AsyncClient, tab_name: str) -> List[List[Any]]:
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                if self._creds is not None:
                    token = self._get_access_token()
                    rng = quote(f"'{tab_name}'!A1:R200", safe="")
                    url = f"https://sheets.googleapis.com/v4/spreadsheets/{self.sheet_id}/values/{rng}?valueRenderOption=FORMATTED_VALUE"
                    resp = await client.get(url, headers={"Authorization": f"Bearer {token}"})
                    resp.raise_for_status()
                    return resp.json().get("values", [])

                # Public viewer-shared CSV fallback
                url = (
                    f"https://docs.google.com/spreadsheets/d/{self.sheet_id}"
                    f"/gviz/tq?tqx=out:csv&sheet={quote(tab_name, safe='')}"
                )
                resp = await client.get(url, follow_redirects=True)
                resp.raise_for_status()
                text = resp.text
                if text.lstrip().startswith("<!DOCTYPE html") or "<html" in text[:200].lower():
                    raise RuntimeError(
                        "Google Sheet returned an HTML login page. Share the sheet as 'Anyone with the link can view' or configure a Service Account."
                    )
                reader = csv.reader(io.StringIO(text))
                return [row for row in reader]
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(0.7 * (2 ** attempt))
                    continue
                raise
        raise last_exc or RuntimeError(f"Failed fetching tab {tab_name}")

    async def fetch_all(self) -> Dict[str, Any]:
        raw_tabs: Dict[str, List[List[Any]]] = {}
        async with httpx.AsyncClient(timeout=20.0) as client:
            for tab in ALL_TABS:
                try:
                    raw_tabs[tab] = await self.fetch_tab_values(client, tab)
                except Exception as exc:
                    logger.warning("Failed to fetch tab '%s': %s", tab, exc)
                    if tab == TAB_SUMMARY:
                        raise
                    raw_tabs[tab] = []
        parsed = parse_workbook_tabs(raw_tabs)
        parsed["auth_mode"] = self._auth_mode
        return parsed

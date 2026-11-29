from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Dict, List, Optional
from playwright.sync_api import sync_playwright

TARGET_URL = "https://resultados.29neleccionesgenerales.es/escrutinio/congreso"
_PLAYWRIGHT_READY = False


def ensure_playwright_browser(timeout_sec: int = 300) -> None:
    global _PLAYWRIGHT_READY
    if _PLAYWRIGHT_READY:
        return

    cache_root = Path(
        os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH",
            Path.home() / ".cache" / "ms-playwright",
        )
    )
    has_chromium = cache_root.exists() and any(
        entry.is_dir() and "chromium" in entry.name.lower()
        for entry in cache_root.iterdir()
    )

    if not has_chromium:
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
            timeout=timeout_sec,
        )

    _PLAYWRIGHT_READY = True


def normalize_party_name(raw_name: str) -> str:
    cleaned = " ".join(raw_name.upper().strip().split())
    aliases = {
        "COMPROMÍS-SUMAR": "FRENTE AMPLIO-COMPROMÍS",
        "SUMAR-COMPROMÍS": "FRENTE AMPLIO-COMPROMÍS",
        "FRENTE AMPLIO COMPROMIS": "FRENTE AMPLIO-COMPROMÍS",
        "FRENTE AMPLIO-COMPROMIS": "FRENTE AMPLIO-COMPROMÍS",
        "PODEMOS-IU": "PODEMOS",
        "EUSKAL HERRIA BILDU": "EH BILDU",
        "PNV": "EAJ-PNV",
        "COALICION CANARIA": "CC",
    }
    return aliases.get(cleaned, cleaned)


def _extract_from_json_payloads(payloads: List[Any]) -> Dict[str, Any]:
    provinces: Dict[str, Any] = {}
    national_scrutiny_pct: Optional[float] = None

    def walk(obj: Any) -> None:
        nonlocal national_scrutiny_pct
        if isinstance(obj, dict):
            name = obj.get("nombre") or obj.get("provincia") or obj.get("name")
            escrutado = (
                obj.get("escrutado")
                or obj.get("porcentajeEscrutado")
                or obj.get("scrutinyPct")
            )
            parties = obj.get("partidos") or obj.get("candidaturas") or obj.get("parties")

            if isinstance(escrutado, (int, float)) and national_scrutiny_pct is None:
                national_scrutiny_pct = float(escrutado)

            if isinstance(name, str) and isinstance(parties, list) and len(parties) > 0:
                party_votes: Dict[str, float] = {}
                for item in parties:
                    if isinstance(item, dict):
                        p_name = item.get("siglas") or item.get("nombre") or item.get("name") or ""
                        votes = item.get("votos") or item.get("votes") or 0
                        if p_name:
                            norm = normalize_party_name(str(p_name))
                            party_votes[norm] = party_votes.get(norm, 0.0) + float(votes or 0)
                if party_votes:
                    provinces[name.strip()] = {
                        "scrutiny_pct": float(escrutado) if isinstance(escrutado, (int, float)) else None,
                        "turnout_pct": obj.get("participacion") or obj.get("turnoutPct"),
                        "votes": party_votes,
                    }

            for val in obj.values():
                walk(val)
        elif isinstance(obj, list):
            for elem in obj:
                walk(elem)

    for payload in payloads:
        walk(payload)

    return {
        "national_scrutiny_pct": national_scrutiny_pct,
        "provinces": provinces,
    }


def fetch_live_scrutiny(timeout_ms: int = 60000) -> Dict[str, Any]:
    ensure_playwright_browser()
    captured_json: List[Any] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = context.new_page()
        page.set_default_timeout(timeout_ms)

        def handle_response(response: Any) -> None:
            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type or response.url.endswith(".json"):
                try:
                    captured_json.append(response.json())
                except Exception:
                    pass

        page.on("response", handle_response)
        page.goto(TARGET_URL, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(4000)

        for selector in [
            "button:has-text('Territorios')",
            "a:has-text('Territorios')",
            "[role='tab']:has-text('Territorios')",
        ]:
            loc = page.locator(selector).first
            if loc.count() > 0:
                try:
                    loc.click(timeout=5000)
                    page.wait_for_timeout(1500)
                    break
                except Exception:
                    pass

        for selector in [
            "button:has-text('Provincias')",
            "a:has-text('Provincias')",
            "[role='tab']:has-text('Provincias')",
        ]:
            loc = page.locator(selector).first
            if loc.count() > 0:
                try:
                    loc.click(timeout=5000)
                    page.wait_for_timeout(2000)
                    break
                except Exception:
                    pass

        body_text = page.inner_text("body")
        browser.close()

    parsed = _extract_from_json_payloads(captured_json)
    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "source_url": TARGET_URL,
        "json_payload_count": len(captured_json),
        "national_scrutiny_pct": parsed["national_scrutiny_pct"],
        "provinces": parsed["provinces"],
        "dom_sample": body_text[:1500],
    }


def save_snapshot(snapshot: Dict[str, Any], snapshots_dir: Path) -> Path:
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_file = snapshots_dir / f"snapshot_{stamp}.json"
    out_file.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_file
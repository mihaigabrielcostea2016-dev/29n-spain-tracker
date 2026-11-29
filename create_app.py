from pathlib import Path
import json


def build_project(base_dir: Path) -> Path:
    project_root = base_dir / "spain_29n_tracker"

    seats_2026 = {
        "total_seats": 350,
        "majority_threshold": 176,
        "electoral_threshold_pct": 3.0,
        "provinces": {
            "Madrid": 38,
            "Barcelona": 32,
            "Valencia": 16,
            "Alicante": 12,
            "Sevilla": 12,
            "Málaga": 11,
            "Murcia": 10,
            "Cádiz": 8,
            "Asturias": 7,
            "Islas Baleares": 8,
            "Las Palmas": 8,
            "A Coruña": 7,
            "Vizcaya": 8,
            "Granada": 7,
            "Pontevedra": 7,
            "Santa Cruz de Tenerife": 7,
            "Zaragoza": 7,
            "Almería": 6,
            "Córdoba": 6,
            "Girona": 6,
            "Guipúzcoa": 6,
            "Tarragona": 6,
            "Toledo": 6,
            "Badajoz": 5,
            "Cantabria": 5,
            "Castellón": 5,
            "Ciudad Real": 5,
            "Huelva": 5,
            "Jaén": 5,
            "León": 4,
            "Navarra": 5,
            "Valladolid": 5,
            "Álava": 4,
            "Albacete": 4,
            "Burgos": 4,
            "Cáceres": 4,
            "Lugo": 4,
            "Ourense": 4,
            "Salamanca": 4,
            "Ávila": 3,
            "Cuenca": 3,
            "Guadalajara": 3,
            "Huesca": 3,
            "La Rioja": 4,
            "Lleida": 4,
            "Palencia": 3,
            "Segovia": 3,
            "Soria": 2,
            "Teruel": 3,
            "Zamora": 3,
            "Ceuta": 1,
            "Melilla": 1,
        },
    }

    party_mapping = {
        "tracked_2026_parties": [
            "PP",
            "PSOE",
            "VOX",
            "FRENTE AMPLIO",
            "FRENTE AMPLIO-COMPROMÍS",
            "FRENTE AMPLI",
            "PODEMOS",
            "ERC",
            "JUNTS",
            "EH BILDU",
            "EAJ-PNV",
            "BNG",
            "CC",
            "UPN",
        ],
        "sumar_split_priors": {
            "PODEMOS": 0.01,
            "FRENTE AMPLIO-COMPROMÍS": 0.04,
            "FRENTE AMPLI": 0.03,
            "FRENTE AMPLIO": 0.92,
        },
    }

    results_2023 = {
        "national_turnout_2023": 70.39,
        "provinces": {
            "Madrid": {
                "turnout_2023": 72.5,
                "valid_votes_2023": 3650000,
                "votes_2023": {
                    "PP": 1480000,
                    "PSOE": 1030000,
                    "SUMAR": 565000,
                    "VOX": 510000,
                },
            },
            "Barcelona": {
                "turnout_2023": 66.0,
                "valid_votes_2023": 2750000,
                "votes_2023": {
                    "PSOE": 950000,
                    "SUMAR": 430000,
                    "PP": 370000,
                    "ERC": 360000,
                    "JUNTS": 310000,
                    "VOX": 210000,
                },
            },
            "Cádiz": {
                "turnout_2023": 64.2,
                "valid_votes_2023": 640000,
                "votes_2023": {
                    "PP": 230000,
                    "PSOE": 210000,
                    "VOX": 95000,
                    "SUMAR": 75000,
                },
            },
        },
    }

    dhondt_code = """from typing import Dict, List, Tuple


def allocate_dhondt(
    votes_by_party: Dict[str, float],
    seats: int,
    threshold_pct: float = 3.0,
) -> Tuple[Dict[str, int], List[Tuple[str, float, float]]]:
    total_valid = sum(v for v in votes_by_party.values() if v > 0)
    if seats <= 0 or total_valid <= 0:
        return ({k: 0 for k in votes_by_party}, [])

    min_votes = total_valid * (threshold_pct / 100.0)
    eligible = {p: float(v) for p, v in votes_by_party.items() if v >= min_votes}
    allocated = {p: 0 for p in votes_by_party}

    quotients: List[Tuple[float, str, int]] = []
    for party, v in eligible.items():
        for divisor in range(1, seats + 1):
            quotients.append((v / divisor, party, divisor))

    quotients.sort(key=lambda item: (-item[0], -eligible.get(item[1], 0.0), item[1]))

    for idx in range(min(seats, len(quotients))):
        _, party, _ = quotients[idx]
        allocated[party] += 1

    last_won_q = quotients[seats - 1][0] if len(quotients) >= seats and seats > 0 else 0.0
    next_q = quotients[seats][0] if len(quotients) > seats else 0.0
    borderline: List[Tuple[str, float, float]] = []
    for q_val, party, _ in quotients[max(0, seats - 2) : min(len(quotients), seats + 3)]:
        gap_votes = abs(q_val - (next_q if q_val >= last_won_q else last_won_q))
        borderline.append((party, round(q_val, 1), round(gap_votes, 1)))

    return allocated, borderline
"""

    scraper_code = """from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
from playwright.sync_api import sync_playwright

TARGET_URL = "https://resultados.29neleccionesgenerales.es/escrutinio/congreso"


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


def fetch_live_scrutiny(timeout_ms: int = 25000) -> Dict[str, Any]:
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
        page.goto(TARGET_URL, wait_until="networkidle")

        for selector in [
            "button:has-text('Territorios')",
            "a:has-text('Territorios')",
            "[role='tab']:has-text('Territorios')",
        ]:
            loc = page.locator(selector).first
            if loc.count() > 0:
                try:
                    loc.click(timeout=4000)
                    page.wait_for_timeout(1200)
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
                    loc.click(timeout=4000)
                    page.wait_for_timeout(1500)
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
"""

    model_code = """from typing import Any, Dict, List
from src.dhondt import allocate_dhondt


def _shrinkage_weight(scrutiny_pct: float) -> float:
    clamped = max(0.0, min(100.0, scrutiny_pct))
    return clamped / (clamped + 25.0)


def run_variant_b_prediction(
    live_snapshot: Dict[str, Any],
    seats_cfg: Dict[str, Any],
    results_2023_cfg: Dict[str, Any],
    party_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    provinces_seats: Dict[str, int] = seats_cfg["provinces"]
    threshold_pct: float = float(seats_cfg.get("electoral_threshold_pct", 3.0))
    tracked_parties: List[str] = party_cfg["tracked_2026_parties"]
    split_priors: Dict[str, float] = party_cfg.get(
        "sumar_split_priors",
        {
            "PODEMOS": 0.01,
            "FRENTE AMPLIO-COMPROMÍS": 0.04,
            "FRENTE AMPLI": 0.03,
            "FRENTE AMPLIO": 0.92,
        },
    )

    live_provs: Dict[str, Any] = live_snapshot.get("provinces", {})
    hist_provs: Dict[str, Any] = results_2023_cfg.get("provinces", {})
    default_turnout_2023: float = float(results_2023_cfg.get("national_turnout_2023", 70.39))

    national_projected_votes: Dict[str, float] = {p: 0.0 for p in tracked_parties}
    national_seats: Dict[str, int] = {p: 0 for p in tracked_parties}
    province_outputs: Dict[str, Any] = {}
    all_borderline: List[Dict[str, Any]] = []
    scrutiny_values: List[float] = []

    for prov_name, seat_count in provinces_seats.items():
        hist = hist_provs.get(prov_name, {})
        hist_votes: Dict[str, float] = {
            k.upper(): float(v) for k, v in hist.get("votes_2023", {}).items()
        }
        hist_valid: float = float(hist.get("valid_votes_2023", sum(hist_votes.values()) or 100000.0))
        hist_turnout: float = float(hist.get("turnout_2023", default_turnout_2023))

        live = live_provs.get(prov_name, {})
        live_votes: Dict[str, float] = {
            k.upper(): float(v) for k, v in live.get("votes", {}).items()
        }
        scrutiny_pct = float(live.get("scrutiny_pct") or 0.0)
        if scrutiny_pct > 0:
            scrutiny_values.append(scrutiny_pct)

        live_turnout = live.get("turnout_pct")
        turnout_delta_factor = 1.0
        if isinstance(live_turnout, (int, float)) and hist_turnout > 0:
            turnout_delta_factor = max(0.75, min(1.30, float(live_turnout) / hist_turnout))

        w = _shrinkage_weight(scrutiny_pct)
        observed_total = sum(live_votes.values())

        baseline_shares: Dict[str, float] = {p: 0.0 for p in tracked_parties}
        hist_sum = sum(hist_votes.values()) or 1.0
        for h_party, h_val in hist_votes.items():
            share = h_val / hist_sum
            if h_party == "SUMAR":
                for target_p, weight in split_priors.items():
                    if target_p in baseline_shares:
                        baseline_shares[target_p] += share * weight
            elif h_party in baseline_shares:
                baseline_shares[h_party] += share

        observed_shares: Dict[str, float] = {
            p: (live_votes[p] / observed_total) if (observed_total > 0 and p in live_votes) else 0.0
            for p in tracked_parties
        }

        podemos_prior = float(split_priors.get("PODEMOS", 0.01))
        blended_shares: Dict[str, float] = {}
        for p in tracked_parties:
            if p == "PODEMOS":
                blended_shares[p] = min(
                    0.015,
                    max(0.005, (1.0 - w) * podemos_prior + w * observed_shares[p]),
                )
            else:
                blended_shares[p] = (1.0 - w) * baseline_shares[p] + w * observed_shares[p]

        share_sum = sum(blended_shares.values()) or 1.0
        for p in blended_shares:
            blended_shares[p] /= share_sum

        projected_valid_votes = hist_valid * turnout_delta_factor
        projected_votes_prov = {
            p: blended_shares[p] * projected_valid_votes for p in tracked_parties
        }

        prov_seats, borderline = allocate_dhondt(
            projected_votes_prov, seats=seat_count, threshold_pct=threshold_pct
        )

        for p in tracked_parties:
            national_projected_votes[p] += projected_votes_prov[p]
            national_seats[p] += prov_seats.get(p, 0)

        for party, q_val, gap in borderline:
            all_borderline.append(
                {
                    "province": prov_name,
                    "party": party,
                    "quotient": q_val,
                    "gap_votes": gap,
                }
            )

        province_outputs[prov_name] = {
            "seats": seat_count,
            "scrutiny_pct": scrutiny_pct,
            "turnout_delta_factor": round(turnout_delta_factor, 4),
            "projected_shares_pct": {
                p: round(blended_shares[p] * 100.0, 2) for p in tracked_parties
            },
            "projected_seats": prov_seats,
        }

    total_nat_votes = sum(national_projected_votes.values()) or 1.0
    national_shares_pct = {
        p: round((national_projected_votes[p] / total_nat_votes) * 100.0, 2)
        for p in tracked_parties
    }

    avg_scrutiny = (
        live_snapshot.get("national_scrutiny_pct")
        if isinstance(live_snapshot.get("national_scrutiny_pct"), (int, float))
        else (round(sum(scrutiny_values) / len(scrutiny_values), 2) if scrutiny_values else 0.0)
    )

    all_borderline.sort(key=lambda item: item["gap_votes"])

    return {
        "timestamp_utc": live_snapshot.get("timestamp_utc"),
        "scrutiny_pct": avg_scrutiny,
        "national_shares_pct": national_shares_pct,
        "national_seats": national_seats,
        "majority_threshold": seats_cfg.get("majority_threshold", 176),
        "closest_seats": all_borderline[:10],
        "provinces": province_outputs,
    }
"""

    viz_code = """from pathlib import Path
from typing import Any, Dict
import json
import pandas as pd
import plotly.graph_objects as go


def update_outputs_and_chart(
    prediction: Dict[str, Any],
    summary_path: Path,
    chart_html_path: Path,
    history_csv_path: Path,
) -> None:
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    chart_html_path.parent.mkdir(parents=True, exist_ok=True)
    history_csv_path.parent.mkdir(parents=True, exist_ok=True)

    summary_path.write_text(json.dumps(prediction, indent=2, ensure_ascii=False), encoding="utf-8")

    row: Dict[str, Any] = {
        "timestamp_utc": prediction.get("timestamp_utc", ""),
        "scrutiny_pct": prediction.get("scrutiny_pct", 0.0),
    }
    for party, pct in prediction.get("national_shares_pct", {}).items():
        row[f"{party}_pct"] = pct
    for party, seats in prediction.get("national_seats", {}).items():
        row[f"{party}_seats"] = seats

    if history_csv_path.exists():
        df = pd.concat([pd.read_csv(history_csv_path), pd.DataFrame([row])], ignore_index=True)
    else:
        df = pd.DataFrame([row])

    df.to_csv(history_csv_path, index=False)

    fig = go.Figure()
    x_axis = df["scrutiny_pct"] if df["scrutiny_pct"].nunique() > 1 else df.index + 1
    x_label = "Scrutiny (%)" if df["scrutiny_pct"].nunique() > 1 else "Snapshot #"

    pct_cols = [c for c in df.columns if c.endswith("_pct")]
    for col in pct_cols:
        label = col.replace("_pct", "")
        fig.add_trace(
            go.Scatter(
                x=x_axis,
                y=df[col],
                mode="lines+markers",
                name=label,
            )
        )

    fig.update_layout(
        title="29N Spain Election - National Vote Share Tracking (%)",
        xaxis_title=x_label,
        yaxis_title="Projected Vote Share (%)",
        template="plotly_dark",
        hovermode="x unified",
    )
    fig.write_html(str(chart_html_path))


def print_console_report(prediction: Dict[str, Any]) -> None:
    print("\n" + "=" * 72)
    print(f"UTC: {prediction.get('timestamp_utc')} | Scrutiny: {prediction.get('scrutiny_pct')}%")
    print("-" * 72)
    shares = prediction.get("national_shares_pct", {})
    seats = prediction.get("national_seats", {})
    print(f"{'PARTY':<26} {'EST %':>8} {'EST SEATS':>10}")
    for party in shares:
        print(f"{party:<26} {shares[party]:>7.2f}% {seats.get(party, 0):>10}")
    print("-" * 72)
    total_seats = sum(seats.values())
    print(
        f"Total projected seats: {total_seats} / 350 "
        f"(Majority: {prediction.get('majority_threshold', 176)})"
    )
    print("=" * 72)
"""

    main_code = """from pathlib import Path
import json
import time
from src.model_variant_b import run_variant_b_prediction
from src.scraper import fetch_live_scrutiny, save_snapshot
from src.viz import print_console_report, update_outputs_and_chart

BASE_DIR = Path(__file__).resolve().parent.parent
INTERVAL_SECONDS = 180


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run_once() -> None:
    seats_cfg = load_json(BASE_DIR / "config" / "seats_2026.json")
    party_cfg = load_json(BASE_DIR / "config" / "party_mapping.json")
    hist_cfg = load_json(BASE_DIR / "config" / "results_2023.json")

    snapshot = fetch_live_scrutiny()
    save_snapshot(snapshot, BASE_DIR / "data" / "snapshots")

    prediction = run_variant_b_prediction(snapshot, seats_cfg, hist_cfg, party_cfg)
    print_console_report(prediction)

    update_outputs_and_chart(
        prediction=prediction,
        summary_path=BASE_DIR / "output" / "latest_summary.json",
        chart_html_path=BASE_DIR / "output" / "tracking_procente.html",
        history_csv_path=BASE_DIR / "data" / "snapshots" / "tracking_history.csv",
    )


def main() -> None:
    while True:
        try:
            run_once()
        except Exception as exc:
            print(f"[ERROR] Cycle failed: {exc}")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
"""

    requirements_txt = "playwright>=1.48.0\npandas>=2.2.0\nnumpy>=1.26.0\nplotly>=5.24.0\n"
    gitignore_txt = (
        ".venv/\n__pycache__/\n*.pyc\n"
        "data/snapshots/*.json\ndata/snapshots/*.csv\n"
        "output/*.html\noutput/*.json\n"
    )
    readme_txt = "# 29N Spain Election Live Tracker\n\nRun: `python -m src.main`\n"

    files = {
        "requirements.txt": requirements_txt,
        ".gitignore": gitignore_txt,
        "README.md": readme_txt,
        "config/seats_2026.json": json.dumps(seats_2026, indent=2, ensure_ascii=False),
        "config/party_mapping.json": json.dumps(party_mapping, indent=2, ensure_ascii=False),
        "config/results_2023.json": json.dumps(results_2023, indent=2, ensure_ascii=False),
        "src/__init__.py": "",
        "src/dhondt.py": dhondt_code,
        "src/scraper.py": scraper_code,
        "src/model_variant_b.py": model_code,
        "src/viz.py": viz_code,
        "src/main.py": main_code,
    }

    for rel_path, content in files.items():
        target = project_root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    return project_root


if __name__ == "__main__":
    out = build_project(Path(__file__).resolve().parent)
    print(f"PROJECT CREATED SUCCESSFULLY AT: {out}")
from pathlib import Path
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

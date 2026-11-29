from pathlib import Path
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

    summary_path.write_text(
        json.dumps(prediction, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    row: Dict[str, Any] = {
        "timestamp_utc": prediction.get("timestamp_utc", ""),
        "scrutiny_pct": prediction.get("scrutiny_pct", 0.0),
    }
    for party, pct in prediction.get("national_shares_pct", {}).items():
        row[f"{party}_pct"] = pct
    for party, seats in prediction.get("national_seats", {}).items():
        row[f"{party}_seats"] = seats

    if history_csv_path.exists():
        df = pd.concat(
            [pd.read_csv(history_csv_path), pd.DataFrame([row])], ignore_index=True
        )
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
    sep_eq = "=" * 72
    sep_dash = "-" * 72
    print("\n" + sep_eq)
    print(f"UTC: {prediction.get('timestamp_utc')} | Scrutiny: {prediction.get('scrutiny_pct')}%")
    print(sep_dash)
    shares = prediction.get("national_shares_pct", {})
    seats = prediction.get("national_seats", {})
    print(f"{'PARTY':<26} {'EST %':>8} {'EST SEATS':>10}")
    for party in shares:
        print(f"{party:<26} {shares[party]:>7.2f}% {seats.get(party, 0):>10}")
    print(sep_dash)
    total_seats = sum(seats.values())
    print(
        f"Total projected seats: {total_seats} / 350 "
        f"(Majority: {prediction.get('majority_threshold', 176)})"
    )
    print(sep_eq)
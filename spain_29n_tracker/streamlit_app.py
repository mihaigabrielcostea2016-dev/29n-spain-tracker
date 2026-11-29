from datetime import datetime, timezone
import json
from pathlib import Path
import time
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.model_variant_b import run_variant_b_prediction
from src.scraper import fetch_live_scrutiny, save_snapshot
from src.viz import update_outputs_and_chart

BASE_DIR = Path(__file__).resolve().parent
HISTORY_CSV = BASE_DIR / "data" / "snapshots" / "tracking_history.csv"
SUMMARY_JSON = BASE_DIR / "output" / "latest_summary.json"
CHART_HTML = BASE_DIR / "output" / "tracking_procente.html"

st.set_page_config(page_title="29N Spain Election Tracker", layout="wide")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def run_cycle_and_save() -> dict:
    seats_cfg = load_json(BASE_DIR / "config" / "seats_2026.json")
    party_cfg = load_json(BASE_DIR / "config" / "party_mapping.json")
    hist_cfg = load_json(BASE_DIR / "config" / "results_2023.json")

    snapshot = fetch_live_scrutiny()
    save_snapshot(snapshot, BASE_DIR / "data" / "snapshots")
    prediction = run_variant_b_prediction(snapshot, seats_cfg, hist_cfg, party_cfg)
    update_outputs_and_chart(
        prediction=prediction,
        summary_path=SUMMARY_JSON,
        chart_html_path=CHART_HTML,
        history_csv_path=HISTORY_CSV,
    )
    return prediction


st.title("29N — Congress of Deputies (Live Tracker)")

col_a, col_b, col_c = st.columns([2, 1, 1])
with col_b:
    auto_refresh = st.toggle("Auto-refresh (180s)", value=False)
with col_c:
    run_now = st.button("Update now", type="primary")

prediction = None
if run_now:
    with st.spinner("Fetching live data and running Variant B..."):
        try:
            prediction = run_cycle_and_save()
        except Exception as exc:
            st.error(f"Scrape error: {exc}")

if prediction is None and SUMMARY_JSON.exists():
    prediction = load_json(SUMMARY_JSON)

if prediction is None:
    seats_cfg = load_json(BASE_DIR / "config" / "seats_2026.json")
    party_cfg = load_json(BASE_DIR / "config" / "party_mapping.json")
    hist_cfg = load_json(BASE_DIR / "config" / "results_2023.json")
    empty_snap = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "national_scrutiny_pct": 0.0,
        "provinces": {},
    }
    prediction = run_variant_b_prediction(empty_snap, seats_cfg, hist_cfg, party_cfg)

scrutiny = float(prediction.get("scrutiny_pct") or 0.0)
ts = prediction.get("timestamp_utc", "")
st.caption(
    f"Source: resultados.29neleccionesgenerales.es · **{scrutiny:.2f}%** counted · updated: `{ts}`"
)

shares = prediction.get("national_shares_pct", {})
obs_shares = prediction.get("observed_shares_pct", {})
ci_95 = prediction.get("ci_95_pct", {})
seats = prediction.get("national_seats", {})

top_parties = ["PP", "PSOE", "VOX", "FRENTE AMPLIO"]
card_cols = st.columns(len(top_parties))
palette = {
    "PP": "#1d4ed8",
    "PSOE": "#dc2626",
    "VOX": "#16a34a",
    "FRENTE AMPLIO": "#9333ea",
}

for idx, party in enumerate(top_parties):
    pct_val = float(shares.get(party, 0.0))
    obs_val = float(obs_shares.get(party, 0.0))
    low_val, high_val = ci_95.get(party, [pct_val, pct_val])
    seat_val = int(seats.get(party, 0))
    color = palette.get(party, "#334155")

    with card_cols[idx]:
        st.markdown(
            f"""
            <div style="border:1px solid #e2e8f0;border-radius:10px;padding:14px 16px;background:#ffffff;">
              <div style="font-weight:700;font-size:15px;color:#0f172a;margin-bottom:6px;">
                <span style="color:{color};font-weight:900;">—</span> {party}
                <span style="float:right;color:#475569;font-size:13px;">{seat_val} seats</span>
              </div>
              <div style="font-size:32px;font-weight:800;color:#0f172a;line-height:1.1;">
                {pct_val:.2f}<span style="font-size:18px;font-weight:600;">%</span>
              </div>
              <div style="font-size:12px;color:#64748b;margin-top:2px;">final result projection</div>
              <div style="font-size:13px;font-weight:700;color:#0f172a;margin-top:8px;">
                95% interval: {low_val:.2f}% – {high_val:.2f}%
              </div>
              <div style="font-size:12px;color:#64748b;">
                counted so far: {obs_val:.2f}%
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

st.markdown("### Projection Trajectory (%)")

if HISTORY_CSV.exists():
    df_hist = pd.read_csv(HISTORY_CSV)
else:
    row_init = {"scrutiny_pct": scrutiny, **{f"{k}_pct": v for k, v in shares.items()}}
    df_hist = pd.DataFrame([row_init])

x_vals = (
    df_hist["scrutiny_pct"]
    if "scrutiny_pct" in df_hist.columns and df_hist["scrutiny_pct"].nunique() > 1
    else pd.Series(range(1, len(df_hist) + 1))
)
x_title = (
    "% of ballot boxes / votes counted"
    if "scrutiny_pct" in df_hist.columns and df_hist["scrutiny_pct"].nunique() > 1
    else "Snapshot #"
)

fig = go.Figure()
for party in top_parties:
    col_name = f"{party}_pct"
    if col_name in df_hist.columns:
        y_vals = df_hist[col_name].tolist()
        x_list = x_vals.tolist()
        color = palette.get(party, "#334155")
        fig.add_trace(
            go.Scatter(
                x=x_list,
                y=y_vals,
                mode="lines+markers",
                name=party,
                line=dict(color=color, width=2.5),
            )
        )
        if y_vals:
            fig.add_annotation(
                x=x_list[-1],
                y=y_vals[-1],
                text=f"<b>{party} {y_vals[-1]:.2f}%</b>",
                showarrow=False,
                xanchor="left",
                xshift=8,
                font=dict(color=color, size=12),
            )

fig.update_layout(
    xaxis_title=x_title,
    yaxis_title="Projected Vote Share (%)",
    plot_bgcolor="#ffffff",
    paper_bgcolor="#ffffff",
    font=dict(color="#0f172a"),
    hovermode="x unified",
    margin=dict(r=150),
)
fig.update_xaxes(showgrid=True, gridcolor="#e2e8f0")
fig.update_yaxes(showgrid=True, gridcolor="#e2e8f0")

st.plotly_chart(fig, use_container_width=True)

with st.expander("Full Table — All Parties & Seats (350)"):
    rows_tbl = []
    for p in shares:
        ci_pair = ci_95.get(p, [0.0, 0.0])
        ci_low = float(ci_pair[0]) if len(ci_pair) > 0 else 0.0
        ci_high = float(ci_pair[1]) if len(ci_pair) > 1 else 0.0
        rows_tbl.append(
            {
                "Party": p,
                "Projection %": f"{float(shares.get(p, 0.0)):.2f}%",
                "95% Interval": f"{ci_low:.2f}% - {ci_high:.2f}%",
                "Counted %": f"{float(obs_shares.get(p, 0.0)):.2f}%",
                "Seats": int(seats.get(p, 0)),
            }
        )
    st.dataframe(pd.DataFrame(rows_tbl), use_container_width=True, hide_index=True)
    st.write(f"**Total seats:** {sum(int(v) for v in seats.values())} / 350")

if auto_refresh:
    time.sleep(180)
    st.rerun()
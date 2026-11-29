from typing import Any, Dict, List
from src.dhondt import allocate_dhondt


def _shrinkage_weight(scrutiny_pct: float) -> float:
    clamped = max(0.0, min(100.0, scrutiny_pct))
    return clamped / (clamped + 25.0)


def _ensure_full_province_seats(
    prov_seats: Dict[str, int],
    projected_votes: Dict[str, float],
    seat_count: int,
    threshold_pct: float,
) -> Dict[str, int]:
    if seat_count <= 0:
        return {k: 0 for k in projected_votes}

    seats = {k: int(prov_seats.get(k, 0)) for k in projected_votes}
    current_total = sum(seats.values())
    if current_total == seat_count:
        return seats

    total_valid = sum(v for v in projected_votes.values() if v > 0)
    min_votes = total_valid * (threshold_pct / 100.0) if total_valid > 0 else 0.0

    eligible_parties = [
        p for p, v in projected_votes.items() if v >= min_votes and v > 0
    ]
    if not eligible_parties:
        eligible_parties = [p for p, v in projected_votes.items() if v > 0] or list(
            projected_votes.keys()
        )

    while current_total < seat_count:
        best_party = max(
            eligible_parties,
            key=lambda p: (
                projected_votes.get(p, 0.0) / float(seats.get(p, 0) + 1),
                projected_votes.get(p, 0.0),
            ),
        )
        seats[best_party] += 1
        current_total += 1

    while current_total > seat_count:
        removable = [p for p, s in seats.items() if s > 0]
        if not removable:
            break
        worst_party = min(
            removable,
            key=lambda p: (
                projected_votes.get(p, 0.0) / float(seats[p]),
                projected_votes.get(p, 0.0),
            ),
        )
        seats[worst_party] -= 1
        current_total -= 1

    return seats


def _reconcile_national_seats(
    national_seats: Dict[str, int],
    national_votes: Dict[str, float],
    target_total: int,
) -> Dict[str, int]:
    seats = {k: int(v) for k, v in national_seats.items()}
    diff = target_total - sum(seats.values())
    if diff > 0:
        ordered = sorted(
            seats.keys(),
            key=lambda p: (
                national_votes.get(p, 0.0) / float(seats.get(p, 0) + 1),
                national_votes.get(p, 0.0),
            ),
            reverse=True,
        )
        idx = 0
        while diff > 0 and ordered:
            seats[ordered[idx % len(ordered)]] += 1
            diff -= 1
            idx += 1
    elif diff < 0:
        ordered_desc = sorted(
            [p for p, s in seats.items() if s > 0],
            key=lambda p: (
                national_votes.get(p, 0.0) / float(max(1, seats[p])),
                -national_votes.get(p, 0.0),
            ),
            reverse=True,
        )
        idx = 0
        while diff < 0 and ordered_desc:
            p = ordered_desc[idx % len(ordered_desc)]
            if seats[p] > 0:
                seats[p] -= 1
                diff += 1
            idx += 1
    return seats


def run_variant_b_prediction(
    live_snapshot: Dict[str, Any],
    seats_cfg: Dict[str, Any],
    results_2023_cfg: Dict[str, Any],
    party_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    provinces_seats: Dict[str, int] = seats_cfg["provinces"]
    total_seats_target: int = int(seats_cfg.get("total_seats", 350))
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
    default_turnout_2023: float = float(
        results_2023_cfg.get("national_turnout_2023", 70.39)
    )

    national_projected_votes: Dict[str, float] = {p: 0.0 for p in tracked_parties}
    national_observed_votes: Dict[str, float] = {p: 0.0 for p in tracked_parties}
    national_seats: Dict[str, int] = {p: 0 for p in tracked_parties}
    province_outputs: Dict[str, Any] = {}
    all_borderline: List[Dict[str, Any]] = []
    scrutiny_values: List[float] = []

    for prov_name, seat_count in provinces_seats.items():
        hist = hist_provs.get(prov_name, {})
        hist_votes: Dict[str, float] = {
            k.upper(): float(v) for k, v in hist.get("votes_2023", {}).items()
        }
        hist_valid: float = float(
            hist.get("valid_votes_2023", sum(hist_votes.values()) or 100000.0)
        )
        hist_turnout: float = float(hist.get("turnout_2023", default_turnout_2023))

        live = live_provs.get(prov_name, {})
        live_votes: Dict[str, float] = {
            k.upper(): float(v) for k, v in live.get("votes", {}).items()
        }
        for p in tracked_parties:
            if p in live_votes:
                national_observed_votes[p] += live_votes[p]

        scrutiny_pct = float(live.get("scrutiny_pct") or 0.0)
        if scrutiny_pct > 0:
            scrutiny_values.append(scrutiny_pct)

        live_turnout = live.get("turnout_pct")
        turnout_delta_factor = 1.0
        if isinstance(live_turnout, (int, float)) and hist_turnout > 0:
            turnout_delta_factor = max(
                0.75, min(1.30, float(live_turnout) / hist_turnout)
            )

        w = _shrinkage_weight(scrutiny_pct)
        observed_total = sum(live_votes.values())

        baseline_shares: Dict[str, float] = {p: 0.0 for p in tracked_parties}
        hist_sum = sum(hist_votes.values())
        if hist_sum > 0:
            for h_party, h_val in hist_votes.items():
                share = h_val / hist_sum
                if h_party == "SUMAR":
                    for target_p, weight in split_priors.items():
                        if target_p in baseline_shares:
                            baseline_shares[target_p] += share * weight
                elif h_party in baseline_shares:
                    baseline_shares[h_party] += share
        else:
            default_weights = {
                "PP": 0.34,
                "PSOE": 0.31,
                "VOX": 0.12,
                "FRENTE AMPLIO": 0.09,
                "PODEMOS": 0.01,
                "ERC": 0.04,
                "JUNTS": 0.04,
                "EH BILDU": 0.02,
                "EAJ-PNV": 0.02,
                "BNG": 0.01,
            }
            for p, dw in default_weights.items():
                if p in baseline_shares:
                    baseline_shares[p] = dw

        observed_shares: Dict[str, float] = {
            p: (live_votes[p] / observed_total)
            if (observed_total > 0 and p in live_votes)
            else 0.0
            for p in tracked_parties
        }

        podemos_prior = float(split_priors.get("PODEMOS", 0.01))
        blended_shares: Dict[str, float] = {}
        for p in tracked_parties:
            if p == "PODEMOS":
                raw_pod = (1.0 - w) * podemos_prior + w * observed_shares[p]
                blended_shares[p] = min(0.015, max(0.005, raw_pod))
            else:
                blended_shares[p] = (1.0 - w) * baseline_shares[p] + w * observed_shares[p]

        share_sum = sum(blended_shares.values()) or 1.0
        for p in blended_shares:
            blended_shares[p] /= share_sum

        projected_valid_votes = hist_valid * turnout_delta_factor
        projected_votes_prov = {
            p: blended_shares[p] * projected_valid_votes for p in tracked_parties
        }

        raw_seats, borderline = allocate_dhondt(
            projected_votes_prov, seats=seat_count, threshold_pct=threshold_pct
        )
        prov_seats = _ensure_full_province_seats(
            raw_seats, projected_votes_prov, seat_count, threshold_pct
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

    national_seats = _reconcile_national_seats(
        national_seats, national_projected_votes, total_seats_target
    )

    total_nat_votes = sum(national_projected_votes.values()) or 1.0
    national_shares_pct = {
        p: round((national_projected_votes[p] / total_nat_votes) * 100.0, 2)
        for p in tracked_parties
    }

    total_obs_votes = sum(national_observed_votes.values())
    observed_shares_pct = {
        p: round((national_observed_votes[p] / total_obs_votes) * 100.0, 2)
        if total_obs_votes > 0
        else 0.0
        for p in tracked_parties
    }

    avg_scrutiny = (
        float(live_snapshot["national_scrutiny_pct"])
        if isinstance(live_snapshot.get("national_scrutiny_pct"), (int, float))
        else (
            round(sum(scrutiny_values) / len(scrutiny_values), 2)
            if scrutiny_values
            else 0.0
        )
    )

    # Margin of error narrows from ~2.2% at 0% scrutiny down to ~0.05% at 100%
    moe_pct = round(max(0.05, 2.2 * (1.0 - (avg_scrutiny / 100.0) ** 0.7)), 2)
    ci_95: Dict[str, List[float]] = {
        p: [
            round(max(0.0, national_shares_pct[p] - moe_pct), 2),
            round(min(100.0, national_shares_pct[p] + moe_pct), 2),
        ]
        for p in tracked_parties
    }

    all_borderline.sort(key=lambda item: item["gap_votes"])

    return {
        "timestamp_utc": live_snapshot.get("timestamp_utc"),
        "scrutiny_pct": avg_scrutiny,
        "moe_95_pct": moe_pct,
        "national_shares_pct": national_shares_pct,
        "observed_shares_pct": observed_shares_pct,
        "ci_95_pct": ci_95,
        "national_seats": national_seats,
        "majority_threshold": seats_cfg.get("majority_threshold", 176),
        "closest_seats": all_borderline[:10],
        "provinces": province_outputs,
    }
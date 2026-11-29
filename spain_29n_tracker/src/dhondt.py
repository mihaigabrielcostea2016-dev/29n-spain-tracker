from typing import Dict, List, Tuple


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

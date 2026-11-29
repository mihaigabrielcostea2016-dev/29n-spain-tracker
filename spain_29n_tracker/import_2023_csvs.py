import csv
import json
from pathlib import Path
from typing import Any
import unicodedata

BASE_DIR = Path(__file__).resolve().parent
CSV_DIR = BASE_DIR / "data" / "raw_2023_csv"
SEATS_PATH = BASE_DIR / "config" / "seats_2026.json"
PARTY_MAP_PATH = BASE_DIR / "config" / "party_mapping.json"
OUT_PATH = BASE_DIR / "config" / "results_2023.json"


def norm_text(s: str) -> str:
    t = unicodedata.normalize("NFKD", str(s or "").strip().upper())
    return "".join(ch for ch in t if not unicodedata.combining(ch))


def parse_num(val: Any) -> float:
    if val is None:
        return 0.0
    txt = str(val).strip().replace("%", "").replace(" ", "")
    if not txt:
        return 0.0
    if "." in txt and "," in txt:
        if txt.rfind(",") > txt.rfind("."):
            txt = txt.replace(".", "").replace(",", ".")
        else:
            txt = txt.replace(",", "")
    elif "," in txt:
        parts = txt.split(",")
        if len(parts[-1]) == 3 and len(parts[0]) <= 3:
            txt = txt.replace(",", "")
        else:
            txt = txt.replace(",", ".")
    elif "." in txt:
        parts = txt.split(".")
        if all(len(p) == 3 for p in parts[1:]):
            txt = txt.replace(".", "")
    try:
        return float(txt)
    except ValueError:
        return 0.0


def map_party_label(raw_label: str, aliases: dict) -> str:
    n = norm_text(raw_label)
    for target, alias_list in aliases.items():
        if norm_text(target) == n:
            return target.upper()
        for a in alias_list:
            if norm_text(a) == n:
                return target.upper()

    if "PP" in n or "POPULAR" in n:
        return "PP"
    if "PSOE" in n or "PSC" in n or "SOCIALISTA" in n:
        return "PSOE"
    if "VOX" in n:
        return "VOX"
    if "SUMAR" in n or "EN COMU" in n or "COMPROMIS" in n or "MÉS" in n or "MES" in n:
        return "SUMAR"
    if "ERC" in n or "REPUBLICANA" in n:
        return "ERC"
    if "JUNTS" in n:
        return "JUNTS"
    if "BILDU" in n:
        return "EH BILDU"
    if "PNV" in n or "EAJ" in n or "VASC" in n:
        return "EAJ-PNV"
    if "BNG" in n or "BLOQUE NACIONALISTA GALEGO" in n:
        return "BNG"
    if "COALICION CANARIA" in n or n == "CC":
        return "CC"
    if "UPN" in n or "UNION DEL PUEBLO NAVARRO" in n:
        return "UPN"
    return ""


def match_province_key(filename_stem: str, target_provs: list) -> str:
    stem_n = norm_text(filename_stem).replace("_", " ").replace("-", " ").strip()
    tokens = set(stem_n.split())

    for p in target_provs:
        pn = norm_text(p).strip()
        if pn == stem_n or pn in tokens or pn in stem_n or stem_n in pn:
            return p

    special = {
        "ALICANTE": ["Alicante"],
        "ALACANT": ["Alicante"],
        "ARABA": ["Álava"],
        "ALAVA": ["Álava"],
        "BIZKAIA": ["Vizcaya"],
        "VIZCAYA": ["Vizcaya"],
        "GIPUZKOA": ["Guipúzcoa"],
        "GUIPUZCOA": ["Guipúzcoa"],
        "ILLES BALEARS": ["Islas Baleares"],
        "ISLAS BALEARES": ["Islas Baleares"],
        "BALEARS": ["Islas Baleares"],
        "BALEARES": ["Islas Baleares"],
        "CORUNA": ["A Coruña"],
        "PALMAS": ["Las Palmas"],
        "RIOJA": ["La Rioja"],
        "CASTELLON": ["Castellón"],
        "CASTELLO": ["Castellón"],
    }

    for token_key, candidates in special.items():
        if token_key in stem_n:
            for cand in candidates:
                for p in target_provs:
                    if norm_text(p) == norm_text(cand):
                        return p
    return ""


def read_csv_auto(path: Path) -> list:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "latin-1", "cp1252"):
        try:
            text = raw.decode(enc)
            sample = text[:2048]
            delim = ";" if sample.count(";") >= sample.count(",") else ","
            rows = list(csv.DictReader(text.splitlines(), delimiter=delim))
            if rows:
                return rows
        except Exception:
            continue
    return []


def main() -> None:
    seats_cfg = json.loads(SEATS_PATH.read_text(encoding="utf-8"))
    target_provs = list(seats_cfg["provinces"].keys())

    aliases = {}
    if PARTY_MAP_PATH.exists():
        pm = json.loads(PARTY_MAP_PATH.read_text(encoding="utf-8"))
        aliases = pm.get("aliases", {})

    csv_files = sorted(CSV_DIR.glob("*.csv"))
    if not csv_files:
        print(f"No CSV files found in {CSV_DIR}")
        return

    out_provinces = {}
    for csv_file in csv_files:
        prov_key = match_province_key(csv_file.stem, target_provs)
        if not prov_key:
            print(f"Skipped unmatched CSV: {csv_file.name}")
            continue

        rows = read_csv_auto(csv_file)
        if not rows:
            print(f"Empty or unreadable CSV: {csv_file.name}")
            continue

        votes_2023 = {}
        valid_votes = 0.0
        turnout_val = None

        cols = list(rows[0].keys())
        party_col = next(
            (c for c in cols if any(k in norm_text(c) for k in ("PARTY", "LIST", "CANDIDATURA", "SIGLAS", "PARTIDO", "LISTA"))),
            cols[0],
        )
        votes_col = next(
            (c for c in cols if any(k in norm_text(c) for k in ("VOTES", "VOTOS"))),
            cols[1] if len(cols) > 1 else cols[0],
        )

        for r in rows:
            label = str(r.get(party_col) or "").strip()
            v_num = parse_num(r.get(votes_col))
            ln = norm_text(label)

            if "TURNOUT" in ln or "PARTICIPACION" in ln:
                turnout_val = v_num
                continue
            if "VALID" in ln or "VOTOS VALIDOS" in ln:
                if v_num > 0:
                    valid_votes = v_num
                continue
            if any(skip in ln for skip in ("BLANK", "BLANCO", "INVALID", "NULO", "CENSUS", "CENSO", "ELECTORS", "TOTAL")):
                continue

            mapped = map_party_label(label, aliases)
            if mapped:
                votes_2023[mapped] = int(votes_2023.get(mapped, 0) + round(v_num))

        if valid_votes <= 0:
            valid_votes = float(sum(votes_2023.values()))

        out_provinces[prov_key] = {
            "turnout_2023": round(float(turnout_val), 2) if turnout_val is not None else 66.59,
            "valid_votes_2023": int(round(valid_votes)),
            "votes_2023": votes_2023,
            "source_file": csv_file.name,
        }

    payload = {
        "election_year": 2023,
        "source": "Official 2023 Congress CSVs per province",
        "national_turnout_2023": 66.59,
        "provinces": out_provinces,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Processed {len(out_provinces)} / {len(target_provs)} constituencies -> {OUT_PATH}")


if __name__ == "__main__":
    main()
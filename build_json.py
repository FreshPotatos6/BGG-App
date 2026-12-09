import json
import os
import re
import gspread
from google.oauth2.service_account import Credentials

SPREADSHEET_ID = "1epBOjwD8fSr-1DEy7FKG-t2ggheubK9Fhrul_Ui3Aqo"
SHEET_NAME = "App"
OUTPUT_PATH = "bgg_collection.json"


def parse_bool_flag(val):
    s = str(val if val is not None else "").strip().lower()
    return s in ("yes", "true", "1")


def get_first_non_empty(row, keys, fallback):
    for k in keys:
        if k in row and row[k] is not None and str(row[k]).strip() != "":
            return str(row[k]).strip()
    lower_map = {str(k).strip().lower(): v for k, v in row.items()}
    for k in keys:
        v = lower_map.get(str(k).strip().lower())
        if v is not None and str(v).strip() != "":
            return str(v).strip()
    return fallback


def split_csv(val):
    if val is None:
        return []
    return [part.strip() for part in str(val).split(",") if part.strip()]


def clean_int(val, fallback):
    if val is None:
        return fallback
    match = re.search(r"\d+", str(val).strip())
    return int(match.group(0)) if match else fallback


def clean_float(val, fallback):
    if val is None:
        return fallback
    cleaned = re.sub(r"[^0-9.\-]", "", str(val).strip())
    if not cleaned:
        return fallback
    try:
        return float(cleaned)
    except ValueError:
        return fallback


def clean_title(raw_title):
    if not raw_title:
        return "Untitled Game"
    return re.sub(r"\s*\(\d{4}\)\s*$", "", str(raw_title)).strip()


def clean_award_name(raw_award):
    if not raw_award:
        return ""
    cleaned = re.sub(r"^\d{4}\s+", "", str(raw_award).strip())
    return re.sub(r"\s+\(\d{4}\)$", "", cleaned).strip()


def parse_player_counts(val, default_min=1, default_max=4):
    if val is None:
        return [default_min, default_max]
    matches = re.findall(r"\d+", str(val).strip())
    if not matches:
        return [default_min, default_max]
    if len(matches) >= 2:
        return [int(matches[0]), int(matches[1])]
    single = int(matches[0])
    return [single, single]


def build_game_record(row):
    is_expansion = parse_bool_flag(row.get("Is Expansion"))
    parent_ref = str(row.get("Parent Game ID") or row.get("Parent Game") or "").strip()

    is_standalone_raw = parse_bool_flag(row.get("Is Standalone"))
    supports_one_off_raw = parse_bool_flag(row.get("Supports One-Off"))
    is_standalone = is_standalone_raw and supports_one_off_raw

    campaign_struct = str(row.get("Campaign Structure") or "").strip()
    game_mode = str(row.get("Game Mode") or row.get("Game mode") or "Competitive").strip() or "Competitive"
    raw_play_time = str(row.get("Play Time") if row.get("Play Time") is not None else "").strip()

    designer_val = get_first_non_empty(row, ["Designers", "Designer", "Game Designer"], "Unknown")
    artist_val = get_first_non_empty(row, ["Artists", "Artist"], "Unknown")
    publisher_val = get_first_non_empty(row, ["Publisher", "Publishers"], "Unknown")

    box_players_raw = row.get("Box Player Count")
    if box_players_raw is not None and str(box_players_raw).strip() != "":
        min_players, max_players = parse_player_counts(box_players_raw, 1, 4)
    else:
        min_players = clean_int(row.get("Min Players"), 1)
        max_players = clean_int(row.get("Max Players"), max(min_players, 4))

    major_awards = [a for a in (clean_award_name(x) for x in split_csv(row.get("Major Awards"))) if a]
    minor_awards = [a for a in (clean_award_name(x) for x in split_csv(row.get("Minor Awards"))) if a]

    desc_raw = row.get("Description")
    description = str(desc_raw) if (desc_raw is not None and str(desc_raw).strip() != "") else "No description available."

    return {
        "id": str(row.get("Game ID") if row.get("Game ID") is not None else "").strip(),
        "title": clean_title(row.get("Title") or "Unknown"),
        "year": clean_int(row.get("Year Published"), 0),
        "playing_time_raw": raw_play_time if raw_play_time != "" else "0",
        "playing_time": clean_int(row.get("Play Time"), 0),
        "weight": clean_float(row.get("Weight / Complexity"), 0.0),
        "bgg_rating": clean_float(row.get("BGG Geek Rating"), 0.0),
        "user_rating": clean_float(row.get("User Rating"), 0.0),
        "plays_recorded": clean_int(row.get("Plays Recorded"), 0),
        "popularity_owned": clean_int(row.get("Popularity (Owned)"), 0),
        "publisher": publisher_val,
        "designer": designer_val,
        "artist": artist_val,
        "description": description,
        "is_expansion": is_expansion,
        "is_standalone": is_standalone,
        "parent_game_id": parent_ref,
        "min_players": min_players,
        "max_players": max_players,
        "image": str(row.get("Full Image URL") or "").strip(),
        "thumbnail": str(row.get("Thumbnail URL") or "").strip(),
        "categories": split_csv(row.get("Categories")),
        "mechanics": split_csv(row.get("Mechanics")),
        "themes": split_csv(row.get("Themes")),
        "major_awards": major_awards,
        "minor_awards": minor_awards,
        "game_mode": game_mode,
        "conflict_level": str(row.get("Conflict Level") or "Medium").strip() or "Medium",
        "campaign_structure": campaign_struct,
        "supports_one_off": supports_one_off_raw,
    }


def main():
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if not creds_json:
        raise RuntimeError("Missing GOOGLE_CREDENTIALS_JSON environment variable.")

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    creds = Credentials.from_service_account_info(json.loads(creds_json), scopes=scopes)
    client = gspread.authorize(creds)

    worksheet = client.open_by_key(SPREADSHEET_ID).worksheet(SHEET_NAME)
    records = worksheet.get_all_records()
    games_list = [
        build_game_record(row)
        for row in records
        if str(row.get("Title") or row.get("Game ID") or "").strip() != ""
    ]

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(games_list, f, indent=2)

    print(f"Wrote {len(games_list)} games to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()

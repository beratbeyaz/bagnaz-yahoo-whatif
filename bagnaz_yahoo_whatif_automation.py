import sys
import pandas as pd
from yahoo_fantasy_api import league
from yahoo_oauth import OAuth2
import json
import os
from datetime import datetime
import gspread
from google.oauth2.service_account import Credentials

LEAGUE_ID = "nba.l.220348"

# Komut satırından hafta al
if len(sys.argv) > 1:
    try:
        WEEK = int(sys.argv[1])
    except ValueError:
        print("Geçersiz hafta numarası. Varsayılan olarak 2 alındı.")
        WEEK = 2
else:
    try:
        WEEK = int(input("Hafta numarasını girin (örn. 2): "))
    except ValueError:
        print("Geçersiz hafta numarası. Varsayılan olarak 2 alındı.")
        WEEK = 2

# Stat ID → İsim mapping
STAT_MAP = {
    '4': 'FGM',
    '3': 'FGA',        # gösterim, puan etkisi yok
    '5': 'FG%',
    '9007006': 'FTM/A', # gösterim, puan etkisi yok
    '8': 'FT%',
    '10': '3PM',
    '12': 'PTS',
    '15': 'REB',
    '16': 'AST',
    '17': 'STL',
    '18': 'BLK',
    '19': 'TO',
    '27': 'DD'
}

LOWER_IS_BETTER = {"TO"}

# Yahoo OAuth2 bağlantısı
with open("oauth2.json", "r") as f:
    creds = json.load(f)

sc = OAuth2(consumer_key=creds["client_id"], consumer_secret=creds["client_secret"])
lg = league.League(sc, LEAGUE_ID)

matchups_raw = lg.matchups(week=WEEK)

# === Takım istatistiklerini çıkar ===
def find_all_team_stats(obj, result=None):
    if result is None:
        result = {}
    if isinstance(obj, dict):
        if 'team' in obj and isinstance(obj['team'], list):
            team_info = obj['team'][0]
            team_stats_list = obj['team'][1]['team_stats']['stats']
            team_id = team_info[1]['team_id']
            team_name = team_info[2]['name']
            stats_dict = {}
            for s in team_stats_list:
                sid = s['stat']['stat_id']
                if sid not in ['3','9007006']:  # FGA ve FTM/A hariç
                    try:
                        stats_dict[STAT_MAP.get(sid, sid)] = float(s['stat']['value'].replace('%','')) \
                            if s['stat']['value'] not in ('','-') else 0
                    except ValueError:
                        stats_dict[STAT_MAP.get(sid, sid)] = 0
            result[team_id] = {'name': team_name, 'stats': stats_dict}
        else:
            for v in obj.values():
                find_all_team_stats(v, result)
    elif isinstance(obj, list):
        for item in obj:
            find_all_team_stats(item, result)
    return result

all_team_stats = find_all_team_stats(matchups_raw)
teams = list(all_team_stats.keys())

# === Google Sheets bağlantısı ===
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID")
if not GOOGLE_SHEET_ID:
    raise Exception("GOOGLE_SHEET_ID ortam değişkeni tanımlanmadı!")

creds = Credentials.from_service_account_file(
    "service_account.json",
    scopes=["https://www.googleapis.com/auth/spreadsheets"]
)
gc = gspread.authorize(creds)
spreadsheet = gc.open_by_key(GOOGLE_SHEET_ID)

# === Her takım için ayrı sheet ===
for team_a_id in teams:
    results = []
    for team_b_id in teams:
        if team_a_id == team_b_id:
            continue
        w, l, d = 0, 0, 0
        for cat, _ in all_team_stats[team_a_id]['stats'].items():
            a_val = all_team_stats[team_a_id]['stats'].get(cat, 0)
            b_val = all_team_stats[team_b_id]['stats'].get(cat, 0)
            if cat in LOWER_IS_BETTER:
                if a_val < b_val: w += 1
                elif a_val > b_val: l += 1
                else: d += 1
            else:
                if a_val > b_val: w += 1
                elif a_val < b_val: l += 1
                else: d += 1
        results.append({
            "Opponent": all_team_stats[team_b_id]['name'],
            "W": w,
            "L": l,
            "D": d
        })
    df = pd.DataFrame(results)

    # Sayfa ismi
    sheet_name = all_team_stats[team_a_id]['name'][:31]

    # Sheet varsa temizle, yoksa oluştur
    try:
        worksheet = spreadsheet.worksheet(sheet_name)
        worksheet.clear()
    except gspread.exceptions.WorksheetNotFound:
        worksheet = spreadsheet.add_worksheet(title=sheet_name, rows="100", cols="10")

    worksheet.update([df.columns.values.tolist()] + df.values.tolist())

print(f"✅ Google Sheet güncellendi: {GOOGLE_SHEET_ID} (Week {WEEK})")

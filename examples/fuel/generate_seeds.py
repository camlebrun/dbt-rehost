"""Writes the seeds: invented stations and prices, always the same. `python generate_seeds.py`"""

import csv
import datetime as dt
import json
import random
from pathlib import Path

rng = random.Random(7)
out = Path(__file__).parent / "seeds" / "raw"
stations = [
    (1, "station du Port", "Marseille", "13002", "43.3055", "5.3676", "24h/24;Lavage;Gonflage"),
    (2, "Relais de l'Étang", "Évry", "91000", "48.6290", "2.4410", "Lavage"),
    (3, "AIRE DES CHÊNES", "Orléans", "45000", "47.9029", "1.9093", ""),
    (4, "garage martin", "Brest", "29200", "48.3904", "-4.4861", "Gonflage;Boutique;Lavage"),
    (5, "Station  Sans-Nom", "Lille", "59000", "not_a_number", "3.0573", "Boutique"),
]
fuels = {"gazole": 1.72, "SP95-E10 ": 1.79, "e85": 0.86}
prices, events = [], []
start = dt.datetime(2023, 12, 18, 6, 0)
for station, *_ in stations:
    for fuel, base in fuels.items():
        price = base + rng.uniform(-0.05, 0.05)
        for day in range(80):
            if rng.random() < 0.45:
                continue  # no change that day
            price += rng.uniform(-0.03, 0.03)
            at = start + dt.timedelta(days=day, minutes=rng.randrange(0, 1000), seconds=rng.randrange(60))
            text = f"{price:.3f}".replace(".", "," if station % 2 else ".")
            if rng.random() < 0.03:
                text = rng.choice(["", "n/a"])
            payload = {"source": rng.choice(["api", "manual"]), "agent": {"version": f"v{rng.randrange(1, 4)}"}}
            row = [station, fuel, text, at.strftime("%Y-%m-%d %H:%M:%S"), json.dumps(payload)]
            prices.append(row)
            if rng.random() < 0.08:
                prices.append(row)  # sent twice
for user in ("ana", "Bob", "zoé"):
    at = start
    for _ in range(40):
        at += dt.timedelta(minutes=rng.choice([1, 4, 12, 29, 31, 95, 1500]), seconds=rng.randrange(60))
        page = rng.choice(["/station/{}", "/station/{}?tab=prix", "/recherche", "/"]).format(rng.randrange(1, 6))
        events.append([user, at.strftime("%Y-%m-%d %H:%M:%S"), page])

for name, header, rows in (
    ("raw_stations", ["station_id", "name", "city", "postcode", "latitude", "longitude", "services"], stations),
    ("raw_prices", ["station_id", "fuel", "price_text", "updated_at", "payload"], prices),
    ("raw_app_events", ["user_name", "occurred_at", "page"], events),
):
    with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

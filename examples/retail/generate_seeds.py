"""Writes the seeds: an invented shop, always the same. `python generate_seeds.py`"""

import csv
import datetime as dt
import json
import random
from pathlib import Path

rng = random.Random(11)
out = Path(__file__).parent / "seeds" / "raw"
start = dt.datetime(2023, 1, 1, 0, 0)

countries = ["FR", "fr ", "DE", "GB", "US", "", "ES"]
first = ["Zoé", "Bob", "Anaïs", "Li", "O'Brien", "MARIA", "jean-luc", "Søren", "Inès", "Max"]
domains = ["example.com", "Example.org", "mail.example.net"]
customers = []
for i in range(1, 61):
    name = rng.choice(first)
    email = (
        f"{name.lower().replace(chr(39), '')}.{i}@{rng.choice(domains)}" if rng.random() > 0.08 else rng.choice(["", "no email"])
    )
    at = start + dt.timedelta(days=rng.randrange(0, 420), seconds=rng.randrange(86400))
    birth = dt.date(rng.randrange(1950, 2006), rng.randrange(1, 13), rng.randrange(1, 29))
    prefs = {"newsletter": rng.random() > 0.5, "channel": rng.choice(["email", "sms", None]), "size": rng.randrange(36, 47)}
    phone = f"+33 6 {rng.randrange(10, 99)} {rng.randrange(10, 99)}-{rng.randrange(10, 99)}" if rng.random() > 0.2 else ""
    customers.append(
        [
            i,
            f" {name} ",
            email,
            rng.choice(countries),
            birth.strftime("%d/%m/%Y"),
            phone,
            at.strftime("%Y-%m-%d %H:%M:%S"),
            json.dumps(prefs),
        ]
    )

categories = ["Shoes > Running", "Shoes > City", "Bags", "Clothes > Tops > T-shirts", "Clothes > Coats"]
products = []
for i in range(1, 25):
    price = round(rng.uniform(5, 180), 2)
    attributes = {
        "color": rng.choice(["red", "blue", None]),
        "weight_g": rng.randrange(80, 2500),
        "maker": {"country": rng.choice(["PT", "IT"])},
    }
    sku = f"{rng.choice('ABC')}{rng.randrange(100, 999)}-{i:03d}"
    products.append(
        [
            i,
            sku,
            f"Item n°{i}",
            rng.choice(categories),
            f"{price:.2f}",
            json.dumps(attributes),
            rng.choice(["true", "false", "true"]),
        ]
    )

orders, items, payments, returns = [], [], [], []
item_id = payment_id = 0
for i in range(1, 501):
    customer = rng.randrange(1, 63)  # 61 and 62 don't exist
    at = start + dt.timedelta(days=rng.randrange(0, 480), seconds=rng.randrange(86400))
    status = rng.choices(["paid", "Shipped", "cancelled", "pending"], [6, 8, 2, 1])[0]
    tags = "|".join(rng.sample(["gift", "vip", "promo", "first", ""], rng.randrange(0, 4)))
    currency = rng.choices(["EUR", "GBP", "USD"], [7, 2, 1])[0]
    coupon = rng.choice(["", "", "SAVE10", "save-20", "X"])
    orders.append([i, customer, at.strftime("%Y-%m-%dT%H:%M:%SZ"), status, currency, tags, coupon])
    for product in rng.sample(products, rng.randrange(1, 5)):
        item_id += 1
        quantity = rng.randrange(1, 5)
        discount = rng.choice(["", "0", "5", "12.5"])
        items.append([item_id, i, product[0], quantity, product[4], discount])
        if rng.random() < 0.07:
            back = at + dt.timedelta(days=rng.randrange(1, 40))
            returns.append([item_id, back.strftime("%Y-%m-%d"), rng.choice(["Too small", "damaged ", "changed mind", ""])])
    for _ in range(rng.choice([1, 1, 1, 2])):
        payment_id += 1
        paid = at + dt.timedelta(minutes=rng.randrange(0, 3000))
        row = [
            payment_id,
            i,
            rng.choice(["card", "paypal", "transfer"]),
            rng.randrange(500, 30000),
            int(paid.timestamp()),
            rng.choice(["ok", "ok", "ko"]),
        ]
        payments.append(row)
        if rng.random() < 0.05:
            payments.append(row)  # sent twice

events = []
for i in range(1, 1201):
    at = start + dt.timedelta(days=rng.randrange(0, 60), seconds=rng.randrange(86400))
    step = rng.choices(["view", "cart", "checkout", "purchase"], [8, 4, 2, 1])[0]
    payload = {
        "step": step,
        "device": {"os": rng.choice(["ios", "android", "web"])},
        "items": rng.sample(range(1, 25), rng.randrange(0, 4)),
    }
    if rng.random() < 0.05:
        payload = {"step": step}
    page = f"{rng.choice(['p', 'c', 'cart'])}/{rng.randrange(1, 25)}"
    url = f"https://shop.example.com/{page}{rng.choice(['', '?utm_source=mail', '?utm_source=ads&x=1'])}"
    events.append([i, rng.randrange(1, 61), at.strftime("%Y-%m-%d %H:%M:%S"), url, json.dumps(payload)])

rates = []
for month in range(16):
    day = dt.date(2023 + month // 12, month % 12 + 1, 1)
    rates.append([day.isoformat(), "GBP", f"{1.15 + rng.uniform(-0.03, 0.03):.4f}"])
    if month % 5 != 3:  # a missing month: the last known rate is used
        rates.append([day.isoformat(), "USD", f"{0.92 + rng.uniform(-0.03, 0.03):.4f}"])

for name, header, rows in (
    ("raw_customers", ["id", "name", "email", "country", "birth_date", "phone", "created_at", "preferences"], customers),
    ("raw_products", ["id", "sku", "title", "category_path", "price", "attributes", "is_active"], products),
    ("raw_orders", ["id", "customer_id", "ordered_at", "status", "currency", "tags", "coupon"], orders),
    ("raw_order_items", ["id", "order_id", "product_id", "quantity", "unit_price", "discount_percent"], items),
    ("raw_payments", ["id", "order_id", "method", "amount_cents", "paid_epoch", "result"], payments),
    ("raw_returns", ["order_item_id", "returned_on", "reason"], returns),
    ("raw_events", ["id", "customer_id", "occurred_at", "url", "payload"], events),
    ("raw_exchange_rates", ["valid_from", "currency", "rate"], rates),
):
    with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)

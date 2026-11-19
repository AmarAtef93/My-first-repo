"""Try the phone app from a phone on the same Wi-Fi as this PC (no cloud needed).

    python run_local_test.py --demo
        made-up patients only; sign in on the phone with staff ID 900001 and PIN 2468
    python run_local_test.py --desk-fingerprint <fingerprint from the desktop's "Create desktop key...">
        linked to the desktop app: in Settings & Tools > Mobile app use the address http://localhost:8766

The phone opens http://<this PC's Wi-Fi address>:8766. Plain http is for a short test on a trusted network only:
the "works without signal" part and "Add to Home screen" need the https address of the real server.
Windows may ask to allow Python through the firewall for private networks: allow it for the test, and remove the
rule afterwards if you wish (Windows Security > Firewall > Allow an app).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import secrets
import socket
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 8766


def wifi_addresses() -> list[str]:
    found = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))              # no packet is sent; this only picks the outgoing interface
        found.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            found.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith("127."))


def seed_demo(app_module) -> None:
    conn = app_module.connect()
    now = time.time()
    salt = secrets.token_bytes(16).hex()
    conn.execute("INSERT OR REPLACE INTO staff VALUES ('900001', 'Demo Nurse', ?, ?, 1, ?)",
                 (app_module.pin_hash("2468", salt), salt, now))
    d = datetime.date.today()
    demo = [
        ("REQ-DEMO-0001", d, "09:30", "Demo Patient One", "مريض تجريبي واحد", "Smouha", "nursing", "Nursing Services",
         "خدمات التمريض", [("EGHOC-0089", "Short Nursing Visit (2 Hours)", "رعاية تمريضية قصيرة (ساعتين)"),
                           ("EGHOC-0103", "IV Fluid Infusion Bottle", "محلول وريدى / زجاجه في المنزل")], 1595, "1/5"),
        ("REQ-DEMO-0002", d, "12:00", "Demo Patient Two", "مريض تجريبي اثنان", "Sidi Gaber", "physio", "Physical Therapy",
         "العلاج الطبيعي", [("EGHOC-0127", "Physiotherapy (Single Session)", "جلسة علاج طبيعي")], 2035, ""),
        ("REQ-DEMO-0003", d + datetime.timedelta(days=1), "10:00", "Demo Patient Three", "مريض تجريبي ثلاثة",
         "Agami / Bitash", "extended", "Extended Care", "الرعاية الممتدة",
         [("EGHOC-0093", "Registered Nurse 12H Shift", "ممرضة 12 ساعة -رعاية منزلية-")], 2320, ""),
    ]
    for rid, day, tm, name, ar, dist, st, sname, sname_ar, items, amt, sched in demo:
        payload = {"request_id": rid, "staff_id": "900001", "date": day.isoformat(), "time": tm, "patient_name": name,
                   "patient_name_ar": ar, "patient_pin": "DEMO", "phone": "01000000000", "district": dist,
                   "service_type": st, "service": sname, "service_ar": sname_ar,
                   "items": [{"code": c, "name": n, "name_ar": a, "qty": 1} for c, n, a in items],
                   "amount": amt, "notes": "Demo visit (made-up data)", "receipt_number": "", "payment_method": "Cash",
                   "schedule": sched}
        conn.execute("INSERT OR REPLACE INTO assignments VALUES (?, '900001', ?, 1, ?)",
                     (rid, json.dumps(payload, ensure_ascii=False), now))
    conn.commit()
    conn.close()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo", action="store_true", help="made-up patients; staff ID 900001, PIN 2468")
    ap.add_argument("--desk-fingerprint", default="", help="fingerprint shown by the desktop (links the desktop app)")
    args = ap.parse_args()
    if not args.demo and not args.desk_fingerprint:
        ap.error("use --demo, or --desk-fingerprint <fingerprint> to link the desktop app")
    data_dir = os.path.join(HERE, "local_test_data")
    os.makedirs(data_dir, exist_ok=True)
    os.environ["MOBILE_DB"] = os.path.join(data_dir, "demo.db" if args.demo else "linked.db")
    if args.desk_fingerprint:
        os.environ["DESK_KEY_SHA256"] = args.desk_fingerprint.strip().lower()
    sys.path.insert(0, HERE)
    import app as server                                   # noqa: E402  (after MOBILE_DB is set)
    if args.demo:
        seed_demo(server)
    addrs = wifi_addresses()
    print("\n  SGH Home Care phone app: local test server")
    print("  On the phone (same Wi-Fi as this PC) open:")
    for a in addrs or ["<this PC's IP address>"]:
        print(f"      http://{a}:{PORT}")
    if args.demo:
        print("  Sign in with staff ID 900001 and PIN 2468 (made-up patients only).")
    else:
        print(f"  Desktop: Settings & Tools > Mobile app > address http://localhost:{PORT} > Save > Sync now.")
    print("  Stop with Ctrl+C.\n")
    import uvicorn                                          # noqa: E402
    uvicorn.run(server.app, host="0.0.0.0", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()

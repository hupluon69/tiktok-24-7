#!/usr/bin/env python3
"""Tự tải và lọc proxy HTTP miễn phí chạy được với Leofame -> xuất ra proxies.txt."""
from __future__ import annotations

import concurrent.futures
import os
import re
import time
import requests

SOURCES = [
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=all&ssl=all&anonymity=all",
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
]

OUT_FILE = "proxies.txt"
TEST_URL = "https://leofame.com/free-tiktok-views"
MAX_WORKERS = 80
TIMEOUT = 6.0
TARGET_COUNT = 50  # Dừng sớm khi đã lọc đủ 50 proxy sống (đặt 0 để quét hết)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def fetch_raw_proxies() -> list[str]:
    found: set[str] = set()
    ip_port_re = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d{2,5}\b")
    for url in SOURCES:
        try:
            r = requests.get(url, timeout=10)
            if r.ok:
                matches = ip_port_re.findall(r.text)
                found.update(matches)
                print(f"[+] Lấy được {len(matches):>4} proxy từ {url.split('/')[2]}")
        except Exception as e:
            print(f"[!] Bỏ qua nguồn {url.split('/')[2]}: {e}")
    return list(found)


def check_proxy(proxy: str) -> str | None:
    proxies = {"http": f"http://{proxy}", "https": f"http://{proxy}"}
    try:
        r = requests.get(
            TEST_URL,
            headers={"User-Agent": UA},
            proxies=proxies,
            timeout=(4.0, TIMEOUT),
        )
        if r.status_code == 200 and 'name="token"' in r.text:
            return proxy
    except Exception:
        pass
    return None


def load_existing(path: str) -> list[str]:
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(s)
    return out


def main() -> None:
    t0 = time.time()
    print("=== TẢI DANH SÁCH PROXY MIỄN PHÍ ===")
    raw = fetch_raw_proxies()
    if not raw:
        print("Không tải được proxy nào. Kiểm tra lại kết nối mạng.")
        return

    print(f"\n=== ĐANG LỌC {len(raw)} PROXY (test trực tiếp trên Leofame) ===")
    good: list[str] = []
    checked = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = [ex.submit(check_proxy, p) for p in raw]
        for fut in concurrent.futures.as_completed(futs):
            checked += 1
            res = fut.result()
            if res:
                good.append(res)
                print(f"  [OK {len(good):>2}] {res}")
                if TARGET_COUNT and len(good) >= TARGET_COUNT:
                    for f in futs:
                        f.cancel()
                    break
            if checked % 200 == 0:
                print(f"  ... đã kiểm tra {checked}/{len(raw)} | sống: {len(good)}")

    # Giữ lại các proxy có user:pass cũ (ví dụ Webshare) ở đầu danh sách
    old_private = [p for p in load_existing(OUT_FILE) if p.count(":") == 3 or "@" in p]
    final_list = list(dict.fromkeys(old_private + good))

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(final_list) + ("\n" if final_list else ""))

    print(f"\nHoàn tất trong {time.time() - t0:.1f}s!")
    print(f"- Giữ lại proxy riêng cũ: {len(old_private)}")
    print(f"- Proxy miễn phí sống mới: {len(good)}")
    print(f"- Tổng đã lưu vào {OUT_FILE}: {len(final_list)}")


if __name__ == "__main__":
    main()
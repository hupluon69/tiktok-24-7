#!/usr/bin/env python3
"""Tải và lọc proxy HTTP "sạch" hơn cho Leofame (loại 403/block/chậm) -> xuất ra proxies.txt."""
from __future__ import annotations

import concurrent.futures
import os
import random
import re
import time
import requests

SOURCES = [
    # API công khai
    "https://api.proxyscrape.com/v2/?request=displayproxies&protocol=http&timeout=5000&country=all&ssl=all&anonymity=all",
    "https://www.proxy-list.download/api/v1/get?type=http",
    "https://api.openproxylist.xyz/http.txt",
    "https://proxyspace.pro/http.txt",
    # Các kho GitHub cập nhật tự động
    "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/http.txt",
    "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt",
    "https://raw.githubusercontent.com/clarketm/proxy-list/master/proxy-list-raw.txt",
    "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/protocols/http/data.txt",
    "https://raw.githubusercontent.com/vakhov/fresh-proxy-list/master/http.txt",
    "https://raw.githubusercontent.com/mmpx12/proxy-list/master/http.txt",
    "https://raw.githubusercontent.com/sunny9577/proxy-scraper/master/generated/http_proxies.txt",
    "https://raw.githubusercontent.com/MuRongPIG/Proxy-Master/main/http.txt",
    "https://raw.githubusercontent.com/officialputuid/KangProxy/KangProxy/http/http.txt",
    "https://raw.githubusercontent.com/Roosterkid/openproxylist/main/HTTPS_RAW.txt",
    "https://raw.githubusercontent.com/ErcinDedeoglu/proxies/main/proxies/http.txt",
    "https://raw.githubusercontent.com/Zaeem20/FREE_PROXIES_LIST/master/http.txt",
]

OUT_FILE = "proxies.txt"
TEST_URL = "https://leofame.com/free-tiktok-views"
MAX_WORKERS = 200
CONNECT_TIMEOUT = 2.0
READ_TIMEOUT = 2.5
MAX_LATENCY_SEC = 2.5
TARGET_COUNT = 100  # Ưu tiên chất lượng (100 proxy sạch) thay vì gom nhiều proxy dễ 403

BLOCK_MARKERS = (
    "<title>Error</title>",
    "cf-browser-verification",
    "Attention Required! | Cloudflare",
    "Just a moment...",
    "Access denied",
    "ERR_ACCESS_DENIED",
    "Proxy Authentication Required",
)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)


def fetch_raw_proxies() -> list[str]:
    found: set[str] = set()
    ip_port_re = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d{2,5}\b")
    for url in SOURCES:
        host = url.split("/")[2]
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=10)
            if r.ok:
                matches = ip_port_re.findall(r.text)
                found.update(matches)
                print(f"[+] Lấy được {len(matches):>5} proxy từ {host}")
        except Exception as e:
            print(f"[!] Bỏ qua nguồn {host}: {e}")
    proxies = list(found)
    random.shuffle(proxies)
    return proxies


def is_clean_leofame_response(status_code: int, text: str) -> bool:
    if status_code != 200:
        return False
    if 'name="token"' not in text:
        return False
    low = text.lower()
    for marker in BLOCK_MARKERS:
        if marker.lower() in low:
            return False
    return True


def check_proxy_clean(proxy: str) -> tuple[str, float] | None:
    proxies = {"http": f"http://{proxy}", "https": f"http://{proxy}"}
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
        "Connection": "close",
    }
    t_start = time.monotonic()
    try:
        r = requests.get(
            TEST_URL,
            headers=headers,
            proxies=proxies,
            timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
            allow_redirects=True,
        )
        elapsed = time.monotonic() - t_start
        if elapsed > MAX_LATENCY_SEC:
            return None
        if is_clean_leofame_response(r.status_code, r.text):
            # Kiểm tra thêm header lộ proxy/chặn cơ bản nếu có
            via = (r.headers.get("Via") or "").lower()
            if "cloudflare" in (r.headers.get("Server") or "").lower() and r.status_code in (403, 429):
                return None
            if "squid" in via and "anonymous" not in via:
                return None
            return (proxy, elapsed)
    except Exception:
        pass
    return None


def load_existing(path: str) -> list[str]:
    if not os.path.exists(path):
        return []
    out: list[str] = []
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

    print(
        f"\n=== ĐANG LỌC SẠCH {len(raw)} PROXY (mục tiêu: {TARGET_COUNT or 'tất cả'}, "
        f"luồng: {MAX_WORKERS}, latency <= {MAX_LATENCY_SEC}s) ==="
    )
    scored: list[tuple[str, float]] = []
    checked = 0

    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
            futs = [ex.submit(check_proxy_clean, p) for p in raw]
            for fut in concurrent.futures.as_completed(futs):
                checked += 1
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res:
                    proxy, elapsed = res
                    scored.append((proxy, elapsed))
                    print(f"  [CLEAN {len(scored):>3}] {proxy:<22} ({elapsed:.2f}s)")
                    if TARGET_COUNT and len(scored) >= TARGET_COUNT:
                        for f in futs:
                            f.cancel()
                        break
                if checked % 500 == 0:
                    print(f"  ... đã kiểm tra {checked}/{len(raw)} | sạch: {len(scored)}")
    except KeyboardInterrupt:
        print("\n[!] Đã dừng lọc sớm theo yêu cầu người dùng.")

    # Sắp xếp proxy miễn phí theo độ trễ tăng dần (nhanh nhất lên trước)
    scored.sort(key=lambda x: x[1])
    good = [p for p, _ in scored]

    # Giữ proxy riêng (user:pass hoặc @) ở đầu danh sách
    old_private = [p for p in load_existing(OUT_FILE) if p.count(":") == 3 or "@" in p]
    final_list = list(dict.fromkeys(old_private + good))

    with open(OUT_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(final_list) + ("\n" if final_list else ""))

    print(f"\nHoàn tất trong {time.time() - t0:.1f}s!")
    print(f"- Giữ lại proxy riêng cũ: {len(old_private)}")
    print(f"- Proxy miễn phí sạch mới: {len(good)}")
    print(f"- Tổng đã lưu vào {OUT_FILE}: {len(final_list)}")


if __name__ == "__main__":
    main()

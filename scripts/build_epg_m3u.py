import json
import os
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from bs4 import BeautifulSoup

URLS = {
    "star-sports-1-hd": "https://www.epgschedule.com/channel/star-sports-1-hd/",
    "star-sports-1-hindi-hd": "https://www.epgschedule.com/channel/star-sports-1-hindi-hd/",
    "star-sports-2-hd": "https://www.epgschedule.com/channel/star-sports-2-hd/",
    "star-sports-2-hindi-hd": "https://www.epgschedule.com/channel/star-sports-2-hindi-hd/",
    "star-sports-3": "https://www.epgschedule.com/channel/star-sports-3/",
    "star-sports-khel": "https://www.epgschedule.com/channel/star-sports-khel/",
    "dd-sports": "https://www.epgschedule.com/channel/dd-sports/",
    "star-sports-select-1": "https://www.epgschedule.com/channel/star-sports-select-1/",
    "star-sports-select-2": "https://www.epgschedule.com/channel/star-sports-select-2/",
    "EUROSPORT HD": "https://www.epgschedule.com/channel/eurosport-hd/",
    "EUROSPORT SD": "https://www.epgschedule.com/channel/eurosport/",
    "Sony sports 3 Hindi HD": "https://www.epgschedule.com/channel/sony-sports-ten-3-hindi-hd/",
    "Sony sports 1 HD": "https://www.epgschedule.com/channel/sony-sports-ten-1-hd/",
    "Sony sports 2 HD": "https://www.epgschedule.com/channel/sony-sports-ten-2-hd/",
    "Sony sports 5 HD": "https://www.epgschedule.com/channel/sony-sports-ten-5-hd/",
    "Sony sports 4 Tamil": "https://www.epgschedule.com/channel/sony-sports-ten-4-tamil/",
    "Sony sports 4 Telugu": "https://www.epgschedule.com/channel/sony-sports-ten-4-telugu/",
    "Sony sports 4 Kannada": "https://www.epgschedule.com/channel/sony-sports-ten-4-kannada/",
    "Unite8 Sports 2 HD": "https://www.epgschedule.com/channel/unite8-sports-2-hd/",
    "Unite8 Sports 1 HD": "https://www.epgschedule.com/channel/unite8-sports-1-hd/",
    "dd-sports-1": "https://www.epgschedule.com/channel/dd-sports-1/",
    # Naye channels yahan comma laga kar add kar sakte hain
}

PLAYLIST_URL = "https://mainplaylist.poonamchouhan076.workers.dev/"
SONY_PLAYLIST_URL = "https://raw.githubusercontent.com/sportlive18/Sonyliv-Playlist-Autoupdate/refs/heads/main/sony.m3u"
JIO_PLAYLIST_URL = "https://raw.githubusercontent.com/Prtstream820894/Jio-tv-playlist/refs/heads/main/playlist.m3u"

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-IN,en-US;q=0.9,en;q=0.8",
    "Referer": "https://www.epgschedule.com/",
    "Upgrade-Insecure-Requests": "1",
}


def log(msg: str) -> None:
    print(msg, flush=True)


def make_channel_name(slug: str) -> str:
    name = " ".join(w.capitalize() for w in slug.split("-"))
    return re.sub(r"\bHd\b", "HD", name)


def extract_live_from_html(html: str) -> str:
    if not html:
        return ""

    soup = BeautifulSoup(html, "html.parser")
    el = soup.select_one("#live-now .live-title, .live-title")
    if el:
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if "live" in text.lower():
            return text

    ld_match = re.search(
        r'"name"\s*:\s*"([^"]+)"[\s\S]{0,400}?"isLiveBroadcast"\s*:\s*true',
        html,
        re.IGNORECASE,
    )
    if ld_match:
        return ld_match.group(1).strip()

    return ""


def fetch_epg_requests(url: str) -> tuple[int, str]:
    session = requests.Session()
    for attempt in range(2):
        try:
            r = session.get(url, headers=HEADERS, timeout=15)
            if r.status_code in (409, 429) and attempt == 0:
                time.sleep(1.2)
                continue
            return r.status_code, r.text if r.ok else ""
        except requests.RequestException:
            if attempt == 0:
                time.sleep(0.8)
    return 0, ""


def _fetch_real_browser_source(slug: str, url: str) -> tuple[str, tuple[int, str]]:
    from playwright.sync_api import sync_playwright

    blocked_hosts = (
        "googlesyndication.com",
        "googletagmanager.com",
        "google-analytics.com",
        "statcounter.com",
        "doubleclick.net",
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        context = browser.new_context(
            user_agent=USER_AGENT,
            locale="en-IN",
            viewport={"width": 412, "height": 915},
            is_mobile=True,
            has_touch=True,
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });"
        )
        page = context.new_page()
        page.set_default_timeout(15000)

        def route_handler(route):
            req = route.request
            if req.resource_type in ("image", "media", "font") or any(
                h in req.url for h in blocked_hosts
            ):
                route.abort()
            else:
                route.continue_()

        page.route("**/*", route_handler)

        try:
            # 1) Pehle site ka home page open karke session/referer banate hain
            try:
                page.goto("https://www.epgschedule.com/", wait_until="domcontentloaded", timeout=12000)
                page.wait_for_timeout(random.randint(400, 900))
            except Exception:
                pass

            # 2) Channel page open karke rendered source read karte hain
            resp = page.goto(url, wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(random.randint(700, 1300))
            status = resp.status if resp else 0
            source_html = page.evaluate("() => document.documentElement.outerHTML") or page.content()

            # 3) Agar page abhi bhi block/empty lage toh view-source: URL try karte hain
            if status in (0, 403, 409, 429, 503) or len(source_html) < 1000:
                try:
                    vs_page = context.new_page()
                    vs_page.goto(f"view-source:{url}", wait_until="domcontentloaded", timeout=12000)
                    vs_text = vs_page.evaluate(
                        "() => document.body ? document.body.innerText : document.documentElement.innerText"
                    )
                    if vs_text and len(vs_text) > len(source_html):
                        source_html = vs_text
                        if status == 0:
                            status = 200
                    vs_page.close()
                except Exception:
                    pass

            return slug, (status, source_html)
        except Exception as e:
            log(f"[webview-err] {slug}: {type(e).__name__}: {str(e)[:120]}")
            return slug, (0, "")
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


def fetch_epg_playwright_batch(items: list[tuple[str, str]]) -> dict[str, tuple[int, str]]:
    out = {}
    try:
        import playwright.sync_api  # noqa: F401
    except ImportError:
        return out

    log(f"[webview] Running {len(items)} isolated browser contexts (2 parallel)...")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = {
            pool.submit(_fetch_real_browser_source, slug, url): slug
            for slug, url in items
        }
        for fut in as_completed(futures):
            slug = futures[fut]
            try:
                res_slug, result = fut.result(timeout=45)
                out[res_slug] = result
                log(f"[webview] {res_slug} -> status {result[0]} (len={len(result[1])})")
            except Exception as e:
                out[slug] = (0, "")
                log(f"[webview] {slug} -> timeout/error: {e}")
    return out


def build_channels_json(previous_json: dict) -> dict:
    channels_data = {}
    blocked_items = []

    log(f"[http] Fetching {len(URLS)} channels...")
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(fetch_epg_requests, url): (slug, url)
            for slug, url in URLS.items()
        }
        for fut in as_completed(futures):
            slug, url = futures[fut]
            status, html = fut.result()
            title = extract_live_from_html(html)
            channel_name = make_channel_name(slug)

            if title:
                channels_data[slug] = {
                    "status": "live",
                    "title": title,
                    "channel_name": channel_name,
                }
            else:
                channels_data[slug] = {
                    "status": "offline",
                    "title": None,
                    "channel_name": channel_name,
                    "debug_status": status,
                }
                if status in (403, 409, 429, 503, 0):
                    blocked_items.append((slug, url))

    if blocked_items and os.getenv("USE_PLAYWRIGHT_FALLBACK", "1") == "1":
        pw_results = fetch_epg_playwright_batch(blocked_items)
        for slug, (status, html) in pw_results.items():
            title = extract_live_from_html(html)
            channel_name = make_channel_name(slug)
            if title:
                channels_data[slug] = {
                    "status": "live",
                    "title": title,
                    "channel_name": channel_name,
                }
            elif previous_json.get(slug, {}).get("status") == "live":
                channels_data[slug] = {
                    **previous_json[slug],
                    "stale": True,
                    "debug_status": status,
                }
            else:
                channels_data[slug] = {
                    "status": "offline",
                    "title": None,
                    "channel_name": channel_name,
                    "debug_status": status,
                }

    return {slug: channels_data[slug] for slug in URLS}


def parse_playlist_blocks(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?=#EXTINF:)", text)
    return [b for b in parts if b.strip().startswith("#EXTINF:")]


def fetch_text_safe(url: str) -> str:
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=20)
        return r.text if r.ok else ""
    except requests.RequestException:
        return ""


def find_in_blocks(blocks: list[str], search_key: str, exclude_digital: bool = False) -> str | None:
    key = search_key.lower().strip()
    for block in blocks:
        first_line = block.splitlines()[0].lower() if block.splitlines() else ""
        comma_idx = first_line.find(",")
        channel_name = (first_line[comma_idx + 1 :] if comma_idx != -1 else first_line).strip()

        if exclude_digital and "digital" in channel_name:
            continue

        if "star sports 1 hindi hd" in key and "star sports 1 hindi" in channel_name:
            return block
        if "star sports 1 hd" in key and "star sports 1" in channel_name:
            return block
        if "star sports 2 hindi hd" in key and "star sports hindi 2" in channel_name:
            return block
        if "star sports 2 hd" in key and "star sports 2" in channel_name:
            return block
        if "star sports 3" in key and "star sports 3" in channel_name:
            return block
        if "select 1" in key and "star sports select 1" in channel_name:
            return block
        if "select 2" in key and "star sports select 2" in channel_name:
            return block

        normalized_key = re.sub(r"\s+", " ", re.sub(r"\bhd\b", "", key)).strip()
        if normalized_key and normalized_key in channel_name:
            return block
    return None


def rewrite_m3u_block(block: str, clean_title: str) -> str:
    modified = block.strip()
    modified = re.sub(
        r'group-title="[^"]*"',
        'group-title="✨✦ʟɪᴠᴇ ᴇᴠᴇɴᴛꜱ✦✨"',
        modified,
        count=1,
        flags=re.IGNORECASE,
    )

    first_nl = modified.find("\n")
    meta_line = modified[:first_nl] if first_nl != -1 else modified
    rest = modified[len(meta_line) :]

    comma_idx = meta_line.rfind(",")
    logo_idx = meta_line.find("tvg-logo")
    kodiprop_idx = meta_line.find("#KODIPROP")

    if comma_idx != -1 and (logo_idx == -1 or comma_idx > logo_idx):
        new_meta = meta_line[: comma_idx + 1] + clean_title
    elif kodiprop_idx != -1:
        new_meta = meta_line[:kodiprop_idx] + "," + clean_title + meta_line[kodiprop_idx:]
    else:
        new_meta = meta_line + "," + clean_title

    return new_meta + rest


def build_m3u(channels_data: dict) -> str:
    log("[m3u] Fetching Primary, Sony, Jio playlists...")
    primary_blocks = parse_playlist_blocks(fetch_text_safe(PLAYLIST_URL))
    sony_blocks = parse_playlist_blocks(fetch_text_safe(SONY_PLAYLIST_URL))
    jio_blocks = parse_playlist_blocks(fetch_text_safe(JIO_PLAYLIST_URL))

    def find_channel(search_key: str, exclude_digital: bool) -> str | None:
        return (
            find_in_blocks(primary_blocks, search_key, exclude_digital)
            or find_in_blocks(sony_blocks, search_key, exclude_digital)
            or find_in_blocks(jio_blocks, search_key, exclude_digital)
        )

    lines = ["#EXTM3U"]
    matched_count = 0
    for _, info in channels_data.items():
        if info.get("status") != "live" or not info.get("title") or not info.get("channel_name"):
            continue

        search_key = info["channel_name"].lower()
        matched = find_channel(search_key, True) or find_channel(search_key, False)
        if not matched:
            continue

        lines.append(rewrite_m3u_block(matched, info["title"]))
        matched_count += 1

    log(f"[m3u] Matched {matched_count} live channels.")
    return "\n\n".join(lines) + "\n"


def main() -> None:
    out_dir = Path("output")
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "channels_live.json"
    m3u_path = out_dir / "live_events.m3u"

    previous_json = {}
    if json_path.exists():
        try:
            previous_json = json.loads(json_path.read_text(encoding="utf-8"))
        except Exception:
            previous_json = {}

    channels_data = build_channels_json(previous_json)
    json_path.write_text(json.dumps(channels_data, indent=2, ensure_ascii=False), encoding="utf-8")

    m3u_text = build_m3u(channels_data)
    m3u_path.write_text(m3u_text, encoding="utf-8")
    log("[done] Wrote output/channels_live.json and output/live_events.m3u")


if __name__ == "__main__":
    main()

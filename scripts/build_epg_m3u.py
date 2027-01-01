import gzip
import io
import json
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from sport_logos import build_sport_logo, make_logo_filename

EPG_GZ_URL = os.getenv("EPG_GZ_URL", "https://avkb.short.gy/jioepg.xml.gz")

PLAYLIST_URL = "https://mainplaylist.poonamchouhan076.workers.dev/"
SONY_PLAYLIST_URL = "https://raw.githubusercontent.com/sportlive18/Sonyliv-Playlist-Autoupdate/refs/heads/main/sony.m3u"
JIO_PLAYLIST_URL = "https://raw.githubusercontent.com/Prtstream820894/Jio-tv-playlist/refs/heads/main/playlist.m3u"

LOGO_DIR = Path("output/logos")
RAW_LOGO_BASE = os.getenv(
    "RAW_LOGO_BASE",
    "https://raw.githubusercontent.com/poonamchouhan54/Star-epg/main/output/logos",
)

# Sirf sports/events channels chahiye toh True rakho; sab EPG live channels chahiye toh False
SPORTS_ONLY = os.getenv("SPORTS_ONLY", "true").lower() == "true"

SPORTS_FILTER_RE = re.compile(
    r"\b(cricket|t20|odi|test|ipl|bbl|psl|cpl|football|soccer|fifa|uefa|premier league|la liga|"
    r"serie a|bundesliga|ucl|isl|kabaddi|pkl|tennis|atp|wta|wwe|ufc|mma|f1|motogp|hockey|sports|live)\b",
    re.IGNORECASE,
)

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
)


def log(msg: str) -> None:
    print(msg, flush=True)


def parse_xmltv_time(raw: str | None) -> datetime | None:
    if not raw:
        return None
    s = raw.strip()
    m = re.match(r"^(\d{14})(?:\s*([+-]\d{4}|Z))?$", s)
    if not m:
        return None
    dt = datetime.strptime(m.group(1), "%Y%m%d%H%M%S")
    tz_part = m.group(2)
    if not tz_part or tz_part == "Z":
        return dt.replace(tzinfo=timezone.utc)
    sign = 1 if tz_part[0] == "+" else -1
    hours = int(tz_part[1:3])
    mins = int(tz_part[3:5])
    return dt.replace(tzinfo=timezone(sign * timedelta(hours=hours, minutes=mins)))


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def fetch_epg_xml(url: str) -> bytes:
    r = requests.get(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        allow_redirects=True,
        timeout=45,
    )
    r.raise_for_status()
    raw = r.content
    if raw[:2] == b"\x1f\x8b":
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
            return gz.read()
    return raw


def extract_live_from_epg(xml_bytes: bytes) -> dict[str, dict]:
    root = ET.fromstring(xml_bytes)
    now = datetime.now(timezone.utc)

    id_to_names: dict[str, list[str]] = {}
    for ch in root.findall("channel"):
        cid = (ch.attrib.get("id") or "").strip()
        if not cid:
            continue
        names = [
            re.sub(r"\s+", " ", (dn.text or "")).strip()
            for dn in ch.findall("display-name")
            if (dn.text or "").strip()
        ]
        if cid not in names:
            names.append(cid)
        id_to_names[cid] = names

    live_map: dict[str, dict] = {}
    for prog in root.findall("programme"):
        cid = (prog.attrib.get("channel") or "").strip()
        if not cid:
            continue
        start_dt = parse_xmltv_time(prog.attrib.get("start"))
        stop_dt = parse_xmltv_time(prog.attrib.get("stop"))
        if not start_dt or not stop_dt or not (start_dt <= now < stop_dt):
            continue

        title_el = prog.find("title")
        title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
        if not title:
            continue

        names = id_to_names.get(cid, [cid])
        primary_name = names[0]

        if SPORTS_ONLY and not SPORTS_FILTER_RE.search(f"{title} {' '.join(names)}"):
            continue

        live_map[cid] = {
            "channel_id": cid,
            "channel_name": primary_name,
            "aliases": names,
            "title": title,
            "status": "live",
        }

    return live_map


def parse_playlist_blocks(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"(?=#EXTINF:)", text)
    return [b for b in parts if b.strip().startswith("#EXTINF:")]


def fetch_text_safe(url: str) -> str:
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=25)
        return r.text if r.ok else ""
    except requests.RequestException:
        return ""


def extract_extinf_name(block: str) -> str:
    first_line = block.splitlines()[0] if block.splitlines() else ""
    comma_idx = first_line.rfind(",")
    return (first_line[comma_idx + 1 :] if comma_idx != -1 else first_line).strip()


def find_matching_block(blocks: list[str], aliases: list[str], exclude_digital: bool = False) -> str | None:
    norm_aliases = [norm_text(a) for a in aliases if norm_text(a)]
    if not norm_aliases:
        return None

    for block in blocks:
        ch_name = extract_extinf_name(block).lower()
        if exclude_digital and "digital" in ch_name:
            continue
        norm_ch = norm_text(ch_name)
        for alias in norm_aliases:
            if alias == norm_ch or (len(alias) >= 5 and alias in norm_ch):
                return block
    return None


def rewrite_m3u_block(block: str, clean_title: str, logo_url: str) -> str:
    modified = block.strip()

    # 1) Group replace
    modified = re.sub(
        r'group-title="[^"]*"',
        'group-title="✨✦ʟɪᴠᴇ ᴇᴠᴇɴᴛꜱ✦✨"',
        modified,
        count=1,
        flags=re.IGNORECASE,
    )

    # 2) tvg-logo replace (ya add agar missing ho)
    if re.search(r'tvg-logo="[^"]*"', modified, flags=re.IGNORECASE):
        modified = re.sub(
            r'tvg-logo="[^"]*"',
            f'tvg-logo="{logo_url}"',
            modified,
            count=1,
            flags=re.IGNORECASE,
        )
    else:
        modified = re.sub(
            r"^(#EXTINF:[^\r\n]*?)(,)",
            rf'\1 tvg-logo="{logo_url}"\2',
            modified,
            count=1,
        )

    # 3) Title replace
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


def cleanup_unused_logos(used_files: set[str]) -> None:
    if not LOGO_DIR.exists():
        return
    for p in LOGO_DIR.iterdir():
        if p.is_file() and p.name not in used_files:
            try:
                p.unlink()
            except Exception:
                pass


def main() -> None:
    out_dir = Path("output")
    out_dir.mkdir(parents=True, exist_ok=True)
    LOGO_DIR.mkdir(parents=True, exist_ok=True)

    json_path = out_dir / "channels_live.json"
    m3u_path = out_dir / "live_events.m3u"

    log(f"[epg] Downloading {EPG_GZ_URL} ...")
    xml_bytes = fetch_epg_xml(EPG_GZ_URL)
    epg_live = extract_live_from_epg(xml_bytes)
    log(f"[epg] Live entries found: {len(epg_live)} (SPORTS_ONLY={SPORTS_ONLY})")

    log("[m3u] Fetching Primary, Sony, Jio playlists...")
    primary_blocks = parse_playlist_blocks(fetch_text_safe(PLAYLIST_URL))
    sony_blocks = parse_playlist_blocks(fetch_text_safe(SONY_PLAYLIST_URL))
    jio_blocks = parse_playlist_blocks(fetch_text_safe(JIO_PLAYLIST_URL))

    def find_channel(aliases: list[str], exclude_digital: bool) -> str | None:
        return (
            find_matching_block(primary_blocks, aliases, exclude_digital)
            or find_matching_block(sony_blocks, aliases, exclude_digital)
            or find_matching_block(jio_blocks, aliases, exclude_digital)
        )

    lines = ["#EXTM3U"]
    saved_json: dict[str, dict] = {}
    used_logos: set[str] = set()
    matched_count = 0

    for cid, info in epg_live.items():
        aliases = info["aliases"]
        matched = find_channel(aliases, True) or find_channel(aliases, False)
        if not matched:
            continue

        title = info["title"]
        ch_name = info["channel_name"]

        sport = re.sub(r"[^a-z0-9]+", "", ch_name.lower()) or "sports"
        filename = make_logo_filename(f"{ch_name} {title}", sport)
        logo_file = LOGO_DIR / filename

        if not logo_file.exists():
            try:
                build_sport_logo(title, str(logo_file), channel_name=ch_name, size=1024)
            except Exception as e:
                log(f"[logo-err] {ch_name}: {e}")

        logo_url = f"{RAW_LOGO_BASE.rstrip('/')}/{urllib.parse.quote(filename)}"
        if logo_file.exists():
            used_logos.add(filename)

        lines.append(rewrite_m3u_block(matched, title, logo_url))
        saved_json[cid] = {
            "status": "live",
            "channel_name": ch_name,
            "title": title,
            "tvg_logo": logo_url,
        }
        matched_count += 1

    cleanup_unused_logos(used_logos)

    json_path.write_text(json.dumps(saved_json, indent=2, ensure_ascii=False), encoding="utf-8")
    m3u_path.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    log(f"[done] Matched {matched_count} EPG live channels -> {m3u_path}")


if __name__ == "__main__":
    main()

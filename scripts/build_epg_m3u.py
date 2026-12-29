import gzip
import io
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

import requests

EPG_GZ_URL = "https://avkb.short.gy/epg.xml.gz"

PLAYLIST_URL = "https://mainplaylist.poonamchouhan076.workers.dev/"
SONY_PLAYLIST_URL = "https://raw.githubusercontent.com/sportlive18/Sonyliv-Playlist-Autoupdate/refs/heads/main/sony.m3u"
JIO_PLAYLIST_URL = "https://raw.githubusercontent.com/Prtstream820894/Jio-tv-playlist/refs/heads/main/playlist.m3u"

CHANNEL_SLUGS = {
    "star-sports-1-hd": ["star sports 1 hd", "star sports 1"],
    "star-sports-1-hindi-hd": ["star sports 1 hindi hd", "star sports 1 hindi"],
    "star-sports-2-hd": ["star sports 2 hd", "star sports 2"],
    "star-sports-2-hindi-hd": ["star sports 2 hindi hd", "star sports hindi 2"],
    "star-sports-3": ["star sports 3"],
    "star-sports-khel": ["star sports khel"],
    "dd-sports": ["dd sports"],
    "star-sports-select-1": ["star sports select 1"],
    "star-sports-select-2": ["star sports select 2"],
    "EUROSPORT HD": ["eurosport hd"],
    "EUROSPORT SD": ["eurosport"],
    "Sony sports 3 Hindi HD": ["sony sports ten 3 hindi hd", "sony sports 3 hindi"],
    "Sony sports 1 HD": ["sony sports ten 1 hd", "sony sports 1"],
    "Sony sports 2 HD": ["sony sports ten 2 hd", "sony sports 2"],
    "Sony sports 5 HD": ["sony sports ten 5 hd", "sony sports 5"],
    "Sony sports 4 Tamil": ["sony sports ten 4 tamil", "sony sports 4 tamil"],
    "Sony sports 4 Telugu": ["sony sports ten 4 telugu", "sony sports 4 telugu"],
    "Sony sports 4 Kannada": ["sony sports ten 4 kannada", "sony sports 4 kannada"],
    "Unite8 Sports 2 HD": ["unite8 sports 2 hd", "unite8 sports 2"],
    "Unite8 Sports 1 HD": ["unite8 sports 1 hd", "unite8 sports 1"],
    "dd-sports-1": ["dd sports 1"],
}

USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
)


def log(msg: str) -> None:
    print(msg, flush=True)


def make_channel_name(slug: str) -> str:
    name = " ".join(w.capitalize() for w in slug.split("-"))
    return re.sub(r"\bHd\b", "HD", name)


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
    from datetime import timedelta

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


def build_channels_from_xmltv(xml_bytes: bytes, previous_json: dict) -> dict:
    root = ET.fromstring(xml_bytes)
    now = datetime.now(timezone.utc)

    # channel_id -> list of normalized display names
    id_to_names: dict[str, list[str]] = {}
    for ch in root.findall("channel"):
        cid = (ch.attrib.get("id") or "").strip()
        if not cid:
            continue
        names = [norm_text(dn.text or "") for dn in ch.findall("display-name") if (dn.text or "").strip()]
        names.append(norm_text(cid))
        id_to_names[cid] = names

    # Map each slug to matching channel IDs
    slug_to_cids: dict[str, set[str]] = {slug: set() for slug in CHANNEL_SLUGS}
    for cid, names in id_to_names.items():
        hay = " | ".join(names)
        for slug, aliases in CHANNEL_SLUGS.items():
            if any(norm_text(a) in hay for a in aliases):
                slug_to_cids[slug].add(cid)

    # Collect currently live programmes
    live_by_cid: dict[str, str] = {}
    for prog in root.findall("programme"):
        cid = (prog.attrib.get("channel") or "").strip()
        if not cid:
            continue
        start_dt = parse_xmltv_time(prog.attrib.get("start"))
        stop_dt = parse_xmltv_time(prog.attrib.get("stop"))
        if not start_dt or not stop_dt:
            continue
        if start_dt <= now < stop_dt:
            title_el = prog.find("title")
            title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
            if title:
                live_by_cid[cid] = title

    channels_data = {}
    for slug in CHANNEL_SLUGS:
        channel_name = make_channel_name(slug)
        matched_title = None
        for cid in slug_to_cids[slug]:
            if cid in live_by_cid:
                matched_title = live_by_cid[cid]
                break

        if matched_title:
            channels_data[slug] = {
                "status": "live",
                "title": matched_title,
                "channel_name": channel_name,
            }
        elif previous_json.get(slug, {}).get("status") == "live":
            channels_data[slug] = {
                **previous_json[slug],
                "stale": True,
            }
        else:
            channels_data[slug] = {
                "status": "offline",
                "title": None,
                "channel_name": channel_name,
            }

    return channels_data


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

    log(f"[epg] Downloading {EPG_GZ_URL} ...")
    try:
        xml_bytes = fetch_epg_xml(EPG_GZ_URL)
        channels_data = build_channels_from_xmltv(xml_bytes, previous_json)
    except Exception as e:
        log(f"[epg-err] {type(e).__name__}: {e}")
        channels_data = previous_json

    json_path.write_text(json.dumps(channels_data, indent=2, ensure_ascii=False), encoding="utf-8")

    m3u_text = build_m3u(channels_data)
    m3u_path.write_text(m3u_text, encoding="utf-8")
    log("[done] Wrote output/channels_live.json and output/live_events.m3u")


if __name__ == "__main__":
    main()

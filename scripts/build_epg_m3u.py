import gzip
import hashlib
import io
import json
import math
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

IST_TZ = timezone(timedelta(hours=5, minutes=30))

EPG_GZ_URL = os.getenv(
    "EPG_GZ_URL",
    "https://epgshare01.online/epgshare01/epg_ripper_IN4.xml.gz",
)

PLAYLIST_URL = "https://mainplaylist.poonamchouhan076.workers.dev/"
SONY_PLAYLIST_URL = "https://raw.githubusercontent.com/sportlive18/Sonyliv-Playlist-Autoupdate/refs/heads/main/sony.m3u"
JIO_PLAYLIST_URL = "https://raw.githubusercontent.com/Prtstream820894/Jio-tv-playlist/refs/heads/main/playlist.m3u"

LOGO_DIR = Path("output/logos")
RAW_LOGO_BASE = os.getenv(
    "RAW_LOGO_BASE",
    "https://raw.githubusercontent.com/poonamchouhan54/Star-epg/main/output/logos",
)

# Sirf sports/events channels chahiye toh true; env se override ho sakta hai
SPORTS_ONLY = os.getenv("SPORTS_ONLY", "true").lower() == "true"
REQUIRE_LIVE_PREFIX = os.getenv("REQUIRE_LIVE_PREFIX", "true").lower() == "true"
PREFER_HD = os.getenv("PREFER_HD", "true").lower() == "true"

LIVE_START_RE = re.compile(r"^\s*live\b[\s:|\-–—]*", re.IGNORECASE)

SPORTS_CHANNEL_ALLOW_RE = re.compile(
    r"\b(star\s*sports|sony\s*(ten|sports|six|liv)|willow|espn|tnt\s*sports|sky\s*sports|"
    r"supersport|astro\s*cricket|dd\s*sports|eurosport|ten\s*cricket|ptv\s*sports|a\s*sports|"
    r"sports\s*18|sports18|jio\s*sports|fan\s*code|fancode|cricket|football|soccer|hockey|"
    r"tennis|kabaddi|wwe|ufc|mma|golf|f1|motogp|racing)\b",
    re.IGNORECASE,
)

SPORTS_KEYWORDS_RE = re.compile(
    r"\b(cricket|t20|odi|test|ipl|bbl|psl|cpl|wpl|ashes|wicket|innings|football|soccer|fifa|"
    r"uefa|premier\s*league|la\s*liga|serie\s*a|bundesliga|ucl|isl|kabaddi|pkl|pro\s*kabaddi|"
    r"tennis|atp|wta|wimbledon|roland\s*garros|us\s*open|australian\s*open|wwe|aew|ufc|mma|"
    r"wrestling|f1|motogp|hockey|sports)\b",
    re.IGNORECASE,
)

BLOCKED_NON_SPORTS_PATTERNS = [
    r"\bnews\b", r"\bसमाचार\b", r"\bbulletin\b", r"\bheadlines\b", r"\bdebate\b", r"\b aaj\s*tak\b",
    r"\baaj\s*tak\b", r"\bindia\s*tv\b", r"\brepublic\b", r"\btimes\s*now\b", r"\bcnbc\b",
    r"\bbbc\b", r"\bcnn\b", r"\bal\s*jazeera\b", r"\bndtv\b", r"\btv9\b", r"\bzeenews\b",
    r"\bzee\s*(news|tv|cinema|anmol|bharat|business|marathi|bangla|tamil|telugu|cafe|talkies)\b",
    r"\bsun\s*(news|tv|music|nxt|marathi|bangla|action|life|ktv)\b",
    r"\bcolors\b", r"\bstar\s*(plus|bharat|pravah|jalsha|vijay|maa|utsav|gold)\b",
    r"\bsony\s*(sab|pal|entertainment|marathi|aath|yay)\b", r"\b&tv\b", r"\bmtv\b", r"\bvh1\b",
    r"\bmovies?\b", r"\bcinema\b", r"\bserial\b", r"\bepisode\b", r"\bdrama\b", r"\bcartoon\b",
    r"\bkids\b", r"\bmusic\b", r"\bdevotional\b", r"\bbhakti\b", r"\bcomedy\b", r"\b reality\b",
]

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]

EMOJI_CACHE_DIR = Path("/tmp/twemoji_cache")

SPORT_THEMES = {
    "cricket": {
        "label": "CRICKET",
        "emoji": "🏏",
        "bg_inner": (88, 124, 168),
        "bg_outer": (16, 33, 64),
        "left_glow": (245, 132, 34),
        "right_glow": (28, 132, 225),
        "badge_fill": (212, 36, 52),
        "ring": (214, 178, 86),
        "pill_text": (255, 206, 26),
        "keywords": ["cricket", "t20", "odi", "test", "ipl", "bbl", "psl", "cpl", "wpl", "ashes", "wicket", "innings", "cric"],
    },
    "football": {
        "label": "FOOTBALL",
        "emoji": "⚽",
        "bg_inner": (24, 128, 96),
        "bg_outer": (7, 36, 34),
        "left_glow": (16, 185, 129),
        "right_glow": (37, 99, 235),
        "badge_fill": (22, 154, 98),
        "ring": (166, 240, 198),
        "pill_text": (130, 255, 190),
        "keywords": ["football", "soccer", "fifa", "uefa", "premier league", "la liga", "serie a", "bundesliga", "ucl", "isl", "fc ", " united", " city"],
    },
    "kabaddi": {
        "label": "KABADDI",
        "emoji": "🤼",
        "bg_inner": (184, 76, 28),
        "bg_outer": (48, 15, 12),
        "left_glow": (249, 115, 22),
        "right_glow": (225, 29, 72),
        "badge_fill": (232, 92, 24),
        "ring": (255, 205, 92),
        "pill_text": (255, 220, 110),
        "keywords": ["kabaddi", "pkl", "pro kabaddi", "raid", "super tackle"],
    },
    "tennis": {
        "label": "TENNIS",
        "emoji": "🎾",
        "bg_inner": (34, 112, 148),
        "bg_outer": (10, 28, 52),
        "left_glow": (132, 204, 22),
        "right_glow": (14, 165, 233),
        "badge_fill": (154, 206, 38),
        "ring": (240, 250, 180),
        "pill_text": (215, 255, 90),
        "keywords": ["tennis", "atp", "wta", "wimbledon", "roland garros", "us open", "australian open"],
    },
    "wrestling": {
        "label": "WRESTLING",
        "emoji": "🥊",
        "bg_inner": (146, 28, 52),
        "bg_outer": (26, 8, 18),
        "left_glow": (229, 9, 20),
        "right_glow": (124, 58, 237),
        "badge_fill": (204, 34, 50),
        "ring": (245, 196, 64),
        "pill_text": (255, 206, 26),
        "keywords": ["wwe", "aew", "ufc", "mma", "wrestling", "raw", "smackdown", "nxt"],
    },
    "sports": {
        "label": "SPORTS",
        "emoji": "🏏",
        "bg_inner": (72, 76, 148),
        "bg_outer": (16, 20, 46),
        "left_glow": (245, 158, 11),
        "right_glow": (59, 130, 246),
        "badge_fill": (212, 36, 52),
        "ring": (214, 184, 112),
        "pill_text": (255, 206, 26),
        "keywords": ["sport", "sports", "star sports", "sony ten", "sony sports", "willow", "espn", "tnt sports", "sky sports", "supersport", "astro cricket"],
    },
}

COUNTRY_META = {
    "india": ("in", "INDIA"), "ind": ("in", "INDIA"),
    "sri lanka": ("lk", "SRI LANKA"), "srilanka": ("lk", "SRI LANKA"), "sl": ("lk", "SRI LANKA"),
    "australia": ("au", "AUSTRALIA"), "aus": ("au", "AUSTRALIA"),
    "england": ("gb", "ENGLAND"), "eng": ("gb", "ENGLAND"),
    "pakistan": ("pk", "PAKISTAN"), "pak": ("pk", "PAKISTAN"),
    "new zealand": ("nz", "NEW ZEALAND"), "nz": ("nz", "NEW ZEALAND"),
    "south africa": ("za", "SOUTH AFRICA"), "sa": ("za", "SOUTH AFRICA"),
    "bangladesh": ("bd", "BANGLADESH"), "ban": ("bd", "BANGLADESH"),
    "afghanistan": ("af", "AFGHANISTAN"), "afg": ("af", "AFGHANISTAN"),
    "zimbabwe": ("zw", "ZIMBABWE"), "zim": ("zw", "ZIMBABWE"),
    "ireland": ("ie", "IRELAND"), "ire": ("ie", "IRELAND"),
    "west indies": ("jm", "WEST INDIES"), "wi": ("jm", "WEST INDIES"),
    "nepal": ("np", "NEPAL"), "uae": ("ae", "UAE"), "oman": ("om", "OMAN"),
    "scotland": ("gb", "SCOTLAND"), "netherlands": ("nl", "NETHERLANDS"), "namibia": ("na", "NAMIBIA"),
    "argentina": ("ar", "ARGENTINA"), "brazil": ("br", "BRAZIL"), "france": ("fr", "FRANCE"),
    "germany": ("de", "GERMANY"), "spain": ("es", "SPAIN"), "portugal": ("pt", "PORTUGAL"),
    "italy": ("it", "ITALY"), "japan": ("jp", "JAPAN"), "iran": ("ir", "IRAN"),
    "usa": ("us", "USA"), "canada": ("ca", "CANADA"),
}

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
        dt_aware = dt.replace(tzinfo=timezone.utc)
    else:
        sign = 1 if tz_part[0] == "+" else -1
        hours = int(tz_part[1:3])
        mins = int(tz_part[3:5])
        dt_aware = dt.replace(tzinfo=timezone(sign * timedelta(hours=hours, minutes=mins)))
    return dt_aware.astimezone(IST_TZ)


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", s.lower())).strip()


def is_blocked_non_sports(text: str) -> bool:
    low = f" {text.lower()} "
    return any(re.search(pat, low, flags=re.IGNORECASE) for pat in BLOCKED_NON_SPORTS_PATTERNS)


def is_live_start_title(title: str) -> bool:
    return bool(LIVE_START_RE.match((title or "").strip()))


def clean_live_title(title: str) -> str:
    cleaned = LIVE_START_RE.sub("", (title or "").strip()).strip()
    return cleaned or (title or "").strip()


def is_sports_channel(title: str, channel_name: str = "") -> bool:
    combined = f"{channel_name} {title}".strip()
    if is_blocked_non_sports(combined):
        return False
    if SPORTS_CHANNEL_ALLOW_RE.search(channel_name):
        return True
    if SPORTS_KEYWORDS_RE.search(title):
        return True
    return False


def detect_sport(title: str, channel_name: str = "") -> str | None:
    if not is_sports_channel(title, channel_name):
        return None
    text = f" {title} {channel_name} ".lower()
    for sport in ("cricket", "football", "kabaddi", "tennis", "wrestling", "sports"):
        cfg = SPORT_THEMES[sport]
        if any(kw in text for kw in cfg["keywords"]):
            return sport
    return "sports"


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
    now_ist = datetime.now(IST_TZ)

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
        if not start_dt or not stop_dt or not (start_dt <= now_ist < stop_dt):
            continue

        title_el = prog.find("title")
        title = re.sub(r"\s+", " ", (title_el.text or "")).strip() if title_el is not None else ""
        if not title:
            continue

        names = id_to_names.get(cid, [cid])
        primary_name = names[0]
        combined_names = " ".join(names)

        if REQUIRE_LIVE_PREFIX and not is_live_start_title(title):
            continue

        if is_blocked_non_sports(f"{combined_names} {title}"):
            continue

        if SPORTS_ONLY and not is_sports_channel(title, combined_names):
            continue

        live_map[cid] = {
            "channel_id": cid,
            "channel_name": primary_name,
            "aliases": names,
            "title": title,
            "clean_title": clean_live_title(title),
            "ist_time": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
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


def is_hd_block(block: str) -> bool:
    header = block.splitlines()[0].lower() if block.splitlines() else ""
    return bool(re.search(r"\b(fhd|uhd|4k|hd|1080p?|720p?)\b", header))


def find_matching_block(
    blocks: list[str],
    aliases: list[str],
    exclude_digital: bool = False,
    require_hd: bool | None = None,
) -> str | None:
    norm_aliases = [norm_text(a) for a in aliases if norm_text(a)]
    if not norm_aliases:
        return None

    for block in blocks:
        ch_name = extract_extinf_name(block).lower()
        if exclude_digital and "digital" in ch_name:
            continue
        if is_blocked_non_sports(ch_name):
            continue
        if require_hd is True and not is_hd_block(block):
            continue
        if require_hd is False and is_hd_block(block):
            continue

        norm_ch = norm_text(ch_name)
        for alias in norm_aliases:
            if alias == norm_ch or (len(alias) >= 5 and alias in norm_ch):
                return block
    return None


def rewrite_m3u_block(block: str, clean_title: str, logo_url: str) -> str:
    modified = block.strip()

    modified = re.sub(
        r'group-title="[^"]*"',
        'group-title="✨✦ʟɪᴠᴇ ᴇᴠᴇɴᴛꜱ✦✨"',
        modified,
        count=1,
        flags=re.IGNORECASE,
    )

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


# ---------------- Logo Builder (Merged from sport_logos.py) ----------------

def load_bold_font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if os.path.exists(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def fit_text_width(draw: ImageDraw.ImageDraw, text: str, max_w: int, start_size: int, min_size: int = 22):
    size = start_size
    while size >= min_size:
        font = load_bold_font(size)
        bbox = draw.textbbox((0, 0), text, font=font)
        if (bbox[2] - bbox[0]) <= max_w:
            return font, bbox
        size -= 2
    font = load_bold_font(min_size)
    return font, draw.textbbox((0, 0), text, font=font)


def _emoji_to_codepoints(emoji_char: str) -> str:
    cps = [f"{ord(ch):x}" for ch in emoji_char if ord(ch) != 0xFE0F]
    return "-".join(cps)


def fetch_emoji_image(emoji_char: str, target_size: int) -> Image.Image | None:
    code = _emoji_to_codepoints(emoji_char)
    if not code:
        return None
    EMOJI_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = EMOJI_CACHE_DIR / f"{code}.png"
    try:
        if cache_file.exists():
            raw = cache_file.read_bytes()
        else:
            url = f"https://cdnjs.cloudflare.com/ajax/libs/twemoji/14.0.2/72x72/{code}.png"
            r = requests.get(url, timeout=12)
            r.raise_for_status()
            raw = r.content
            cache_file.write_bytes(raw)
        img = Image.open(io.BytesIO(raw)).convert("RGBA")
        return img.resize((target_size, target_size), Image.Resampling.LANCZOS)
    except Exception:
        return None


def _shift_rgb(rgb: tuple[int, int, int], shift: int) -> tuple[int, int, int]:
    return (
        max(0, min(255, rgb[0] + shift)),
        max(0, min(255, rgb[1] + shift // 2)),
        max(0, min(255, rgb[2] - shift // 2)),
    )


def make_radial_bg(size: int, sport: str, seed_text: str = "") -> Image.Image:
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["sports"])
    digest = hashlib.md5(f"{sport}:{seed_text}".encode("utf-8")).digest()
    shift = (digest[0] % 37) - 18
    cx_mul = 0.36 + (digest[1] % 29) / 100.0
    cy_mul = 0.34 + (digest[2] % 25) / 100.0

    c_inner = _shift_rgb(cfg["bg_inner"], shift)
    c_outer = _shift_rgb(cfg["bg_outer"], shift // 2)

    img = Image.new("RGBA", (size, size), (*c_outer, 255))
    px = img.load()
    cx, cy = size * cx_mul, size * cy_mul
    max_r = math.hypot(size * 0.68, size * 0.68)

    for y in range(size):
        dy = y - cy
        for x in range(size):
            t = min(1.0, math.hypot(x - cx, dy) / max_r)
            t = t * t * (3 - 2 * t)
            px[x, y] = (
                int(c_inner[0] + (c_outer[0] - c_inner[0]) * t),
                int(c_inner[1] + (c_outer[1] - c_inner[1]) * t),
                int(c_inner[2] + (c_outer[2] - c_inner[2]) * t),
                255,
            )

    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    angle_offset = (digest[3] % 220) + 80
    od.line((0, size - angle_offset, size, angle_offset), fill=(255, 255, 255, 18), width=140)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=36))
    img = Image.alpha_composite(img, overlay)
    return img.filter(ImageFilter.GaussianBlur(radius=2))


def make_split_stadium_bg(size: int, sport: str, seed_text: str = "") -> Image.Image:
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["sports"])
    digest = hashlib.sha1(f"stadium:{sport}:{seed_text}".encode("utf-8")).digest()

    left_glow = _shift_rgb(cfg["left_glow"], (digest[0] % 31) - 15)
    right_glow = _shift_rgb(cfg["right_glow"], (digest[1] % 31) - 15)
    if digest[2] % 2 == 1:
        left_glow, right_glow = right_glow, left_glow

    mid_x = size // 2
    bg = Image.new("RGBA", (size, size), (10, 14, 22, 255))

    left_col = Image.new("RGBA", (mid_x, size))
    right_col = Image.new("RGBA", (size - mid_x, size))
    ld, rd = ImageDraw.Draw(left_col), ImageDraw.Draw(right_col)
    for y in range(size):
        t = y / max(1, size - 1)
        lc = tuple(int(left_glow[i] * (1 - t) * 0.85 + 10 * t) for i in range(3)) + (255,)
        rc = tuple(int(right_glow[i] * (1 - t) * 0.85 + 8 * t) for i in range(3)) + (255,)
        ld.line((0, y, mid_x, y), fill=lc)
        rd.line((0, y, size - mid_x, y), fill=rc)

    bg.paste(left_col, (0, 0))
    bg.paste(right_col, (mid_x, 0))

    stadium = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stadium)
    for r_idx in range(5):
        inset = 30 + r_idx * 34
        sd.arc(
            (-size * 0.18 + inset, size * 0.12 + inset, size * 1.18 - inset, size * 1.15 - inset),
            start=195,
            end=345,
            fill=(255, 255, 255, max(12, 42 - r_idx * 6)),
            width=4,
        )

    horizon_y = int(size * 0.66)
    for k in range(-6, 7):
        sd.line((mid_x + k * 26, horizon_y, mid_x + k * 125, size), fill=(255, 245, 220, 28), width=2)

    towers = [
        (int(size * 0.14), int(size * 0.24), -18, left_glow),
        (int(size * 0.30), int(size * 0.16), -10, left_glow),
        (int(size * 0.70), int(size * 0.16), 10, right_glow),
        (int(size * 0.86), int(size * 0.24), 18, right_glow),
    ]
    for tx, ty, angle, glow_col in towers:
        panel = Image.new("RGBA", (170, 86), (0, 0, 0, 0))
        pd = ImageDraw.Draw(panel)
        pd.rounded_rectangle((4, 4, 166, 82), radius=10, fill=(20, 24, 34, 210), outline=(255, 255, 255, 90), width=2)
        for gy in range(14, 74, 16):
            for gx in range(14, 158, 18):
                pd.rectangle((gx, gy, gx + 11, gy + 10), fill=(255, 250, 232, 235))
        rot = panel.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
        stadium.paste(rot, (tx - rot.width // 2, ty - rot.height // 2), rot)

        beam = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        ImageDraw.Draw(beam).polygon([(tx, ty + 24), (tx - 160, size), (tx + 160, size)], fill=(*glow_col, 34))
        stadium = Image.alpha_composite(stadium, beam.filter(ImageFilter.GaussianBlur(radius=36)))

    seam = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    smd = ImageDraw.Draw(seam)
    smd.line((mid_x, 0, mid_x, size), fill=(255, 255, 255, 70), width=4)
    smd.ellipse((mid_x - 190, size // 2 - 190, mid_x + 190, size // 2 + 190), fill=(255, 245, 220, 48))
    seam = seam.filter(ImageFilter.GaussianBlur(radius=18))

    vignette = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vignette)
    vd.rectangle((0, 0, size, size), fill=(6, 10, 18, 95))
    vd.rectangle((0, int(size * 0.56), size, size), fill=(5, 8, 15, 130))

    return Image.alpha_composite(Image.alpha_composite(Image.alpha_composite(bg, stadium), seam), vignette)


def draw_center_vs_shield(canvas: Image.Image, cx: int, cy: int, radius: int, gold_rgb):
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    pts = [
        (cx, cy - radius),
        (cx + int(radius * 0.92), cy - int(radius * 0.55)),
        (cx + int(radius * 0.78), cy + int(radius * 0.35)),
        (cx, cy + int(radius * 1.05)),
        (cx - int(radius * 0.78), cy + int(radius * 0.35)),
        (cx - int(radius * 0.92), cy - int(radius * 0.55)),
    ]
    d.polygon(pts, fill=(16, 24, 38, 245), outline=(235, 242, 250, 255))
    font = load_bold_font(int(radius * 0.74))
    bb = d.textbbox((0, 0), "VS", font=font)
    tx = cx - (bb[2] - bb[0]) // 2
    ty = cy - (bb[3] - bb[1]) // 2 - 4
    d.text((tx + 3, ty + 4), "VS", fill=(0, 0, 0, 220), font=font)
    d.text((tx, ty), "VS", fill=gold_rgb, font=font)
    canvas.paste(layer, (0, 0), layer)


def _draw_title_box(canvas: Image.Image, box: tuple[int, int, int, int], text: str, border_rgba, accent_rgb):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    card = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    cd = ImageDraw.Draw(card)
    cd.rounded_rectangle((x0 + 4, y0 + 8, x1 + 4, y1 + 8), radius=34, fill=(4, 8, 16, 170))
    cd.rounded_rectangle((x0, y0, x1, y1), radius=34, fill=(10, 16, 28, 215), outline=border_rgba, width=5)
    cd.rounded_rectangle((x0 + 28, y0 + 14, x1 - 28, y0 + 24), radius=5, fill=accent_rgb)
    canvas.paste(card, (0, 0), card)

    draw = ImageDraw.Draw(canvas)
    clean = re.sub(r"\s+", " ", text).strip().upper()
    words = clean.split(" ")
    lines = [" ".join(words[: len(words) // 2]), " ".join(words[len(words) // 2 :])] if len(words) > 2 else [clean]
    lines = [ln for ln in lines if ln]

    max_w = int(w * 0.88)
    if len(lines) == 1:
        font, bbox = fit_text_width(draw, lines[0], max_w, 66, 30)
        tx = x0 + (w - (bbox[2] - bbox[0])) // 2
        ty = y0 + (h - (bbox[3] - bbox[1])) // 2 + 4
        draw.text((tx, ty), lines[0], fill=(252, 254, 255, 255), font=font)
    else:
        f1, b1 = fit_text_width(draw, lines[0], max_w, 52, 26)
        f2, b2 = fit_text_width(draw, lines[1], max_w, 52, 26)
        h1, h2 = b1[3] - b1[1], b2[3] - b2[1]
        y_start = y0 + (h - (h1 + 12 + h2)) // 2 + 6
        draw.text((x0 + (w - (b1[2] - b1[0])) // 2, y_start), lines[0], fill=(252, 254, 255, 255), font=f1)
        draw.text((x0 + (w - (b2[2] - b2[0])) // 2, y_start + h1 + 12), lines[1], fill=(252, 254, 255, 255), font=f2)


def draw_sport_badge(draw: ImageDraw.ImageDraw, canvas: Image.Image, cx: int, cy: int, size: int, sport: str):
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["sports"])
    r = int(size * 0.165)
    ring_pad = 10

    draw.ellipse((cx - r - ring_pad, cy - r - ring_pad, cx + r + ring_pad, cy + r + ring_pad), fill=(248, 250, 255, 255))
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*cfg["badge_fill"], 255), outline=(*cfg["ring"], 255), width=8)

    emoji_size = int(r * 1.28)
    emoji_img = fetch_emoji_image(cfg["emoji"], emoji_size)
    if emoji_img is not None:
        canvas.paste(emoji_img, (cx - emoji_size // 2, cy - emoji_size // 2), emoji_img)


def fetch_flag(iso: str) -> Image.Image:
    url = f"https://flagcdn.com/w640/{iso}.png"
    r = requests.get(url, timeout=20)
    r.raise_for_status()
    img = Image.open(io.BytesIO(r.content)).convert("RGBA")
    if img.width < 50 or img.height < 30:
        raise RuntimeError(f"Invalid flag image for {iso}")
    return img


def make_rounded_flag_with_shadow(flag: Image.Image, box_w: int, box_h: int) -> Image.Image:
    radius = max(18, int(min(box_w, box_h) * 0.14))
    border_w = max(5, int(box_w * 0.022))
    resized = flag.resize((box_w, box_h), Image.Resampling.LANCZOS)

    mask = Image.new("L", (box_w, box_h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, box_w, box_h), radius=radius, fill=255)

    card = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    card.paste(resized, (0, 0), mask)

    border = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (border_w // 2, border_w // 2, box_w - border_w // 2, box_h - border_w // 2),
        radius=radius,
        outline=(245, 248, 255, 255),
        width=border_w,
    )
    card = Image.alpha_composite(card, border)

    pad = 24
    out = Image.new("RGBA", (box_w + pad * 2, box_h + pad * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((0, 6, box_w, box_h + 6), radius=radius, fill=(5, 10, 20, 150))
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
    out.paste(shadow, (pad, pad), shadow)
    out.paste(card, (pad, pad), card)
    return out


def extract_teams(title: str):
    cleaned = re.sub(r"\[[^\]]*\]|\([^\)]*\)", " ", title)
    cleaned = re.sub(
        r"\b(live|hd|fhd|4k|t20|odi|test|match|stream|cricket|football|kabaddi|tennis|women|w|s-\d+)\b",
        " ",
        cleaned,
        flags=re.I,
    )
    m = re.search(
        r"([a-zA-Z0-9 .&'/-]{2,28}?)\s+(?:vs?\.?|v|@|-|–|—)\s+([a-zA-Z0-9 .&'/-]{2,28})(?:\s|$|:|\|)",
        cleaned,
        flags=re.I,
    )
    if not m:
        return None
    return m.group(1).strip().lower(), m.group(2).strip().lower()


def resolve_team(team: str):
    if team in COUNTRY_META:
        return COUNTRY_META[team]
    parts = team.split()
    for size in (2, 1):
        if len(parts) >= size:
            key = " ".join(parts[-size:])
            if key in COUNTRY_META:
                return COUNTRY_META[key]
    return None


def build_sport_logo(title: str, out_file: str, channel_name: str = "", size: int = 1024) -> str:
    sport = detect_sport(title, channel_name)
    if sport is None:
        raise ValueError(f"Non-sports channel skipped: {channel_name} | {title}")

    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["sports"])
    teams = extract_teams(title)
    m1 = resolve_team(teams[0]) if teams else None
    m2 = resolve_team(teams[1]) if teams else None

    if m1 and m2:
        try:
            f1 = fetch_flag(m1[0])
            f2 = fetch_flag(m2[0])
            canvas = make_radial_bg(size, sport, seed_text=f"{channel_name}|{title}")
            draw = ImageDraw.Draw(canvas)
            pad = int(size * 0.045)
            draw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=48, outline=(*cfg["ring"], 220), width=5)
            draw_sport_badge(draw, canvas, size // 2, int(size * 0.21), int(size * 0.72), sport)

            vs_font = load_bold_font(int(size * 0.062))
            vs_bbox = draw.textbbox((0, 0), "VS", font=vs_font)
            vs_w, vs_h = vs_bbox[2] - vs_bbox[0], vs_bbox[3] - vs_bbox[1]

            gap_vs = int(size * 0.03)
            side_margin = int(size * 0.05)
            flag_w = (size - side_margin * 2 - vs_w - gap_vs * 2) // 2
            flag_h = int(flag_w * 0.65)
            flag_y = int(size * 0.46)

            card1 = make_rounded_flag_with_shadow(f1, flag_w, flag_h)
            card2 = make_rounded_flag_with_shadow(f2, flag_w, flag_h)
            x1 = side_margin
            x2 = side_margin + flag_w + gap_vs * 2 + vs_w
            canvas.paste(card1, (x1 - 24, flag_y - 24), card1)
            canvas.paste(card2, (x2 - 24, flag_y - 24), card2)

            vs_x = side_margin + flag_w + gap_vs
            vs_y = flag_y + (flag_h - vs_h) // 2
            draw.text((vs_x, vs_y), "VS", fill=(*cfg["pill_text"], 255), font=vs_font)

            label_y = flag_y + flag_h + int(size * 0.05)
            font1, b1 = fit_text_width(draw, m1[1], int(flag_w * 1.15), int(size * 0.052))
            font2, b2 = fit_text_width(draw, m2[1], int(flag_w * 1.15), int(size * 0.052))
            draw.text(((x1 + flag_w // 2) - (b1[2] - b1[0]) / 2, label_y), m1[1], fill=(248, 250, 255, 255), font=font1)
            draw.text(((x2 + flag_w // 2) - (b2[2] - b2[0]) / 2, label_y), m2[1], fill=(248, 250, 255, 255), font=font2)

            os.makedirs(os.path.dirname(out_file), exist_ok=True)
            canvas.save(out_file)
            return sport
        except Exception:
            pass

    canvas = make_split_stadium_bg(size, sport, seed_text=f"{channel_name}|{title}")
    draw = ImageDraw.Draw(canvas)
    pad = int(size * 0.04)
    border_rgba = (*cfg["ring"], 220)
    draw.rounded_rectangle((pad, pad, size - pad, size - pad), radius=48, outline=border_rgba, width=5)

    pill_w, pill_h = int(size * 0.38), 64
    px0, py0 = (size - pill_w) // 2, int(size * 0.08)
    draw.rounded_rectangle((px0, py0, px0 + pill_w, py0 + pill_h), radius=pill_h // 2, fill=(10, 14, 24, 235), outline=cfg["pill_text"], width=4)
    draw.ellipse((px0 + 22, py0 + 20, px0 + 46, py0 + 44), fill=(229, 9, 20, 255))
    p_font = load_bold_font(28)
    pb = draw.textbbox((0, 0), f"LIVE {cfg['label']}", font=p_font)
    draw.text((px0 + 60, py0 + (pill_h - (pb[3] - pb[1])) // 2 - 3), f"LIVE {cfg['label']}", fill=(255, 255, 255, 255), font=p_font)

    if teams:
        t1, t2 = teams
        box_w, box_h, top_y = int(size * 0.37), int(size * 0.28), int(size * 0.37)
        left_box = (int(size * 0.06), top_y, int(size * 0.06) + box_w, top_y + box_h)
        right_box = (size - int(size * 0.06) - box_w, top_y, size - int(size * 0.06), top_y + box_h)
        _draw_title_box(canvas, left_box, t1, border_rgba, cfg["pill_text"])
        _draw_title_box(canvas, right_box, t2, border_rgba, cfg["ring"])
        draw_center_vs_shield(canvas, size // 2, top_y + box_h // 2, radius=74, gold_rgb=cfg["pill_text"])
    else:
        full_box = (int(size * 0.08), int(size * 0.35), size - int(size * 0.08), int(size * 0.67))
        _draw_title_box(canvas, full_box, title, border_rgba, cfg["pill_text"])

    clean_title = re.sub(r"\s+", " ", title).strip().upper()
    font, bbox = fit_text_width(draw, clean_title, int(size * 0.86), 42, 24)
    sx = (size - (bbox[2] - bbox[0])) // 2
    sy = int(size * 0.82)
    draw.rounded_rectangle((sx - 24, sy - 12, sx + (bbox[2] - bbox[0]) + 24, sy + (bbox[3] - bbox[1]) + 14), radius=20, fill=(8, 12, 20, 205))
    draw.text((sx, sy), clean_title, fill=(250, 252, 255, 255), font=font)

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    canvas.save(out_file)
    return sport


def make_logo_filename(title: str, sport: str) -> str:
    norm = re.sub(r"\s+", " ", title).strip().lower()
    digest = hashlib.sha1(f"{sport}:{norm}".encode("utf-8")).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")[:42] or sport
    return f"{sport}-{slug}-{digest}.png"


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

    now_ist = datetime.now(IST_TZ)
    log(f"[epg] Downloading {EPG_GZ_URL} (IST: {now_ist.strftime('%Y-%m-%d %H:%M:%S')}) ...")
    xml_bytes = fetch_epg_xml(EPG_GZ_URL)
    epg_live = extract_live_from_epg(xml_bytes)
    log(
        f"[epg] Live sports entries: {len(epg_live)} "
        f"(SPORTS_ONLY={SPORTS_ONLY}, REQUIRE_LIVE_PREFIX={REQUIRE_LIVE_PREFIX}, PREFER_HD={PREFER_HD})"
    )

    log("[m3u] Fetching Primary, Sony, Jio playlists...")
    primary_blocks = parse_playlist_blocks(fetch_text_safe(PLAYLIST_URL))
    sony_blocks = parse_playlist_blocks(fetch_text_safe(SONY_PLAYLIST_URL))
    jio_blocks = parse_playlist_blocks(fetch_text_safe(JIO_PLAYLIST_URL))
    sources = [primary_blocks, sony_blocks, jio_blocks]

    def find_channel(aliases: list[str]) -> tuple[str | None, str]:
        search_order = (
            [
                (True, True),    # HD, exclude digital
                (True, False),   # HD, include digital
                (False, True),   # Non-HD / without-HD, exclude digital
                (False, False),  # Non-HD / without-HD, include digital
            ]
            if PREFER_HD
            else [
                (None, True),
                (None, False),
            ]
        )
        for req_hd, excl_digital in search_order:
            for blocks in sources:
                blk = find_matching_block(blocks, aliases, exclude_digital=excl_digital, require_hd=req_hd)
                if blk:
                    quality = "HD" if is_hd_block(blk) else "SD/WITHOUT-HD"
                    return blk, quality
        return None, "NONE"

    lines = ["#EXTM3U"]
    saved_json: dict[str, dict] = {}
    used_logos: set[str] = set()
    matched_count = 0

    for cid, info in epg_live.items():
        aliases = info["aliases"]
        matched, quality = find_channel(aliases)
        if not matched:
            continue

        title = info["title"]
        clean_title = info["clean_title"]
        ch_name = info["channel_name"]

        sport = detect_sport(title, ch_name) or "sports"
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

        lines.append(rewrite_m3u_block(matched, clean_title, logo_url))
        saved_json[cid] = {
            "status": "live",
            "quality": quality,
            "ist_time": info["ist_time"],
            "channel_name": ch_name,
            "title": title,
            "clean_title": clean_title,
            "tvg_logo": logo_url,
        }
        matched_count += 1

    cleanup_unused_logos(used_logos)

    json_path.write_text(json.dumps(saved_json, indent=2, ensure_ascii=False), encoding="utf-8")
    m3u_path.write_text("\n\n".join(lines) + "\n", encoding="utf-8")
    log(f"[done] Matched {matched_count} LIVE sports channels -> {m3u_path}")


if __name__ == "__main__":
    main()

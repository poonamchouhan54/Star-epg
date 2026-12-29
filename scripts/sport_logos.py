import hashlib
import io
import math
import os
import re
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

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
        "badge_fill": (212, 36, 52),
        "ring": (214, 178, 86),
        "pill_text": (255, 206, 26),
        "keywords": ["cricket", "t20", "odi", "test", "ipl", "bbl", "psl", "cpl", "ashes", "wicket", "innings"],
    },
    "football": {
        "label": "FOOTBALL",
        "emoji": "⚽",
        "bg_inner": (24, 128, 96),
        "bg_outer": (7, 36, 34),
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
        "badge_fill": (204, 34, 50),
        "ring": (245, 196, 64),
        "pill_text": (255, 206, 26),
        "keywords": ["wwe", "aew", "ufc", "mma", "wrestling", "raw", "smackdown", "nxt"],
    },
    "news": {
        "label": "NEWS",
        "emoji": "📰",
        "bg_inner": (30, 86, 158),
        "bg_outer": (9, 20, 44),
        "badge_fill": (204, 34, 50),
        "ring": (235, 240, 250),
        "pill_text": (255, 220, 110),
        "keywords": ["news", "aaj tak", "republic", "ndtv", "cnn", "bbc", "times now", "india tv", "zee news", "news18", "headline"],
    },
    "movies": {
        "label": "MOVIES",
        "emoji": "🎬",
        "bg_inner": (118, 42, 148),
        "bg_outer": (24, 9, 38),
        "badge_fill": (180, 42, 92),
        "ring": (245, 196, 64),
        "pill_text": (255, 215, 120),
        "keywords": ["movie", "movies", "cinema", "film", "box office", "hbo", "star gold", "sony max", "zee cinema"],
    },
    "default": {
        "label": "SPORTS",
        "emoji": "🏏🏐🏑",
        "bg_inner": (72, 76, 148),
        "bg_outer": (16, 20, 46),
        "badge_fill": (212, 36, 52),
        "ring": (214, 184, 112),
        "pill_text": (255, 206, 26),
        "keywords": [],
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


def detect_sport(title: str, channel_name: str = "") -> str:
    text = f" {title} {channel_name} ".lower()
    if re.search(r"\b(news|news18|aaj tak|ndtv|republic|bbc|cnn|times now|zee news|india tv)\b", text):
        return "news"
    if re.search(r"\b(movie|movies|cinema|film|box office|star gold|sony max|zee cinema)\b", text):
        return "movies"
    for sport in ("cricket", "football", "kabaddi", "tennis", "wrestling"):
        cfg = SPORT_THEMES[sport]
        if any(kw in text for kw in cfg["keywords"]):
            return sport
    return "default"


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
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["default"])
    digest = hashlib.md5(f"{sport}:{seed_text}".encode("utf-8")).digest()
    shift = (digest[0] % 37) - 18  # -18..+18 subtle per-event variation
    cx_mul = 0.36 + (digest[1] % 29) / 100.0  # 0.36..0.64
    cy_mul = 0.34 + (digest[2] % 25) / 100.0  # 0.34..0.58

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

    # Subtle diagonal sheen / glow lines for distinct look per card
    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    angle_offset = (digest[3] % 220) + 80
    od.line((0, size - angle_offset, size, angle_offset), fill=(255, 255, 255, 18), width=140)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=36))
    img = Image.alpha_composite(img, overlay)
    return img.filter(ImageFilter.GaussianBlur(radius=2))


def draw_sport_badge(draw: ImageDraw.ImageDraw, canvas: Image.Image, cx: int, cy: int, size: int, sport: str):
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["default"])
    r = int(size * 0.165)
    ring_pad = 10

    draw.ellipse(
        (cx - r - ring_pad, cy - r - ring_pad, cx + r + ring_pad, cy + r + ring_pad),
        fill=(248, 250, 255, 255),
    )
    draw.ellipse(
        (cx - r, cy - r, cx + r, cy + r),
        fill=(*cfg["badge_fill"], 255),
        outline=(*cfg["ring"], 255),
        width=8,
    )

    emoji_size = int(r * 1.28)
    emoji_img = fetch_emoji_image(cfg["emoji"], emoji_size)
    if emoji_img is not None:
        canvas.paste(emoji_img, (cx - emoji_size // 2, cy - emoji_size // 2), emoji_img)
    else:
        f = load_bold_font(int(r * 0.72))
        tag = cfg["label"][:2]
        b = draw.textbbox((0, 0), tag, font=f)
        draw.text((cx - (b[2] - b[0]) / 2, cy - (b[3] - b[1]) / 2 - 4), tag, fill=(255, 255, 255, 255), font=f)

    pill_w, pill_h = int(size * 0.48), int(size * 0.082)
    px0 = cx - pill_w // 2
    py0 = cy + r + int(size * 0.055)
    draw.rounded_rectangle(
        (px0, py0, px0 + pill_w, py0 + pill_h),
        radius=pill_h // 2,
        fill=(12, 14, 20, 240),
        outline=(*cfg["ring"], 255),
        width=4,
    )

    live_w = int(pill_w * 0.30)
    live_pad = 10
    lx0, ly0 = px0 + live_pad, py0 + live_pad
    lx1, ly1 = px0 + live_w, py0 + pill_h - live_pad
    draw.rounded_rectangle((lx0, ly0, lx1, ly1), radius=(ly1 - ly0) // 2, fill=(216, 34, 48, 255))

    live_font = load_bold_font(int((ly1 - ly0) * 0.56))
    lb = draw.textbbox((0, 0), "LIVE", font=live_font)
    draw.text(
        (lx0 + ((lx1 - lx0) - (lb[2] - lb[0])) / 2, ly0 + ((ly1 - ly0) - (lb[3] - lb[1])) / 2 - 2),
        "LIVE",
        fill=(255, 255, 255, 255),
        font=live_font,
    )

    label_font = load_bold_font(int(pill_h * 0.44))
    label = cfg["label"]
    cb = draw.textbbox((0, 0), label, font=label_font)
    rem_cx = (lx1 + (px0 + pill_w)) / 2
    draw.text(
        (rem_cx - (cb[2] - cb[0]) / 2, py0 + (pill_h - (cb[3] - cb[1])) / 2 - 2),
        label,
        fill=(*cfg["pill_text"], 255),
        font=label_font,
    )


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
        r"([a-zA-Z .'-]{2,25}?)\s+(?:vs?\.?|v|@|-|–|—)\s+([a-zA-Z .'-]{2,25})(?:\s|$|:|\|)",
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
    canvas = make_radial_bg(size, sport, seed_text=f"{channel_name}|{title}")
    draw = ImageDraw.Draw(canvas)

    pad = int(size * 0.045)
    cfg = SPORT_THEMES.get(sport, SPORT_THEMES["default"])
    draw.rounded_rectangle(
        (pad, pad, size - pad, size - pad),
        radius=48,
        outline=(*cfg["ring"], 220),
        width=5,
    )

    teams = extract_teams(title)
    m1 = resolve_team(teams[0]) if teams else None
    m2 = resolve_team(teams[1]) if teams else None

    if m1 and m2 and sport in ("cricket", "football", "kabaddi", "tennis", "wrestling"):
        try:
            f1 = fetch_flag(m1[0])
            f2 = fetch_flag(m2[0])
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
            draw.text((vs_x + 2, vs_y + 3), "VS", fill=(10, 18, 36, 170), font=vs_font)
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

    draw_sport_badge(draw, canvas, size // 2, int(size * 0.30), size, sport)
    clean_title = re.sub(r"\s+", " ", title).strip().upper()
    font, bbox = fit_text_width(draw, clean_title, int(size * 0.86), 68, 34)
    x = (size - (bbox[2] - bbox[0])) // 2
    y = int(size * 0.80) - (bbox[3] - bbox[1]) // 2
    draw.text((x + 4, y + 5), clean_title, fill=(8, 16, 32, 210), font=font)
    draw.text((x, y), clean_title, fill=(250, 252, 255, 255), font=font)

    os.makedirs(os.path.dirname(out_file), exist_ok=True)
    canvas.save(out_file)
    return sport


def make_logo_filename(title: str, sport: str) -> str:
    norm = re.sub(r"\s+", " ", title).strip().lower()
    digest = hashlib.sha1(f"{sport}:{norm}".encode("utf-8")).hexdigest()[:12]
    slug = re.sub(r"[^a-z0-9]+", "-", norm).strip("-")[:42] or sport
    return f"{sport}-{slug}-{digest}.png"

import io
import os
import json
import base64
import unicodedata
import urllib.request
from PIL import Image, ImageDraw, ImageFont

SUMMARY_API = base64.b64decode(
    "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci9hbGwvc3VtbWFyeT9ldmVudD0="
).decode()


def _hex_to_rgb(hex_str, fallback=(16, 185, 129)):
    try:
        h = str(hex_str or "").strip().lstrip("#")
        if len(h) == 6:
            return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))
    except Exception:
        pass
    return fallback


def _load_font(size):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size=size)
    except Exception:
        return ImageFont.load_default()


def _fetch_club_assets(event_id):
    assets = {
        "home_logo": None,
        "away_logo": None,
        "home_color": (16, 185, 129),
        "away_color": (6, 182, 212),
    }
    if not event_id:
        return assets
    try:
        req = urllib.request.Request(f"{SUMMARY_API}{event_id}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read().decode("utf-8"))
            comps = (data.get("header") or {}).get("competitions") or []
            if comps:
                for c in comps[0].get("competitors") or []:
                    side = c.get("homeAway")
                    team = c.get("team") or {}
                    c_hex = team.get("color") or team.get("alternateColor")
                    logos = team.get("logos") or []
                    logo_url = logos[0].get("href") if logos else ""
                    if side in ("home", "away"):
                        assets[f"{side}_color"] = _hex_to_rgb(c_hex, assets[f"{side}_color"])
                        if logo_url:
                            l_req = urllib.request.Request(logo_url, headers={"User-Agent": "Mozilla/5.0"})
                            with urllib.request.urlopen(l_req, timeout=4) as lr:
                                img = Image.open(io.BytesIO(lr.read())).convert("RGBA")
                                assets[f"{side}_logo"] = img.resize((164, 164), Image.LANCZOS)
    except Exception:
        pass
    return assets


def _clean_en(text, fallback=""):
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    ascii_only = "".join(c for c in nfkd if not unicodedata.combining(c))
    s = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in ascii_only)
    s = " ".join(s.split()).strip(" -:|()")
    return s if len(s) >= 2 else fallback


def _draw_anonymous_backdrop(draw, W, H, th):
    grid_c = th["grid"]
    for x in range(0, W, 60):
        draw.line([(x, 0), (x, H)], fill=grid_c, width=1)
    for y in range(0, H, 60):
        draw.line([(0, y), (W, y)], fill=grid_c, width=1)

    cx, cy = W // 2, 760
    hood_col = th["watermark"]
    line_col = th["wm_line"]
    hood_pts = [
        (cx, cy - 310),
        (cx + 250, cy - 120),
        (cx + 290, cy + 240),
        (cx, cy + 320),
        (cx - 290, cy + 240),
        (cx - 250, cy - 120),
    ]
    draw.polygon(hood_pts, fill=hood_col, outline=line_col)
    mask_pts = [
        (cx, cy - 210),
        (cx + 155, cy - 90),
        (cx + 125, cy + 130),
        (cx, cy + 230),
        (cx - 125, cy + 130),
        (cx - 155, cy - 90),
    ]
    draw.polygon(mask_pts, fill=th["bg"], outline=line_col)
    draw.polygon([(cx - 105, cy - 45), (cx - 35, cy - 60), (cx - 45, cy - 25)], fill=line_col)
    draw.polygon([(cx + 105, cy - 45), (cx + 35, cy - 60), (cx + 45, cy - 25)], fill=line_col)
    draw.line([(cx - 95, cy + 65), (cx, cy + 40), (cx + 95, cy + 65)], fill=line_col, width=5)
    draw.polygon([(cx - 18, cy + 115), (cx + 18, cy + 115), (cx, cy + 175)], fill=line_col)


def _draw_vector_icon(draw, kind, cx, cy, size, color):
    r = size // 2
    if kind == "SHIELD":
        pts = [(cx, cy - r), (cx + r, cy - r // 2), (cx + int(r * 0.8), cy + int(r * 0.6)), (cx, cy + r), (cx - int(r * 0.8), cy + int(r * 0.6)), (cx - r, cy - r // 2)]
        draw.polygon(pts, fill=color)
    elif kind == "DIAMOND":
        pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
        draw.polygon(pts, fill=color)
    elif kind == "TARGET":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=5)
        draw.ellipse([cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2], fill=color)
    elif kind == "SWITCH":
        draw.rounded_rectangle([cx - r, cy - r // 2, cx + r, cy + r // 2], radius=r // 2, outline=color, width=5)
        draw.ellipse([cx, cy - r // 3, cx + int(r * 0.7), cy + r // 3], fill=color)


def _wrap_lines(draw, text, font, max_w):
    words = str(text or "").split()
    lines, cur = [], ""
    for w in words:
        t = f"{cur} {w}".strip()
        if (draw.textbbox((0, 0), t, font=font)[2]) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:2]
THEMES = {
    "EMERALD": {
        "bg": (7, 13, 12),
        "panel": (13, 24, 21),
        "sub": (19, 35, 31),
        "grid": (12, 22, 19),
        "watermark": (11, 21, 18),
        "wm_line": (18, 42, 35),
        "accent": (16, 185, 129),
        "tag": "SHIELD PROTOCOL",
    },
    "GOLD": {
        "bg": (14, 11, 7),
        "panel": (26, 20, 12),
        "sub": (38, 29, 17),
        "grid": (22, 18, 11),
        "watermark": (21, 17, 10),
        "wm_line": (45, 35, 19),
        "accent": (245, 158, 11),
        "tag": "SWARM DECOUPLED",
    },
    "CYAN": {
        "bg": (7, 11, 19),
        "panel": (13, 20, 34),
        "sub": (19, 30, 50),
        "grid": (12, 19, 31),
        "watermark": (11, 18, 30),
        "wm_line": (20, 36, 60),
        "accent": (6, 182, 212),
        "tag": "QUANT ENGINE",
    },
}


def render_quantedge_card(card_data):
    th = THEMES.get(str(card_data.get("theme", "CYAN")).upper(), THEMES["CYAN"])
    W, H = 1080, 1350
    img = Image.new("RGB", (W, H), th["bg"])
    draw = ImageDraw.Draw(img)

    _draw_anonymous_backdrop(draw, W, H, th)

    f_brand = _load_font(48)
    f_tagline = _load_font(20)
    f_tag = _load_font(24)
    f_league = _load_font(24)
    f_team = _load_font(34)
    f_status = _load_font(34)
    f_lbl = _load_font(24)
    f_pill = _load_font(22)
    f_hero = _load_font(46)
    f_val = _load_font(34)
    f_foot = _load_font(20)

    draw.rectangle([0, 0, W, 130], fill=th["panel"])
    draw.rectangle([0, 124, W, 132], fill=th["accent"])
    draw.text((46, 22), "QUANTEDGE", fill=(255, 255, 255), font=f_brand)
    draw.text((48, 82), "ANONYMOUS QUANT INTELLIGENCE  |  2027", fill=th["accent"], font=f_tagline)

    tw = draw.textbbox((0, 0), th["tag"], font=f_tag)[2] + 46
    draw.rounded_rectangle([W - tw - 46, 34, W - 46, 94], radius=14, fill=th["accent"])
    draw.text((W - tw - 23, 50), th["tag"], fill=(10, 14, 18), font=f_tag)

    draw.rounded_rectangle([40, 154, W - 40, 444], radius=26, fill=th["panel"], outline=th["accent"], width=3)
    home_name = _clean_en(card_data.get("home"), "HOME CLUB")[:16]
    away_name = _clean_en(card_data.get("away"), "AWAY CLUB")[:16]
    league_txt = _clean_en(card_data.get("league"), "OFFICIAL MATCH").upper()[:32]
    status_txt = _clean_en(card_data.get("status_line"), "PRE-MATCH VERIFIED").upper()[:28]
    is_live_mode = "LIVE" in status_txt

    assets = _fetch_club_assets(str(card_data.get("event_id") or ""))
    draw.ellipse([66, 188, 246, 368], fill=th["sub"], outline=assets["home_color"], width=6)
    draw.ellipse([W - 246, 188, W - 66, 368], fill=th["sub"], outline=assets["away_color"], width=6)
    if assets["home_logo"]:
        img.paste(assets["home_logo"], (74, 196), assets["home_logo"])
    if assets["away_logo"]:
        img.paste(assets["away_logo"], (W - 238, 196), assets["away_logo"])

    lw = draw.textbbox((0, 0), league_txt, font=f_league)[2]
    draw.text(((W - lw) // 2, 174), league_txt, fill=(180, 195, 192), font=f_league)

    vs_txt = f"{home_name}  VS  {away_name}"
    vw = draw.textbbox((0, 0), vs_txt, font=f_team)[2]
    draw.text(((W - vw) // 2, 232), vs_txt, fill=(255, 255, 255), font=f_team)

    pill_bg = (220, 38, 38) if is_live_mode else th["sub"]
    pill_fg = (255, 255, 255) if is_live_mode else th["accent"]
    sw = draw.textbbox((0, 0), status_txt, font=f_status)[2] + 60
    draw.rounded_rectangle([(W - sw) // 2, 306, (W + sw) // 2, 376], radius=18, fill=pill_bg, outline=pill_fg, width=2)
    draw.text(((W - (sw - 60)) // 2, 320), status_txt, fill=pill_fg, font=f_status)

    p_pick = _clean_en(card_data.get("primary_pick"), "Total Over 1.5 Goals")
    s_pick = _clean_en(card_data.get("secondary_pick"), "2nd Half - Total Over 0.5 Goals")
    g_pick = _clean_en(card_data.get("goldmine_pick"), "Multi-Goals: 2-3 Buts")
    raw_m = _clean_en(card_data.get("morocco_avail"), "Cote Sport (MDJS) & Linebet")
    m_pick = raw_m.replace("Linebet C t Sport MDJS", "Cote Sport (MDJS)").replace("C t Sport", "Cote Sport")

    modules = [
        ("SHIELD", "PRIMARY CONSTITUTIONAL PICK", "85% | 1.0 UNIT", p_pick, True),
        ("SWITCH", "SECONDARY SAFE ALTERNATIVE", "HEDGE OPTION", s_pick, False),
        ("DIAMOND", "HIGH-ODDS GOLDMINE", "15% | 0.25 UNIT", g_pick, False),
        ("TARGET", "MOROCCO EXECUTION DESK", "MDJS & LINEBET", m_pick, False),
    ]

    y = 468
    for icon_kind, title, badge, val_txt, is_hero in modules:
        bh = 216 if is_hero else 180
        border_c = th["accent"] if is_hero else (50, 66, 64)
        draw.rounded_rectangle([40, y, W - 40, y + bh], radius=22, fill=th["panel"], outline=border_c, width=4 if is_hero else 2)

        _draw_vector_icon(draw, icon_kind, 84, y + 40, 30, th["accent"])
        draw.text((116, y + 25), title, fill=th["accent"] if is_hero else (185, 200, 198), font=f_lbl)

        bw = draw.textbbox((0, 0), badge, font=f_pill)[2] + 30
        draw.rounded_rectangle([W - bw - 66, y + 18, W - 66, y + 58], radius=12, fill=th["sub"], outline=th["accent"], width=1)
        draw.text((W - bw - 51, y + 26), badge, fill=th["accent"], font=f_pill)

        use_f = f_hero if is_hero else f_val
        lines = _wrap_lines(draw, val_txt, use_f, W - 136)
        ly = y + 80
        for ln in lines:
            draw.text((72, ly), ln, fill=(255, 255, 255), font=use_f)
            ly += 52
        y += bh + 20

    foot = "QUANTEDGE ANONYMOUS TERMINAL 2027  •  PRIVATE AUTOMATED FEED"
    fw = draw.textbbox((0, 0), foot, font=f_foot)[2]
    draw.text(((W - fw) // 2, H - 48), foot, fill=(135, 155, 152), font=f_foot)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

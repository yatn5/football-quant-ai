import io
import os
import json
import base64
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


def _load_font(size, bold=False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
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
                                assets[f"{side}_logo"] = img.resize((148, 148), Image.LANCZOS)
    except Exception:
        pass
    return assets


def _clean_en(text, fallback=""):
    s = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in str(text or ""))
    s = " ".join(s.split()).strip(" -:|()")
    return s if len(s) >= 2 else fallback


def _draw_vector_icon(draw, kind, cx, cy, size, color):
    r = size // 2
    if kind == "SHIELD":
        pts = [(cx, cy - r), (cx + r, cy - r // 2), (cx + int(r * 0.8), cy + int(r * 0.6)), (cx, cy + r), (cx - int(r * 0.8), cy + int(r * 0.6)), (cx - r, cy - r // 2)]
        draw.polygon(pts, fill=color)
    elif kind == "DIAMOND":
        pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
        draw.polygon(pts, fill=color)
    elif kind == "TARGET":
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=4)
        draw.ellipse([cx - r // 2, cy - r // 2, cx + r // 2, cy + r // 2], fill=color)
    elif kind == "SWITCH":
        draw.rounded_rectangle([cx - r, cy - r // 2, cx + r, cy + r // 2], radius=r // 2, outline=color, width=4)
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
    "EMERALD": {"bg": (8, 15, 14), "panel": (14, 26, 23), "sub": (20, 36, 32), "accent": (16, 185, 129), "tag": "SHIELD PROTOCOL"},
    "GOLD": {"bg": (16, 13, 8), "panel": (28, 22, 14), "sub": (38, 30, 19), "accent": (245, 158, 11), "tag": "SWARM DECOUPLED"},
    "CYAN": {"bg": (8, 13, 22), "panel": (14, 22, 36), "sub": (20, 31, 50), "accent": (6, 182, 212), "tag": "QUANT ENGINE"},
}


def render_quantedge_card(card_data):
    th = THEMES.get(str(card_data.get("theme", "CYAN")).upper(), THEMES["CYAN"])
    W, H = 1080, 1350
    img = Image.new("RGB", (W, H), th["bg"])
    draw = ImageDraw.Draw(img)

    f_brand = _load_font(42, bold=True)
    f_tagline = _load_font(18, bold=True)
    f_tag = _load_font(22, bold=True)
    f_league = _load_font(22, bold=True)
    f_team = _load_font(32, bold=True)
    f_status = _load_font(30, bold=True)
    f_lbl = _load_font(21, bold=True)
    f_pill = _load_font(20, bold=True)
    f_hero = _load_font(42, bold=True)
    f_val = _load_font(32, bold=True)
    f_foot = _load_font(19, bold=True)

    # 1. Top Header Bar
    draw.rectangle([0, 0, W, 124], fill=th["panel"])
    draw.rectangle([0, 120, W, 126], fill=th["accent"])
    draw.text((48, 24), "QUANTEDGE", fill=(255, 255, 255), font=f_brand)
    draw.text((48, 78), "DATA. PRECISION. ADVANTAGE.", fill=th["accent"], font=f_tagline)

    tw = draw.textbbox((0, 0), th["tag"], font=f_tag)[2] + 44
    draw.rounded_rectangle([W - tw - 48, 34, W - 48, 90], radius=14, fill=th["accent"])
    draw.text((W - tw - 26, 48), th["tag"], fill=(10, 14, 18), font=f_tag)

    # 2. Match Hero Module (Logos + Live/Pre-Match Status)
    draw.rounded_rectangle([42, 150, W - 42, 438], radius=26, fill=th["panel"], outline=th["accent"], width=2)
    home_name = _clean_en(card_data.get("home"), "HOME CLUB")[:17]
    away_name = _clean_en(card_data.get("away"), "AWAY CLUB")[:17]
    league_txt = _clean_en(card_data.get("league"), "OFFICIAL COMPETITION").upper()[:34]
    status_txt = _clean_en(card_data.get("status_line"), "PRE-MATCH VERIFIED").upper()[:30]
    is_live_mode = "LIVE" in status_txt

    assets = _fetch_club_assets(str(card_data.get("event_id") or ""))
    draw.ellipse([70, 188, 234, 352], fill=th["sub"], outline=assets["home_color"], width=5)
    draw.ellipse([W - 234, 188, W - 70, 352], fill=th["sub"], outline=assets["away_color"], width=5)
    if assets["home_logo"]:
        img.paste(assets["home_logo"], (78, 196), assets["home_logo"])
    if assets["away_logo"]:
        img.paste(assets["away_logo"], (W - 226, 196), assets["away_logo"])

    lw = draw.textbbox((0, 0), league_txt, font=f_league)[2]
    draw.text(((W - lw) // 2, 174), league_txt, fill=(175, 190, 188), font=f_league)

    vs_txt = f"{home_name}  VS  {away_name}"
    vw = draw.textbbox((0, 0), vs_txt, font=f_team)[2]
    draw.text(((W - vw) // 2, 232), vs_txt, fill=(255, 255, 255), font=f_team)

    # Status Pill (Red Glow if LIVE, Accent if PRE-MATCH)
    pill_bg = (220, 38, 38) if is_live_mode else th["sub"]
    pill_fg = (255, 255, 255) if is_live_mode else th["accent"]
    sw = draw.textbbox((0, 0), status_txt, font=f_status)[2] + 56
    draw.rounded_rectangle([(W - sw) // 2, 304, (W + sw) // 2, 368], radius=18, fill=pill_bg, outline=pill_fg, width=2)
    draw.text(((W - (sw - 56)) // 2, 317), status_txt, fill=pill_fg, font=f_status)

    # 3. Four Structured Decision Modules
    p_pick = _clean_en(card_data.get("primary_pick"), "Total Over 1.5 Goals")
    s_pick = _clean_en(card_data.get("secondary_pick"), "2nd Half - Total Over 0.5 Goals")
    g_pick = _clean_en(card_data.get("goldmine_pick"), "Multi-Goals: 2-3 Buts")
    m_pick = _clean_en(card_data.get("morocco_avail"), "Cote Sport (MDJS) & Linebet")

    modules = [
        ("SHIELD", "PRIMARY CONSTITUTIONAL EXECUTION", "85% | 1.0 UNIT", p_pick, True),
        ("SWITCH", "SECONDARY SAFE ALTERNATIVE", "HEDGE OPTION", s_pick, False),
        ("DIAMOND", "HIGH-ODDS GOLDMINE", "15% | 0.25 UNIT", g_pick, False),
        ("TARGET", "MOROCCO BOOKMAKER EXECUTION", "MDJS & LINEBET", m_pick, False),
    ]

    y = 462
    for icon_kind, title, badge, val_txt, is_hero in modules:
        bh = 216 if is_hero else 182
        border_c = th["accent"] if is_hero else (48, 62, 60)
        draw.rounded_rectangle([42, y, W - 42, y + bh], radius=22, fill=th["panel"], outline=border_c, width=4 if is_hero else 2)

        # Vector Icon + Header Title
        _draw_vector_icon(draw, icon_kind, 84, y + 38, 28, th["accent"])
        draw.text((114, y + 25), title, fill=th["accent"] if is_hero else (180, 195, 192), font=f_lbl)

        # Right Stake Pill
        bw = draw.textbbox((0, 0), badge, font=f_pill)[2] + 28
        draw.rounded_rectangle([W - bw - 68, y + 18, W - 68, y + 54], radius=10, fill=th["sub"], outline=th["accent"], width=1)
        draw.text((W - bw - 54, y + 25), badge, fill=th["accent"], font=f_pill)

        # Main Value Text
        use_f = f_hero if is_hero else f_val
        lines = _wrap_lines(draw, val_txt, use_f, W - 140)
        ly = y + 78
        for ln in lines:
            draw.text((74, ly), ln, fill=(255, 255, 255), font=use_f)
            ly += 50
        y += bh + 20

    # 4. Footer
    foot = "QUANTEDGE INSTITUTIONAL TERMINAL 2027  •  PRIVATE AUTOMATED ENGINE"
    fw = draw.textbbox((0, 0), foot, font=f_foot)[2]
    draw.text(((W - fw) // 2, H - 48), foot, fill=(125, 145, 142), font=f_foot)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

import io
import os
import json
import base64
import urllib.request
from PIL import Image, ImageDraw, ImageFont

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    HAS_ARABIC_LIBS = True
except Exception:
    HAS_ARABIC_LIBS = False

SUMMARY_API = base64.b64decode(
    "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci9hbGwvc3VtbWFyeT9ldmVudD0="
).decode()


def _ar(text):
    s = str(text or "").strip()
    if not s:
        return ""
    if HAS_ARABIC_LIBS and any("\u0600" <= ch <= "\u06FF" for ch in s):
        try:
            reshaped = arabic_reshaper.reshape(s)
            return get_display(reshaped)
        except Exception:
            return s
    return s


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
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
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
                                assets[f"{side}_logo"] = img.resize((124, 124), Image.LANCZOS)
    except Exception:
        pass
    return assets


def _wrap_text(draw, text, font, max_width):
    words = str(text or "").split()
    lines = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), _ar(test), font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]
THEMES = {
    "EMERALD": {
        "bg": (10, 18, 16),
        "card": (16, 29, 25),
        "accent": (16, 185, 129),
        "badge": "SHIELD PROTOCOL | أمان عالي",
    },
    "GOLD": {
        "bg": (18, 15, 10),
        "card": (31, 25, 16),
        "accent": (245, 158, 11),
        "badge": "SWARM DECOUPLED | تفكيك ذكي",
    },
    "CYAN": {
        "bg": (10, 15, 24),
        "card": (16, 25, 40),
        "accent": (6, 182, 212),
        "badge": "QUANT ENGINE | قيمة إحصائية",
    },
}


def render_quantedge_card(card_data):
    theme_key = str(card_data.get("theme", "CYAN")).upper()
    th = THEMES.get(theme_key, THEMES["CYAN"])

    W, H = 1080, 1350
    img = Image.new("RGB", (W, H), th["bg"])
    draw = ImageDraw.Draw(img)

    f_brand = _load_font(40, bold=True)
    f_sub = _load_font(20, bold=False)
    f_badge = _load_font(22, bold=True)
    f_team = _load_font(30, bold=True)
    f_league = _load_font(22, bold=False)
    f_sec_title = _load_font(24, bold=True)
    f_main = _load_font(28, bold=True)
    f_body = _load_font(23, bold=False)

    draw.rectangle([0, 0, W, 130], fill=th["card"])
    draw.rectangle([0, 126, W, 132], fill=th["accent"])
    draw.text((50, 28), "QUANTEDGE", fill=(255, 255, 255), font=f_brand)
    draw.text((50, 80), "DATA. PRECISION. ADVANTAGE.", fill=th["accent"], font=f_sub)

    badge_txt = _ar(th["badge"])
    bb = draw.textbbox((0, 0), badge_txt, font=f_badge)
    bw = (bb[2] - bb[0]) + 36
    draw.rounded_rectangle([W - bw - 50, 38, W - 50, 92], radius=14, fill=th["accent"])
    draw.text((W - bw - 32, 50), badge_txt, fill=(10, 15, 20), font=f_badge)

    draw.rounded_rectangle([45, 160, W - 45, 410], radius=24, fill=th["card"], outline=th["accent"], width=2)
    home_name = str(card_data.get("home") or "Home Team")
    away_name = str(card_data.get("away") or "Away Team")
    league_txt = str(card_data.get("league") or "Official Match")
    status_txt = str(card_data.get("status_line") or "")

    assets = _fetch_club_assets(str(card_data.get("event_id") or ""))
    draw.ellipse([85, 185, 229, 329], outline=assets["home_color"], width=4)
    draw.ellipse([W - 229, 185, W - 85, 329], outline=assets["away_color"], width=4)
    if assets["home_logo"]:
        img.paste(assets["home_logo"], (95, 195), assets["home_logo"])
    if assets["away_logo"]:
        img.paste(assets["away_logo"], (W - 219, 195), assets["away_logo"])

    lg_ar = _ar(league_txt)
    lb = draw.textbbox((0, 0), lg_ar, font=f_league)
    draw.text(((W - (lb[2] - lb[0])) // 2, 180), lg_ar, fill=th["accent"], font=f_league)

    vs_ar = _ar(f"{home_name}  VS  {away_name}")
    vb = draw.textbbox((0, 0), vs_ar, font=f_team)
    draw.text(((W - (vb[2] - vb[0])) // 2, 245), vs_ar, fill=(255, 255, 255), font=f_team)

    st_ar = _ar(status_txt)
    sb = draw.textbbox((0, 0), st_ar, font=f_body)
    draw.text(((W - (sb[2] - sb[0])) // 2, 325), st_ar, fill=(200, 215, 210), font=f_body)

    sections = [
        ("القرار الدستوري الحاسم (85% — وحدة كاملة)", card_data.get("primary_pick", ""), True),
        ("البديل الثاني الآمن (Alternative)", card_data.get("secondary_pick", ""), False),
        ("منجم الأودز المرتفع (15% — ربع وحدة)", card_data.get("goldmine_pick", ""), False),
        ("التوافر في المغرب (Côté Sport & Linebet)", card_data.get("morocco_avail", ""), False),
    ]

    y = 440
    for title, content, is_primary in sections:
        box_h = 215 if is_primary else 185
        outline_c = th["accent"] if is_primary else (55, 70, 68)
        draw.rounded_rectangle([45, y, W - 45, y + box_h], radius=20, fill=th["card"], outline=outline_c, width=3 if is_primary else 1)

        t_ar = _ar(title)
        tb = draw.textbbox((0, 0), t_ar, font=f_sec_title)
        draw.text((W - 75 - (tb[2] - tb[0]), y + 20), t_ar, fill=th["accent"], font=f_sec_title)

        use_f = f_main if is_primary else f_body
        lines = _wrap_text(draw, content, use_f, W - 150)
        ly = y + 68
        for ln in lines:
            l_ar = _ar(ln)
            lbb = draw.textbbox((0, 0), l_ar, font=use_f)
            draw.text((W - 75 - (lbb[2] - lbb[0]), ly), l_ar, fill=(255, 255, 255), font=use_f)
            ly += 42
        y += box_h + 22

    footer_txt = _ar("QUANTEDGE PERSONAL ENGINE 2027 • EXCLUSIVE PRIVATE FEED")
    fb = draw.textbbox((0, 0), footer_txt, font=f_sub)
    draw.text(((W - (fb[2] - fb[0])) // 2, H - 52), footer_txt, fill=(130, 150, 145), font=f_sub)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

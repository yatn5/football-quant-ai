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
    s = " ".join(s.split()).strip(" -:|")
    if s.count("(") > s.count(")"):
        s += ")"
    return s if len(s) >= 2 else fallback


def _draw_anonymous_backdrop(draw, W, H, th):
    import random
    rng = random.Random(2027)
    f_code = _load_font(18)

    # 1. Matrix Digital Code Rain (0s, 1s & Hex)
    for col_x in range(24, W - 20, 44):
        col_len = rng.randint(10, 26)
        start_y = rng.randint(40, 320)
        for step in range(col_len):
            cy_txt = start_y + (step * 34)
            if cy_txt > H - 60:
                break
            ch = rng.choice(("0", "1", "0", "1", "X", "9", "7", "A", "F"))
            col_c = th["wm_line"] if step >= col_len - 2 else th["grid"]
            draw.text((col_x, cy_txt), ch, fill=col_c, font=f_code)

    # 2. Cyberpunk PCB Circuit Traces on Left & Right Edges
    for side_x, dir_x in ((35, 1), (W - 35, -1)):
        for row_y in range(220, H - 150, 140):
            x1 = side_x
            x2 = side_x + (dir_x * 95)
            x3 = x2 + (dir_x * 45)
            y2 = row_y + 45
            draw.line([(x1, row_y), (x2, row_y), (x3, y2)], fill=th["wm_line"], width=3)
            draw.ellipse([x3 - 6, y2 - 6, x3 + 6, y2 + 6], fill=th["accent"])

    # 3. Ambient Neon Aura Behind Hacker Silhouette
    cx, cy = W // 2, 760
    for rad, col in ((380, th["watermark"]), (290, th["mask_face"]), (210, th["wm_line"])):
        draw.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col)

    # 4. Hooded Hacker Silhouette with Neon Rim Glow
    hood_outer = [
        (cx, cy - 340),
        (cx + 210, cy - 230),
        (cx + 295, cy + 40),
        (cx + 390, cy + 360),
        (cx - 390, cy + 360),
        (cx - 295, cy + 40),
        (cx - 210, cy - 230),
    ]
    draw.polygon(hood_outer, fill=th["bg"], outline=th["accent"])

    # Inner Shadowed Face & Glowing Cyber Eyes
    face_shadow = [
        (cx, cy - 235),
        (cx + 135, cy - 120),
        (cx + 115, cy + 85),
        (cx, cy + 165),
        (cx - 115, cy + 85),
        (cx - 135, cy - 120),
    ]
    draw.polygon(face_shadow, fill=(4, 7, 12), outline=th["wm_line"])

    # Glowing Neon Visor / Eyes
    draw.polygon([(cx - 95, cy - 55), (cx - 28, cy - 68), (cx - 38, cy - 38)], fill=th["accent"])
    draw.polygon([(cx + 95, cy - 55), (cx + 28, cy - 68), (cx + 38, cy - 38)], fill=th["accent"])
    # Subtle Mask Contour Lines
    draw.line([(cx - 85, cy + 45), (cx, cy + 25), (cx + 85, cy + 45)], fill=th["accent"], width=4)
    draw.polygon([(cx - 16, cy + 85), (cx + 16, cy + 85), (cx, cy + 135)], fill=th["accent"])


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
        "bg": (6, 12, 11),
        "panel": (12, 22, 19),
        "sub": (18, 34, 30),
        "grid": (14, 34, 28),
        "watermark": (11, 26, 22),
        "mask_face": (16, 42, 35),
        "wm_line": (24, 72, 58),
        "accent": (16, 185, 129),
        "tag": "SHIELD PROTOCOL",
    },
    "GOLD": {
        "bg": (13, 10, 6),
        "panel": (24, 18, 11),
        "sub": (36, 27, 16),
        "grid": (34, 26, 14),
        "watermark": (26, 20, 11),
        "mask_face": (44, 33, 18),
        "wm_line": (78, 58, 28),
        "accent": (245, 158, 11),
        "tag": "SWARM DECOUPLED",
    },
    "CYAN": {
        "bg": (6, 10, 18),
        "panel": (12, 19, 32),
        "sub": (18, 29, 48),
        "grid": (14, 28, 48),
        "watermark": (11, 22, 40),
        "mask_face": (17, 36, 64),
        "wm_line": (26, 62, 105),
        "accent": (6, 182, 212),
        "tag": "QUANT ENGINE",
    },
}



def render_quantedge_card(card_data):
    th = THEMES.get(str(card_data.get("theme", "CYAN")).upper(), THEMES["CYAN"])
    W, H = 1080, 1350
    base = Image.new("RGBA", (W, H), th["bg"] + (255,))
    bg_draw = ImageDraw.Draw(base)
    _draw_anonymous_backdrop(bg_draw, W, H, th)

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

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

    panel_glass = th["panel"] + (195,)
    sub_glass = th["sub"] + (215,)
    acc_solid = th["accent"] + (255,)

    draw.rectangle([0, 0, W, 130], fill=panel_glass)
    draw.rectangle([0, 124, W, 132], fill=acc_solid)
    draw.text((46, 22), "QUANTEDGE", fill=(255, 255, 255, 255), font=f_brand)
    draw.text((48, 82), "ANONYMOUS QUANT INTELLIGENCE  |  2027", fill=acc_solid, font=f_tagline)

    tw = draw.textbbox((0, 0), th["tag"], font=f_tag)[2] + 46
    draw.rounded_rectangle([W - tw - 46, 34, W - 46, 94], radius=14, fill=acc_solid)
    draw.text((W - tw - 23, 50), th["tag"], fill=(10, 14, 18, 255), font=f_tag)

    draw.rounded_rectangle([40, 154, W - 40, 444], radius=26, fill=panel_glass, outline=acc_solid, width=3)
    home_name = _clean_en(card_data.get("home"), "HOME CLUB")[:16]
    away_name = _clean_en(card_data.get("away"), "AWAY CLUB")[:16]
    league_txt = _clean_en(card_data.get("league"), "OFFICIAL MATCH").upper()[:32]
    status_txt = _clean_en(card_data.get("status_line"), "PRE-MATCH VERIFIED").upper()[:28]
    is_live_mode = "LIVE" in status_txt

    assets = _fetch_club_assets(str(card_data.get("event_id") or ""))
    draw.ellipse([66, 188, 246, 368], fill=sub_glass, outline=assets["home_color"] + (255,), width=6)
    draw.ellipse([W - 246, 188, W - 66, 368], fill=sub_glass, outline=assets["away_color"] + (255,), width=6)

    lw = draw.textbbox((0, 0), league_txt, font=f_league)[2]
    draw.text(((W - lw) // 2, 174), league_txt, fill=(185, 200, 198, 255), font=f_league)

    vs_txt = f"{home_name}  VS  {away_name}"
    vw = draw.textbbox((0, 0), vs_txt, font=f_team)[2]
    draw.text(((W - vw) // 2, 232), vs_txt, fill=(255, 255, 255, 255), font=f_team)

    pill_bg = (220, 38, 38, 245) if is_live_mode else sub_glass
    pill_fg = (255, 255, 255, 255) if is_live_mode else acc_solid
    sw = draw.textbbox((0, 0), status_txt, font=f_status)[2] + 60
    draw.rounded_rectangle([(W - sw) // 2, 306, (W + sw) // 2, 376], radius=18, fill=pill_bg, outline=pill_fg, width=2)
    draw.text(((W - (sw - 60)) // 2, 320), status_txt, fill=pill_fg, font=f_status)

    p_pick = _clean_en(card_data.get("primary_pick"), "Total Over 1.5 Goals")
    s_pick = _clean_en(card_data.get("secondary_pick"), "2nd Half - Total Over 0.5 Goals")
    g_pick = _clean_en(card_data.get("goldmine_pick"), "Multi-Goals: 2-3 Buts")
    raw_m = _clean_en(card_data.get("morocco_avail"), "Cote Sport (MDJS) & Linebet")
    m_pick = raw_m.replace("Linebet Cote Sport (MDJS): | ", "").replace("Linebet C t Sport MDJS", "Cote Sport (MDJS)")

    modules = [
        ("SHIELD", "PRIMARY CONSTITUTIONAL PICK", "85% | 1.0 UNIT", p_pick, True),
        ("SWITCH", "SECONDARY SAFE ALTERNATIVE", "HEDGE OPTION", s_pick, False),
        ("DIAMOND", "HIGH-ODDS GOLDMINE", "15% | 0.25 UNIT", g_pick, False),
        ("TARGET", "MOROCCO EXECUTION DESK", "MDJS & LINEBET", m_pick, False),
    ]

    y = 468
    for icon_kind, title, badge, val_txt, is_hero in modules:
        bh = 216 if is_hero else 180
        border_c = acc_solid if is_hero else (55, 75, 72, 220)
        draw.rounded_rectangle([40, y, W - 40, y + bh], radius=22, fill=panel_glass, outline=border_c, width=4 if is_hero else 2)

        _draw_vector_icon(draw, icon_kind, 84, y + 40, 30, acc_solid)
        draw.text((116, y + 25), title, fill=acc_solid if is_hero else (190, 205, 202, 255), font=f_lbl)

        bw = draw.textbbox((0, 0), badge, font=f_pill)[2] + 30
        draw.rounded_rectangle([W - bw - 66, y + 18, W - 66, y + 58], radius=12, fill=sub_glass, outline=acc_solid, width=1)
        draw.text((W - bw - 51, y + 26), badge, fill=acc_solid, font=f_pill)

        use_f = f_hero if is_hero else f_val
        lines = _wrap_lines(draw, val_txt, use_f, W - 136)
        ly = y + 80
        for ln in lines:
            draw.text((72, ly), ln, fill=(255, 255, 255, 255), font=use_f)
            ly += 52
        y += bh + 20

    foot = "QUANTEDGE ANONYMOUS TERMINAL 2027  |  PRIVATE AUTOMATED FEED"
    fw = draw.textbbox((0, 0), foot, font=f_foot)[2]
    draw.text(((W - fw) // 2, H - 48), foot, fill=(145, 165, 162, 255), font=f_foot)

    merged = Image.alpha_composite(base, overlay)
    if assets["home_logo"]:
        merged.paste(assets["home_logo"], (74, 196), assets["home_logo"])
    if assets["away_logo"]:
        merged.paste(assets["away_logo"], (W - 238, 196), assets["away_logo"])

    buf = io.BytesIO()
    merged.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()

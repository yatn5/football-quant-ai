import io
import os
import json
import math
import base64
import random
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
                                assets[f"{side}_logo"] = img.resize((112, 112), Image.LANCZOS)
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


def _draw_animated_cyber_bg(draw, W, H, th, frame_idx, total_frames, f_code):
    rng = random.Random(2027)
    step_px = H // total_frames

    # 1. Seamless Falling Matrix Digital Rain
    for col_x in range(16, W - 12, 32):
        speed_mult = rng.choice((1, 2))
        col_len = rng.randint(8, 16)
        base_y = rng.randint(0, H)
        head_y = (base_y + frame_idx * step_px * speed_mult) % H
        for s in range(col_len):
            cy_txt = (head_y - s * 24) % H
            ch = rng.choice(("0", "1", "0", "1", "X", "9", "7", "A", "F"))
            if s == 0:
                col_c = th["accent"]
            elif s <= 2:
                col_c = th["wm_line"]
            else:
                col_c = th["grid"]
            draw.text((col_x, cy_txt), ch, fill=col_c, font=f_code)

    # 2. Pulsing Neon Aura & Hooded Anonymous Silhouette
    pulse = 0.5 + 0.5 * math.sin((2.0 * math.pi * frame_idx) / total_frames)
    cx, cy = W // 2, 510
    for base_r, col in ((255, th["watermark"]), (195, th["mask_face"]), (140, th["wm_line"])):
        r = int(base_r + pulse * 10)
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)

    hood_outer = [
        (cx, cy - 235),
        (cx + 145, cy - 155),
        (cx + 205, cy + 30),
        (cx + 265, cy + 245),
        (cx - 265, cy + 245),
        (cx - 205, cy + 30),
        (cx - 145, cy - 155),
    ]
    draw.polygon(hood_outer, fill=th["bg"], outline=th["accent"])

    face_shadow = [
        (cx, cy - 160),
        (cx + 92, cy - 82),
        (cx + 78, cy + 58),
        (cx, cy + 112),
        (cx - 78, cy + 58),
        (cx - 92, cy - 82),
    ]
    draw.polygon(face_shadow, fill=(4, 7, 12), outline=th["wm_line"])

    # Glowing Eyes & Mask Lines
    eye_col = (255, 255, 255) if pulse > 0.72 else th["accent"]
    draw.polygon([(cx - 64, cy - 38), (cx - 18, cy - 46), (cx - 26, cy - 26)], fill=eye_col)
    draw.polygon([(cx + 64, cy - 38), (cx + 18, cy - 46), (cx + 26, cy - 26)], fill=eye_col)
    draw.line([(cx - 58, cy + 30), (cx, cy + 16), (cx + 58, cy + 30)], fill=th["accent"], width=3)
    draw.polygon([(cx - 12, cy + 58), (cx + 12, cy + 58), (cx, cy + 92)], fill=th["accent"])

    # 3. Scanning Cyber Laser Line
    scan_y = (frame_idx * step_px * 2) % H
    draw.line([(0, scan_y), (W, scan_y)], fill=th["wm_line"], width=2)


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


def _ease_slide(frame_idx, start_f, dur_f=4, dist=45):
    if frame_idx < start_f:
        return None
    p = min(1.0, (frame_idx - start_f + 1) / float(dur_f))
    eased = 1.0 - ((1.0 - p) ** 3)
    return int(dist * (1.0 - eased))

THEMES = {
    "EMERALD": {
        "bg": (6, 12, 11),
        "panel": (12, 22, 19),
        "sub": (18, 34, 30),
        "grid": (14, 38, 31),
        "watermark": (11, 28, 23),
        "mask_face": (16, 44, 36),
        "wm_line": (24, 82, 66),
        "accent": (16, 185, 129),
        "tag": "SHIELD PROTOCOL",
    },
    "GOLD": {
        "bg": (13, 10, 6),
        "panel": (24, 18, 11),
        "sub": (36, 27, 16),
        "grid": (38, 29, 15),
        "watermark": (28, 21, 12),
        "mask_face": (46, 35, 19),
        "wm_line": (88, 66, 32),
        "accent": (245, 158, 11),
        "tag": "SWARM DECOUPLED",
    },
    "CYAN": {
        "bg": (6, 10, 18),
        "panel": (12, 19, 32),
        "sub": (18, 29, 48),
        "grid": (14, 32, 56),
        "watermark": (11, 24, 44),
        "mask_face": (17, 38, 68),
        "wm_line": (28, 70, 118),
        "accent": (6, 182, 212),
        "tag": "QUANT ENGINE",
    },
}


def render_quantedge_card(card_data):
    th = THEMES.get(str(card_data.get("theme", "CYAN")).upper(), THEMES["CYAN"])
    W, H = 720, 900
    total_frames = 20

    f_code = _load_font(13)
    f_brand = _load_font(32)
    f_tagline = _load_font(14)
    f_tag = _load_font(16)
    f_league = _load_font(16)
    f_team = _load_font(23)
    f_status = _load_font(23)
    f_lbl = _load_font(16)
    f_pill = _load_font(15)
    f_hero = _load_font(31)
    f_val = _load_font(23)
    f_foot = _load_font(14)

    home_name = _clean_en(card_data.get("home"), "HOME CLUB")[:16]
    away_name = _clean_en(card_data.get("away"), "AWAY CLUB")[:16]
    league_txt = _clean_en(card_data.get("league"), "OFFICIAL MATCH").upper()[:32]
    status_txt = _clean_en(card_data.get("status_line"), "PRE-MATCH VERIFIED").upper()[:28]
    is_live_mode = "LIVE" in status_txt

    assets = _fetch_club_assets(str(card_data.get("event_id") or ""))

    p_pick = _clean_en(card_data.get("primary_pick"), "Total Over 1.5 Goals")
    s_pick = _clean_en(card_data.get("secondary_pick"), "2nd Half - Total Over 0.5 Goals")
    g_pick = _clean_en(card_data.get("goldmine_pick"), "Multi-Goals: 2-3 Buts")
    raw_m = _clean_en(card_data.get("morocco_avail"), "Cote Sport (MDJS) & Linebet")
    m_pick = raw_m.replace("Linebet Cote Sport (MDJS): | ", "").replace("Linebet C t Sport MDJS", "Cote Sport (MDJS)")

    modules = [
        ("SHIELD", "PRIMARY CONSTITUTIONAL PICK", "85% | 1.0 UNIT", p_pick, True, 5),
        ("SWITCH", "SECONDARY SAFE ALTERNATIVE", "HEDGE OPTION", s_pick, False, 7),
        ("DIAMOND", "HIGH-ODDS GOLDMINE", "15% | 0.25 UNIT", g_pick, False, 9),
        ("TARGET", "MOROCCO EXECUTION DESK", "MDJS & LINEBET", m_pick, False, 11),
    ]

    panel_glass = th["panel"] + (188,)
    sub_glass = th["sub"] + (215,)
    acc_solid = th["accent"] + (255,)

    frames = []
    for f_idx in range(total_frames):
        base = Image.new("RGBA", (W, H), th["bg"] + (255,))
        bg_draw = ImageDraw.Draw(base)
        _draw_animated_cyber_bg(bg_draw, W, H, th, f_idx, total_frames, f_code)

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        # 1. Header Slide-In (Frames 0+)
        off_hdr = _ease_slide(f_idx, 0, dur_f=3, dist=30)
        if off_hdr is not None:
            hy = -off_hdr
            draw.rectangle([0, hy, W, hy + 86], fill=panel_glass)
            draw.rectangle([0, hy + 82, W, hy + 88], fill=acc_solid)
            draw.text((30, hy + 14), "QUANTEDGE", fill=(255, 255, 255, 255), font=f_brand)
            draw.text((32, hy + 54), "ANONYMOUS QUANT INTELLIGENCE  |  2027", fill=acc_solid, font=f_tagline)
            tw = draw.textbbox((0, 0), th["tag"], font=f_tag)[2] + 30
            draw.rounded_rectangle([W - tw - 30, hy + 22, W - 30, hy + 62], radius=10, fill=acc_solid)
            draw.text((W - tw - 15, hy + 33), th["tag"], fill=(10, 14, 18, 255), font=f_tag)

        # 2. Match Hero Card Slide-In (Frames 2+)
        off_hero = _ease_slide(f_idx, 2, dur_f=4, dist=40)
        paste_logos_y = None
        if off_hero is not None:
            my = 102 + off_hero
            draw.rounded_rectangle([26, my, W - 26, my + 194], radius=18, fill=panel_glass, outline=acc_solid, width=2)
            draw.ellipse([44, my + 22, 166, my + 144], fill=sub_glass, outline=assets["home_color"] + (255,), width=4)
            draw.ellipse([W - 166, my + 22, W - 44, my + 144], fill=sub_glass, outline=assets["away_color"] + (255,), width=4)

            lw = draw.textbbox((0, 0), league_txt, font=f_league)[2]
            draw.text(((W - lw) // 2, my + 14), league_txt, fill=(185, 200, 198, 255), font=f_league)

            vs_txt = f"{home_name}  VS  {away_name}"
            vw = draw.textbbox((0, 0), vs_txt, font=f_team)[2]
            draw.text(((W - vw) // 2, my + 52), vs_txt, fill=(255, 255, 255, 255), font=f_team)

            blink = (f_idx % 6) < 4
            pill_bg = ((235, 45, 45, 250) if blink else (185, 28, 28, 235)) if is_live_mode else sub_glass
            pill_fg = (255, 255, 255, 255) if is_live_mode else acc_solid
            sw = draw.textbbox((0, 0), status_txt, font=f_status)[2] + 40
            draw.rounded_rectangle([(W - sw) // 2, my + 102, (W + sw) // 2, my + 148], radius=12, fill=pill_bg, outline=pill_fg, width=2)
            draw.text(((W - (sw - 40)) // 2, my + 111), status_txt, fill=pill_fg, font=f_status)
            paste_logos_y = my + 27

        # 3. Four Staggered Decision Boxes
        base_y = 312
        for icon_kind, title, badge, val_txt, is_hero, start_f in modules:
            bh = 144 if is_hero else 120
            off_m = _ease_slide(f_idx, start_f, dur_f=4, dist=36)
            if off_m is not None:
                y = base_y + off_m
                border_c = acc_solid if is_hero else (55, 75, 72, 220)
                draw.rounded_rectangle([26, y, W - 26, y + bh], radius=15, fill=panel_glass, outline=border_c, width=3 if is_hero else 1)

                _draw_vector_icon(draw, icon_kind, 56, y + 26, 20, acc_solid)
                draw.text((78, y + 17), title, fill=acc_solid if is_hero else (190, 205, 202, 255), font=f_lbl)

                bw = draw.textbbox((0, 0), badge, font=f_pill)[2] + 20
                draw.rounded_rectangle([W - bw - 44, y + 12, W - 44, y + 38], radius=8, fill=sub_glass, outline=acc_solid, width=1)
                draw.text((W - bw - 34, y + 17), badge, fill=acc_solid, font=f_pill)

                use_f = f_hero if is_hero else f_val
                lines = _wrap_lines(draw, val_txt, use_f, W - 90)
                ly = y + 54
                for ln in lines:
                    draw.text((48, ly), ln, fill=(255, 255, 255, 255), font=use_f)
                    ly += 34
            base_y += bh + 13

        foot = "QUANTEDGE ANONYMOUS TERMINAL 2027  |  PRIVATE AUTOMATED FEED"
        fw = draw.textbbox((0, 0), foot, font=f_foot)[2]
        draw.text(((W - fw) // 2, H - 32), foot, fill=(145, 165, 162, 255), font=f_foot)

        merged = Image.alpha_composite(base, overlay)
        if paste_logos_y is not None:
            if assets["home_logo"]:
                merged.paste(assets["home_logo"], (49, paste_logos_y), assets["home_logo"])
            if assets["away_logo"]:
                merged.paste(assets["away_logo"], (W - 161, paste_logos_y), assets["away_logo"])

        frames.append(merged.convert("RGB"))

    buf = io.BytesIO()
    frames[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=frames[1:],
        duration=85,
        loop=0,
        optimize=True,
    )
    return buf.getvalue()


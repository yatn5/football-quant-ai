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


def _fetch_club_logos(event_id):
    logos_out = {"home": None, "away": None}
    if not event_id:
        return logos_out
    try:
        req = urllib.request.Request(f"{SUMMARY_API}{event_id}", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            data = json.loads(r.read().decode("utf-8"))
            comps = (data.get("header") or {}).get("competitions") or []
            if comps:
                for c in comps[0].get("competitors") or []:
                    side = c.get("homeAway")
                    team = c.get("team") or {}
                    logos = team.get("logos") or []
                    logo_url = logos[0].get("href") if logos else ""
                    if side in ("home", "away") and logo_url:
                        l_req = urllib.request.Request(logo_url, headers={"User-Agent": "Mozilla/5.0"})
                        with urllib.request.urlopen(l_req, timeout=4) as lr:
                            img = Image.open(io.BytesIO(lr.read())).convert("RGBA")
                            logos_out[side] = img.resize((156, 156), Image.LANCZOS)
    except Exception:
        pass
    return logos_out


def _clean_en(text, fallback=""):
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    ascii_only = "".join(c for c in nfkd if not unicodedata.combining(c))
    s = "".join(ch if 32 <= ord(ch) <= 126 else " " for ch in ascii_only)
    s = " ".join(s.split()).strip(" -:|")
    if s.count("(") > s.count(")"):
        s += ")"
    return s if len(s) >= 2 else fallback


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


def _fetch_tg_template():
    tg_token = os.environ.get("ADVISOR_TG_TOKEN", "").strip()
    gist_id = os.environ.get("GIST_ID", "").strip()
    gist_token = os.environ.get("GIST_TOKEN", "").strip()
    if not (tg_token and gist_id and gist_token):
        return None
    try:
        g_api = base64.b64decode("aHR0cHM6Ly9hcGkuZ2l0aHViLmNvbS9naXN0cy8=").decode() + gist_id
        req = urllib.request.Request(
            g_api,
            headers={"Authorization": f"Bearer {gist_token}", "User-Agent": "QuantEdge2027"},
        )
        with urllib.request.urlopen(req, timeout=4) as r:
            gdata = json.loads(r.read().decode("utf-8"))
            file_id = (gdata.get("files") or {}).get("quantedge_tpl_id.txt", {}).get("content", "").strip()
        if not file_id:
            return None
        tg_base = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3Jn").decode()
        f_req = urllib.request.Request(f"{tg_base}/bot{tg_token}/getFile?file_id={file_id}")
        with urllib.request.urlopen(f_req, timeout=4) as fr:
            fpath = json.loads(fr.read().decode("utf-8")).get("result", {}).get("file_path", "")
        if not fpath:
            return None
        dl_req = urllib.request.Request(f"{tg_base}/file/bot{tg_token}/{fpath}")
        with urllib.request.urlopen(dl_req, timeout=5) as dr:
            return Image.open(io.BytesIO(dr.read())).convert("RGBA").resize((1080, 1920), Image.LANCZOS)
    except Exception:
        return None

def render_quantedge_card(card_data):
    from datetime import datetime, timezone, timedelta

    img = _fetch_tg_template()
    if img is None:
        img = Image.new("RGBA", (1080, 1920), (8, 13, 22, 255))
    W, H = img.size
    draw = ImageDraw.Draw(img)

    f_sub = _load_font(21)
    f_tag = _load_font(22)
    f_time = _load_font(22)
    f_league = _load_font(26)
    f_teams = _load_font(36)
    f_status = _load_font(30)
    f_hero = _load_font(34)
    f_val = _load_font(33)

    # 1. Clean Top Subtitle Area Completely & Draw Brand Subtitle
    draw.rectangle([55, 106, 680, 176], fill=(10, 13, 18, 255))
    draw.text((66, 128), "ANONYMOUS QUANT INTELLIGENCE | 2027", fill=(215, 180, 105, 255), font=f_sub)

    # 2. Protocol Tag (Top Right)
    theme_map = {"EMERALD": "SHIELD PROTOCOL", "GOLD": "SWARM DECOUPLED", "CYAN": "QUANT ENGINE"}
    top_tag = theme_map.get(str(card_data.get("theme", "CYAN")).upper(), "QUANT ENGINE")
    draw.rectangle([805, 68, 1030, 118], fill=(14, 24, 34, 255))
    tw = draw.textbbox((0, 0), top_tag, font=f_tag)[2]
    draw.text((918 - tw // 2, 81), top_tag, fill=(245, 210, 130, 255), font=f_tag)

    # 3. Verified Timestamp Badge (Morocco / Tangier Time - WET UTC+0)
    ma_now = datetime.now(timezone.utc) + timedelta(hours=0)
    ts_badge = ma_now.strftime("%d %b %Y | %H:%M MA").upper()
    ts_w = draw.textbbox((0, 0), ts_badge, font=f_time)[2] + 36
    x_right = 1030
    x_left = x_right - ts_w
    draw.rounded_rectangle([x_left, 128, x_right, 172], radius=10, fill=(14, 24, 38, 255), outline=(215, 180, 105, 255), width=2)
    draw.text((x_left + 18, 138), ts_badge, fill=(255, 255, 255, 255), font=f_time)

    # 4. Clean & Draw League Title Tab
    league_txt = _clean_en(card_data.get("league"), "OFFICIAL COMPETITION").upper()[:26]
    draw.rounded_rectangle([350, 276, 730, 332], radius=8, fill=(10, 18, 28, 255))
    lw = draw.textbbox((0, 0), league_txt, font=f_league)[2]
    draw.text(((W - lw) // 2, 289), league_txt, fill=(245, 210, 130, 255), font=f_league)

    # 5. Clean & Paste Dynamic Club Logos
    draw.ellipse([66, 350, 230, 514], fill=(12, 20, 32, 255))
    draw.ellipse([850, 350, 1014, 514], fill=(12, 20, 32, 255))
    logos = _fetch_club_logos(str(card_data.get("event_id") or ""))
    if logos["home"]:
        img.paste(logos["home"], (70, 354), logos["home"])
    if logos["away"]:
        img.paste(logos["away"], (854, 354), logos["away"])

    # 6. Clean & Draw Dynamic Teams + Live/Pre-Match Status
    draw.rectangle([255, 360, 825, 435], fill=(10, 18, 30, 255))
    home_name = _clean_en(card_data.get("home"), "HOME CLUB")[:15]
    away_name = _clean_en(card_data.get("away"), "AWAY CLUB")[:15]
    vs_txt = f"{home_name} VS {away_name}"
    vw = draw.textbbox((0, 0), vs_txt, font=f_teams)[2]
    draw.text(((W - vw) // 2, 376), vs_txt, fill=(255, 255, 255, 255), font=f_teams)

    status_txt = _clean_en(card_data.get("status_line"), "PRE-MATCH VERIFIED").upper()[:24]
    is_live = "LIVE" in status_txt
    pill_fill = (210, 35, 35, 255) if is_live else (14, 28, 44, 255)
    pill_txt_col = (255, 255, 255, 255) if is_live else (56, 189, 248, 255)
    draw.rounded_rectangle([350, 458, 730, 524], radius=12, fill=pill_fill)
    sw = draw.textbbox((0, 0), status_txt, font=f_status)[2]
    draw.text(((W - sw) // 2, 476), status_txt, fill=pill_txt_col, font=f_status)

    # 7. Clean & Fill Four Dynamic Decision Panels
    p_pick = _clean_en(card_data.get("primary_pick"), "See Analysis Below")
    s_pick = _clean_en(card_data.get("secondary_pick"), "Live Confirmation")
    g_pick = _clean_en(card_data.get("goldmine_pick"), "Single Value Pick")
    raw_m = _clean_en(card_data.get("morocco_avail"), "Cote Sport (MDJS) & Linebet")
    m_pick = raw_m.replace("Linebet Cote Sport (MDJS): | ", "").replace("Linebet C t Sport MDJS", "Cote Sport (MDJS)")

    boxes = [
        (680, 795, p_pick, f_hero, (255, 255, 255, 255)),
        (930, 1035, s_pick, f_val, (226, 238, 250, 255)),
        (1165, 1270, g_pick, f_val, (250, 224, 150, 255)),
        (1395, 1505, m_pick, f_val, (226, 238, 250, 255)),
    ]
    for y_top, y_bot, txt, font_use, col_use in boxes:
        draw.rectangle([68, y_top, 1012, y_bot], fill=(10, 18, 30, 255))
        lines = _wrap_lines(draw, txt, font_use, 880)
        cy = y_top + 14
        for ln in lines:
            draw.text((80, cy), ln, fill=col_use, font=font_use)
            cy += 46


    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()



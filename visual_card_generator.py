import io
import sqlite3
import hashlib
import requests
from datetime import datetime, timezone
from PIL import Image, ImageDraw, ImageFont


class QuantVisualCardGenerator:
    def __init__(self, tg_token, tg_chat_id):
        self.tg_token = tg_token
        self.tg_chat_id = tg_chat_id
        self.tg_base = "".join(["https://", "api.", "telegram.org", "/bot"])
        self.logo_cache = {}

    def _sync_pick_to_web_db(self, match_data, summary_text=""):
        try:
            home = str(match_data.get("home") or "").strip()
            away = str(match_data.get("away") or "").strip()
            if len(home) < 2 or len(away) < 2 or home.isdigit() or away.isdigit():
                return
            if away.lower() in ("exotic", "unknown", "tbd", "none"):
                return

            mkt = match_data.get("top_market") or {}
            mkt_en = str(mkt.get("linebet_name") or "").strip()
            if not mkt_en or "under" in mkt_en.lower():
                return

            kickoff_up = str(match_data.get("kickoff") or "").upper()
            league = str(match_data.get("league") or "ALL").strip()
            lg_up = league.upper()
            mkt_up = mkt_en.upper()

            if any(
                k in lg_up
                for k in (
                    "LIVE",
                    "EXOTIC",
                    "SWARM",
                    "SHOCK",
                    "GOALSCORER",
                    "SOT COMBO",
                    "PLAYER",
                )
            ):
                return
            if any(k in kickoff_up for k in ("SOT COMBO", "LIVE")):
                return
            if any(k in mkt_up for k in ("GOALSCORER", "SHOTS ON TARGET", "PLAYER")):
                return

            h_logo = str(match_data.get("home_logo") or "")
            a_logo = str(match_data.get("away_logo") or "")

            mkt_ar = mkt_en
            for line in str(summary_text).splitlines():
                if any(
                    k in line
                    for k in (
                        "🎯",
                        "🔥",
                        "🛡️",
                        "🟨",
                        "🚩",
                        "⚡",
                        "💥",
                        "🌊",
                        "🦈",
                        "💎",
                        "⚽",
                    )
                ):
                    if any(
                        w in line
                        for w in (
                            "السوق:",
                            "خط آسيوي",
                            "هدف",
                            "ركنيات",
                            "بطاقات",
                            "سوق خاص",
                            "سرب",
                        )
                    ):
                        mkt_ar = line.replace("🎯 السوق:", "").replace("🎯", "").strip()
                        break

            day_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            uid_raw = (
                f"{day_str}_{home[:8].lower()}_{away[:8].lower()}_{mkt_en.lower()}"
            )
            rec_id = f"PRE_AUTO_{hashlib.md5(uid_raw.encode('utf-8')).hexdigest()[:12]}"

            conn = sqlite3.connect("sent_matches.db")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    rec_id TEXT PRIMARY KEY, day_str TEXT, home TEXT, away TEXT,
                    league TEXT, market_ar TEXT, market_en TEXT, status TEXT DEFAULT 'PENDING',
                    home_logo TEXT DEFAULT '', away_logo TEXT DEFAULT '',
                    prob REAL DEFAULT 70.0, odds REAL DEFAULT 1.60
                )
            """)
            exists = conn.execute(
                "SELECT 1 FROM audit_log WHERE day_str = ? AND LOWER(home) = ? AND LOWER(away) = ? AND market_en = ?",
                (day_str, home.lower(), away.lower(), mkt_en),
            ).fetchone()
            if not exists:
                clean_lg = "Brazil Série A" if "brazil" in league.lower() else league
                prob_v = float(mkt.get("posterior_prob") or 70.0)
                odds_v = float(mkt.get("min_odds") or 1.60)
                conn.execute(
                    """INSERT OR IGNORE INTO audit_log
                       (rec_id, day_str, home, away, league, market_ar, market_en, status, home_logo, away_logo, prob, odds)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?, ?, ?)""",
                    (
                        rec_id,
                        day_str,
                        home,
                        away,
                        clean_lg,
                        mkt_ar,
                        mkt_en,
                        h_logo,
                        a_logo,
                        prob_v,
                        odds_v,
                    ),
                )
                conn.commit()
            conn.close()
        except Exception:
            pass

    def _get_font(self, size):
        try:
            return ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size
            )
        except Exception:
            return ImageFont.load_default()

    def _fetch_logo(self, url, size=(50, 50)):
        if not url:
            return None
        cache_key = (url, size)
        if cache_key in self.logo_cache:
            return self.logo_cache[cache_key]
        try:
            r = requests.get(url, timeout=4)
            if r.status_code == 200:
                logo = Image.open(io.BytesIO(r.content)).convert("RGBA")
                logo = logo.resize(size, Image.Resampling.LANCZOS)
                self.logo_cache[cache_key] = logo
                return logo
        except Exception:
            pass
        self.logo_cache[cache_key] = None
        return None

    def _draw_progress_pill(self, draw, x, y, w, h, pct, fill_color):
        draw.rounded_rectangle(
            [x, y, x + w, y + h],
            radius=h // 2,
            fill=(15, 23, 42),
            outline=(51, 65, 85),
            width=2,
        )
        fw = int(w * min(100.0, max(0.0, pct)) / 100.0)
        if fw > h:
            draw.rounded_rectangle(
                [x, y, x + fw, y + h], radius=h // 2, fill=fill_color
            )

    def create_and_send_batch_board(self, opps_list, summary_text):
        count = len(opps_list)
        if count == 0:
            return
        from pipeline_bridge import dispatch_raw_signal_to_advisor
        first_lg = str((opps_list[0] or {}).get("league") or "").upper()
        if "COMBO" in first_lg:
            dispatch_raw_signal_to_advisor(summary_text, "PLAYER_COMBO_BATCH")
        else:
            for opp in opps_list:
                m = opp.get("top_market") or {}
                sig_line = (
                    f"{opp.get('home')} vs {opp.get('away')} | {opp.get('league')} | "
                    f"التوقيت: {opp.get('kickoff', '')} | السوق الخام: {m.get('market_ar')} ({m.get('linebet_name')}) | "
                    f"احتمال البوت الخام: {m.get('posterior_prob')}% | أودز: {m.get('min_odds')} | "
                    f"ملاحظة المجلس: {opp.get('council_verdict', '')}"
                )
                dispatch_raw_signal_to_advisor(sig_line, "PRE_MATCH_BATCH")

        for opp in opps_list:
            self._sync_pick_to_web_db(opp, "")

        row_h = 220
        W = 2200
        H = 380 + (count * row_h) + 140
        img = Image.new("RGB", (W, H), color=(8, 12, 24))
        draw = ImageDraw.Draw(img)

        bg_card = (15, 22, 38)
        bg_row_even = (22, 31, 52)
        bg_row_odd = (18, 26, 45)
        accent_blue = (56, 189, 248)
        accent_gold = (250, 204, 21)
        accent_green = (34, 197, 94)
        border_col = (51, 65, 85)

        draw.rounded_rectangle(
            [32, 32, W - 32, H - 32],
            radius=42,
            fill=bg_card,
            outline=accent_blue,
            width=5,
        )
        draw.rounded_rectangle([60, 60, W - 60, 220], radius=26, fill=(24, 34, 58))
        f_logo = self._get_font(44)
        f_sub = self._get_font(30)
        f_col_hdr = self._get_font(28)
        f_team = self._get_font(36)
        f_mkt = self._get_font(34)
        f_num = self._get_font(36)
        f_small = self._get_font(26)

        draw.rounded_rectangle([90, 92, 540, 188], radius=18, fill=(37, 99, 235))
        draw.text((125, 118), "QUANT DESK 2027", fill=(255, 255, 255), font=f_logo)

        draw.text(
            (580, 102),
            "PRE-MATCH INSTITUTIONAL PORTFOLIO",
            fill=(248, 250, 252),
            font=f_logo,
        )
        now_str = datetime.now().strftime("%d %b %Y  |  %H:%M MOR")
        draw.text(
            (580, 158),
            f"MULTI-AGENT VERIFIED SIGNALS  •  {now_str}",
            fill=accent_gold,
            font=f_sub,
        )

        draw.rounded_rectangle(
            [W - 390, 95, W - 90, 185],
            radius=18,
            fill=(20, 83, 45),
            outline=accent_green,
            width=3,
        )
        draw.text(
            (W - 355, 118), f"{count} ELITE PICKS", fill=accent_green, font=f_team
        )

        hdr_y = 250
        draw.rounded_rectangle(
            [60, hdr_y, W - 60, hdr_y + 68], radius=14, fill=(30, 41, 59)
        )
        draw.text(
            (95, hdr_y + 18), "TIME & LEAGUE", fill=(148, 163, 184), font=f_col_hdr
        )
        draw.text(
            (480, hdr_y + 18), "MATCHUP & CLUBS", fill=(148, 163, 184), font=f_col_hdr
        )
        draw.text(
            (1040, hdr_y + 18),
            "TARGET MARKET (LINEBET / COTE SPORT)",
            fill=(148, 163, 184),
            font=f_col_hdr,
        )
        draw.text(
            (1680, hdr_y + 18), "CONFIDENCE", fill=(148, 163, 184), font=f_col_hdr
        )
        draw.text(
            (1960, hdr_y + 18), "ODDS / MAD", fill=(148, 163, 184), font=f_col_hdr
        )
        cur_y = 335
        for idx, opp in enumerate(opps_list):
            row_fill = bg_row_even if idx % 2 == 0 else bg_row_odd
            top_m = opp["top_market"]
            is_sniper = top_m.get("is_sniper", False)
            row_outline = accent_gold if is_sniper else border_col

            draw.rounded_rectangle(
                [60, cur_y, W - 60, cur_y + row_h - 16],
                radius=22,
                fill=row_fill,
                outline=row_outline,
                width=3,
            )

            ko = str(opp.get("kickoff", "")).replace("(المغرب)", "").strip()
            lg = str(opp.get("league", "")).upper()[:22]
            draw.text((95, cur_y + 38), ko, fill=accent_gold, font=f_mkt)
            draw.text((95, cur_y + 98), lg, fill=accent_blue, font=f_small)

            h_logo_img = self._fetch_logo(opp.get("home_logo", ""), (50, 50))
            a_logo_img = self._fetch_logo(opp.get("away_logo", ""), (50, 50))
            text_x = 480
            if h_logo_img:
                img.paste(h_logo_img, (480, cur_y + 28), h_logo_img)
                text_x = 545
            if a_logo_img:
                img.paste(a_logo_img, (480, cur_y + 92), a_logo_img)
                text_x = 545

            h_name = str(opp.get("home", ""))[:20]
            a_name = str(opp.get("away", ""))[:20]
            draw.text((text_x, cur_y + 34), h_name, fill=(255, 255, 255), font=f_team)
            draw.text(
                (text_x, cur_y + 96), f"vs  {a_name}", fill=(203, 213, 225), font=f_mkt
            )

            lb_mkt = str(top_m.get("linebet_name", ""))[:32]
            cs_mkt = str(top_m.get("cotesport_name", ""))[:32]
            mkt_color = accent_gold if is_sniper else accent_blue
            draw.text((1040, cur_y + 34), lb_mkt, fill=mkt_color, font=f_mkt)
            draw.text(
                (1040, cur_y + 98),
                f"MDJS: {cs_mkt}",
                fill=(148, 163, 184),
                font=f_small,
            )

            prob = float(top_m.get("posterior_prob", 0))
            p_col = accent_gold if is_sniper else accent_green
            draw.text((1680, cur_y + 32), f"{prob}%", fill=p_col, font=f_num)
            self._draw_progress_pill(draw, 1680, cur_y + 95, 230, 26, prob, p_col)

            odds_v = top_m.get("min_odds", 1.50)
            mad_v = opp.get("stake_mad", 25)
            draw.text(
                (1960, cur_y + 32), f">={odds_v}", fill=(255, 255, 255), font=f_num
            )
            draw.rounded_rectangle(
                [1955, cur_y + 88, 2110, cur_y + 138], radius=12, fill=(30, 58, 138)
            )
            draw.text(
                (1972, cur_y + 98), f"{mad_v} MAD", fill=accent_blue, font=f_small
            )

            cur_y += row_h

        foot_y = H - 105
        draw.text(
            (85, foot_y),
            "SINGLE CONSOLIDATED PORTFOLIO  •  DIXON-COLES & MULTI-AGENT COUNCIL VERIFIED  •  EXECUTE ONLY AT >= MIN ODDS",
            fill=(148, 163, 184),
            font=f_small,
        )

        final_img = img.resize((1100, H // 2), Image.Resampling.LANCZOS)
        bio = io.BytesIO()
        bio.name = "master_quant_board.png"
        final_img.save(bio, "PNG", optimize=True)
        bio.seek(0)

        url = f"{self.tg_base}{self.tg_token}/sendPhoto"
        files = {"photo": bio}
        data = {"chat_id": self.tg_chat_id, "caption": summary_text[:1020]}
        r = requests.post(url, files=files, data=data, timeout=25)
        print("Master Board Card Status:", r.status_code)

    def create_and_send_card(self, match_data, summary_text):
        self._sync_pick_to_web_db(match_data, summary_text)
        from pipeline_bridge import dispatch_raw_signal_to_advisor
        dispatch_raw_signal_to_advisor(summary_text, "LIVE_SWARM_EXOTIC")
        W, H = 2000, 1180
        img = Image.new("RGB", (W, H), color=(10, 14, 26))
        draw = ImageDraw.Draw(img)

        accent_red = (239, 68, 68)
        accent_gold = (250, 204, 21)
        accent_green = (34, 197, 94)
        card_bg = (18, 24, 41)
        panel_bg = (26, 34, 56)

        draw.rounded_rectangle(
            [36, 36, W - 36, H - 36],
            radius=44,
            fill=card_bg,
            outline=accent_red,
            width=6,
        )
        draw.rounded_rectangle([64, 64, W - 64, 205], radius=28, fill=panel_bg)

        f_badge = self._get_font(36)
        f_title = self._get_font(42)
        f_teams = self._get_font(50)
        f_mkt = self._get_font(44)
        f_stat = self._get_font(38)
        f_footer = self._get_font(30)

        draw.rounded_rectangle([90, 90, 560, 180], radius=20, fill=accent_red)
        draw.text((120, 113), "LIVE IN-PLAY RADAR", fill=(255, 255, 255), font=f_badge)

        clean_league = (
            str(match_data.get("league", "LIVE"))
            .replace("(المغرب)", "")
            .strip()
            .upper()[:28]
        )
        clean_time = str(match_data.get("kickoff", "")).replace("(المغرب)", "").strip()
        draw.text((600, 110), clean_league, fill=(226, 232, 240), font=f_title)
        draw.text((W - 420, 110), clean_time, fill=accent_gold, font=f_title)

        h_logo_img = self._fetch_logo(match_data.get("home_logo", ""), (95, 95))
        a_logo_img = self._fetch_logo(match_data.get("away_logo", ""), (95, 95))
        if h_logo_img:
            img.paste(h_logo_img, (90, 275), h_logo_img)
        if a_logo_img:
            img.paste(a_logo_img, (W - 190, 275), a_logo_img)

        home_txt = str(match_data.get("home", "HOME")).upper()[:16]
        away_txt = str(match_data.get("away", "AWAY")).upper()[:16]
        draw.text((205, 295), home_txt, fill=(255, 255, 255), font=f_teams)
        draw.rounded_rectangle(
            [W // 2 - 80, 280, W // 2 + 80, 380], radius=24, fill=accent_gold
        )
        draw.text((W // 2 - 42, 300), "VS", fill=(10, 14, 26), font=f_title)
        draw.text((W - 780, 295), away_txt, fill=(255, 255, 255), font=f_teams)

        mkt = match_data["top_market"]
        draw.rounded_rectangle(
            [64, 445, W - 64, 900],
            radius=32,
            fill=panel_bg,
            outline=(51, 65, 85),
            width=3,
        )

        draw.text((110, 490), "LIVE TARGET:", fill=(148, 163, 184), font=f_badge)
        draw.text(
            (460, 485),
            str(mkt.get("linebet_name", ""))[:38],
            fill=(56, 189, 248),
            font=f_mkt,
        )

        prob_val = float(mkt.get("posterior_prob", 0))
        draw.text(
            (110, 600),
            f"QUANT PROBABILITY:  {prob_val}%",
            fill=accent_green,
            font=f_stat,
        )
        self._draw_progress_pill(draw, 760, 608, W - 880, 34, prob_val, accent_green)

        alpha_val = mkt.get("alpha_score", 0)
        min_odds = mkt.get("min_odds", 1.50)
        draw.text(
            (110, 710), f"ALPHA EDGE:  +{alpha_val} EV", fill=accent_gold, font=f_stat
        )
        draw.text(
            (1020, 710),
            f"MIN ENTRY ODDS:  >= {min_odds}",
            fill=(255, 255, 255),
            font=f_stat,
        )
        draw.text(
            (110, 815),
            "EXECUTION:  LINEBET / 1XBET LIVE DESK",
            fill=(203, 213, 225),
            font=f_stat,
        )
        draw.text(
            (100, 990),
            "LIVE MOMENTUM VERIFIED  •  EXECUTE ONLY AT >= 1.50 ODDS",
            fill=(148, 163, 184),
            font=f_footer,
        )

        final_img = img.resize((1000, 590), Image.Resampling.LANCZOS)
        bio = io.BytesIO()
        bio.name = "quant_live_card.png"
        final_img.save(bio, "PNG", optimize=True)
        bio.seek(0)

        url = f"{self.tg_base}{self.tg_token}/sendPhoto"
        files = {"photo": bio}
        data = {"chat_id": self.tg_chat_id, "caption": summary_text[:1020]}
        r = requests.post(url, files=files, data=data, timeout=20)
        print("HD Card Status:", r.status_code)
        try:
            from web_dashboard_exporter import export_dashboard_json

            export_dashboard_json()
        except Exception:
            pass

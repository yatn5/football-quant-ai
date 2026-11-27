import io
import requests
from datetime import datetime
from PIL import Image, ImageDraw, ImageFont

class QuantVisualCardGenerator:
    def __init__(self, tg_token, tg_chat_id):
        self.tg_token = tg_token
        self.tg_chat_id = tg_chat_id
        self.tg_base = "".join(["https://", "api.", "telegram.org", "/bot"])

    def _get_font(self, size):
        try:
            return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
        except Exception:
            return ImageFont.load_default()

    def _draw_progress_pill(self, draw, x, y, w, h, pct, fill_color):
        draw.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=(15, 23, 42), outline=(51, 65, 85), width=2)
        fw = int(w * min(100.0, max(0.0, pct)) / 100.0)
        if fw > h:
            draw.rounded_rectangle([x, y, x + fw, y + h], radius=h // 2, fill=fill_color)

    def create_and_send_batch_board(self, opps_list, summary_text):
        """
        لوحة تداول كمي مؤسسية موحدة (Master Quant Board 2K):
        تجمع كل مباريات ما قبل البث في بطاقة بصرية واحدة منظمة بدقة فائقة
        """
        count = len(opps_list)
        if count == 0:
            return

        row_h = 220
        W = 2200
        H = 380 + (count * row_h) + 140
        img = Image.new("RGB", (W, H), color=(8, 12, 24))
        draw = ImageDraw.Draw(img)

        # لوحة الألوان المؤسسية
        bg_card = (15, 22, 38)
        bg_row_even = (22, 31, 52)
        bg_row_odd = (18, 26, 45)
        accent_blue = (56, 189, 248)
        accent_gold = (250, 204, 21)
        accent_green = (34, 197, 94)
        border_col = (51, 65, 85)

        # الإطار الخارجي المضيء
        draw.rounded_rectangle([32, 32, W - 32, H - 32], radius=42, fill=bg_card, outline=accent_blue, width=5)

        # الترويسة العليا (Header Bar)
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

        draw.text((580, 102), "PRE-MATCH INSTITUTIONAL PORTFOLIO", fill=(248, 250, 252), font=f_logo)
        now_str = datetime.now().strftime("%d %b %Y  |  %H:%M MOR")
        draw.text((580, 158), f"MULTI-AGENT VERIFIED SIGNALS  •  {now_str}", fill=accent_gold, font=f_sub)

        # شارة عدد الصفقات
        draw.rounded_rectangle([W - 390, 95, W - 90, 185], radius=18, fill=(20, 83, 45), outline=accent_green, width=3)
        draw.text((W - 355, 118), f"{count} ELITE PICKS", fill=accent_green, font=f_team)

        # عناوين الأعمدة (Table Column Headers)
        hdr_y = 250
        draw.rounded_rectangle([60, hdr_y, W - 60, hdr_y + 68], radius=14, fill=(30, 41, 59))
        draw.text((95, hdr_y + 18), "TIME & LEAGUE", fill=(148, 163, 184), font=f_col_hdr)
        draw.text((480, hdr_y + 18), "MATCHUP", fill=(148, 163, 184), font=f_col_hdr)
        draw.text((1040, hdr_y + 18), "TARGET MARKET (LINEBET / COTE SPORT)", fill=(148, 163, 184), font=f_col_hdr)
        draw.text((1680, hdr_y + 18), "CONFIDENCE", fill=(148, 163, 184), font=f_col_hdr)
        draw.text((1960, hdr_y + 18), "ODDS / MAD", fill=(148, 163, 184), font=f_col_hdr)

        # رسم صفوف المباريات المنظمة
        cur_y = 335
        for idx, opp in enumerate(opps_list):
            row_fill = bg_row_even if idx % 2 == 0 else bg_row_odd
            top_m = opp["top_market"]
            is_sniper = top_m.get("is_sniper", False)
            row_outline = accent_gold if is_sniper else border_col

            draw.rounded_rectangle([60, cur_y, W - 60, cur_y + row_h - 16], radius=22, fill=row_fill, outline=row_outline, width=3)

            # العمود 1: الوقت والدوري
            ko = str(opp.get("kickoff", "")).replace("(المغرب)", "").strip()
            lg = str(opp.get("league", "")).upper()[:20]
            draw.text((95, cur_y + 38), ko, fill=accent_gold, font=f_mkt)
            draw.text((95, cur_y + 98), lg, fill=(148, 163, 184), font=f_small)

            # العمود 2: الفريقان
            h_name = str(opp.get("home", ""))[:22]
            a_name = str(opp.get("away", ""))[:22]
            draw.text((480, cur_y + 34), h_name, fill=(255, 255, 255), font=f_team)
            draw.text((480, cur_y + 96), f"vs  {a_name}", fill=(203, 213, 225), font=f_mkt)

            # العمود 3: السوق المستهدف + اسم Côté Sport
            lb_mkt = str(top_m.get("linebet_name", ""))[:32]
            cs_mkt = str(top_m.get("cotesport_name", ""))[:32]
            mkt_color = accent_gold if is_sniper else accent_blue
            draw.text((1040, cur_y + 34), lb_mkt, fill=mkt_color, font=f_mkt)
            draw.text((1040, cur_y + 98), f"MDJS: {cs_mkt}", fill=(148, 163, 184), font=f_small)

            # العمود 4: شريط الاحتمال البايزي
            prob = float(top_m.get("posterior_prob", 0))
            p_col = accent_gold if is_sniper else accent_green
            draw.text((1680, cur_y + 32), f"{prob}%", fill=p_col, font=f_num)
            self._draw_progress_pill(draw, 1680, cur_y + 95, 230, 26, prob, p_col)

            # العمود 5: الأودز والتمويه بالدرهم
            odds_v = top_m.get("min_odds", 1.50)
            mad_v = opp.get("stake_mad", 25)
            draw.text((1960, cur_y + 32), f">={odds_v}", fill=(255, 255, 255), font=f_num)
            draw.rounded_rectangle([1955, cur_y + 88, 2110, cur_y + 138], radius=12, fill=(30, 58, 138))
            draw.text((1972, cur_y + 98), f"{mad_v} MAD", fill=accent_blue, font=f_small)

            cur_y += row_h

        # الشريط السفلي (Footer)
        foot_y = H - 105
        draw.text((85, foot_y), "SINGLE CONSOLIDATED PORTFOLIO  •  DIXON-COLES & MULTI-AGENT COUNCIL VERIFIED  •  EXECUTE ONLY AT >= MIN ODDS", fill=(148, 163, 184), font=f_small)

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
        """بطاقة البث المباشر الفردية عالية الدقة (Live In-Play Radar Card)"""
        W, H = 2000, 1180
        img = Image.new("RGB", (W, H), color=(10, 14, 26))
        draw = ImageDraw.Draw(img)

        accent_red = (239, 68, 68)
        accent_gold = (250, 204, 21)
        accent_green = (34, 197, 94)
        card_bg = (18, 24, 41)
        panel_bg = (26, 34, 56)

        draw.rounded_rectangle([36, 36, W - 36, H - 36], radius=44, fill=card_bg, outline=accent_red, width=6)
        draw.rounded_rectangle([64, 64, W - 64, 205], radius=28, fill=panel_bg)

        f_badge = self._get_font(36)
        f_title = self._get_font(42)
        f_teams = self._get_font(54)
        f_mkt = self._get_font(44)
        f_stat = self._get_font(38)
        f_footer = self._get_font(30)

        draw.rounded_rectangle([90, 90, 560, 180], radius=20, fill=accent_red)
        draw.text((120, 113), "LIVE IN-PLAY RADAR", fill=(255, 255, 255), font=f_badge)

        clean_league = str(match_data.get("league", "LIVE")).replace("(المغرب)", "").strip().upper()[:28]
        clean_time = str(match_data.get("kickoff", "")).replace("(المغرب)", "").strip()
        draw.text((600, 110), clean_league, fill=(226, 232, 240), font=f_title)
        draw.text((W - 420, 110), clean_time, fill=accent_gold, font=f_title)

        home_txt = str(match_data.get("home", "HOME")).upper()[:18]
        away_txt = str(match_data.get("away", "AWAY")).upper()[:18]
        draw.text((100, 295), home_txt, fill=(255, 255, 255), font=f_teams)
        draw.rounded_rectangle([W // 2 - 80, 280, W // 2 + 80, 380], radius=24, fill=accent_gold)
        draw.text((W // 2 - 42, 300), "VS", fill=(10, 14, 26), font=f_title)
        draw.text((W - 760, 295), away_txt, fill=(255, 255, 255), font=f_teams)

        mkt = match_data["top_market"]
        draw.rounded_rectangle([64, 445, W - 64, 900], radius=32, fill=panel_bg, outline=(51, 65, 85), width=3)

        draw.text((110, 490), "LIVE TARGET:", fill=(148, 163, 184), font=f_badge)
        draw.text((460, 485), str(mkt.get("linebet_name", ""))[:38], fill=(56, 189, 248), font=f_mkt)

        prob_val = float(mkt.get("posterior_prob", 0))
        draw.text((110, 600), f"QUANT PROBABILITY:  {prob_val}%", fill=accent_green, font=f_stat)
        self._draw_progress_pill(draw, 760, 608, W - 880, 34, prob_val, accent_green)

        alpha_val = mkt.get("alpha_score", 0)
        min_odds = mkt.get("min_odds", 1.50)
        draw.text((110, 710), f"ALPHA EDGE:  +{alpha_val} EV", fill=accent_gold, font=f_stat)
        draw.text((1020, 710), f"MIN ENTRY ODDS:  >= {min_odds}", fill=(255, 255, 255), font=f_stat)

        draw.text((110, 815), "EXECUTION:  LINEBET / 1XBET LIVE DESK", fill=(203, 213, 225), font=f_stat)
        draw.text((100, 990), "LIVE MOMENTUM VERIFIED  •  EXECUTE ONLY AT >= 1.50 ODDS", fill=(148, 163, 184), font=f_footer)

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

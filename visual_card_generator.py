import io
import requests
from PIL import Image, ImageDraw, ImageFont

class QuantVisualCardGenerator:
    def __init__(self, tg_token, tg_chat_id):
        self.tg_token = tg_token
        self.tg_chat_id = tg_chat_id

    def _get_font(self, size):
        try:
            return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)
        except Exception:
            return ImageFont.load_default()

    def create_and_send_card(self, match_data, summary_text):
        # رسم بدقة مضاعفة 2X للحصول على حواف فائقة النعومة (Super-Sampling HD)
        W, H = 2000, 1240
        img = Image.new("RGB", (W, H), color=(10, 14, 26))
        draw = ImageDraw.Draw(img)

        league_raw = str(match_data.get("league", "ELITE QUANT"))
        is_live = "LIVE" in league_raw.upper()

        # لوحة ألوان عصرية مستوحاة من واجهات Google & DeepMind
        accent_primary = (239, 68, 68) if is_live else (66, 133, 244)     # أحمر للبث الحي / أزرق جوجل لما قبل المباراة
        accent_gold = (251, 188, 5)                                       # ذهبي للمؤشرات
        accent_green = (52, 168, 83)                                      # أخضر للقيمة الموجبة
        card_bg = (18, 24, 41)
        panel_bg = (26, 34, 56)

        # خلفية البطاقة الرئيسية مع إطار مضيء
        draw.rounded_rectangle([36, 36, W - 36, H - 36], radius=44, fill=card_bg, outline=accent_primary, width=6)

        # الشريط العلوي (Header)
        draw.rounded_rectangle([64, 64, W - 64, 210], radius=28, fill=panel_bg)
        f_badge = self._get_font(36)
        f_title = self._get_font(42)
        f_teams = self._get_font(56)
        f_mkt = self._get_font(44)
        f_stat = self._get_font(38)
        f_footer = self._get_font(32)

        # شارة الحالة (LIVE أو QUANT AI)
        badge_txt = "LIVE IN-PLAY RADAR" if is_live else "GOOGLE-GRADE QUANT AI"
        draw.rounded_rectangle([90, 92, 560, 182], radius=20, fill=accent_primary)
        draw.text((120, 115), badge_txt, fill=(255, 255, 255), font=f_badge)

        # اسم الدوري والتوقيت
        clean_league = league_raw.replace("(المغرب)", "").strip().upper()[:28]
        clean_time = str(match_data.get("kickoff", "")).replace("(المغرب)", "MOR").strip()
        draw.text((600, 112), clean_league, fill=(226, 232, 240), font=f_title)
        draw.text((W - 440, 112), clean_time, fill=accent_gold, font=f_title)

        # منطقة المواجهة (Team A vs Team B)
        home_txt = str(match_data.get("home", "HOME")).upper()[:18]
        away_txt = str(match_data.get("away", "AWAY")).upper()[:18]
        draw.text((100, 310), home_txt, fill=(255, 255, 255), font=f_teams)

        draw.rounded_rectangle([W // 2 - 80, 295, W // 2 + 80, 395], radius=24, fill=accent_gold)
        draw.text((W // 2 - 42, 315), "VS", fill=(10, 14, 26), font=f_title)

        draw.text((W - 760, 310), away_txt, fill=(255, 255, 255), font=f_teams)

        # لوحة بيانات السوق والقيمة الكمية (Metrics Dashboard)
        mkt = match_data["top_market"]
        draw.rounded_rectangle([64, 470, W - 64, 940], radius=32, fill=panel_bg, outline=(51, 65, 85), width=3)

        draw.text((110, 515), "TARGET OPPORTUNITY:", fill=(148, 163, 184), font=f_badge)
        draw.text((620, 510), str(mkt.get("linebet_name", ""))[:36], fill=(56, 189, 248), font=f_mkt)

        # شريط التقدم البصري للاحتمال البايزي (Bayesian Probability Bar)
        prob_val = float(mkt.get("posterior_prob", 0))
        draw.text((110, 625), f"QUANT PROBABILITY:  {prob_val}%", fill=accent_green, font=f_stat)
        bar_x1, bar_y1, bar_x2, bar_y2 = 760, 632, W - 120, 668
        draw.rounded_rectangle([bar_x1, bar_y1, bar_x2, bar_y2], radius=18, fill=(15, 23, 42))
        fill_w = int((bar_x2 - bar_x1) * min(100.0, max(0.0, prob_val)) / 100.0)
        if fill_w > 20:
            draw.rounded_rectangle([bar_x1, bar_y1, bar_x1 + fill_w, bar_y2], radius=18, fill=accent_green)

        # مؤشر Alpha والسعر المطلوب
        alpha_val = mkt.get("alpha_score", 0)
        min_odds = mkt.get("min_odds", 1.50)
        draw.text((110, 735), f"ALPHA EDGE SCORE:  +{alpha_val} EV", fill=accent_gold, font=f_stat)
        draw.text((1020, 735), f"MIN ENTRY ODDS:  >= {min_odds}", fill=(255, 255, 255), font=f_stat)

        # المنصة المقترحة للتنفيذ
        lb_name = str(mkt.get("linebet_name", ""))
        platform_rec = "LINEBET (Priority Live & Asian Lines)" if any(k in lb_name for k in ["Live", "Over", "Under", "Corners", "Cards"]) else "COTE SPORT / LINEBET"
        draw.text((110, 845), f"EXECUTION DESK:  {platform_rec}", fill=(203, 213, 225), font=f_stat)

        # الشريط السفلي (Footer)
        draw.text((100, 1020), "AI VERIFIED SIGNAL  |  SINGLE ENTRY ONLY  |  VERIFY LIVE ODDS BEFORE EXECUTION", fill=(148, 163, 184), font=f_footer)
        draw.text((100, 1085), "POWERED BY ADAPTIVE QUANT ENGINE 2027", fill=accent_primary, font=f_footer)

        # تصغير ناعم إلى 1000x620 لوضوح فائق
        final_img = img.resize((1000, 620), Image.Resampling.LANCZOS)

        bio = io.BytesIO()
        bio.name = "quant_hd_card.png"
        final_img.save(bio, "PNG", optimize=True)
        bio.seek(0)

        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + self.tg_token + "/sendPhoto"
        files = {"photo": bio}
        data = {"chat_id": self.tg_chat_id, "caption": summary_text[:1000]}
        r = requests.post(url, files=files, data=data, timeout=20)
        print("HD Card Status:", r.status_code)

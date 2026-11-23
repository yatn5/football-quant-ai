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
        width, height = 1000, 620
        img = Image.new("RGB", (width, height), color=(11, 17, 32))
        draw = ImageDraw.Draw(img)

        # خلفية تدرجية وإطارات ذهبية حديثة
        draw.rectangle([20, 20, width - 20, height - 20], outline=(212, 175, 55), width=4)
        draw.rectangle([24, 24, width - 24, 105], fill=(23, 37, 64))
        draw.line([(45, 255), (width - 45, 255)], fill=(51, 65, 85), width=2)
        draw.line([(45, 455), (width - 45, 455)], fill=(51, 65, 85), width=2)

        f_title = self._get_font(24)
        f_sub = self._get_font(20)
        f_teams = self._get_font(30)
        f_body = self._get_font(22)
        f_small = self._get_font(18)

        # الشريط العلوي
        league_txt = str(match_data.get("league", "ELITE QUANT")).upper()[:32]
        kickoff_txt = str(match_data.get("kickoff", "LIVE"))
        draw.text((45, 50), f"QUANT AI SIGNAL | {league_txt}", fill=(250, 204, 21), font=f_title)
        draw.text((width - 260, 52), f"TIME: {kickoff_txt}", fill=(226, 232, 240), font=f_sub)

        # أسماء الفريقين وشارة المواجهة
        home_txt = str(match_data.get("home", "HOME")).upper()[:20]
        away_txt = str(match_data.get("away", "AWAY")).upper()[:20]
        draw.text((55, 160), home_txt, fill=(255, 255, 255), font=f_teams)
        draw.rounded_rectangle([width // 2 - 42, 152, width // 2 + 42, 202], radius=10, fill=(212, 175, 55))
        draw.text((width // 2 - 22, 162), "VS", fill=(11, 17, 32), font=f_title)
        draw.text((width - 370, 160), away_txt, fill=(255, 255, 255), font=f_teams)

        # بطاقة المؤشرات الكمية
        mkt = match_data["top_market"]
        draw.text((50, 280), f"TARGET MARKET :  {mkt['linebet_name']}", fill=(56, 189, 248), font=f_body)
        draw.text((50, 330), f"BAYESIAN PROB :  {mkt['posterior_prob']}%   |   ALPHA: {mkt['alpha_score']}", fill=(74, 222, 128), font=f_body)
        draw.text((50, 380), f"MIN FAIR ODDS :  >= {mkt['min_odds']}   |   COTE SPORT: {mkt['cotesport_name']}", fill=(248, 250, 252), font=f_body)

        # التوصية التنفيذية بالأسفل
        lb_name = mkt.get("linebet_name", "")
        platform_rec = "LINEBET (Best Odds & Asian Lines)" if any(k in lb_name for k in ["Over", "Under", "Corners", "Cards"]) else "COTE SPORT / LINEBET"
        draw.text((50, 485), f"EXECUTION DESK: {platform_rec}", fill=(250, 204, 21), font=f_sub)
        draw.text((50, 530), "RULE: Single Bet Only | Enter Only If Live Odds >= Min Fair Odds", fill=(148, 163, 184), font=f_small)

        bio = io.BytesIO()
        bio.name = "quant_signal.png"
        img.save(bio, "PNG")
        bio.seek(0)

        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + self.tg_token + "/sendPhoto"
        files = {"photo": bio}
        data = {"chat_id": self.tg_chat_id, "caption": summary_text[:1000]}
        r = requests.post(url, files=files, data=data, timeout=20)
        print("Telegram Photo Status:", r.status_code)

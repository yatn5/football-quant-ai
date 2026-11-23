import io
import requests
from PIL import Image, ImageDraw, ImageFont

class QuantVisualCardGenerator:
    def __init__(self, tg_token, tg_chat_id):
        self.tg_token = tg_token
        self.tg_chat_id = tg_chat_id

    def create_and_send_card(self, match_data, summary_text):
        """
        يرسم بطاقة تحليل احترافية (PNG) ويرسلها كصورة إلى Telegram مع الخلاصة
        """
        width, height = 900, 560
        img = Image.new("RGB", (width, height), color=(15, 23, 42)) # خلفية كحلية داكنة احترافية
        draw = ImageDraw.Draw(img)

        # إطار ذهبي خارجي وخطوط تقسيم
        draw.rectangle([15, 15, width - 15, height - 15], outline=(234, 179, 8), width=3)
        draw.rectangle([15, 15, width - 15, 85], fill=(30, 41, 59))
        draw.line([(40, 220), (width - 40, 220)], fill=(71, 85, 105), width=2)
        draw.line([(40, 410), (width - 40, 410)], fill=(71, 85, 105), width=2)

        font_lg = ImageFont.load_default()

        # العنوان العلوي
        draw.text((40, 40), f"QUANT AI ELITE SIGNAL  |  {match_data['league'].upper()}", fill=(250, 204, 21))
        draw.text((width - 240, 40), f"KICKOFF: {match_data['kickoff']}", fill=(203, 213, 225))

        # أسماء الفريقين
        draw.text((60, 135), match_data["home"].upper(), fill=(255, 255, 255))
        draw.text((width // 2 - 20, 135), "VS", fill=(234, 179, 8))
        draw.text((width - 320, 135), match_data["away"].upper(), fill=(255, 255, 255))

        # تفاصيل السوق والقيمة الكمية
        mkt = match_data["top_market"]
        draw.text((50, 250), f"TARGET MARKET :  {mkt['linebet_name']}", fill=(56, 189, 248))
        draw.text((50, 290), f"BAYESIAN PROB :  {mkt['posterior_prob']}%    |    ALPHA SCORE: {mkt['alpha_score']}", fill=(74, 222, 128))
        draw.text((50, 330), f"MIN FAIR ODDS :  >= {mkt['min_odds']}    |    COTE SPORT: {mkt['cotesport_name']}", fill=(248, 250, 252))

        # التوصية التنفيذية بالمنصة الأنسب
        platform_rec = "LINEBET (Higher Odds & Asian Lines)" if "Over" in mkt["linebet_name"] or "Corners" in mkt["linebet_name"] or "Cards" in mkt["linebet_name"] else "COTE SPORT / LINEBET"
        draw.text((50, 445), f"EXECUTION DESK:  {platform_rec}", fill=(250, 204, 21))
        draw.text((50, 485), "STRATEGY: Single Bet Only | Verify Min Odds Before Entry", fill=(148, 163, 184))

        # حفظ الصورة في الذاكرة وإرسالها لتيليغرام
        bio = io.BytesIO()
        bio.name = "quant_signal.png"
        img.save(bio, "PNG")
        bio.seek(0)

        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + self.tg_token + "/sendPhoto"
        files = {"photo": bio}
        data = {"chat_id": self.tg_chat_id, "caption": summary_text[:1000]}
        requests.post(url, files=files, data=data)

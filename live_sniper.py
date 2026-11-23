import os
import re
import requests
import numpy as np
from scipy.stats import poisson
from google import genai

def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e]', '', val)

GEMINI_KEY = clean_secret("GEMINI_KEY")
TG_TOKEN = clean_secret("TG_TOKEN")
TG_CHAT_ID = clean_secret("TG_CHAT_ID")

class AdaptiveLiveQuantEngine:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_KEY)
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        self.leagues = [
            "eng.1", "esp.1", "ita.1", "ger.1", "fra.1",
            "ned.1", "por.1", "bel.1", "tur.1", "eng.2",
            "esp.2", "ita.2", "ger.2", "fra.2", "uefa.champions",
            "uefa.europa", "mex.1", "bra.1", "arg.1", "usa.1"
        ]

    def send_telegram_msg(self, text):
        base = "".join(["https://", "api.", "telegram.", "org/", "bot"])
        url = base + TG_TOKEN + "/sendMessage"
        max_len = 3800
        for i in range(0, len(text), max_len):
            requests.post(url, json={"chat_id": TG_CHAT_ID, "text": text[i:i + max_len]})

    def _extract_stat(self, stats_list, stat_name):
        for s in stats_list:
            if s.get("name") == stat_name:
                try:
                    return float(s.get("displayValue", 0))
                except Exception:
                    return 0.0
        return 0.0

    def compute_dynamic_live_probabilities(self, minute, h_score, a_score, stats):
        """
        نموذج بواسون الحي الديناميكي:
        يدمج الوقت المتبقي + جودة التسديدات الحية + حالة النتيجة (Game State)
        لتوليد توزيع احتمالات كامل لما تبقى من المباراة دون أي قوالب جامدة.
        """
        mins_left = max(1.0, 94.0 - minute)
        time_fraction = mins_left / 90.0

        total_goals = h_score + a_score
        total_shots = stats["h_shots"] + stats["a_shots"]
        sot = stats["h_sot"] + stats["a_sot"]
        corners = stats["h_corners"] + stats["a_corners"]
        fouls = stats["h_fouls"] + stats["a_fouls"]
        yellows = stats["h_yellow"] + stats["a_yellow"]

        # 1. حساب معدل الأهداف المتوقع الحي (Live xG Rate) من مجريات الملعب
        live_xg_so_far = (sot * 0.28) + ((total_shots - sot) * 0.06) + (corners * 0.03)
        live_xg_per_min = live_xg_so_far / max(1.0, float(minute))

        # 2. معامل الحالة النفسية والتكتيكية (Game State Multiplier)
        goal_diff = abs(h_score - a_score)
        if minute >= 65 and goal_diff == 1:
            state_boost = 1.25  # فريق متأخر بهدف يهاجم بكل خطوطه ويترك مساحات
        elif minute >= 70 and goal_diff == 0 and live_xg_per_min >= 0.025:
            state_boost = 1.18  # تعادل مع إيقاع هجومي مرتفع
        elif minute >= 65 and goal_diff == 0 and live_xg_per_min < 0.012:
            state_boost = 0.72  # تعادل سلبي حذر يميل للإغلاق
        else:
            state_boost = 1.0

        # الأهداف المتوقعة لما تبقى من دقائق المباراة
        rem_xg = max(0.05, (live_xg_per_min * 90.0) * time_fraction * state_boost)

        # حساب احتمالات السيناريوهات المتبقية بدقة (0 أهداف إضافية، 1 فقط، 2 أو أكثر)
        prob_0_more = round(poisson.pmf(0, rem_xg) * 100, 1)
        prob_1_more = round(poisson.pmf(1, rem_xg) * 100, 1)
        prob_2_plus_more = round((1.0 - poisson.cdf(1, rem_xg)) * 100, 1)

        # توقع الركنيات والبطاقات المتبقية
        rem_corners = round((corners / max(1.0, float(minute))) * mins_left * (1.15 if goal_diff == 1 else 1.0), 1)
        rem_cards = round((fouls / max(1.0, float(minute))) * mins_left * 0.16 * (1.25 if minute >= 60 else 1.0), 1)

        return {
            "rem_xg": round(rem_xg, 2),
            "prob_0_more": prob_0_more,
            "prob_1_more": prob_1_more,
            "prob_2_plus_more": prob_2_plus_more,
            "exp_final_corners": round(corners + rem_corners, 1),
            "exp_final_cards": round(yellows + rem_cards, 1)
        }

    def get_ai_tactical_verdict(self, match_info, quant):
        prompt = f"""
        أنت محلل كمي محترف للمباريات الحية (Live In-Play Quant).
        لديك هذه المعطيات الحية الدقيقة من داخل الملعب:
        - المباراة: {match_info['home']} ({match_info['h_score']}) ضد ({match_info['a_score']}) {match_info['away']} ({match_info['league']})
        - الدقيقة الحالية: {match_info['minute']}'
        - إحصائيات الملعب حتى الآن: تسديدات ({match_info['shots']})، على المرمى ({match_info['sot']})، ركنيات ({match_info['corners']})، أخطاء ({match_info['fouls']})، بطاقات صفراء ({match_info['yellows']}).
        - مخرجات نموذج بواسون الديناميكي لما تبقى من المباراة:
          * الأهداف المتوقعة المتبقية (Remaining xG): {quant['rem_xg']}
          * احتمال عدم تسجيل أي هدف إضافي: {quant['prob_0_more']}%
          * احتمال تسجيل هدف واحد فقط إضافي: {quant['prob_1_more']}%
          * احتمال انفجار المباراة (هدفين إضافيين أو أكثر): {quant['prob_2_plus_more']}%
          * إجمالي الركنيات المتوقع بنهاية المباراة: {quant['exp_final_corners']}
          * إجمالي البطاقات المتوقع بنهاية المباراة: {quant['exp_final_cards']}

        المطلوب منك في 4 أسطر واضحة ومحددة باللغة العربية:
        1. اشرح السيناريو الأرجح لما تبقى من المباراة بناءً على التفاعل بين النتيجة الحالية وإيقاع الملعب (هل ستنغلق المباراة، أم ستشهد هدفاً يتيماً، أم ستنفجر بالأهداف/الركنيات/البطاقات؟).
        2. حدد **أقوى سوق واحد أو سوقين فقط** للدخول الحي الآن (سواء أهداف Over/Under، شوط أول، ركنيات، أو بطاقات) بشرط أن يكون الاحتمال قوياً والسعر المتوقع في السوق مجزياً (>= 1.50).
        """
        try:
            res = self.client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            return res.text.strip()
        except Exception:
            return (
                f"التوزيع الكمي لما تبقى: بقاء النتيجة ({quant['prob_0_more']}%) | "
                f"هدف إضافي واحد ({quant['prob_1_more']}%) | هدفان فأكثر ({quant['prob_2_plus_more']}%)."
            )

    def run_live_scan(self):
        analyzed_matches = []
        for lg in self.leagues:
            try:
                url = f"https://espn.com{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=8)
                if r.status_code != 200:
                    continue
                data = r.json()
                league_name = next(iter(data.get("leagues") or []), {}).get("name", lg.upper())

                for ev in data.get("events") or []:
                    status = ev.get("status", {})
                    if status.get("type", {}).get("state") != "in":
                        continue

                    clock = status.get("displayClock", "0'")
                    minute_digits = re.sub(r'\D', '', clock.split("+"))
                    minute = int(minute_digits) if minute_digits else 0
                    if minute < 15 or minute > 83:
                        continue

                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    home = next((c for c in competitors if c.get("homeAway") == "home"), {})
                    away = next((c for c in competitors if c.get("homeAway") == "away"), {})
                    if not home or not away:
                        continue

                    h_name = home.get("team", {}).get("displayName", "")
                    a_name = away.get("team", {}).get("displayName", "")
                    h_score = int(home.get("score", 0))
                    a_score = int(away.get("score", 0))

                    h_stats = home.get("statistics") or []
                    a_stats = away.get("statistics") or []
                    stats = {
                        "h_shots": self._extract_stat(h_stats, "totalShots"),
                        "a_shots": self._extract_stat(a_stats, "totalShots"),
                        "h_sot": self._extract_stat(h_stats, "shotsOnTarget"),
                        "a_sot": self._extract_stat(a_stats, "shotsOnTarget"),
                        "h_corners": self._extract_stat(h_stats, "wonCorners"),
                        "a_corners": self._extract_stat(a_stats, "wonCorners"),
                        "h_fouls": self._extract_stat(h_stats, "foulsCommitted"),
                        "a_fouls": self._extract_stat(a_stats, "foulsCommitted"),
                        "h_yellow": self._extract_stat(h_stats, "yellowCards"),
                        "a_yellow": self._extract_stat(a_stats, "yellowCards"),
                    }

                    quant = self.compute_dynamic_live_probabilities(minute, h_score, a_score, stats)
                    match_info = {
                        "league": league_name,
                        "home": h_name,
                        "away": a_name,
                        "h_score": h_score,
                        "a_score": a_score,
                        "minute": minute,
                        "shots": int(stats["h_shots"] + stats["a_shots"]),
                        "sot": int(stats["h_sot"] + stats["a_sot"]),
                        "corners": int(stats["h_corners"] + stats["a_corners"]),
                        "fouls": int(stats["h_fouls"] + stats["a_fouls"]),
                        "yellows": int(stats["h_yellow"] + stats["a_yellow"])
                    }
                    ai_analysis = self.get_ai_tactical_verdict(match_info, quant)
                    analyzed_matches.append({"info": match_info, "quant": quant, "ai": ai_analysis})
            except Exception:
                continue

        if not analyzed_matches:
            self.send_telegram_msg("📡 الرادار الحي الديناميكي: لا توجد مباريات جارية حالياً في نافذة التحليل (الدقيقة 15 إلى 83).")
            return

        msg = f"⚡ التحليل الكمي الحي الشامل (Live In-Play)\n"
        msg += f"📊 المباريات الجارية المحللة: {len(analyzed_matches)}\n"
        msg += "━━━━━━━━━━━━━━━━━━━━\n\n"


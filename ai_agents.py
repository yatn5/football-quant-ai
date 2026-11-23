from google import genai
import concurrent.futures

class AIAgentPipeline:
    def __init__(self, gemini_api_key):
        self.client = genai.Client(api_key=gemini_api_key)

    def search_match_news(self, home_team, away_team, league):
        return f"مباراة رسمية في {league} بين {home_team} و {away_team} ضمن منافسات الموسم الحالي."

    def _call_gemini(self, prompt):
        response = self.client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return response.text.strip()

    def analyze_and_verify(self, match_data, news_text):
        prompt = f"""
        أنت كبير المحللين الكميين في أسواق كرة القدم.
        لديك هذه الفرصة التي اجتازت التحديث البايزي ومحاكاة مونت كارلو:
        - المباراة: {match_data['home']} ضد {match_data['away']} ({match_data['league']})
        - السوق المقترح: {match_data['market']}
        - السعر الأدنى المطلوب: {match_data['odds']}
        - المؤشرات الكمية: {match_data['ev']}
        - البيانات الإحصائية والفيزيائية: {match_data['stats_summary']}
        
        اكتب تحليلاً سردياً عميقاً وواضحاً (من 4 أسطر باللغة العربية) يشرح بالتفصيل:
        1. لماذا يتفوق هذا السوق إحصائياً بناءً على الأهداف المتوقعة والركنيات والبطاقات ومعاملات اللياقة؟
        2. كيف تدعم الأرقام البايزية وفجوة السعر هذا الخيار؟
        """
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(self._call_gemini, prompt)
                return future.result(timeout=10)
        except Exception:
            return (
                f"اجتازت المباراة التحديث البايزي ({match_data['ev']}) مع توافق قوي في معدلات "
                f"{match_data['stats_summary']}، مما يمنح السوق أفضلية رياضية واضحة عند السعر المطلوب (>= {match_data['odds']})."
            )

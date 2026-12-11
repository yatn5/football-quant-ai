import os
import re
import json
from google import genai


def clean_secret(key_name):
    val = os.environ.get(key_name) or ""
    return re.sub(r"[\s\u200b-\u200f\u202a-\u202e]", "", val)


GEMINI_KEY = clean_secret("GEMINI_KEY")


class MultiAgentQuantCouncil:
    def __init__(self):
        self.client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

    def evaluate_match_council(
        self, match_data, markets_list, bookie_note="", physics_note="", weather_note=""
    ):
        """
        مجلس العملاء الثلاثة بنظام Fail-Closed:
        عند غياب المفتاح أو فشل الاتصال تكون الحالة UNVERIFIED (approved=False) ولا تُعتمد الصفقة تلقائياً.
        """
        if not markets_list:
            return {
                "approved": False,
                "status": "UNVERIFIED",
                "veto_reason": "لا توجد أسواق مرشحة صالحة للتقييم.",
                "council_verdict": "UNVERIFIED: بيانات السوق غير مكتملة.",
                "cotesport_alert": "",
            }

        if not self.client:
            return {
                "approved": False,
                "status": "UNVERIFIED",
                "veto_reason": "مفتاح Gemini غير متوفر (Fail-Closed).",
                "council_verdict": "UNVERIFIED: تعذّر التحقق عبر مجلس العملاء.",
                "cotesport_alert": "",
            }

        top_m = markets_list[0]
        prompt = f"""
        أنت رئيس مجلس التداول الكمي الرياضي (Multi-Agent Quant Council).
        قم بمحاكاة نقاش صارم بين 3 عملاء مستقلين حول هذه المباراة قبل اعتمادها:
        - المباراة: {match_data.get("home")} ضد {match_data.get("away")} ({match_data.get("league")})
        - السوق الأقوى المرشح: {top_m.get("market_ar")} | الاحتمال البايزي: {top_m.get("posterior_prob")}% | الأودز المطلوب: >= {top_m.get("min_odds")}
        - بيانات الفيزياء والإجهاد: {physics_note}
        - بيانات الطقس والميدان: {weather_note or "طقس قياسي مستقر"}
        - تدفق السيولة وفجوة الأسعار: {bookie_note or "تسعير متوازن"}

        أجب بصيغة JSON فقط بهذا الشكل الدقيق دون أي نص إضافي:
        {{
          "approved": true,
          "veto_reason": "",
          "council_verdict": "ملخص مكثف في سطرين يجمع رأي العملاء الثلاثة ولماذا تمت الموافقة أو الرفض",
          "cotesport_alert": "ملاحظة قصيرة لـ Côté Sport إذا وجدت فجوة سعرية أو فارغة"
        }}
        """
        try:
            res = self.client.models.generate_content(
                model="gemini-2.5-flash", contents=prompt
            )
            raw = res.text.strip()
            raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
            parsed = json.loads(raw)
            approved = bool(parsed.get("approved", False))
            return {
                "approved": approved,
                "status": "APPROVED" if approved else "VETOED",
                "veto_reason": str(parsed.get("veto_reason", "")),
                "council_verdict": str(parsed.get("council_verdict", "")),
                "cotesport_alert": str(parsed.get("cotesport_alert", "")),
            }
        except Exception as err:
            return {
                "approved": False,
                "status": "UNVERIFIED",
                "veto_reason": f"فشل التحقق الآلي: {str(err)[:60]}",
                "council_verdict": "UNVERIFIED: توقف الاعتماد بسبب تعذر الاتصال بمجلس الذكاء الاصطناعي.",
                "cotesport_alert": "",
            }

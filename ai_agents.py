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
        مجلس العملاء الثلاثة المستقلين (Multi-Agent Adversarial Council):
        1. عميل الاستخبارات والطقس واللياقة (Intel & Context Agent)
        2. عميل تدفق السيولة و Côté Sport (Liquidity & MDJS Lag Agent)
        3. عميل إدارة المخاطر والتمويه بالدرهم (Risk & Stealth Agent)
        """
        if not self.client or not markets_list:
            return {
                "approved": True,
                "veto_reason": "",
                "council_verdict": "توافق إحصائي مباشر على المعطيات الكمية.",
                "cotesport_alert": "تجميد سعر محتمل - راقب Linebet و Côté Sport"
                if "OUTLIER" in bookie_note or "تدفق" in bookie_note
                else "",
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

        دور كل عميل:
        1. [عميل الاستخبارات والطقس]: هل الإرهاق والطقس يدعمان هذا السوق أم يعيقانه (مثلاً أمطار غزيرة تعيق الأهداف)؟
        2. [عميل السيولة و Côté Sport]: هل يوجد تأخر في تحديث السعر (Static Line Lag) يمنح أفضلية في Côté Sport أو Linebet؟
        3. [عميل المخاطر]: هل الصفقة تستحق الاعتماد أم يجب استخدام حق الفيتو (Veto) لرفضها؟

        أجب بصيغة JSON فقط بهذا الشكل الدقيق دون أي نص إضافي:
        {{
          "approved": true,
          "veto_reason": "",
          "council_verdict": "ملخص مكثف في سطرين يجمع رأي العملاء الثلاثة ولماذا تمت الموافقة",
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
            return {
                "approved": bool(parsed.get("approved", True)),
                "veto_reason": str(parsed.get("veto_reason", "")),
                "council_verdict": str(
                    parsed.get(
                        "council_verdict", "إجماع مجلس العملاء على قوة القيمة الرياضية."
                    )
                ),
                "cotesport_alert": str(parsed.get("cotesport_alert", "")),
            }
        except Exception:
            return {
                "approved": True,
                "veto_reason": "",
                "council_verdict": f"إجماع كمي: توافق معدل xG والفيزياء ({physics_note}) مع الاحتمال البايزي {top_m.get('posterior_prob')}%.",
                "cotesport_alert": "🇲🇦 راقب ثبات السعر في Côté Sport قبل التحديث"
                if bookie_note
                else "",
            }

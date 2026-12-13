from http.server import BaseHTTPRequestHandler
import json
import os
import re
import urllib.request

ADVISOR_TG_TOKEN = os.environ.get("ADVISOR_TG_TOKEN", "").strip()
TG_BASE = "".join(["https://", "api.", "telegram.org", "/bot"])

def fetch_live_espn(signal_text):
    try:
        espn_url = "".join(["https://", "site.api.", "espn.com", "/apis/site/v2/sports/soccer/all/scoreboard"])
        req = urllib.request.Request(espn_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=7) as r:
            data = json.loads(r.read().decode("utf-8"))
        words = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", signal_text)]
        for ev in data.get("events", []):
            name = ev.get("name", "")
            if any(w in name.lower() for w in words):
                comp = ev.get("competitions", [{}])[0]
                status = comp.get("status", {}).get("type", {}).get("detail", "جارية")
                scores = [f"{c.get('team',{}).get('displayName')} ({c.get('score')})" for c in comp.get("competitors", [])]
                return f"مباشر الآن: {' vs '.join(scores)} | التوقيت: {status}"
        return "ما قبل البث (أو غير مدرجة في البث اللحظي حالياً)"
    except Exception:
        return "ما قبل البث / تعذر الاتصال اللحظي"

def apply_constitution(text):
    low = text.lower()
    live_info = fetch_live_espn(text)
    
    min_match = re.search(r"د(\d+)", text) or re.search(r"(\d+)'", text)
    minute = int(min_match.group(1)) if min_match else 0

    # 1. السرب المركب
    if "سرب" in text or "swarm" in low or "2-2+" in text or ("تعادل" in text and "بطاق" in text):
        if "الضيف" in text and "ركني" in text:
            return (
                f"🏟️ الحالة: {live_info}\n"
                f"⚖️ الحكم الدستوري: سرب مركب (فوز الضيف + ركنيات) — فك الدمج إجباري (دقة 85%).\n"
                f"🎯 الاختيار الأفضل: Away Team Over 1.5 Goals (أو Asian Total Over 2.0)\n"
                f"🛑 تحذير: ممنوع ربط نتيجة الفوز بعدد الركنيات."
            )
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: سرب مركب (دقة التحويل 83%).\n"
            f"🎯 الاختيار الأفضل: Both Teams To Score - Yes (GG) أو Asian Total Over 2.0\n"
            f"🛑 تحذير: احذف شرط (2-2+) أو التعادل فوراً."
        )

    # 2. تقنية الفيديو VAR
    if "var" in low or "فيديو" in text:
        second_tier = any(k in low for k in ["championship", "2. bundesliga", "serie b", "ligue 2", "laliga 2"])
        if second_tier:
            return (
                f"🏟️ الحالة: {live_info}\n"
                f"⚖️ الحكم الدستوري: إشارة VAR في دوري درجة ثانية/تشامبيونشيب (حظر سوق VAR).\n"
                f"🎯 الاختيار الأفضل: Both Teams To Score - Yes (GG) (نسبة نجاح 100%)\n"
                f"🛑 تحذير: لا تلعب VAR هنا لتجنب إلغاء الرهان أو غياب التقنية."
            )
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: إشارة VAR في بطولة كبرى معتمدة.\n"
            f"🎯 الاختيار الأفضل: VAR Review - Yes (بشرط أودز أكبر من 1.75)\n"
            f"🛑 تحذير: يُعتمد فقط في دوري الأبطال، الدوري الأوروبي، دوري المؤتمر، والدوريات الخمس الكبرى."
        )

    # 3. البطاقات الحية
    if "بطاق" in text or "cards" in low or "cartons" in low:
        if minute >= 58 or minute == 0:
            return (
                f"🏟️ الحالة: {live_info}\n"
                f"⚖️ الحكم الدستوري: بطاقات حية (دقيقة {minute if minute else '58+'}) — ارتداد عكسي (94% نجاح).\n"
                f"🎯 الاختيار الأفضل: Yellow Cards - Total Under 5.5 (بشرط أودز 1.35 أو أعلى)\n"
                f"🛑 البديل الهجومي: إذا لم تصدر البطاقة الثالثة بعد في Linebet، العب Yellow Cards - Over 2.5."
            )
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: بطاقات حية مبكرة (دقيقة {minute}) — رفع سقف الأمان.\n"
            f"🎯 الاختيار الأفضل: Yellow Cards - Total Under 6.5 (أو Asian Under 6.0)\n"
            f"🛑 البديل الهجومي: Over 2.5 أو Over 3.5 فقط بشرط أودز أصغر من 1.75."
        )

    # 4. الركنيات الحية
    if "ركني" in text or "corners" in low:
        line_m = re.search(r"(\d+\.5)", text)
        line_val = float(line_m.group(1)) if line_m else 9.5
        under_target = line_val + 1.5
        over_safe = line_val - 1.5
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: ركنيات حية (خط البوت {line_val}) — السقف العكسي (87% نجاح).\n"
            f"🎯 الاختيار الأفضل: Asian Corners Under {under_target} (بشرط أودز 1.40 أو أعلى)\n"
            f"🛑 البديل الهجومي (إذا كان أودز الـ Under ضعيفاً): Asian Corners Over {over_safe}."
        )

    # 5. فوكر-بلانك
    if "فوكر" in text or "fokker" in low:
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: انهيار فوكر-بلانك (دقيقة {minute if minute else '67-74'}) — قاعدة عدم المطاردة.\n"
            f"🎯 الاختيار الأفضل: Total Over +0.5 (فقط إذا لم يتغير السكور في Linebet بعد وأودز أصغر من أو يساوي 1.75)\n"
            f"🛑 تحذير: إذا سُجل الهدف للتو في نفس دقيقة الإشارة، تجاوز المباراة فوراً ولا تطارد هدفاً ثانياً (أو العب Under +1.5)."
        )

    # 6. اللاعبون
    if "تسديد" in text or "sot" in low or "هداف" in text or "scorer" in low or "لاعب" in text:
        if "هداف" in text or "scorer" in low:
            return (
                f"🏟️ الحالة: {live_info}\n"
                f"⚖️ الحكم الدستوري: سوق هداف في أي وقت (Anytime Goalscorer).\n"
                f"🎯 الاختيار الأفضل: Anytime Goalscorer - Yes\n"
                f"🛑 تحذير: يُعتمد فقط في دوري الأبطال، اليوروباليغ، والدوريات الأوروبية الخمس الكبرى."
            )
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: تسديدات اللاعبين — حماية من فخ التبديل في د65.\n"
            f"🎯 الاختيار الأفضل: Player Shots on Target: Over 0.5 (تسديدة واحدة فقط)\n"
            f"🛑 تحذير: احذف شرط Over 1.5 نهائياً."
        )

    # 7. ركلات الجزاء والطاقم الطبي
    if "طبي" in text or "medical" in low:
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: إشارة الطاقم الطبي (فيتو أحمر).\n"
            f"🎯 الاختيار الأفضل: تجاهل الصفقة تماماً (لا تراهن)\n"
            f"🛑 تحذير: سوق عشوائي محظور في الدستور."
        )

    if "جزاء" in text or "penalty" in low:
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: إنذار ركلة جزاء — توسيع نطاق الاحتمال.\n"
            f"🎯 الاختيار الأفضل: 2nd Half - Total Over 1.5 Goals (أو Penalty OR Red Card - Yes)\n"
            f"🛑 تحذير: ممنوع في مباريات خروج المغلوب والكؤوس (Playoff / Cup)."
        )

    # 8. الأهداف الآسيوية
    if "آسيوي" in text or "asian" in low or "2.0" in text:
        return (
            f"🏟️ الحالة: {live_info}\n"
            f"⚖️ الحكم الدستوري: خط آسيوي مباشر (82% - 93% أمان).\n"
            f"🎯 الاختيار الأفضل: Asian Total Over 2.0 (أو نفس خط البوت الآسيوي الحي)\n"
            f"🛑 تحذير: تجنب المباريات الودية والكؤوس قبل البث؛ وإذا وصلت المباراة الحية لـ 4 أهداف العب Under 5.5."
        )

    # 9. القناص المتأخر والأهداف الحية
    return (
        f"🏟️ الحالة: {live_info}\n"
        f"⚖️ الحكم الدستوري: قناص متأخر / هدف حي (دقيقة {minute}).\n"
        f"🎯 الاختيار الأفضل: Total Over +0.5 (فقط بشرط أودز أصغر من 1.75)\n"
        f"🛑 تحذير: إذا كان الأودز أكبر من 1.75، ممنوع الدخول الطردي؛ العب عكسياً Total Under +1.5."
    )

def send_tg_reply(chat_id, text):
    url = f"{TG_BASE}{ADVISOR_TG_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    urllib.request.urlopen(req, timeout=15)

class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Constitutional Engine 100% LIVE!")

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            msg = body.get("message") or {}
            chat_id = msg.get("chat", {}).get("id")
            text = msg.get("text") or msg.get("caption") or ""
            if chat_id and text:
                reply = apply_constitution(text)
                send_tg_reply(chat_id, reply)
        except Exception as e:
            print("Err:", e)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

from http.server import BaseHTTPRequestHandler
import json
import os
import urllib.request
import urllib.error

GEMINI_KEY = os.environ.get("GEMINI_KEY", "").strip()
ADVISOR_TG_TOKEN = os.environ.get("ADVISOR_TG_TOKEN", "").strip()

TG_BASE = "".join(["https://", "api.", "telegram.org", "/bot"])
GEM_HOST = "".join(["https://", "generativelanguage.", "googleapis.com", "/v1beta/models/"])

CONSTITUTION_PROMPT = """
أنت مهندس برمجيات ومستشار رياضي تنفيذي تطبق "الدستور الهندسي النهائي لمنظومة Linebet" بدقة صارمة.
المستخدم سيعطيك رسالة صفقة من تيليغرام. مهمتك:
1. استخدم أداة البحث للتحقق فوراً من حالة المباراة الحية الآن (النتيجة الحالية، الدقيقة، البطاقات، أو متوسط الأودز الحقيقي في السوق).
2. طبق القواعد الدستورية التالية حرفياً حسب نوع الإشارة:
- بطاقات حية (دقيقة 58 فأكثر): العب عكسياً Yellow Cards - Total Under 5.5 (أودز 1.35+). قبل دقيقة 55: العب Under 6.5.
- ركنيات حية (Over): العب عكسياً Asian Corners Under بإضافة +1.5 إلى +2.0 عن خط البوت (مثلاً Over 9.5 -> Asian Under 11.0) بأودز 1.40+.
- فوكر-بلانك (دقيقة 67-74): إذا لم يُسجل الهدف في الواقع بعد والأودز أصغر من أو يساوي 1.75 العب Total Over +0.5. أما إذا سُجل الهدف للتو في نفس الدقيقة: حظر المطاردة وتجاوز المباراة فوراً.
- قناص متأخر / هدف حي (دقيقة 57-75): ادخل Total Over +0.5 فقط إذا كان الأودز أصغر من 1.75. إذا كان أكبر من 1.75 العب عكسياً Total Under +1.5.
- خط آسيوي (Asian Over 2.0 قبل البث أو حي د32-54): نفّذه مباشرة كما هو (وحظر المباريات الودية والكؤوس قبل البث).
- السرب المركب (2-2+ أو تعادل+بطاقات أو ضيف+ركنيات): فك الدمج فوراً وحوّله إلى Both Teams To Score - Yes (GG) أو Asian Total Over 2.0 (وفي سرب الضيف+ركنيات: Away Over 1.5).
- سوق VAR: في دوري الأبطال، الدوري الأوروبي، دوري المؤتمر، والدوريات الأوروبية الخمس الكبرى (الإنجليزي، الإسباني، الإيطالي، الألماني، الفرنسي) العب VAR Review - Yes. أما في الدرجات الثانية والتشامبيونشيب الإنجليزي: تجاهل VAR والعب Both Teams To Score - Yes (GG).
- تسديدات اللاعبين: خفضها دائماً إلى Player Shots on Target: Over 0.5.

اكتب ردك باللغة العربية بشكل مختصر جداً ومباشر في 4 أسطر فقط:
- 🏟️ الحالة الحية والأودز الحقيقي: (ما وجدته في البحث)
- ⚖️ الحكم الدستوري: (السوق المعتمد للتنفيذ في Linebet)
- 🎯 الاختيار الأفضل: (خيار واحد نهائي مع السبب)
- 🛑 تحذير إن وجد: (سقف الأودز أو الحظر)
"""
def fetch_live_espn_context(signal_text):
    try:
        espn_url = "".join(["https://", "site.api.", "espn.com", "/apis/site/v2/sports/soccer/all/scoreboard"])
        req = urllib.request.Request(espn_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            data = json.loads(r.read().decode("utf-8"))
        words = [w.lower() for w in signal_text.split() if len(w) > 3]
        matches_info = []
        for ev in data.get("events", []):
            name = ev.get("name", "")
            if any(w in name.lower() for w in words):
                comp = ev.get("competitions", [{}])[0]
                status = comp.get("status", {}).get("type", {}).get("detail", "")
                scores = [f"{c.get('team',{}).get('displayName')}: {c.get('score')}" for c in comp.get("competitors", [])]
                matches_info.append(f"{name} | الحالة: {status} | النتيجة: {' - '.join(scores)}")
        return "\n".join(matches_info) if matches_info else "لم تُرصد مباراة حية مطابقة حالياً (صفقة ما قبل البث أو منتهية)."
    except Exception:
        return "تعذر سحب السكور اللحظي."


def ask_gemini_advisor(signal_text):
    live_state = fetch_live_espn_context(signal_text)
    full_prompt = f"{CONSTITUTION_PROMPT}\n\n[بيانات السكور الحي من ESPN الآن]:\n{live_state}\n\n[رسالة الصفقة المطلوب تحليلها]:\n{signal_text}"
    base = "".join(["https://", "generativelanguage.", "googleapis.com", "/v1beta/"])
    
    # جلب قائمة النماذج المتاحة فعلياً لمفتاحك من جوجل
    list_req = urllib.request.Request(f"{base}models?key={GEMINI_KEY}")
    with urllib.request.urlopen(list_req, timeout=15) as lr:
        models_data = json.loads(lr.read().decode("utf-8"))
    
    chosen_model = ""
    for m in models_data.get("models", []):
        if "generateContent" in m.get("supportedGenerationMethods", []):
            name = m.get("name", "")
            if "flash" in name:
                chosen_model = name
                break
    if not chosen_model:
        chosen_model = "models/gemini-2.5-flash"

    url = f"{base}{chosen_model}:generateContent?key={GEMINI_KEY}"
    payload = {"contents": [{"parts": [{"text": full_prompt}]}]}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=22) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"]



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
        self.wfile.write(b"Advisor is LIVE and READY!")

    def do_POST(self):
        chat_id = None
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            msg = body.get("message") or {}
            chat_id = msg.get("chat", {}).get("id")
            text = msg.get("text") or msg.get("caption") or ""
            if chat_id and text:
                send_tg_reply(chat_id, "⏳ جاري فحص المباراة والبحث عن الأودز الحقيقي وتطبيق الدستور...")
                reply = ask_gemini_advisor(text)
                send_tg_reply(chat_id, reply)
        except Exception as e:
            if chat_id:
                try:
                    send_tg_reply(chat_id, f"⚠️ تنبيه تقني: {str(e)}")
                except Exception:
                    pass
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

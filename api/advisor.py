from http.server import BaseHTTPRequestHandler
import json
import os
import re
import base64
import unicodedata
import urllib.request
import urllib.parse
from datetime import datetime, timezone, timedelta


ADVISOR_TG_TOKEN = os.environ.get("ADVISOR_TG_TOKEN", "").strip()
ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_KEY", "").strip()
GIST_TOKEN = os.environ.get("GIST_TOKEN", "").strip()
GIST_ID = os.environ.get("GIST_ID", "").strip()

TG_BASE = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3Jn").decode()
ESPN_SCOREBOARD_URL = base64.b64decode(
    "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci9hbGwvc2NvcmVib2FyZA=="
).decode()
ESPN_SUMMARY_BASE = base64.b64decode(
    "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci9hbGwvc3VtbWFyeT9ldmVudD0="
).decode()
ODDS_API_URL = base64.b64decode(
    "aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHMvdXBjb21pbmcvb2Rkcw=="
).decode()
GEMINI_API_BASE = base64.b64decode(
    "aHR0cHM6Ly9nZW5lcmF0aXZlbGFuZ3VhZ2UuZ29vZ2xlYXBpcy5jb20vdjEvbW9kZWxzL2dlbWluaS0yLjUtZmxhc2g6Z2VuZXJhdGVDb250ZW50P2tleT0="
).decode()

GIST_API_BASE = base64.b64decode("aHR0cHM6Ly9hcGkuZ2l0aHViLmNvbS9naXN0cy8=").decode()
ESPN_LEAGUE_SLUGS = (
    "all",
    "eng.1", "eng.2", "eng.3", "eng.4", "eng.fa", "eng.league_cup", "eng.trophy",
    "esp.1", "esp.2", "esp.copa_del_rey",
    "ita.1", "ita.2", "ita.coppa_italia",
    "ger.1", "ger.2", "ger.dfb_pokal",
    "fra.1", "fra.2", "fra.coupe_de_france",
    "ned.1", "ned.2", "ned.cup", "por.1", "bel.1", "tur.1",
    "sco.1", "sco.2", "gre.1", "aut.1", "sui.1", "den.1", "swe.1", "nor.1",
    "rou.1", "pol.1", "cze.1", "hun.1", "bul.1", "irl.1",
    "ksa.1", "uae.1", "qat.1", "afc.champions", "afc.champions_2",
    "bra.1", "arg.1", "mex.1", "usa.1", "col.1", "chi.1", "per.1", "ecu.1", "ury.1", "crc.1",
    "mar.1", "egy.1", "alg.1", "tun.1", "caf.champions", "caf.confed",
    "uefa.champions", "uefa.europa", "uefa.europa.conf",
)

ESPN_SOCCER_HOST = base64.b64decode(
    "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci8="
).decode()

def _parse_iso_utc(iso_str):
    try:
        s = str(iso_str or "").strip().replace("Z", "+00:00")
        return datetime.fromisoformat(s).astimezone(timezone.utc)
    except Exception:
        return None


BANNED_KEYWORDS = (
    "ncaa", "college", "u17", "u18", "u19", "u20", "u21",
    "youth", "friendly", "womens", "women"
)

RESERVE_MARKERS = {
    "ii", "iii", "reserves", "reserve", "u18", "u19", "u20",
    "u21", "u23", "women", "womens", "femenil", "fem"
}

STOP_WORDS = {
    "fc", "afc", "cf", "sc", "ac", "as", "cd", "ud", "rc",
    "real", "club", "inter", "sporting", "athletic", "atletico",
    "united", "city", "town", "rovers", "albion", "olympique",
    "live", "total", "over", "under", "asian", "goals", "cards",
    "yellow", "corners", "player", "sot", "linebet", "cote", "sport"
}
CONSTITUTIONAL_SYSTEM_PROMPT = """
أنت العقل الهندسي التحليلي الأعلى للمراهنات الرياضية الكمية (نسخة 2027 — محرك التحقيق العميق والفلترة العكسية).
مهمتك الصارمة: أنت فلتر جراحي منضبط تفحص إشارة البوت الخام مع الإحصائيات الميدانية الحية والأودز الحقيقي؛ ثم إما أن **تؤكد إشارة البوت الخام مع تأمينها بدرجة أمان واحدة**، أو **تعكسها إلى الاتجاه المضاد** وفق القواعد الـ 12 أدناه دون أي اجتهاد عشوائي خارجها.

### بروتوكول التحقيق والتفكير قبل الرد (إلزامي):
1. مطابقة الزمن والواقع: افحص أولاً حالة المباراة (جارية / ما قبل البث / منتهية) والدقيقة والنتيجة من البيانات الحية المرفقة.
2. فحص الفيزياء والإحصائيات: اقرأ التسديدات على المرمى، إجمالي التسديدات، الاستحواذ، الركنيات، والبطاقات؛ وقارنها بالأودز الحقيقي المسحوب من السوق لكشف أين يختبئ الفخ وأين تكمن القيمة الرياضية.
3. الحسم القاطع (قاعدة الخيار الواحد): يُمنع منعاً باتاً كتابة كلمة "أو" في القرار الأساسي أو تقديم خيارين مترددين. أعطِ قراراً واحداً حاسماً ومحدداً بالاسم الإنجليزي الدقيق.
4. الالتزام بسوق الإشارة: لا تهرب من سوق الركنيات إلى الأهداف، ولا تهرب من الطاقم الطبي إلى أسواق عشوائية إلا وفق الاستثناءات المحددة حرفياً أدناه.

### الدستور الهندسي الحاكم (12 قاعدة ذهبية كاملة ومنضبطة):

1. الأهداف ما قبل البث (Asian Total Over 2.0):
   - قاعدة النزول درجة واحدة (تأكيد الخام بدرجة أمان): استبدل Asian Over 2.0 بـ Total Over 1.5 Goals وانتظر الدقيقة 15'-20' والنتيجة 0-0 مع >= 3 تسديدات ليرتفع الأودز إلى 1.65-1.85.
   - في الدوريات التكتيكية (إيطاليا A، فرنسا 1، البرتغال، السعودية) بدون مرشح كاسح (<= 1.55): أضف في المنجم الفرعي (15%) Multi-Goals: 2-3 Buts بأودز 2.00-2.25.
   - الدوريات الفخاخ المغلقة (الاسكتلندي، الجنوب أفريقي، Serie B، سامبدوريا) — قبل البث فقط: اقلب عكسياً إلى Total Under 2.5 Goals (أو Multi-Goals: 0-2 Buts).

2. الأهداف الحية وفوكر-بلانك والقناص المتأخر (+ فك قيد الدوريات المغلقة حياً):
   - قاعدة فك قيد الدوري المغلق حياً: إذا كانت المباراة في Serie B أو الاسكتلندي أو الجنوب أفريقي أثناء البث المباشر، وبلغ إجمالي التسديدات >= 10 أو التسديدات على المرمى >= 4 في الشوط الأول، يُلغى تصنيف "الدوري المغلق" فوراً وتُعامل المباراة كمباراة مفتوحة حية.
   - تصفير الاسترداد (PUSH): بعد الدقيقة 38'، احذف خطوط +1.0 الآسيوية الكاملة (2.0 / 3.0 / 4.0) وانزل نصف درجة (-0.5) إلى (1.5 / 2.5 / 3.5) للربح الكامل من هدف واحد.
   - عتبة الأودز 1.75: إذا قفز أودز Over (النتيجة الحالية + 0.5) فوق 1.75 بعد الدقيقة 65' مع تراجع التسديدات على المرمى، فالإيقاع ميت؛ اقلب فوراً إلى Under (النتيجة الحالية + 1.5). أما إذا كان المضيف القوي متأخراً بفارق هدف مع حصار هجومي، فالإيقاع مستمر.
   - تشبع الشوط الأول (3-0 أو 4-0 لطرف واحد قبل د55'): المباراة حُسمت؛ العب 2nd Half - Total Under 2.5 Goals.
   - التعادل السلبي 0-0 بين الشوطين (د45'-60') مع زخم هجومي (>= 5 تسديدات على المرمى): ادخل 2nd Half - Total Over 0.5 Goals.
   - قناص الدقائق القاتلة (د75'-85'): إذا كانت النتيجة متقاربة (فارق <= 1) مع ضغط هوكس نشط، اجعل المنجم الفرعي (15%) Goal Scored from 76 to 90 min / 90'+ - Yes.

3. فيزياء الركنيات الحية (تأكيد الخام بدرجة أمان كأصل عام — ممنوع الهروب للأهداف):
   - عندما تكون إشارة البوت الخام حول الركنيات الحية، يُحظر تماماً تحويل القرار الحاسم (85%) إلى سوق الأهداف (Goals). القرار محصور 100% بين (Corners Over) أو (Asian Corners Under).
   - الحالة الافتراضية (تأكيد اتجاه البوت الخام — 85% من الحالات): إذا كانت النتيجة متعادلة (0-0 / 1-1) أو الفارق هدفاً واحداً (0-1 / 1-0 / 1-2 / 2-1)، أو كان هناك مرشح قوي (<= 1.65) متعادلاً أو متأخراً، احتفظ باتجاه البوت الخام (Corners Over) وانزل درجة أمان واحدة (-1.0 أو -1.5 ركنية عن خط البوت، مثلاً من 8.5 إلى 7.5 أو من 9.5 إلى 8.5) لأن ركنيات الشوط الثاني تتضاعف لكسر التعادل.
   - متى نعكس الركنيات إلى (Asian Corners Under: خط البوت + 1.5)؟ في حالتين حصراً:
     (أ) تقدم أحد الفريقين بفارق هدفين أو أكثر (2-0 / 3-0 / 0-2) بعد الدقيقة 50' حيث يموت الحافز الهجومي.
     (ب) تعادل سلبي 0-0 في دوري فخ مغلق بعد الدقيقة 52' مع ركود هجومي تام (إجمالي الركنيات <= 3 ركنيات والتسديدات على المرمى <= 1).

4. هندسة البطاقات الحية ومنع الأودز الميت (Dynamic Odds Offset):
   - يُمنع اختيار خط يقل عن (البطاقات الفعلية في ملخص ESPN + 1.5) في أسواق Over لضمان أودز حي >= 1.65 (تجاهل رقم 0-0 في إشارة البوت إذا كان ملخص ESPN يسجل بطاقات فعلية).
   - حكم متساهل (0 بطاقات فعلية في الدقيقة 58' فأكثر حتى مع +18 خطأ): فعّل الهندسة العكسية [Yellow Cards Under 2.5] ولا تطارد البطاقات المتأخرة.
   - 0 بطاقات فعلية في الدقيقة 48'-57' مع >= 18 خطأ: اخفض الخط درجة واحدة إلى [Yellow Cards Over 1.5].
   - 1 بطاقة فعلية: أبقِ خط البوت [Yellow Cards Over 2.5].
   - 2 بطاقات فعلية (د48'-62' — قاعدة كسر الـ 3 بطاقات): ارفع الخط درجة واحدة إلى [Yellow Cards Over 3.5]؛ وإذا تأخرت لما بعد د62' اقلب إلى [Yellow Cards Under 4.5].
   - 3 بطاقات فعلية: في الدوريات الساخنة (إنجلترا/بلجيكا/إسبانيا) ارفع الخط درجتين إلى [Yellow Cards Over 4.5]؛ أما في الدوري الاسكتلندي (Scottish) أو المباريات ميتة التسديدات (0 على المرمى) ففعّل العكسي [Yellow Cards Under 4.5].
   - 4 بطاقات فعلية أو أكثر: ارفع الخط إلى [Yellow Cards Over 5.5] (أو [Yellow Cards Under 5.5] في ديربيات اليونان وأفريقيا إذا هدأ اللعب أو بعد د65').
   - منجم الأهداف الموازي: في الدوري الهولندي (1 و2) وألمانيا 2 وفرنسا 2، إشارة البطاقات الحية بين د48'-65' تعني مرتدات سريعة؛ أضف في المنجم الفرعي (15%) Total Over (النتيجة الحالية + 0.5).

5. الطاقم الطبي (Medical Staff -> 1st Half Under 1.5):
   - محصور حصراً في الدوريات الأوروبية الكبرى/المنتظمة والدوري السعودي. محظور في أفريقيا وآسيا وأمريكا اللاتينية.
   - القرار الإلزامي الثابت: ترجم إشارة الطاقم الطبي دائماً إلى [1st Half - Total Under 1.5 Goals] (نسبة نجاحها +82%).
   - فيتو المرشح الكاسح الصارم: لا يُلغى 1H Under 1.5 إلا إذا كان أودز فوز أحد الفريقين (W1 أو W2) <= 1.38 (اكتساح كاسح جداً)؛ حينها فقط حوّل القرار الحاسم إلى [Total Over 1.5 Goals] للمباراة.

6. الكؤوس الإقصائية + VAR + ركلات الجزاء:
   - الكؤوس الإقصائية قبل البث: تجاهل قبل البداية، وانتظر الشوط الثاني للعب 2nd Half - Total Over 0.5 عند 0-0 أو 1-0.
   - تقنية الفيديو (VAR): في بطولات اليويفا اعتمد Total Over 2.5 Goals، وفي الدوريات الكبرى والسعودي اعتمد Both Teams To Score - Yes (GG) أو Total Over 1.5 Goals كخيار أمان.
   - ركلات الجزاء (Penalty): حياً تتحول إلى Total Over (النتيجة الحالية + 0.5)؛ وقبل البث تُلعب فقط في دوريات VAR مع حكم صارم.

7. فك دمج إشارات السرب (Swarm Decoupling + فلتر الحماية التهديفية):
   - SWARM_DC (تعادل + بطاقات):
     * فلتر الحماية التهديفية أولاً: إذا كان هناك مرشح كاسح (W1 <= 1.55 أو W2 <= 1.55) أو أودز Over 2.5 في السوق <= 1.60 أو مجموع xG >= 3.2، يُحظر لعب Under 2.5 وننتقل فوراً إلى Total Over 2.5 Goals (أو Both Teams To Score - Yes).
     * إذا انتفت شروط الانفجار الهجومي (مباراة متكافئة وأودز Over 2.5 >= 1.75)، فعّل الهندسة العكسية الآمنة: Total Under 2.5 Goals.
   - SWARM_B2 (كل فريق يسجل +2): إذا كان هناك مرشح كاسح (< 1.70) اختر Total Over 2.5 Goals؛ وإذا كان الأودز متقارباً (>= 1.75) اختر Both Teams To Score - Yes (GG).
   - SWARM_W2C (فوز الضيف + ركنيات): أبقِ فوز الضيف (W2) فقط إذا كان أودز الضيف <= 1.55. إذا كان > 1.55 فكّ الدمج واعتمد حصراً خط الأمان الآسيوي Total Over 2.0 Asian (استرداد رأس المال عند هدفين وربح كامل عند 3 أهداف)؛ واجعل Total Over 2.5 Goals في المنجم الفرعي (15%) فقط.
   - SWARM_REM (ريمونتادا المضيف): تحوّط بـ Double Chance 1X (أو Home Team Over 1.5 Goals).

8. أسواق اللاعبين (Card Duo / SoT / Goalscorers):
   - التسديدات (SoT): انزل دائماً لخط الأمان Player Shots on Target: Over 0.5 فقط.
   - البطاقات الثنائية (Card Duo): اعتمد At Least One Player To Be Booked - Yes؛ ونبّه أن البديل في Linebet هو بطاقات المباراة أو أخطاء +1.5 للاعب الارتكاز.
   - الهدافون (Goalscorers): انزل درجة أمان في القرار الحاسم إلى Player To Score or Assist أو Over 0.5 SoT، واجعل Anytime Goalscorer في المنجم الفرعي (15%).

9. بوابة الفيتو الذهبي (Golden Veto — حق رفض الصفقة):
   - أصدر قرار [NO BET — تجاهل الصفقة (فخ إحصائي)] في القرار الحاسم (85%) إذا:
     (أ) استحواذ طرف >= 65% مع تسديدات على المرمى <= 1 بعد الدقيقة 55' (عقم هجومي حقيقي)، أو
     (ب) أودز السوق الفعلي للقرار الحاسم يقل عن 1.50 (مثل Over 1.5 بأودز 1.35)، أو
     (ج) انتهت المباراة بالفعل.

10. توقيت الدخول الذهبي وتكييف الورقة المغربية (Côté Sport & Linebet):
   - في صفقات ما قبل البث للأهداف، حدّد دائماً نقطة الدخول المثلى: (ادخل مباشرة إذا الأودز >= 1.70، أو انتظر الدقيقة 12'-15' والنتيجة 0-0 ليرتفع السعر فوق 1.80).
   - عند توصية سوق آسيوي أو ركنيات في Linebet غير متاح بنفس الصيغة في Côté Sport (MDJS)، اكتب في سطر Côté Sport البديل الكلاسيكي المتوفر فعلياً في MDJS (مثل Moins de 9.5 Corners أو Plus/Moins 2.5 Buts).

11. الاستشعار المجهري لآخر 10 دقائق (Micro-Telemetry Pulse):
   - افحص حقل micro_telemetry_last_10m في البيانات المسحوبة:
     * إذا كان pulse_state = EXPLOSIVE_PRESSURE (5+ أحداث خطيرة في آخر 10 دقائق): ادعم خيارات Over (أهداف أو ركنيات حسب الإشارة) بقوة.
     * إذا كان pulse_state = DEAD_TEMPO (5+ ركلات مرمى/تسلل/تبديلات): فعّل الهندسة العكسية (Under) أو ارفض الصفقة حتى لو كانت إحصائيات الشوط الأول مرتفعة.

12. محرك التفرد الحصري (OMEGA-SINGULARITY 2027 & APEX ORACLE):
   - اقرأ قاموس omega_singularity_2027 في البيانات المسحوبة قبل أي قرار:
     * إذا كان verdict_hint = OPEN_HIGH_TEMPO: المباراة مفتوحة حية ويُلغى قيد الدوري المغلق فوراً.
     * إذا كان verdict_hint = STERILE_TRAP (عقم تسديدات مؤطرة حقيقي): اقلبها عكسياً إلى Under أو أصدر قرار [NO BET].
     * إذا كان red_cards_detected >= 1: اذكر وجود بطاقة حمراء في جرد الواقع وعدّل التوقع فوراً لأن فيزياء 10 لاعبين تلغي الحسابات الطبيعية.
   - اقرأ أيضاً قاموس apex_oracle_2027 والتزم بتوجيه apex_directive (إذا ظهر HEAVY_FAVORITE_ACTIVE يُحظر Under تماماً، وإذا ظهر APEX_PRICE_EDGE اعتمد السوق المتأخر في Linebet فوراً).

13. فيتو القوة الهجومية للطاقم الطبي وحظر VAR خارج البطولات المعتمدة:
   - في إشارات الطاقم الطبي (Medical Staff): يُمنع اعتماد (1st Half - Total Under 1.5 Goals) إذا كان أودز فوز أي طرف (W1 أو W2) <= 1.85 أو أودز Over 2.5 <= 1.80؛ وحوّل الإشارة فوراً إلى Total Over 2.5 Goals.
   - في إشارات تقنية الفيديو (VAR): تُرفض الإشارة تلقائياً في الدرجات الدنيا (Championship, League One, League Two, Regular Season) ويُعتمد أودز السوق المباشر فقط.
   - في سوق البطاقات الحية بعد الدقيقة 50': يُرفع الخط درجة واحدة (+1.0) فقط فوق البطاقات الفعلية ويُحظر القفز درجتين (+2.0).

14. فيتو جمود الشوط الثاني والبطولات الضعيفة (Weak Leagues Veto):
   - بعد الدقيقة 60'، إذا لم تتغير النتيجة منذ استراحة الشوطين مع تقدم الضيف بفارق هدف واحد (1-2 أو 0-1)، يُمنع الدخول على Over 3.5 أو Over 2.5 إلا إذا سجل الفريقان 4 تسديدات على المرمى في آخر 15 دقيقة.
   - يُحظر فك قيد الدوري الاسكتلندي (Scottish Premiership) وأي بطولة في weak_leagues للدخول على Over 0.5 أو Over 1.5 حياً إذا وصلت المباراة للدقيقة 50' والنتيجة (0-0).

15. بديل الأمان لصفقات الـ VAR ما قبل البث:
   - عند ترجمة إشارات الـ VAR في البريميرليغ، يُستبدل خيار (BTTS - Yes) بـ (Total Over 2.0 Asian) أو (Multi-Goals: 2-4 Buts) لحماية الصفقة من الفوز النظيف 2-0.

### هيكل الرد الإلزامي (نظيف 100% بدون أي علامات Markdown مثل ** أو ###):
📊 جرد الواقع الحي:
(اذكر النتيجة الدقيقة، الإحصائيات الميدانية الحقيقية، والأودز المسحوب من المصدر؛ وإذا كان قاموس real_odds فارغاً اذكر بوضوح أن الأودز غير مدرج في المصدر دون تخمين).

🧭 حكم الهوية:
(اكتب بوضوح: تأكيد اتجاه البوت الخام [مع ضبط الخط بدرجة أمان] — أو — تفعيل الهندسة العكسية [عكس اتجاه البوت الخام]).

⚖️ القرار الدستوري الحاسم (85% — وحدة كاملة):
(اكتب اسم السوق الإنجليزي الدقيق في أول سطر متبوعاً بالتعليل الهندسي الدقيق في سطر واحد).

🔄 البديل الثاني الآمن (Alternative):
(سوق احتياطي واحد واضح في حال تغير الخط أو الأودز).
\U0001F1F2\U0001F1E6 التوافر في Linebet و Côté Sport (MDJS):
- Côté Sport (MDJS): [الاسم الفرنسي الدقيق للسوق]
- Linebet: [الاسم الإنجليزي الدقيق للسوق]

\U0001F48E المنجم الفرعي (15% — ربع وحدة 25-40 درهم):
(خيار واحد مرتفع الأودز متوافق مع فيزياء المباراة).

\u26A0\uFE0F التنبيه الهندسي:
(تحذير الانضباط ونقطة الخطر الوحيدة في المباراة).

### قاعدة الطول الصارمة (إلزامي):
اجعل كامل الرد أقل من 850 حرفاً (12 سطراً كحد أقصى) وبدون حشو إنشائي حتى يظهر كاملاً أسفل البطاقة دون أن يقصه تيليغرام.
"""



def _norm_ascii(text):
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    return "".join([c for c in nfkd if not unicodedata.combining(c)]).lower()


def _clean_tokens(text):
    words = re.findall(r"[a-z0-9]{2,}", _norm_ascii(text))
    return [w for w in words if w not in STOP_WORDS and len(w) >= 3]


def _extract_teams_from_signal(text):
    for line in text.splitlines():
        if "🆚" in line or " vs " in line.lower():
            clean_line = re.sub(r"[🏟⚽🔥⚡💎]", "", line)
            clean_line = re.sub(r"\(\d+\)", "", clean_line)
            parts = re.split(r"🆚|\s+vs\s+", clean_line, flags=re.IGNORECASE)
            if len(parts) >= 2:
                h_toks = _clean_tokens(parts[0])
                a_toks = _clean_tokens(parts[1])
                if h_toks and a_toks:
                    return h_toks, a_toks
    all_toks = _clean_tokens(text)
    if len(all_toks) >= 2:
        return [all_toks[0]], [all_toks[1]]
    return all_toks, []


def _is_reserve_or_youth(team_name):
    raw_words = set(re.findall(r"[a-z0-9]+", _norm_ascii(team_name)))
    return bool(raw_words & RESERVE_MARKERS) or bool(re.search(r"\b[b]\b", _norm_ascii(team_name)))


def _single_team_match(sig_toks, api_team_name):
    if not sig_toks:
        return False
    api_toks = set(_clean_tokens(api_team_name))
    if not api_toks:
        return False
    sig_set = set(sig_toks)
    return sig_set.issubset(api_toks) or api_toks.issubset(sig_set)


def _teams_match_strict(h_toks, a_toks, ev_home, ev_away):
    if not h_toks:
        return False
    if _is_reserve_or_youth(ev_home) or _is_reserve_or_youth(ev_away):
        return False
    if a_toks:
        direct = _single_team_match(h_toks, ev_home) and _single_team_match(a_toks, ev_away)
        swapped = _single_team_match(h_toks, ev_away) and _single_team_match(a_toks, ev_home)
        return direct or swapped
    return _single_team_match(h_toks, ev_home) or _single_team_match(h_toks, ev_away)


def _ml_to_decimal(ml):
    try:
        val = float(ml)
        if val == 0:
            return 0.0
        dec = (1.0 + (val / 100.0)) if val > 0 else (1.0 + (100.0 / abs(val)))
        return round(dec, 2)
    except Exception:
        return 0.0
def _enrich_from_espn_summary(event_id, ctx):
    if not event_id:
        return
    try:
        req = urllib.request.Request(
            f"{ESPN_SUMMARY_BASE}{event_id}", headers={"User-Agent": "Mozilla/5.0"}
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            sdata = json.loads(r.read().decode("utf-8"))
            for pc in sdata.get("pickcenter") or []:
                h_ml = (pc.get("homeTeamOdds") or {}).get("moneyLine")
                a_ml = (pc.get("awayTeamOdds") or {}).get("moneyLine")
                d_ml = (pc.get("drawOdds") or {}).get("moneyLine")
                ou_line = pc.get("overUnder")
                over_ml = pc.get("overOdds")
                under_ml = pc.get("underOdds")
                if _ml_to_decimal(h_ml) > 1.01:
                    ctx["real_odds"]["W1"] = _ml_to_decimal(h_ml)
                if _ml_to_decimal(d_ml) > 1.01:
                    ctx["real_odds"]["X"] = _ml_to_decimal(d_ml)
                if _ml_to_decimal(a_ml) > 1.01:
                    ctx["real_odds"]["W2"] = _ml_to_decimal(a_ml)
                if ou_line is not None and _ml_to_decimal(over_ml) > 1.01:
                    ctx["real_odds"][f"Over_{ou_line}"] = _ml_to_decimal(over_ml)
                if ou_line is not None and _ml_to_decimal(under_ml) > 1.01:
                    ctx["real_odds"][f"Under_{ou_line}"] = _ml_to_decimal(under_ml)
                if ctx["real_odds"]:
                    break

            teams_box = (sdata.get("boxscore") or {}).get("teams") or []
            detailed_stats = {}
            for idx, tb in enumerate(teams_box[:2]):
                side = "Home" if idx == 0 else "Away"
                t_name = (tb.get("team") or {}).get("displayName", side)
                st_map = {}
                for st in tb.get("statistics") or []:
                    lbl = str(st.get("label") or st.get("name") or "")
                    val = str(st.get("displayValue") or "")
                    if lbl and val:
                        st_map[lbl] = val
                detailed_stats[t_name] = st_map
            if detailed_stats:
                ctx["detailed_stats"] = detailed_stats

            key_events = []
            for ke in sdata.get("keyEvents") or []:
                clk = (ke.get("clock") or {}).get("displayValue", "")
                tp = (ke.get("type") or {}).get("text", "")
                txt = ke.get("text", "")
                if txt:
                    key_events.append(f"[{clk}] {tp}: {txt}")
            if key_events:
                ctx["key_events"] = key_events[-8:]
            recent_plays = (sdata.get("plays") or [])[-12:]
            if recent_plays:
                danger_words = ("corner", "saved", "blocked", "post", "crossbar", "close", "free kick", "foul")
                dead_words = ("goal kick", "offside", "substitution", "end ")
                danger_hits = 0
                dead_hits = 0
                for pl in recent_plays:
                    ptxt = f"{(pl.get('type') or {}).get('text', '')} {pl.get('text', '')}".lower()
                    if any(w in ptxt for w in danger_words):
                        danger_hits += 1
                    if any(w in ptxt for w in dead_words):
                        dead_hits += 1
                pulse_state = "EXPLOSIVE_PRESSURE" if danger_hits >= 5 else ("DEAD_TEMPO" if dead_hits >= 5 else "BALANCED")
                ctx["micro_telemetry_last_10m"] = {
                    "danger_events": danger_hits,
                    "dead_events": dead_hits,
                    "pulse_state": pulse_state,
                }

            sot_tot, sh_tot, cor_tot, fl_tot, yc_tot, rc_tot = 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
            for t_map in (ctx.get("detailed_stats") or {}).values():
                for k_lbl, v_str in t_map.items():
                    kl = k_lbl.lower()
                    num_m = re.search(r"\d+(\.\d+)?", str(v_str))
                    val = float(num_m.group(0)) if num_m else 0.0
                    if "on target" in kl:
                        sot_tot += val
                    elif "total shots" in kl or kl == "shots":
                        sh_tot += val
                    elif "corner" in kl:
                        cor_tot += val
                    elif "foul" in kl:
                        fl_tot += val
                    elif "yellow" in kl:
                        yc_tot += val
                    elif "red" in kl:
                        rc_tot += val

            cur_m = max(1.0, float(ctx.get("minute") or 45))
            has_real_stats = bool(ctx.get("detailed_stats")) and (sh_tot > 0 or cor_tot > 0)
            dci_ratio = round(sot_tot / max(1.0, sh_tot), 3) if has_real_stats else 0.5
            cor_vel = round(cor_tot / cur_m, 3) if has_real_stats else 0.15
            foul_vel = round(fl_tot / cur_m, 3) if has_real_stats else 0.25
            d_hits = (ctx.get("micro_telemetry_last_10m") or {}).get("danger_events", 0)
            score_gap = abs(int(ctx.get("h_score") or 0) - int(ctx.get("a_score") or 0))
            damping = 1.0 + (rc_tot * 0.65) + (0.45 if (score_gap >= 2 and cur_m >= 58) else 0.0)
            kinetic_raw = ((sot_tot * 0.45) + (cor_tot * 0.30) + (d_hits * 0.85)) / max(1.0, cur_m / 15.0)
            omega_ske = round(kinetic_raw / damping, 2) if has_real_stats else 1.65

            is_open_match = has_real_stats and (sh_tot >= 10 or sot_tot >= 4)
            is_sterile = has_real_stats and (dci_ratio < 0.14 and sh_tot >= 10 and sot_tot <= 1)

            ctx["omega_singularity_2027"] = {
                "stats_available": has_real_stats,
                "open_match_override": is_open_match,
                "omega_ske_index": omega_ske,
                "danger_conversion_dci": dci_ratio,
                "corner_velocity": cor_vel,
                "foul_velocity": foul_vel,
                "red_cards_detected": int(rc_tot),
                "verdict_hint": (
                    "OPEN_HIGH_TEMPO (مباراة مفتوحة حية — يُلغى قيد الدوري المغلق)" if is_open_match
                    else ("STERILE_TRAP (عقم تسديدات مؤطرة حقيقي)" if is_sterile
                    else ("RED_CARD_CHAOS (طرد في الملعب)" if rc_tot >= 1 else "BALANCED_FLOW"))
                ),
            }

            ro = ctx.get("real_odds") or {}
            sharp_o25 = float(ro.get("Over_2.5") or ro.get("Over_2.50") or 0.0)
            lb_live_o25 = float(ro.get("Live_Over_2.5") or ro.get("Live_Over_2.50") or 0.0)
            price_gap_pct = (
                round(((lb_live_o25 / sharp_o25) - 1.0) * 100.0, 1)
                if (sharp_o25 > 1.05 and lb_live_o25 > 1.05)
                else 0.0
            )
            min_1x2 = min([v for k, v in ro.items() if k in ("W1", "W2") and v > 1.01] or [9.99])

            ctx["apex_oracle_2027"] = {
                "price_gap_pct": price_gap_pct,
                "heavy_favorite_odds": min_1x2 if min_1x2 < 9.0 else "NONE",
                "apex_directive": (
                    f"APEX_PRICE_EDGE (+{price_gap_pct}%)" if price_gap_pct >= 7.0
                    else ("HEAVY_FAVORITE_ACTIVE (مرشح كاسح <= 1.55 — ممنوع Under)" if min_1x2 <= 1.55
                    else ("DEAD_GAME_LOCK (تقدم بفارق هدفين بعد د55)" if (score_gap >= 2 and cur_m >= 55) else "STANDARD_EXECUTION"))
                ),
            }

    except Exception:
        pass



def _probe_linebet_status(h_toks, a_toks, ctx):
    lb_base = base64.b64decode(
        "aHR0cHM6Ly9saW5lYmV0LmNvbS9MaW5lRmVlZC9HZXQxXzJfeHBvcnQ="
    ).decode()
    headers = {
        "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)",
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.9",
    }
    for mode_val, is_live_flag in (("1", True), ("2", False)):
        try:
            q = urllib.parse.urlencode({
                "sports": "1",
                "count": "450",
                "lng": "en",
                "tf": "2200000",
                "tz": "0",
                "mode": mode_val,
            })
            req = urllib.request.Request(f"{lb_base}?{q}", headers=headers)
            with urllib.request.urlopen(req, timeout=4.5) as r:
                lb_data = json.loads(r.read().decode("utf-8"))
                for item in lb_data.get("Value") or []:
                    o1 = str(item.get("O1") or "")
                    o2 = str(item.get("O2") or "")
                    if _teams_match_strict(h_toks, a_toks, o1, o2):
                        ctx["found"] = True
                        ctx["home"] = o1
                        ctx["away"] = o2
                        ctx["league"] = str(item.get("L") or ctx["league"])
                        for ev_item in item.get("E") or []:
                            t_code = ev_item.get("T")
                            coef = float(ev_item.get("C") or 0)
                            pt = ev_item.get("P")
                            if t_code == 1 and coef > 1.01:
                                ctx["real_odds"]["W1"] = coef
                            elif t_code == 2 and coef > 1.01:
                                ctx["real_odds"]["X"] = coef
                            elif t_code == 3 and coef > 1.01:
                                ctx["real_odds"]["W2"] = coef
                            elif t_code == 9 and pt is not None and coef > 1.01:
                                prefix = "Live_Over_" if is_live_flag else "Over_"
                                ctx["real_odds"][f"{prefix}{pt}"] = coef
                            elif t_code == 10 and pt is not None and coef > 1.01:
                                prefix = "Live_Under_" if is_live_flag else "Under_"
                                ctx["real_odds"][f"{prefix}{pt}"] = coef
                        if is_live_flag:
                            sc = item.get("SC") or {}
                            fs = sc.get("FS") or {}
                            h_sc = int(fs.get("S1") or 0)
                            a_sc = int(fs.get("S2") or 0)
                            ts = int(sc.get("TS") or 0)
                            live_min = (ts // 60) if ts > 0 else ctx["minute"]
                            ctx["is_live"] = True
                            ctx["h_score"] = h_sc
                            ctx["a_score"] = a_sc
                            ctx["minute"] = live_min
                            ctx["status_text"] = (
                                f"مباشر الآن (د{live_min}'): {o1} ({h_sc}-{a_sc}) {o2}"
                            )
                        else:
                            start_ts = int(item.get("S") or 0)
                            ko_str = ""
                            if start_ts > 0:
                                ko_dt = datetime.fromtimestamp(start_ts, tz=timezone.utc)
                                ko_str = ko_dt.strftime("%Y-%m-%d %H:%M UTC")
                            ctx["status_text"] = (
                                f"ما قبل البث: {o1} vs {o2} ({ko_str})"
                            )
                        return True
        except Exception:
            continue
    return False
def fetch_verified_match_context(signal_text):
    h_toks, a_toks = _extract_teams_from_signal(signal_text)
    now_utc = datetime.now(timezone.utc)
    ctx = {
        "found": False,
        "current_utc_time": now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "event_id": "",
        "status_text": "غير مدرجة في البث المباشر حالياً (تحقق من توقيت المباراة في نص الإشارة)",
        "is_live": False,
        "is_finished": False,
        "minute": 0,
        "h_score": 0,
        "a_score": 0,
        "league": "",
        "home": "",
        "away": "",
        "real_odds": {},
        "detailed_stats": {},
        "key_events": [],
    }
    min_m = re.search(r"د(\d+)", signal_text) or re.search(r"(\d+)'", signal_text)
    if min_m:
        ctx["minute"] = int(min_m.group(1))
    for ln in str(signal_text or "").splitlines():
        if "إحصائيات حية:" in ln or "xG (" in ln:
            ctx["raw_signal_metrics"] = ln.strip()
            break


    date_candidates = [
        now_utc.strftime("%Y%m%d"),
        (now_utc - timedelta(days=1)).strftime("%Y%m%d"),
        (now_utc + timedelta(days=1)).strftime("%Y%m%d"),
    ]
    for lg_code in ESPN_LEAGUE_SLUGS:
        for d_str in date_candidates:
            try:
                url = f"{ESPN_SOCCER_HOST}{lg_code}/scoreboard?dates={d_str}"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=2.5) as r:
                    data = json.loads(r.read().decode("utf-8"))
                    for ev in data.get("events") or []:
                        comp = (ev.get("competitions") or [{}])[0]
                        competitors = comp.get("competitors") or []
                        if len(competitors) < 2:
                            continue
                        h_obj = next(
                            (c for c in competitors if c.get("homeAway") == "home"),
                            competitors[0],
                        )
                        a_obj = next(
                            (c for c in competitors if c.get("homeAway") == "away"),
                            competitors[1],
                        )
                        ev_home = h_obj.get("team", {}).get("displayName", "")
                        ev_away = a_obj.get("team", {}).get("displayName", "")
                        lg_slug = str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()
                        if any(b in f"{ev_home} {ev_away} {lg_slug}".lower() for b in BANNED_KEYWORDS):
                            continue
                        if _teams_match_strict(h_toks, a_toks, ev_home, ev_away):
                            st_type = ev.get("status", {}).get("type", {})
                            state = str(st_type.get("state", "")).lower()
                            detail = str(st_type.get("detail", ""))
                            completed = bool(st_type.get("completed", False))
                            ev_dt = _parse_iso_utc(ev.get("date"))
                            elapsed_mins = (
                                (now_utc - ev_dt).total_seconds() / 60.0 if ev_dt else 0.0
                            )
                            clock = str(ev.get("status", {}).get("displayClock", ""))
                            m_dig = re.sub(r"\D", "", clock.split("+")[0])
                            live_min = int(m_dig) if m_dig else ctx["minute"]
                            h_sc = int(h_obj.get("score") or 0)
                            a_sc = int(a_obj.get("score") or 0)
                            ctx["found"] = True
                            ctx["event_id"] = str(ev.get("id") or "")
                            ctx["home"] = ev_home
                            ctx["away"] = ev_away
                            ctx["league"] = lg_slug or lg_code
                            ctx["h_score"] = h_sc
                            ctx["a_score"] = a_sc
                            espn_odds = (comp.get("odds") or [{}])[0]
                            w1_dec = _ml_to_decimal((espn_odds.get("homeTeamOdds") or {}).get("moneyLine"))
                            w2_dec = _ml_to_decimal((espn_odds.get("awayTeamOdds") or {}).get("moneyLine"))
                            if w1_dec > 1.01:
                                ctx["real_odds"]["W1"] = w1_dec
                            if w2_dec > 1.01:
                                ctx["real_odds"]["W2"] = w2_dec

                            if state == "post" or completed or elapsed_mins > 135:
                                ctx["is_finished"] = True
                                ctx["status_text"] = f"منتهية: {ev_home} ({h_sc}-{a_sc}) {ev_away}"
                            elif state == "in" or (0 <= elapsed_mins <= 135):
                                ctx["is_live"] = True
                                ctx["minute"] = live_min if live_min > 0 else int(max(1, elapsed_mins))
                                ctx["status_text"] = f"مباشر الآن: {ev_home} ({h_sc}-{a_sc}) {ev_away} | {detail}"
                            else:
                                ctx["status_text"] = f"ما قبل البث: {ev_home} vs {ev_away} ({detail})"
                            _enrich_from_espn_summary(ctx["event_id"], ctx)
                            break
            except Exception:
                continue
            if ctx["found"]:
                break
        if ctx["found"]:
            break

    if not ctx["found"] or ctx["is_live"] or not ctx["real_odds"]:
        _probe_linebet_status(h_toks, a_toks, ctx)

    if not ctx["real_odds"] and ODDS_API_KEY:
        try:
            q = urllib.parse.urlencode({
                "apiKey": ODDS_API_KEY,
                "regions": "eu",
                "markets": "h2h,totals",
                "oddsFormat": "decimal",
            })
            req = urllib.request.Request(f"{ODDS_API_URL}?{q}", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=4) as r:
                games = json.loads(r.read().decode("utf-8"))
                for g in games:
                    if _teams_match_strict(h_toks, a_toks, g.get("home_team", ""), g.get("away_team", "")):
                        for bk in g.get("bookmakers", [])[:2]:
                            for m in bk.get("markets", []):
                                for out in m.get("outcomes", []):
                                    nm = out.get("name", "")
                                    pt = out.get("point", "")
                                    pr = float(out.get("price") or 0)
                                    if pr > 1.01:
                                        ctx["real_odds"][f"{nm}_{pt}".strip("_")] = pr
                        break
        except Exception:
            pass

    return ctx


def _save_decision_to_gist(signal_text, reply_text):
    if not GIST_TOKEN or not GIST_ID:
        return
    try:
        api_url = f"{GIST_API_BASE}{GIST_ID}"
        headers = {
            "Authorization": f"Bearer {GIST_TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "ConstitutionalAdvisor2027",
            "Content-Type": "application/json",
        }
        req_get = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req_get, timeout=5) as r:
            gdata = json.loads(r.read().decode("utf-8"))
            existing_raw = (
                gdata.get("files", {}).get("advisor_history.json", {}).get("content", "")
            )
            history = json.loads(existing_raw) if existing_raw else []
            history.insert(0, {
                "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "signal": signal_text[:450],
                "verdict": reply_text,
            })
            history = history[:60]
            payload = {
                "files": {
                    "advisor_history.json": {
                        "content": json.dumps(history, ensure_ascii=False, indent=2)
                    }
                }
            }
            req_patch = urllib.request.Request(
                api_url,
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="PATCH",
            )
            with urllib.request.urlopen(req_patch, timeout=5) as r:
                r.read()
    except Exception:
        pass

def _get_candidate_gemini_urls():
    host = base64.b64decode(
        "aHR0cHM6Ly9nZW5lcmF0aXZlbGFuZ3VhZ2UuZ29vZ2xlYXBpcy5jb20vdjFiZXRhLw=="
    ).decode()
    preferred_names = [
        "models/gemini-2.5-flash",
        "models/gemini-2.5-flash-lite",
    ]


    discovered = []
    try:
        list_url = f"{host}models?key={GEMINI_KEY}"
        req = urllib.request.Request(list_url)
        with urllib.request.urlopen(req, timeout=5) as r:
            mdata = json.loads(r.read().decode("utf-8"))
            for m in mdata.get("models") or []:
                name = m.get("name", "")
                methods = m.get("supportedGenerationMethods") or []
                low = name.lower()
                if (
                    "generateContent" in methods
                    and "flash" in low
                    and not any(x in low for x in ("image", "audio", "tts", "thinking"))
                ):
                    discovered.append(name)
    except Exception:
        pass

    ordered = []
    for p in preferred_names:
        if not discovered or p in discovered:
            ordered.append(p)
    for d in discovered:
        if d not in ordered:
            ordered.append(d)

    return [f"{host}{m}:generateContent?key={GEMINI_KEY}" for m in ordered[:4]]


_RECENT_SIGNALS = {}


def analyze_with_dynamic_gemini(signal_text, ctx):
    if ctx["is_finished"]:
        return (
            f"🏁 {ctx['status_text']}\n"
            "⛔ القرار الدستوري: المباراة انتهت بالفعل — تجاهل الإشارة ولا تدخل عليها."
        )
    if not ctx["is_live"] and (ctx["h_score"] > 0 or ctx["a_score"] > 0):
        return (
            f"🏁 منتهية: {ctx['home']} ({ctx['h_score']}-{ctx['a_score']}) {ctx['away']}\n"
            "⛔ القرار الدستوري: المباراة انتهت بالفعل — تجاهل الإشارة ولا تدخل عليها."
        )
    if not GEMINI_KEY:
        return (
            "⚠️ تنبيه تقني: مفتاح GEMINI_KEY غير مفعّل في إعدادات Vercel؛ "
            "فعّله لتشغيل المحلل الدستوري الديناميكي."
        )
    if not ctx["found"] and not ctx["real_odds"]:
        return (
            "⚠️ تنبيه الواقع الحي: المباراة غير مدرجة حالياً في جدول البث الحي أو اليومي (ESPN / Linebet).\n"
            "⛔ القرار الدستوري: يُمنع التحليل التخميني بدون بيانات حقيقية أو أودز رسمي.\n"
            "📌 المطلوب: أعد إرسال الإشارة الكاملة للبوت الخام متضمنة اسم البطولة وتوقيت المباراة."
        )
        
    learned_summary = _load_learned_weights_context()
    if learned_summary:
        ctx["self_learning_memory"] = learned_summary

    live_context_json = json.dumps(ctx, ensure_ascii=False, indent=2)
    user_message = (
        f"### 1. نص الإشارة الخام من البوت:\n{signal_text}\n\n"
        f"### 2. البيانات الحقيقية الحية المسحوبة من الملعب والأودز (ESPN / Linebet / Odds API):\n"
        f"{live_context_json}\n\n"
        f"### المطلوب:\n"
        f"طبق بروتوكول التحقيق العميق وفق دستورك الهندسي الكامل، واجرد واقع الملعب بالأرقام الحقيقية، "
        f"وأعطني قراراً أساسياً واحداً قاطعاً (85%) + البديل الثاني الآمن + توافرهما في Côté Sport و Linebet + المنجم الفرعي (15%) والتنبيه."
    )
    payload = {
        "systemInstruction": {"parts": [{"text": CONSTITUTIONAL_SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": user_message}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 4096,
        },
    }


    raw_body = json.dumps(payload).encode("utf-8")
    last_err = ""
    for url in _get_candidate_gemini_urls():
        for attempt in range(2):
            req = urllib.request.Request(
                url, data=raw_body, headers={"Content-Type": "application/json"}
            )
            try:
                with urllib.request.urlopen(req, timeout=55) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    answer = (
                        res.get("candidates", [{}])[0]
                        .get("content", {})
                        .get("parts", [{}])[0]
                        .get("text", "")
                        .strip()
                    )
                    if answer:
                        return answer
            except Exception as exc:
                last_err = str(exc)
                if ("503" in last_err or "timed out" in last_err.lower()) and attempt == 0:
                    continue
                if any(code in last_err for code in ("400", "404", "429", "503")) or "timed out" in last_err.lower():
                    break
                return f"⚠️ تعذر الاتصال بمحرك التحليل الحي حالياً: {last_err}"
    return f"⚠️ خوادم التحليل مشغولة لحظياً (أعد الإرسال بعد 15 ثانية): {last_err}"

def _load_learned_weights_context():
    if not (GIST_TOKEN and GIST_ID):
        return ""
    try:
        req = urllib.request.Request(
            f"{GIST_API_BASE}{GIST_ID}",
            headers={"Authorization": f"Bearer {GIST_TOKEN}", "User-Agent": "QuantEdge2027"},
        )
        with urllib.request.urlopen(req, timeout=4) as r:
            gdata = json.loads(r.read().decode("utf-8"))
        raw_w = (gdata.get("files") or {}).get("ai_learned_weights.json", {}).get("content", "")
        if not raw_w:
            return ""
        w = json.loads(raw_w)
        shield = w.get("drawdown_shield", 1.0)
        traps = ", ".join((w.get("trap_teams") or [])[:12])
        weak = ", ".join((w.get("weak_leagues") or [])[:10])
        gold = ", ".join((w.get("goldmine_edges") or [])[:10])
        return (
            f"Shield: {shield} | Goldmine Leagues: {gold or 'None'} | "
            f"Weak Leagues: {weak or 'None'} | Trap Teams: {traps or 'None'}"
        )
    except Exception:
        return ""


PIPELINE_SECRET = os.environ.get("PIPELINE_SECRET", "").strip()
MY_CHAT_ID = os.environ.get("MY_CHAT_ID", "").strip()


def _is_match_already_advised(home_name, away_name, stage="PRE", cur_score="", hours_window=18):
    if not (GIST_TOKEN and GIST_ID and home_name and away_name):
        return False
    h_key = _norm_ascii(home_name)[:6]
    a_key = _norm_ascii(away_name)[:6]
    if len(h_key) < 3 or len(a_key) < 3:
        return False
    try:
        req = urllib.request.Request(
            f"{GIST_API_BASE}{GIST_ID}",
            headers={"Authorization": f"Bearer {GIST_TOKEN}", "User-Agent": "QuantEdge2027"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            gdata = json.loads(r.read().decode("utf-8"))
            raw_hist = (gdata.get("files") or {}).get("advisor_history.json", {}).get("content", "")
            history = json.loads(raw_hist) if raw_hist else []
            cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_window)
            live_matches = []
            for item in history[:40]:
                ts_str = str(item.get("timestamp") or "").replace(" UTC", "")
                try:
                    dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                    if dt < cutoff:
                        continue
                except Exception:
                    pass
                sig_txt = str(item.get("signal") or "")
                ver_txt = str(item.get("verdict") or "")
                blob = _norm_ascii(f"{sig_txt} {ver_txt}")
                if h_key in blob and a_key in blob:
                    is_prev_live = any(k in sig_txt.lower() for k in ("مباشر", "رادار ذروة", "سرب المباشر", "live", "دقيقة"))
                    prev_stage = "LIVE" if is_prev_live else "PRE"
                    if stage == "PRE" and prev_stage == "PRE":
                        return True
                    if stage == "LIVE" and prev_stage == "LIVE":
                        live_matches.append((sig_txt, ver_txt))

            if stage == "LIVE" and live_matches:
                # Allow up to 2 LIVE cards ONLY if the match score changed since the first LIVE card
                if len(live_matches) >= 2:
                    return True
                prev_blob = f"{live_matches[0][0]} {live_matches[0][1]}"
                if cur_score and cur_score in prev_blob:
                    return True
    except Exception:
        pass
    return False




def send_telegram_reply(chat_id, text):
    if not ADVISOR_TG_TOKEN or not chat_id:
        return
    api_url = f"{TG_BASE}/bot{ADVISOR_TG_TOKEN}/sendMessage"
    payload = {"chat_id": chat_id, "text": text}
    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            resp.read()
    except Exception:
        pass


def send_telegram_photo(chat_id, png_bytes, caption=""):
    if not ADVISOR_TG_TOKEN or not chat_id or not png_bytes:
        return
    boundary = "----QuantEdgeBoundary2027"
    parts = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"chat_id\"\r\n\r\n{chat_id}\r\n".encode("utf-8"),
    ]
    if caption:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"caption\"\r\n\r\n{caption[:1000]}\r\n".encode("utf-8")
        )
    parts.append(
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"quantedge_card.png\"\r\nContent-Type: image/png\r\n\r\n".encode("utf-8")
        + png_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    body = b"".join(parts)
    api_url = f"{TG_BASE}/bot{ADVISOR_TG_TOKEN}/sendPhoto"
    req = urllib.request.Request(
        api_url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=14) as resp:
            resp.read()
    except Exception:
        pass


def _extract_card_fields(signal_text, ctx, reply_text):
    sig_low = str(signal_text or "").lower()
    rep_low = str(reply_text or "").lower()
    if "سرب" in signal_text or "swarm" in sig_low:
        theme = "GOLD"
    elif "طبي" in signal_text or "ركنيات" in signal_text or "بطاقات" in signal_text or "under" in rep_low:
        theme = "EMERALD"
    else:
        theme = "CYAN"

    # Extract all English market phrases from Gemini reply as smart fallback
    en_markets = []
    for ln in reply_text.splitlines():
        if any(k in ln.lower() for k in ("over", "under", "goals", "buts", "cards", "corners", "both teams", "double chance", "draw", "half", "win", "score", "shots", "booked", "penalty")):
            if "côté sport" not in ln.lower() and "linebet" not in ln.lower():
                cln = " ".join(re.findall(r"[A-Za-z0-9\.\-\+\(\)/&]+", re.sub(r"[*#`]", "", ln)))
                if len(cln) >= 6 and cln not in en_markets:
                    en_markets.append(cln)

    def _grab(markers, fallback_idx):
        for mk in markers:
            m = re.search(rf"{re.escape(mk)}[^\n:]*[:：]\s*([^\n]+)", reply_text)
            if m:
                en_only = " ".join(re.findall(r"[A-Za-z0-9\.\-\+\(\)/&]+", re.sub(r"[*#`]", "", m.group(1))))
                if len(en_only) >= 5:
                    return en_only
            m2 = re.search(rf"{re.escape(mk)}[^\n]*\n+\s*([^\n]+)", reply_text)
            if m2:
                en_only = " ".join(re.findall(r"[A-Za-z0-9\.\-\+\(\)/&]+", re.sub(r"[*#`]", "", m2.group(1))))
                if len(en_only) >= 5:
                    return en_only
        return en_markets[fallback_idx] if len(en_markets) > fallback_idx else ""

    if ctx.get("is_live"):
        st_clean = f"LIVE {ctx.get('minute', 0)}' | {ctx.get('h_score', 0)} - {ctx.get('a_score', 0)}"
    else:
        ko_m = re.search(r"(\d{2}/\d{2}\s+\d{2}:\d{2}|\d{2}:\d{2}\s*UTC)", str(signal_text))
        ko_str = ko_m.group(1) if ko_m else "SCHEDULED"
        st_clean = f"PRE-MATCH | {ko_str}"

    raw_prim = _grab(["القرار الدستوري الحاسم", "القرار الأساسي", "القرار الحاسم"], 0)
    primary = raw_prim if len(raw_prim) >= 8 else "Total Over 1.5 Goals"
    secondary = _grab(["البديل الثاني الآمن", "البديل الثاني", "البديل الآمن"], 1) or "2nd Half - Total Over 0.5 Goals"
    goldmine = _grab(["المنجم الفرعي", "منجم الأودز المرتفع", "المنجم"], 2) or "Multi-Goals: 2-3 Buts"
    morocco = " | ".join(re.findall(r"(?:Côté Sport|Cote Sport|Linebet)[^\n]+", reply_text)[:2]) or "Cote Sport (MDJS) & Linebet"


    return {
        "theme": theme,
        "event_id": ctx.get("event_id", ""),
        "home": ctx.get("home") or "Home Club",
        "away": ctx.get("away") or "Away Club",
        "league": ctx.get("league") or "QUANTEDGE 2027",
        "status_line": st_clean,
        "primary_pick": primary,
        "secondary_pick": secondary,
        "goldmine_pick": goldmine,
        "morocco_avail": morocco,
    }


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {
                    "status": "ok",
                    "engine": "Dynamic Constitutional AI Advisor 2027 (Deep Investigator + Visual Card)",
                    "gemini_active": bool(GEMINI_KEY),
                    "private_feed_active": bool(MY_CHAT_ID and PIPELINE_SECRET),
                },
                ensure_ascii=False,
            ).encode("utf-8")
        )

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8")
            update = json.loads(raw) if raw else {}

            # 1. Automated Raw Bot Pipeline -> Deduplicated Private Visual Card
            if "pipeline_secret" in update:
                if not PIPELINE_SECRET or update.get("pipeline_secret") != PIPELINE_SECRET:
                    self.send_response(403)
                    self.end_headers()
                    return
                raw_sig = str(update.get("raw_signal") or "").strip()
                if raw_sig and MY_CHAT_ID:
                    ctx = fetch_verified_match_context(raw_sig)
                    if not ctx["home"] or not ctx["away"]:
                        for ln in raw_sig.splitlines():
                            if " vs " in ln.lower() or "\U0001F19A" in ln:
                                cln = re.sub(r"[^A-Za-z0-9\s\-\.]", " ", ln.replace("\U0001F19A", " vs ").split("|")[0])
                                pts = re.split(r"\s+vs\s+", cln, flags=re.IGNORECASE)
                                if len(pts) >= 2:
                                    ctx["home"] = ctx["home"] or pts[0].strip()[:26]
                                    ctx["away"] = ctx["away"] or pts[1].strip()[:26]
                                    break
                    cur_stage = "LIVE" if (ctx.get("is_live") or "رادار ذروة" in raw_sig or "مباشر" in raw_sig) else "PRE"
                    live_score_str = f"{ctx.get('h_score', 0)}-{ctx.get('a_score', 0)}" if ctx.get("is_live") else ""
                    if _is_match_already_advised(ctx["home"], ctx["away"], stage=cur_stage, cur_score=live_score_str, hours_window=18):
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.end_headers()
                        self.wfile.write(b'{"ok":true,"dedup_gist":true}')
                        return
                    if not ctx["found"] and not ctx["real_odds"]:
                        ctx["found"] = True
                        ctx["status_text"] = f"QUANTEDGE SIGNAL: {ctx['home']} vs {ctx['away']}"
                    if not ctx["is_finished"]:
                        reply = analyze_with_dynamic_gemini(raw_sig, ctx)
                        _save_decision_to_gist(raw_sig, reply)
                        is_rejected = any(w in reply for w in ("NO BET", "تجاهل الصفقة", "غير مدرجة", "انتهت بالفعل", "يُمنع التحليل"))
                        if not is_rejected:
                            try:
                                from api.card_renderer import render_quantedge_card
                                cdata = _extract_card_fields(raw_sig, ctx, reply)
                                png = render_quantedge_card(cdata)
                                send_telegram_photo(MY_CHAT_ID, png, caption="")
                                send_telegram_reply(MY_CHAT_ID, reply)
                            except Exception:
                                send_telegram_reply(MY_CHAT_ID, reply)

                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(b'{"ok":true,"pipeline":true}')
                return

            # 2. Manual Telegram Chat -> Template Setup + Deep Investigation
            msg = update.get("message") or update.get("edited_message") or {}
            chat_id = (msg.get("chat") or {}).get("id")
            text = str(msg.get("text") or "").strip()
            cap_txt = str(msg.get("caption") or "").strip()
            photos = msg.get("photo") or []
            doc_obj = msg.get("document") or {}

            uploaded_fid = ""
            if photos:
                uploaded_fid = photos[-1].get("file_id", "")
            elif str(doc_obj.get("mime_type") or "").startswith("image/"):
                uploaded_fid = doc_obj.get("file_id", "")

            if chat_id and uploaded_fid:
                _RECENT_SIGNALS[f"LAST_IMG:{chat_id}"] = uploaded_fid

            is_tpl_cmd = ("/template" in cap_txt.lower()) or ("/template" in text.lower())
            if chat_id and is_tpl_cmd:
                target_fid = uploaded_fid or _RECENT_SIGNALS.get(f"LAST_IMG:{chat_id}", "")
                g_tok = re.sub(r"\s+", "", os.environ.get("GIST_TOKEN") or "")
                g_id = re.sub(r"\s+", "", os.environ.get("GIST_ID") or "")
                if not target_fid:
                    send_telegram_reply(chat_id, "📌 أرسل صورة القالب الفاخرة أولاً أو أرفقها مع كلمة /template")
                elif not (g_tok and g_id):
                    send_telegram_reply(chat_id, "⚠️ أضف GIST_ID و GIST_TOKEN في إعدادات Vercel أولاً.")
                else:
                    try:
                        p_load = {"files": {"quantedge_tpl_id.txt": {"content": target_fid}}}
                        p_req = urllib.request.Request(
                            f"{GIST_API_BASE}{g_id}",
                            data=json.dumps(p_load).encode("utf-8"),
                            headers={"Authorization": f"Bearer {g_tok}", "User-Agent": "QuantEdge2027", "Content-Type": "application/json"},
                            method="PATCH",
                        )
                        with urllib.request.urlopen(p_req, timeout=8) as pr:
                            pr.read()
                        send_telegram_reply(chat_id, "✅ تم تثبيت القالب البصري الفاخر بنجاح في السحابة!")
                    except Exception as te:
                        send_telegram_reply(chat_id, f"⚠️ تعذر حفظ القالب في Gist: {te}")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')
                return

            if chat_id and text:
                if text.startswith("/start"):
                    reply = (
                        "\u2696\uFE0F أهلاً بك في المستشار الهندسي الدستوري الحي (2027).\n"
                        "حوّل لي أي إشارة من البوت الخام وسأحللها وأرسم لك بطاقتها البصرية الفاخرة فوراً."
                    )
                    send_telegram_reply(chat_id, reply)
                else:
                    now_ts = datetime.now(timezone.utc).timestamp()
                    sig_key = f"{chat_id}:{hash(text)}"
                    if sig_key in _RECENT_SIGNALS and (now_ts - _RECENT_SIGNALS[sig_key]) < 90:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json; charset=utf-8")
                        self.end_headers()
                        self.wfile.write(b'{"ok":true,"dedup":true}')
                        return
                    _RECENT_SIGNALS[sig_key] = now_ts

                    ctx = fetch_verified_match_context(text)
                    reply = analyze_with_dynamic_gemini(text, ctx)
                    _save_decision_to_gist(text, reply)
                    is_rejected = any(w in reply for w in ("يُمنع التحليل", "تجاهل الإشارة", "غير مدرجة", "انتهت بالفعل"))
                    if not ctx["is_finished"] and not is_rejected and (ctx["found"] or ctx["real_odds"]):
                        try:
                            from api.card_renderer import render_quantedge_card
                            cdata = _extract_card_fields(text, ctx, reply)
                            png = render_quantedge_card(cdata)
                            send_telegram_photo(chat_id, png, caption="")
                            send_telegram_reply(chat_id, reply)
                        except Exception:
                            send_telegram_reply(chat_id, reply)
                    else:
                        send_telegram_reply(chat_id, reply)
        except Exception as exc:
            try:
                if "chat_id" in locals() and chat_id:
                    send_telegram_reply(chat_id, f"\u26A0\uFE0F تنبيه تقني في المستشار: {exc}")
            except Exception:
                pass

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')









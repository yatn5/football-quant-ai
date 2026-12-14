from http.server import BaseHTTPRequestHandler
import json
import os
import re
import base64
import urllib.request
import urllib.parse

ADVISOR_TG_TOKEN = os.environ.get("ADVISOR_TG_TOKEN", "").strip()
ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "").strip()
TG_BASE = "".join(["https://", "api.", "telegram.org", "/bot"])

BANNED_KEYWORDS = (
    "ncaa", "college", "u17", "u18", "u19", "u20", "u21",
    "youth", "friendly", "womens", "women"
)

CUP_KEYWORDS = (
    "cup", "copa", "pokal", "trophy", "final stage",
    "playoff", "knockout", "semifinals", "round of 16",
    "كأس", "خروج المغلوب", "تصفيات"
)

TRAP_LEAGUES = (
    "scottish", "premiership", "serie b", "sampdoria",
    "اسكتلندي", "سامبدوريا"
)

OPEN_GOAL_LEAGUES = (
    "eredivisie", "keuken", "bundesliga", "eliteserien",
    "superliga", "ligue 2", "هولند", "ألمان", "نرويج", "دنمارك"
)

MAJOR_VAR_LEAGUES = (
    "champions", "europa", "conference", "premier league", "epl",
    "laliga", "la liga", "serie a", "bundesliga", "ligue 1"
)

LATIN_ARAB_LEAGUES = (
    "brazil", "brasileir", "argentin", "liga mx", "mexican",
    "colombian", "bolivian", "saudi", "roshn",
    "برازيل", "أرجنتين", "مكسيك", "كولومبي", "بوليفي", "سعودي"
)

STOP_WORDS = {
    "fc", "afc", "cf", "sc", "ac", "as", "cd", "ud", "rc",
    "real", "club", "inter", "sporting", "athletic", "atletico",
    "united", "city", "town", "rovers", "albion", "olympique",
    "live", "total", "over", "under", "asian", "goals", "cards",
    "yellow", "corners", "player", "sot", "linebet", "cote", "sport",
    "goalscorer", "anytime", "review", "match", "yes", "penalty"
}
def _clean_tokens(text):
    words = re.findall(r"[A-Za-zÀ-ÿ]{3,}", text.lower())
    return [w for w in words if w not in STOP_WORDS]


def _extract_teams_from_signal(text):
    """استخراج طرفي المباراة بدقة لمنع الخلط بين المباريات"""
    for line in text.splitlines():
        if "🆚" in line or " vs " in line.lower():
            clean_line = re.sub(r"[⚽⚔️🏆⏰📊🎰🇲🇦⚡🔥🛡️🟨🚩🌊🦈💎🎯📺🚑]", "", line)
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


def _teams_match_strict(h_toks, a_toks, ev_home, ev_away):
    """مطابقة صارمة تشترط تطابق الفريقين معاً لمنع أي خطأ"""
    eh = ev_home.lower()
    ea = ev_away.lower()
    if not h_toks:
        return False
    if a_toks:
        h_ok = any(t in eh for t in h_toks) and any(t in ea for t in a_toks)
        rev_ok = any(t in ea for t in h_toks) and any(t in eh for t in a_toks)
        return h_ok or rev_ok
    return any(t in eh or t in ea for t in h_toks)


def fetch_verified_match_context(signal_text):
    """يجلب الحالة اللحظية الدقيقة من ESPN + الأودز الحقيقي من Linebet والبورصة"""
    h_toks, a_toks = _extract_teams_from_signal(signal_text)
    ctx = {
        "found": False,
        "status_text": "ما قبل البث (أو غير مدرجة حالياً)",
        "is_live": False,
        "minute": 0,
        "h_score": 0,
        "a_score": 0,
        "league": "",
        "home": "",
        "away": "",
        "is_cup": False,
        "is_trap_league": False,
        "is_open_league": False,
        "is_major_var": False,
        "is_latin_arab": False,
        "real_odds": {}
    }

    min_m = re.search(r"د(\d+)", signal_text) or re.search(r"(\d+)'", signal_text)
    if min_m:
        ctx["minute"] = int(min_m.group(1))
        
    score_m = re.search(r"\((\d+)\)\s*🆚\s*\((\d+)\)", signal_text)
    if score_m:
        ctx["h_score"] = int(score_m.group(1))
        ctx["a_score"] = int(score_m.group(2))

    # 1. جلب بيانات المباراة الحقيقية من ESPN Scoreboard
    try:
        espn_url = base64.b64decode(
            "aHR0cHM6Ly9zaXRlLmFwaS5lc3BuLmNvbS9hcGlzL3NpdGUvdjIvc3BvcnRzL3NvY2Nlci9hbGwvc2NvcmVib2FyZA=="
        ).decode()
        req = urllib.request.Request(espn_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read().decode("utf-8"))

        for ev in data.get("events", []):
            comp = (ev.get("competitions") or [{}])[0]
            competitors = comp.get("competitors") or []
            if len(competitors) < 2:
                continue
            h_obj = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
            a_obj = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])
            ev_home = h_obj.get("team", {}).get("displayName", "")
            ev_away = a_obj.get("team", {}).get("displayName", "")
            lg_slug = str(ev.get("season", {}).get("slug", "")).replace("-", " ").title()

            if any(b in f"{ev_home} {ev_away} {lg_slug}".lower() for b in BANNED_KEYWORDS):
                continue

            if _teams_match_strict(h_toks, a_toks, ev_home, ev_away):
                state = ev.get("status", {}).get("type", {}).get("state", "")
                detail = ev.get("status", {}).get("type", {}).get("detail", "")
                clock = str(ev.get("status", {}).get("displayClock", ""))
                m_dig = re.sub(r"\D", "", clock.split("+")[0])
                live_min = int(m_dig) if m_dig else ctx["minute"]

                h_sc = int(h_obj.get("score") or 0)
                a_sc = int(a_obj.get("score") or 0)
                ctx["found"] = True
                ctx["home"] = ev_home
                ctx["away"] = ev_away
                ctx["league"] = lg_slug
                ctx["h_score"] = h_sc
                ctx["a_score"] = a_sc
                if state == "in":
                    ctx["is_live"] = True
                    ctx["minute"] = live_min if live_min > 0 else ctx["minute"]
                    ctx["status_text"] = f"مباشر الآن: {ev_home} ({h_sc}-{a_sc}) {ev_away} | {detail}"
                elif state == "post":
                    ctx["status_text"] = f"منتهية: {ev_home} ({h_sc}-{a_sc}) {ev_away}"
                else:
                    ctx["status_text"] = f"ما قبل البث: {ev_home} vs {ev_away} ({detail})"
                break
    except Exception:
        pass

    # 2. جلب الأودز الحقيقي من Linebet Feed (مباشر + قبل البث)
    try:
        for mode in ("1", "4"):
            lb_host = base64.b64decode(
                "aHR0cHM6Ly9saW5lYmV0LmNvbS9MaW5lRmVlZC9HZXQxXzJfeHBvcnQ="
            ).decode()
            q = urllib.parse.urlencode({
                "sports": "1", "count": "250", "lng": "en", "tf": "2200000", "tz": "0", "mode": mode
            })
            req = urllib.request.Request(f"{lb_host}?{q}", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
                lb_data = json.loads(r.read().decode("utf-8"))
            for item in lb_data.get("Value") or []:
                o1 = str(item.get("O1") or "")
                o2 = str(item.get("O2") or "")
                if _teams_match_strict(h_toks, a_toks, o1, o2):
                    if not ctx["league"]:
                        ctx["league"] = str(item.get("L") or "")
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
                            ctx["real_odds"][f"Over_{pt}"] = coef
                        elif t_code == 10 and pt is not None and coef > 1.01:
                            ctx["real_odds"][f"Under_{pt}"] = coef
                    if ctx["real_odds"]:
                        break
            if ctx["real_odds"]:
                break
    except Exception:
        pass

    # 3. جلب سعر البورصة المرجعي من The Odds API كدعم إضافي
    if not ctx["real_odds"] and ODDS_API_KEY:
        try:
            odds_host = base64.b64decode(
                "aHR0cHM6Ly9hcGkudGhlLW9kZHMtYXBpLmNvbS92NC9zcG9ydHMvdXBjb21pbmcvb2Rkcw=="
            ).decode()
            q = urllib.parse.urlencode({
                "apiKey": ODDS_API_KEY, "regions": "eu", "markets": "h2h,totals", "oddsFormat": "decimal"
            })
            req = urllib.request.Request(f"{odds_host}?{q}", headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=5) as r:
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

    full_blob = f"{signal_text} {ctx['league']} {ctx['home']} {ctx['away']}".lower()
    ctx["is_cup"] = any(k in full_blob for k in CUP_KEYWORDS)
    ctx["is_trap_league"] = any(k in full_blob for k in TRAP_LEAGUES)
    ctx["is_open_league"] = any(k in full_blob for k in OPEN_GOAL_LEAGUES)
    ctx["is_major_var"] = any(k in full_blob for k in MAJOR_VAR_LEAGUES)
    ctx["is_latin_arab"] = any(k in full_blob for k in LATIN_ARAB_LEAGUES)
    return ctx


def _format_odds_line(real_odds):
    if not real_odds:
        return "💰 السعر الحي: قيد التحديث (تحقق من عتبة 1.75 في Linebet)"
    parts = []
    for k in ("W1", "X", "W2"):
        if k in real_odds:
            parts.append(f"{k}: {real_odds[k]}")
    for k, v in real_odds.items():
        if k.startswith(("Over_", "Under_")) and len(parts) < 5:
            parts.append(f"{k.replace('_', ' ')}: {v}")
    return "💰 الأسعار الحقيقية المرصودة: " + " | ".join(parts)
def apply_constitution(text):
    low = text.lower()
    ctx = fetch_verified_match_context(text)
    minute = ctx["minute"]
    h_sc = ctx["h_score"]
    a_sc = ctx["a_score"]
    tot_goals = h_sc + a_sc
    odds_map = ctx["real_odds"]
    odds_banner = _format_odds_line(odds_map)
    lg_label = f" | 🏆 {ctx['league']}" if ctx["league"] else ""

    # تنبيهات الفيتو الأحمر وتصنيف الدوريات
    notes = []
    if ctx["is_cup"]:
        notes.append("🛑 فيتو كأس/خروج مغلوب: ممنوع ركلات الجزاء وخط Over 2.0.")
    if ctx["is_trap_league"]:
        notes.append("🛑 دوري فخ (مغلق دفاعياً): ممنوع الأهداف قبل البث؛ التزم بالسقف العكسي.")
    if ctx["is_latin_arab"] and not ctx["is_live"]:
        notes.append("⚠️ دوري لاتيني/عربي: يُفضل اللعب فيه مباشراً فقط (فوكر-بلانك / ركنيات).")
    if ctx["is_open_league"]:
        notes.append("🔥 منجم أهداف مفتوح: مثالي لـ Total Over 1.5 (د15') و Multi-Goals 3-4.")
    extra_notes = ("\n" + "\n".join(notes)) if notes else ""

    # 1. السرب المركب (فك الدمج الإجباري + المنجم الفرعي)
    if "سرب" in text or "swarm" in low or "2-2+" in text or ("تعادل" in text and "بطاق" in text):
        if "الضيف" in text and "ركني" in text:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: سرب مركب (ضيف + ركنيات) — فك الدمج إجباري (دقة 86%).\n"
                f"🎯 الخيار الآمن (85% رصيد): Away Team Corners Over 3.5 / 4.5 (احذف فوز الضيف تماماً)\n"
                f"💎 المنجم الفرعي (15% نصف وحدة): Away Team Over 5.5 / 6.5 Corners أو Away To Score in 2nd Half{extra_notes}"
            )
        if "2-2+" in text or "هدفين أو أكثر" in text:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: سرب مهرجان الأهداف — فك الدمج إجباري (دقة 85%).\n"
                f"🎯 الخيار الآمن (85% رصيد): Both Teams To Score - Yes (GG) أو Total Over 2.5\n"
                f"💎 المنجم الفرعي (15% نصف وحدة): Total Over 3.5 Goals (بدون اشتراط 2-2){extra_notes}"
            )
         if "46" in text or "first goal time" in low:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: سرب التوقيت المتأخر (تحفظ شوط أول وانفجار في الثاني).\n"
                f"🎯 الخيار الآمن (85% رصيد): 2nd Half - Total Over 0.5 Goals (أو Total Over 1.5 عند د15')\n"
                f"💎 المنجم الفرعي (15% نصف وحدة): Highest Scoring Half: 2nd Half أو Half-Time Draw (X){extra_notes}"
            )


        if "ريمونتادا" in text or "comeback" in low:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: سرب الريمونتادا الحية (د{minute}').\n"
                f"🎯 الخيار الآمن (85% رصيد): Home Team Over 1.5 Goals أو Double Chance 1X\n"
                f"💎 المنجم الفرعي (15% نصف وحدة): Home To Win 2nd Half - Yes (أو Home Win From Behind){extra_notes}"
            )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: سرب التعادل والبطاقات — فك الدمج إجباري (دقة 84%).\n"
            f"🎯 الخيار الآمن (85% رصيد): Yellow Cards Over 2.5 أو Both Teams To Score (GG)\n"
            f"💎 المنجم الفرعي (15% نصف وحدة): Half-Time Draw (X) أو HT/FT: X/1 or X/2{extra_notes}"
        )

    # 2. تقنية الفيديو VAR
    if re.search(r"\bvar\b", low) or "فيديو" in text:
        second_tier = any(k in low or k in ctx["league"].lower() for k in ["championship", "2. bundesliga", "serie b", "ligue 2", "laliga 2"])
        if second_tier or not ctx["is_major_var"]:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: إشارة VAR في بطولة غير كبرى/درجة ثانية (حظر سوق VAR).\n"
                f"🎯 الخيار الآمن (85% رصيد): Both Teams To Score - Yes (GG) (دقة 100%)\n"
                f"💎 المنجم الفرعي: Total Over 2.5 Goals{extra_notes}"
            )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: إشارة VAR في بطولة كبرى معتمدة.\n"
            f"🎯 الخيار الآمن (85% رصيد): VAR Review - Yes (بشرط أودز > 1.75)\n"
            f"💎 المنجم الفرعي (15% نصف وحدة): Penalty Awarded OR Red Card - Yes (أو Goal Disallowed - Yes){extra_notes}"
        )

    # 3. البطاقات الحية (اختيار ذكي بين Over و Under حسب الدقيقة والأودز 1.75)
    if "بطاق" in text or "cards" in low or "cartons" in low:
        if minute >= 58 or minute == 0:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: بطاقات حية (د{minute if minute else '58+'}) — ارتداد وتهدئة الحكم (دقة 94%).\n"
                f"🎯 الخيار الآمن (Under): Yellow Cards - Total Under 5.5 (أودز >= 1.35)\n"
                f"⚡ البديل الهجومي (Over): إذا لم تصدر البطاقة الثالثة بعد وأودز Over 2.5 < 1.75 ادخل Over 2.5.\n"
                f"💎 المنجم الفرعي (15% نصف وحدة): Red Card in Match - Yes (إذا النتيجة تعادل أو ديربي){extra_notes}"
            )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: بطاقات حية مبكرة (د{minute}) — قاعدة عتبة الأودز 1.75.\n"
            f"🎯 الخيار الآمن: إذا أودز Over 2.5 < 1.75 العب Over 2.5؛ وإلا اقلب عكسياً إلى Yellow Cards Under 6.5.\n"
            f"💎 المنجم الفرعي: Penalty OR Red Card - Yes{extra_notes}"
        )

    # 4. الركنيات الحية (موازنة ذكية بين الاختراق السريع -1.5 والسقف العكسي +1.5)
    if "ركني" in text or "corners" in low:
        line_m = re.search(r"(\d+\.5)", text)
        line_val = float(line_m.group(1)) if line_m else 9.5
        step_down_over = round(line_val - 1.5, 1)
        reverse_under = round(line_val + 1.5, 1)
        if minute >= 66:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: ركنيات متأخرة (د{minute}') — تجميد العداد والتبديلات (دقة 91%).\n"
                f"🎯 الخيار الآمن (Under): Asian Corners Under {reverse_under} (أودز >= 1.40)\n"
                f"💎 المنجم الفرعي: Goal Scored by Header - Yes{extra_notes}"
            )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: ركنيات حية (د{minute if minute else '45'}' | خط البوت {line_val}) — قرار مزدوج (دقة 91%).\n"
            f"🎯 الخيار الآمن (Over السريع): Corners Over {step_down_over} (نزول 1.5 خط للربح السريع قبل د75')\n"
            f"🛡️ الخيار العكسي (Under إذا أودز Over ضعيف): Asian Corners Under {reverse_under}\n"
            f"💎 المنجم الفرعي (أودز 2.75+): Goal Scored by Header - Yes (أو Race to 9 Corners للمهاجم){extra_notes}"
        )
    # 5. فوكر-بلانك والقناص المتأخر (قرار Over / Under حسب السكور والأودز 1.75)
    if "فوكر" in text or "fokker" in low or "قناص" in text or "القاتلة" in text:
        next_over = round(tot_goals + 0.5, 1)
        safe_under = round(tot_goals + 1.5, 1)
        over_price = odds_map.get(f"Over_{next_over}")
        price_verdict = (
            f"سعر Over {next_over} الحقيقي هو {over_price} "
            + ("(✅ مقبول <= 1.75 — ادخل Over فوراً)" if over_price <= 1.75 else "(🛑 مرتفع > 1.75 — ممنوع الطردي، اقلب Under)")
            if over_price else "تحقق من Linebet: إذا أودز Over +0.5 <= 1.75 ادخل Over؛ وإذا > 1.75 العب Under +1.5"
        )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: ضغط متأخر / فوكر-بلانك (د{minute if minute else '70'}' | السكور {h_sc}-{a_sc}).\n"
            f"📊 قرار السعر الذكي: {price_verdict}\n"
            f"🎯 الخيار الآمن (85% رصيد): Total Over {next_over} (أودز <= 1.75) أو Total Under {safe_under} (أودز > 1.75)\n"
            f"💎 المنجم الفرعي (15% نصف وحدة): Goal in Injury Time (90'+) - Yes (أو Substitute To Score - Yes)\n"
            f"🛑 قاعدة عدم المطاردة: إذا سُجل هدف في نفس دقيقة الإشارة تجاوز المباراة فوراً.{extra_notes}"
        )

            # 6. اللاعبون والتسديدات والهدافين
    if "player_" in low or "كومبو تسديدات" in text or "تسديدات المؤطرة" in text or "هداف" in text or "goalscorer" in low or "👤" in text:
        if "هداف" in text or "scorer" in low:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"⚖️ الحكم الدستوري: سوق الهدافين (يُعتمد حصرياً في اليويفا والـ 5 الكبرى).\n"
                f"🎯 الخيار الآمن (نصف وحدة): Anytime Goalscorer - Yes\n"
                f"💎 المنجم الفرعي (أودز 3.20+): Player To Score in 1st Half - Yes (المهاجمون يضربون مبكراً قبل الاستبدال في د61'-66'){extra_notes}"
            )
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"⚖️ الحكم الدستوري: تسديدات اللاعبين — حماية من فخ التبديل في د65' (دقة 91%).\n"
            f"🎯 الخيار الآمن (85% رصيد): Player Shots on Target: Over 0.5 (تسديدة واحدة فقط — احذف Over 1.5 نهائياً)\n"
            f"💎 المنجم الفرعي (15% نصف وحدة): Player To Score Or Assist - Yes{extra_notes}"
        )

    # 7. الطاقم الطبي وركلات الجزاء
    if "طبي" in text or "medical" in low:
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"⚖️ الحكم الدستوري: إشارة الطاقم الطبي — لا تراهن على الطاقم الطبي!\n"
            f"🎯 التحويل الذكي: 1st Half - Total Under 1.5 Goals (أو Total Corners Under بسبب التوقفات وموت الإيقاع){extra_notes}"
        )

    if "جزاء" in text or "penalty" in low:
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: إنذار ركلة جزاء — توسيع نطاق الاحتمال.\n"
            f"🎯 الخيار الآمن (85% رصيد): 2nd Half - Total Over 1.5 Goals\n"
            f"💎 المنجم الفرعي (15% نصف وحدة): Penalty Awarded OR Red Card - Yes{extra_notes}"
        )
    # 7.5 إشارة هدف الشوط الأول (1st Half - القوانين الثلاثة الموثقة)
    if "الشوط الأول" in text or "1st half" in low or "1ère mi-temps" in low:
        if "under" in low or "أقل من" in text:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: حظر إغلاق الشوط الأول (Under 1.5 يفشل دائماً في رادارك).\n"
                f"🎯 التحويل الذكي (85% رصيد): Total Over 1.5 Goals للمباراة كاملة (أو 1st Half Over 0.5 إذا ما زالت 0-0){extra_notes}"
            )
        if tot_goals == 0 and minute >= 24:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: فيتو الشوط الأول الميت (د{minute}' والنتيجة 0-0).\n"
                f"🛑 القرار: ألغِ الشوط الأول فوراً ولا تراهن عليه!\n"
                f"🎯 البديل الذكي: انتظر الاستراحة والعب 2nd Half - Total Over 0.5 Goals.{extra_notes}"
            )
        if "0.5" in text and tot_goals == 0:
            return (
                f"🏟️ {ctx['status_text']}{lg_label}\n"
                f"{odds_banner}\n"
                f"⚖️ الحكم الدستوري: هدف الشوط الأول المبكر (دقة 100% في السجلات).\n"
                f"🎯 الخيار الآمن (85% رصيد): 1st Half - Total Over 0.5 Goals (بشرط أودز >= 1.50){extra_notes}"
            )
        next_ft_over = round(tot_goals + 0.5, 1)
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: إشارة الشوط الأول الحية (د{minute}' | السكور {h_sc}-{a_sc}) — حماية من ضيق وقت الشوط الأول.\n"
            f"🎯 الخيار الآمن (95% نجاح): Total Over {next_ft_over} (للمباراة كاملة) أو 2nd Half - Total Over 0.5 Goals\n"
            f"💎 المنجم الفرعي (في الهولندي والألماني فقط): 1st Half - Total Over {next_ft_over}{extra_notes}"
        )
    # 8. الخط الآسيوي والأهداف (قبل البث والمباشر — قرار ذكي بين Over و Under)
    if ctx["is_live"] and tot_goals >= 3 and minute <= 52 and abs(h_sc - a_sc) >= 3 and not ctx["is_open_league"] and "هوكس" not in text:
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: قانون تشبع الشوط الأول (تقدم عريض {h_sc}-{a_sc} مبكراً).\n"
            f"🎯 الخيار الآمن (Under): 2nd Half - Total Under 1.5 Goals (دقة 88% لأن الفائز يهدئ اللعب)\n"
            f"🛑 تحذير: تجنب الخط الآسيوي المرتفع Over 4.0 / 5.0 هنا.{extra_notes}"
        )

    if ctx["is_live"] and tot_goals >= 4:
        return (
            f"🏟️ {ctx['status_text']}{lg_label}\n"
            f"{odds_banner}\n"
            f"⚖️ الحكم الدستوري: قاعدة السقف الإضافي بعد 4 أهداف حية.\n"
            f"🎯 الخيار الآمن (Under): Total Under 5.5 Goals (أو Under {tot_goals + 1.5}){extra_notes}"
        )

    w1_odds = odds_map.get("W1")
    home_fav_note = (
        f"\n🔥 المضيف مرشح قوي بأودز {w1_odds} (< 1.85): خيار Home Team Over 1.5 Goals ممتاز بأودز ~1.85!"
        if (w1_odds and w1_odds < 1.85 and not ctx["is_cup"]) else ""
    )
    return (
        f"🏟️ {ctx['status_text']}{lg_label}\n"
        f"{odds_banner}\n"
        f"⚖️ الحكم الدستوري: خط الأهداف الآسيوي (دقة 90.5%).\n"
        f"🎯 الخيار الآمن (85% رصيد): انتظر الدقيقة 15'-20' (0-0 مع 3 تسديدات) والعب Total Over 1.5 Goals (أودز 1.75+) أو Asian Total Over 2.0{home_fav_note}\n"
        f"💎 المنجم الفرعي (15% نصف وحدة): Total Goals: 3 or 4 (Multi-Goals 3-4) أو 1st Half Over 1.5 (في الهولندي والألماني)\n"
        f"🛑 فيتو د25': إذا وصلت د25' والنتيجة 0-0 والتسديدات على المرمى <= 1 ألغِ المباراة فوراً.{extra_notes}"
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
        self.wfile.write(b"Constitutional Smart Advisor 100% LIVE!")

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

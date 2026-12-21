from http.server import BaseHTTPRequestHandler
import json
import os
import re
import base64
import unicodedata
import urllib.request
import urllib.parse

ADVISOR_TG_TOKEN = os.environ.get("ADVISOR_TG_TOKEN", "").strip()
ODDS_API_KEY = os.environ.get("ODDS_API_KEY", "").strip()
GEMINI_KEY = os.environ.get("GEMINI_KEY", "").strip()
TG_BASE = base64.b64decode("aHR0cHM6Ly9hcGkudGVsZWdyYW0ub3Jn").decode()


BANNED_KEYWORDS = (
    "ncaa", "college", "u17", "u18", "u19", "u20", "u21",
    "youth", "friendly", "womens", "women"
)

CUP_KEYWORDS = (
    "cup", "copa", "pokal", "trophy", "final stage",
    "playoff", "knockout", "beker", "coupe", "coppa",
    "كأس", "خروج المغلوب", "نهائي", "تصفيات"
)

TRAP_LEAGUES = (
    "scottish", "premiership", "serie b", "south african",
    "sampdoria", "اسكتلندي", "سامبدوريا", "جنوب أفريقي"
)

TACTICAL_2_3_LEAGUES = (
    "serie a", "ligue 1", "primeira", "portuguese",
    "saudi", "roshn", "الإيطالي", "الفرنسي", "البرتغالي", "السعودي"
)

ATTACKING_GOALS_LEAGUES = (
    "eredivisie", "keuken", "bundesliga", "2. bundesliga",
    "ligue 2", "eliteserien", "superliga", "هولندي", "ألماني", "نرويجي", "دنماركي"
)

EURO_SAUDI_MED_LEAGUES = (
    "premier league", "epl", "championship", "laliga", "la liga",
    "serie a", "bundesliga", "ligue 1", "ligue 2", "eredivisie",
    "primeira", "pro league", "super lig", "champions", "europa",
    "conference", "saudi", "roshn", "الإنجليزي", "الإسباني",
    "الإيطالي", "الألماني", "الفرنسي", "الهولندي", "التركي", "السعودي"
)

VAR_APPROVED_LEAGUES = (
    "premier league", "epl", "laliga", "la liga", "serie a",
    "bundesliga", "ligue 1", "champions", "europa", "conference",
    "saudi", "roshn", "السعودي", "روشن", "الأبطال", "الأوروبي"
)

UEFA_CUPS_ONLY = (
    "champions", "europa", "conference", "الأبطال", "الأوروبي", "المؤتمر"
)

STOP_WORDS = {
    "fc", "afc", "cf", "sc", "ac", "as", "cd", "ud", "rc",
    "real", "club", "inter", "sporting", "athletic", "atletico",
    "united", "city", "town", "rovers", "albion", "olympique",
    "live", "total", "over", "under", "asian", "goals", "cards",
    "yellow", "corners", "player", "sot", "linebet", "cote", "sport"
}


def _norm_ascii(text):
    nfkd = unicodedata.normalize("NFKD", str(text or ""))
    return "".join([c for c in nfkd if not unicodedata.combining(c)]).lower()


RESERVE_MARKERS = {"ii", "iii", "reserves", "reserve", "u18", "u19", "u20", "u21", "u23", "women", "womens", "femenil", "fem"}

def _clean_tokens(text):
    words = re.findall(r"[a-z0-9]{2,}", _norm_ascii(text))
    return [w for w in words if w not in STOP_WORDS and len(w) >= 3]



def _extract_teams_from_signal(text):
    for line in text.splitlines():
        if "🆚" in line or " vs " in line.lower():
            clean_line = re.sub(r"[⚽🛡️🚩🟨🔥⚡🌊🦈💎📺🚑🎯🏛️🏆⏰📊💰🎰🇲🇦⚠️]", "", line)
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


def _extract_stat_val(stats_list, stat_name):
    for s in stats_list or []:
        if str(s.get("name") or "").lower() == stat_name.lower():
            try:
                return int(float(s.get("displayValue") or s.get("value") or 0))
            except Exception:
                return 0
    return 0
def fetch_verified_match_context(signal_text):
    h_toks, a_toks = _extract_teams_from_signal(signal_text)
    ctx = {
        "found": False,
        "status_text": "ما قبل البث (أو غير مدرجة حالياً)",
        "is_live": False,
        "is_finished": False,
        "minute": 0,
        "h_score": 0,
        "a_score": 0,
        "sot": 0,
        "corners": 0,
        "yellows": 0,
        "league": "",
        "home": "",
        "away": "",
        "is_cup": False,
        "is_trap_league": False,
        "is_tactical_2_3": False,
        "is_attacking_lg": False,
        "is_euro_saudi_med": False,
        "is_var_approved": False,
        "is_uefa_cup": False,
        "real_odds": {},
    }

    min_m = re.search(r"د(\d+)", signal_text) or re.search(r"(\d+)'", signal_text)
    if min_m:
        ctx["minute"] = int(min_m.group(1))

    # 1. سحب البيانات الحية من ESPN Scoreboard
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

                h_st = h_obj.get("statistics") or []
                a_st = a_obj.get("statistics") or []
                ctx["sot"] = _extract_stat_val(h_st, "shotsOnTarget") + _extract_stat_val(a_st, "shotsOnTarget")
                ctx["corners"] = _extract_stat_val(h_st, "wonCorners") + _extract_stat_val(a_st, "wonCorners")
                ctx["yellows"] = _extract_stat_val(h_st, "yellowCards") + _extract_stat_val(a_st, "yellowCards")

                ctx["found"] = True
                ctx["home"] = ev_home
                ctx["away"] = ev_away
                ctx["league"] = lg_slug
                ctx["h_score"] = h_sc
                ctx["a_score"] = a_sc
                
                # سحب أودز ESPN المدمجة كاحتياطي فوري لا يُحظر على Vercel
                espn_odds = (comp.get("odds") or [{}])[0]
                for side_key, out_key in (("homeTeamOdds", "W1"), ("awayTeamOdds", "W2")):
                    ml = (espn_odds.get(side_key) or {}).get("moneyLine")
                    if isinstance(ml, (int, float)) and ml != 0:
                        dec = (1.0 + (ml / 100.0)) if ml > 0 else (1.0 + (100.0 / abs(ml)))
                        ctx["real_odds"][out_key] = round(dec, 2)
                        
                if state == "in":
                    ctx["is_live"] = True
                    ctx["minute"] = live_min if live_min > 0 else ctx["minute"]
                    ctx["status_text"] = f"مباشر الآن: {ev_home} ({h_sc}-{a_sc}) {ev_away} | {detail}"
                elif state == "post":
                    ctx["is_finished"] = True
                    ctx["status_text"] = f"منتهية: {ev_home} ({h_sc}-{a_sc}) {ev_away}"
                else:
                    ctx["status_text"] = f"ما قبل البث: {ev_home} vs {ev_away} ({detail})"
                break
    except Exception:
        pass

    # 2. جلب الأودز الحقيقي من Linebet (مباشر + قبل البث)
    try:
        lb_host = base64.b64decode(
            "aHR0cHM6Ly9saW5lYmV0LmNvbS9MaW5lRmVlZC9HZXQxXzJfeHBvcnQ="
        ).decode()
        for mode in ("1", "4"):
            q = urllib.parse.urlencode({
                "sports": "1", "count": "300", "lng": "en", "tf": "2200000", "tz": "0", "mode": mode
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
                    break
            if ctx["real_odds"]:
                break
    except Exception:
        pass

    # 3. دعم إضافي من The Odds API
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
    ctx["is_tactical_2_3"] = any(k in full_blob for k in TACTICAL_2_3_LEAGUES)
    ctx["is_attacking_lg"] = any(k in full_blob for k in ATTACKING_GOALS_LEAGUES)
    ctx["is_euro_saudi_med"] = any(k in full_blob for k in EURO_SAUDI_MED_LEAGUES)
    ctx["is_var_approved"] = any(k in full_blob for k in VAR_APPROVED_LEAGUES)
    ctx["is_uefa_cup"] = any(k in full_blob for k in UEFA_CUPS_ONLY)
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
    return "💰 الأسعار الحقيقية: " + " | ".join(parts)


def _cotesport_tag(pick):
    p = str(pick or "").lower()
    if "تجاهل" in p:
        return "⛔ محظور دستورياً"
    if any(
        w in p
        for w in (
            "asian",
            "corners",
            "cards",
            "booked",
            "shots",
            "var",
            "penalty",
            "red card",
            "header",
            "2nd half",
            "76 to 90",
            "90'+",
            "substitute",
        )
    ):
        return "🎰 حصري لـ Linebet (غير متاح في Côté Sport)"
    if "both teams" in p or "(gg)" in p:
        return "🇲🇦 متاح في Côté Sport ✅: Les deux équipes marquent (GG)"
    if "1st half - total under 1.5" in p:
        return "🇲🇦 متاح في Côté Sport ✅: 1ère Mi-Temps Moins de 1.5"
    if "1st half: draw" in p or "mt/fm" in p:
        return "🇲🇦 متاح في Côté Sport ✅: Mi-Temps (X) / MT-FM"
    if "2 or 3" in p or "multi-goals" in p:
        return "🇲🇦 متاح في Côté Sport ✅: Multibut: 2-3 Buts"
    if "double chance" in p:
        return "🇲🇦 متاح في Côté Sport ✅: Double Chance (1X)"
    return "🇲🇦 متاح في Côté Sport ✅: Total Buts (Plus/Moins)"


def _ask_gemini_analyst(ctx, rule_title, single_pick):
    if not GEMINI_KEY:
        return ""
    gemini_base = base64.b64decode(
        "aHR0cHM6Ly9nZW5lcmF0aXZlbGFuZ3VhZ2UuZ29vZ2xlYXBpcy5jb20vdjFiZXRhL21vZGVscy9nZW1pbmktMi41LWZsYXNoOmdlbmVyYXRlQ29udGVudD9rZXk9"
    ).decode()
    url = f"{gemini_base}{GEMINI_KEY}"

    prompt = (
        f"أنت مهندس كمي رياضي. اشرح في سطر واحد مركز بالعربية البسيطة لماذا خيار "
        f"({single_pick}) هو الأصح لمباراة {ctx['home']} ضد {ctx['away']} "
        f"({ctx['status_text']}) بناءً على قاعدة: {rule_title}."
    )
    payload = {"contents": [{"parts": [{"text": prompt}]}]}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            txt = (
                res.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            return f"\n🧠 التحليل الهندسي: {txt}" if txt else ""
    except Exception:
        return ""


def _build_verdict(
    ctx, odds_banner, lg_label, rule_title, single_pick, goldmine_pick, warning_txt
):
    stats_line = ""
    if ctx["is_live"] and (ctx["sot"] > 0 or ctx["corners"] > 0 or ctx["yellows"] > 0):
        stats_line = (
            f"\n📊 إحصائيات الملعب: تسديدات مؤطرة {ctx['sot']} | "
            f"ركنيات {ctx['corners']} | بطاقات {ctx['yellows']}"
        )
    cs_badge = _cotesport_tag(single_pick)
    ai_note = _ask_gemini_analyst(ctx, rule_title, single_pick)
    return (
        f"🏟️ {ctx['status_text']}{lg_label}{stats_line}\n"
        f"{odds_banner}\n\n"
        f"⚖️ الحكم الدستوري: {rule_title}\n"
        f"🎯 ادخل مباشرة على: {single_pick}\n"
        f"{cs_badge}\n"
        f"💎 المنجم الفرعي (أودز مرتفع): {goldmine_pick}\n"
        f"🛑 التنبيه: {warning_txt}{ai_note}"
    )

def _evaluate_pre_and_exotic_rules(signal_text, ctx):
    txt = signal_text.lower()
    odds = ctx["real_odds"]
    w1 = odds.get("W1", 0.0)
    w2 = odds.get("W2", 0.0)
    odds_banner = _format_odds_line(odds)
    lg_label = f"\n🏆 البطولة: {ctx['league']}" if ctx["league"] else ""

    has_heavy_fav = (0 < w1 < 1.75) or (0 < w2 < 1.75)
    is_balanced_1x2 = (w1 >= 1.80 and w2 >= 1.80)

    # 1. فيتو الكؤوس الإقصائية قبل البث
    if ctx["is_cup"] and not ctx["is_live"]:
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "فيتو الكؤوس الإقصائية قبل البث (Cup Pre-Match Veto)",
            "تجاهل قبل البث -> انتظر نهاية الشوط الأول (0-0 أو 1-0) والعب 2nd Half - Total Over 0.5",
            "HT Draw (X) أو MT/FM: X/1 (أودز 2.15 - 4.50)",
            "مباريات الكؤوس تبدأ بحذر تكتيكي شديد وتنكسر في الشوط الثاني فقط."
        )

    # 2. فك دمج السرب: تعادل + بطاقات (EXOTIC_SWARM_DC)
    if "swarm_dc" in txt or ("تعادل" in txt and "بطاق" in txt) or ("draw" in txt and "cards" in txt):
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "فك دمج السرب التكتيكي (EXOTIC_SWARM_DC)",
            "1st Half - Total Under 1.5 Goals (بديل Linebet: Yellow Over 2.5)",
            "1st Half: Draw (X) أو MT/FM: X/1 (أودز 2.15 - 4.80)",
            "تبدأ المباراة بحذر تكتيكي متكافئ وتنكسر بالبطاقات والأهداف في الشوط الثاني."
        )

    # 3. فك دمج السرب: كل فريق يسجل +2 (EXOTIC_SWARM_B2)
    if "swarm_b2" in txt or "2-2" in txt or ("كل فريق يسجل" in txt and "2" in txt):
        if has_heavy_fav:
            pick = "Total Over 2.5 Goals (أو Team Total Over 1.5 للمرشح الكاسح)"
            reason = "وجود مرشح كاسح (< 1.75) يرجح فوزاً من طرف واحد (3-0 أو 4-0) ويسقط GG."
        elif is_balanced_1x2 or not odds:
            pick = "Both Teams To Score - Yes (GG)"
            reason = "تقارب القوة والأودز (>= 1.80) يفتح اللعب لتبادل الأهداف من الطرفين."
        else:
            pick = "Total Over 2.5 Goals"
            reason = "إجمالي الأهداف المتوقعة مرتفع مع أفضلية نسبية لأحد الطرفين."
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "مصفوفة الفصل الدستورية للسرب (GG vs Over 2.5)",
            pick,
            "Multi-Goals: 2-3 Buts (أودز 2.00 - 2.25)",
            reason
        )

    # 4. فك دمج السرب: فوز الضيف + ركنيات (EXOTIC_SWARM_W2C)
    if "swarm_w2c" in txt or ("ضيف" in txt and "ركني" in txt) or ("team 2" in txt and "corners" in txt):
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "فك دمج ركنيات الضيف (EXOTIC_SWARM_W2C)",
            "Total Over 1.5 Goals (مثالي للدمج في Combo | بديل Linebet: Away 3.5+ ركنيات)",
            "Both Teams To Score - Yes (GG) إذا كان أودز الضيف > 1.85",
            "احذف شرط فوز الضيف نهائياً؛ ضغط الضيف خارج أرضه يفتح المساحات ويمنع 0-0."
        )

    # 5. ريمونتادا المضيف الحية (EXOTIC_SWARM_REM)
    if "swarm_rem" in txt or "ريمونتادا" in txt or "comeback" in txt:
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "تحوط ريمونتادا المضيف (Home Comeback Hedge)",
            "Double Chance 1X (أو Home Team Over 1.5 Goals)",
            "Home To Win 2nd Half - Yes (أودز 2.50 - 3.40 في Linebet)",
            "المضيف المتأخر يضغط بقوة في الشوط الثاني لكنه قد يكتفي بالتعادل (1-1 أو 2-2)."
        )

    # 6. الطاقم الطبي (Medical Staff -> 1H Under 1.5)
    if "medical" in txt or "الطاقم الطبي" in txt or "إرهاق" in txt:
        if not ctx["is_euro_saudi_med"]:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "فيتو الطاقم الطبي خارج أوروبا والسعودية",
                "تجاهل الإشارة تماماً (محظورة في أفريقيا وآسيا وأمريكا اللاتينية)",
                "لا يوجد — تجنب الدخول",
                "التوقفات الطبية خارج الدوريات التكتيكية تسبب فقدان التركيز الدفاعي وأهدافاً مبكرة."
            )
        if (0 < w1 <= 1.55) or (0 < w2 <= 1.55):
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "استثناء المرشح الكاسح في الطاقم الطبي",
                "تجاهل 1H Under 1.5 (وجود مرشح كاسح بأودز <= 1.55)",
                "Favorite Team Over 0.5 1st Half",
                "المرشح الكاسح يهاجم منذ البداية ويسجل رغم التوقفات الطبية."
            )
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "انقلاب الطاقم الطبي الأوروبي/السعودي",
            "1st Half - Total Under 1.5 Goals",
            "1st Half: Draw (X) (أودز ~2.15)",
            "التوقفات والاحتكاكات تستهلك 6 دقائق من الشوط الأول وتكسر إيقاع التسجيل."
        )

    # 7. تقنية الفيديو (VAR Review)
    if "var" in txt or "تقنية الفيديو" in txt:
        if ctx["is_uefa_cup"]:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "منجم تقنية الفيديو في بطولات اليويفا (UEFA VAR Goldmine)",
                "Total Over 2.5 Goals (أو VAR Review - Yes إذا كان الأودز >= 1.75)",
                "Penalty Awarded OR Sending Off - Yes (أودز 2.20 - 2.65)",
                "مباريات اليويفا المرصودة بتقارب xG تشهد انفجاراً هجومياً ولقطات حاسمة داخل المنطقة."
            )
        if ctx["is_var_approved"]:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "تقنية الفيديو في الدوريات الكبرى والسعودي",
                "VAR Review - Yes (أو Both Teams To Score - Yes)",
                "Penalty Awarded OR Sending Off - Yes (أودز 2.20 - 2.65)",
                "صرامة التحكيم وتقنية الفيديو يرفعان احتمالية مراجعة اللقطات الجدلية."
            )
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "فيتو VAR خارج البطولات المعتمدة",
            "تجاهل الإشارة (بطولة غير معتمدة لتقنية VAR الصارمة)",
            "لا يوجد",
            "الدرجات الثانية والبطولات الصغرى لا تطبق تقنية الفيديو بنفس الصرامة."
        )

    # 8. ركلات الجزاء (Penalty: مباشر vs قبل البث)
    if "penalty" in txt or "ركلة جزاء" in txt:
        if ctx["is_live"]:
            next_line = ctx["h_score"] + ctx["a_score"] + 0.5
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "تحويل ركلة الجزاء الحية (Live Penalty Proxy)",
                f"Total Over {next_line} Goals (النتيجة الحالية + 0.5)",
                "Goal Scored from 76 to 90 min / Penalty OR Red Card - Yes",
                "سوق ركلة الجزاء يغلق حياً؛ الحصار الهجومي يترجم لهدف محقق بنسبة مرتفعة."
            )
        if ctx["is_var_approved"]:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "ركلة جزاء قبل البث (حكم صارم + دوري VAR)",
                "Both Teams To Score - Yes (GG) أو Penalty Awarded - Yes",
                "Penalty Awarded OR Sending Off - Yes (أودز 2.20 - 2.65)",
                "معتمدة لوجود تقنية VAR وتقارب القوة بين الفريقين."
            )
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "فيتو ركلة الجزاء قبل البث",
            "تجاهل الإشارة (يشترط دوري VAR وحكم صارم >= 1.20)",
            "لا يوجد",
            "ركلات الجزاء قبل البث خارج دوريات VAR تحقق نسبة نجاح منخفضة."
        )

    # 9. أسواق اللاعبين والتشكيلات المؤكدة (معزولة تماماً عن إحصائيات المباراة الحية)
    is_live_match_alert = ctx["is_live"] or any(
        w in txt for w in ("مباشر", "فوكر", "fokker", "قناص", "انهيار", "دقيقة", "الشوط", "live", "2nd half", "1st half")
    )
    is_player_market = (not is_live_match_alert) and any(
        k in txt for k in ("card duo", "قناص البطاقات", "booked", "tirs", "goalscorer", "هداف", "كومبو", "تذكرة", "لاعب", "player")
    )

    if is_player_market:
        if "card duo" in txt or "بطاق" in txt or "booked" in txt:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "قناص البطاقات الثنائية (Player Card Duo)",
                "At Least One Player To Be Booked - Yes (قلوب الدفاع / الارتكاز)",
                "Yellow Cards Over 3.5 للمباراة",
                "الالتحامات المباشرة لثنائي الارتكاز والدفاع مع حكم صارم تضمن بطاقة لأحدهما."
            )
        if "sot" in txt or "tirs" in txt or "تسديد" in txt:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "قاعدة أمان التسديدات (Step-Down 0.5 SoT)",
                "Player Shots on Target: Over 0.5 فقط (احذف 1.5 و 2.5 نهائياً)",
                "دمج 2 إلى 3 لاعبين Over 0.5 SoT في تذكرة Combo",
                "تبديل المهاجمين بين الدقيقة 61 و 74 يسقط خطوط 1.5 و 2.5 بينما يتحقق 0.5 مبكراً."
            )
        if any(k in txt for k in ("laliga", "ligue 1", "ligue 2", "الإسباني", "الفرنسي")):
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "البديل الذهبي للهدافين في إسبانيا وفرنسا",
                "Team Total Over 0.5 (كومبو) أو Team Total Over 1.5 (فردي) لفريق اللاعب",
                "Anytime Goalscorer بمبلغ صغير جداً (ربع وحدة)",
                "يؤمنك من تسجيل زميل المهاجم أو تبديله المبكر مع ضمان هدف فريقه."
            )
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "تذكرة الهدافين في الدوريات الكبرى",
            "Anytime Goalscorer (أو Team Total Over 1.5 للتحوط)",
            "Player Shots on Target: Over 0.5",
            "اعتمد فقط على اللاعبين الأساسيين في التشكيلة الرسمية المؤكدة."
        )


    return None
def apply_constitutional_philosophy(signal_text):
    ctx = fetch_verified_match_context(signal_text)

    if ctx["is_finished"]:
        return (
            f"🏁 {ctx['status_text']}\n"
            f"⛔ القرار الدستوري: المباراة انتهت بالفعل — تجاهل الإشارة."
        )

    # فحص قواعد السرب والكؤوس والطاقم الطبي وركلات الجزاء واللاعبين أولاً
    special_verdict = _evaluate_pre_and_exotic_rules(signal_text, ctx)
    if special_verdict:
        return special_verdict

    txt = signal_text.lower()
    minute = ctx["minute"]
    h_sc = ctx["h_score"]
    a_sc = ctx["a_score"]
    cur_goals = h_sc + a_sc
    odds = ctx["real_odds"]
    w1 = odds.get("W1", 0.0)
    w2 = odds.get("W2", 0.0)
    odds_banner = _format_odds_line(odds)
    lg_label = f"\n🏆 البطولة: {ctx['league']}" if ctx["league"] else ""

    line_m = re.search(r"(?:over|under)\s*(\d+(?:\.\d+)?)", txt)
    bot_line = float(line_m.group(1)) if line_m else 0.0

    # 1. هندسة البطاقات الحية (مصفوفة السقف الديناميكي حسب العدد الفعلي في الملعب)
    if "card" in txt or "yellow" in txt or "بطاق" in txt:
        y_m = re.search(r"yellows?\s*:\s*(\d+)", txt)
        cur_yellows = int(y_m.group(1)) if y_m else ctx["yellows"]
        if cur_yellows == 0 and bot_line >= 2.5:
            cur_yellows = max(0, int(bot_line - 1.5))

        is_minor_or_greek = any(
            k in f"{signal_text} {ctx['league']}".lower()
            for k in ("greece", "greek", "super league 1", "caf", "africa", "اليونان", "أفريقيا")
        )

        if minute >= 65:
            dyn_under = cur_yellows + 2.5
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "السقف العكسي الذهبي للبطاقات (الانكماش التحكيمي بعد د65')",
                f"Yellow Cards Under {dyn_under} (البطاقات الحالية: {cur_yellows})",
                "Penalty Awarded OR Sending Off - Yes (فقط إذا كان ديربي متعادل)",
                "ممنوع Over نهائياً بعد الدقيقة 65؛ الحكم يتجنب إشهار البطاقة الثانية والطرد."
            )

        if cur_yellows == 2 and 48 <= minute <= 62 and abs(h_sc - a_sc) <= 1:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "قاعدة كسر حاجز الـ 3 بطاقات (بطاقتان قبل د62')",
                "Yellow Cards Over 2.5 (بطاقة واحدة فقط) أو Under 4.5 بعد د60'",
                "Penalty Awarded OR Sending Off - Yes (أودز 2.20 - 2.65)",
                "إذا تأخرت البطاقة الثالثة لما بعد د62'، اقلب فوراً إلى Under 4.5."
            )

        if is_minor_or_greek and cur_yellows >= 4 and minute < 62:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "فيتو ديربيات اليونان وأفريقيا المبكرة",
                "تجاهل الإشارة الآن -> انتظر الدقيقة 65' والعب (البطاقات الحالية + 2.5) Under",
                "لا يوجد — خطر انفجار هستيري",
                "وصول البطاقات إلى 4 قبل د56' في اليونان وأفريقيا يؤدي لـ 6 أو 7 بطاقات."
            )
            
        if ctx["is_attacking_lg"] and 48 <= minute <= 65:
            next_g = cur_goals + 0.5
            dyn_under = max(3.5, cur_yellows + 2.5)
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "منجم الأهداف في البطاقات الحية (هولندا / ألمانيا 2 / فرنسا 2)",
                f"Yellow Cards Under {dyn_under} + منجم موازٍ: Total Over {next_g} Goals",
                f"Total Over {next_g} Goals (دقة تاريخية 100% في هذه الدوريات)",
                "ارتفاع الأخطاء بعد د48' في هذه الدوريات ناتج عن هجمات مرتدة سريعة تنتهي بهدف."
            )

        dyn_under = max(3.5, cur_yellows + 2.5)
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "السقف العكسي الديناميكي للبطاقات الحية",
            f"Yellow Cards Under {dyn_under} (البطاقات الحالية في الملعب: {cur_yellows})",
            "Yellow Cards Under 5.5 (أمان إضافي إذا كانت البطاقات <= 3)",
            "خط الإغلاق في Linebet يتحرك مع عدد البطاقات الموجودة فعلياً في الملعب."
        )

    # 2. هندسة الركنيات الحية (فيزياء النتيجة: متى نواصل Over ومتى نعكس Under)
    if "corner" in txt or "ركني" in txt:
        home_trailing = (h_sc < a_sc) and (w1 == 0.0 or w1 <= 2.30)
        close_cup_late = ctx["is_cup"] and minute >= 58 and abs(h_sc - a_sc) <= 1

        if home_trailing or close_cup_late:
            over_line = max(6.5, (bot_line - 1.5) if bot_line > 0 else (ctx["corners"] + 1.5))
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "حالة الانفجار المستمر للركنيات (استثناء تأخر المضيف / الكؤوس)",
                f"Asian Corners Over {over_line} (ممنوع Under نهائياً)",
                "Goal Scored by Header - Yes (في الدوري الإنجليزي والألماني)",
                "المضيف الكبير المتأخر أو مباراة الكأس المتقاربة تولد عرضيات متتالية تكسر خط 11-13."
            )

        under_line = (bot_line + 1.5) if bot_line > 0 else max(9.5, ctx["corners"] + 2.5)
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "حالة التجمد والسقف العكسي للركنيات (Scoreline Freeze)",
            f"Asian Corners Under {under_line}",
            "Goal Scored by Header - Yes (إذا كانت الركنيات >= 8 قبل د55' في إنجلترا/ألمانيا)",
            "تقدم المضيف أو التعادل السلبي في دوري منتظم بعد د58' يجمد عداد الركنيات عند 8-10."
        )

    # 3. هندسة الأهداف الحية وفوكر-بلانك والقناص المتأخر
    if ctx["is_live"] or any(
        k in txt for k in ("fokker", "فوكر", "قناص", "مباشر", "live", "2nd half", "الشوط الثاني", "1.0")
    ):
          # حالة التعادل السلبي بين الشوطين أو بداية الشوط الثاني (0-0)
        if cur_goals == 0 and 45 <= minute <= 60:
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "قاعدة التعادل السلبي بين الشوطين (0-0 Half-Time Rule)",
                "2nd Half - Total Over 0.5 Goals (متاح في Côté Sport و Linebet)",
                "Home To Win 2nd Half - Yes (إذا كان المضيف مسيطراً بالتسديدات)",
                "انتهاء الشوط الأول 0-0 في مباراة ذات زخم هجومي يرفع احتمالية هدف الشوط الثاني بأودز مرتفع."
            )
      
        # قانون تشبع الشوط الأول (3-0 أو 4-0)
        if (h_sc >= 3 and a_sc == 0) or (a_sc >= 3 and h_sc == 0):
            if minute <= 55:
                return _build_verdict(
                    ctx,
                    odds_banner,
                    lg_label,
                    "قانون تشبع الشوط الأول (3-0 / 4-0 لطرف واحد)",
                    "2nd Half - Total Under 1.5 Goals",
                    "Both Teams To Score - No",
                    "المباراة حُسمت مبكراً ويهبط الإيقاع الهجومي للفريق المتقدم في الشوط الثاني."
                )

        # نمط انفجار الأهداف في البطاقات الحية للدوري الهولندي والألماني 2 والفرنسي 2
        next_goal_line = cur_goals + 0.5
        over_05_odds = odds.get(f"Over_{next_goal_line}", 0.0)

        # قانون عتبة الأودز 1.75 (الحاجز الفاصل)
        if over_05_odds > 1.75 and minute >= 65:
            under_15_line = cur_goals + 1.5
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "انقلاب عتبة الأودز 1.75 (موت الإيقاع الهجومي)",
                f"Total Under {under_15_line} Goals (اقلب عكسياً فوراً)",
                "لا يوجد — تجنب مطاردة الهدف",
                f"قفز أودز Over {next_goal_line} إلى {over_05_odds} (> 1.75) يعني أن البورصة ترصد تراجع الإيقاع."
            )

        if 30 <= minute <= 48 and ("1.0" in txt or "آسيوي" in txt):
            return _build_verdict(
                ctx,
                odds_banner,
                lg_label,
                "قاعدة الزمن الذهبي (د30' - د48' كافية لهدفين)",
                f"Asian Total Over {cur_goals + 1.0} Goals (تسترد مالك عند هدف واحد)",
                f"Total Over {next_goal_line} Goals كخيار أمان",
                "الوقت المتبقي كافٍ لهدفين مع حماية رأس المال عند تسجيل هدف واحد."
            )

        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "قاعدة الزمن الذهبي وعتبة 1.75 (تصفير الاسترداد PUSH)",
            f"Total Over {next_goal_line} Goals (فقط إذا كان الأودز <= 1.75 ولم يتغير السكور)",
            "Goal Scored from 76 to 90 min / 90'+ - Yes (أودز 2.20 - 4.50)",
            "تجاهل خط +1.0 الآسيوي بعد د48' وادخل مباشرة على +0.5 للربح الكامل من هدف واحد."
        )

    # 4. هندسة ما قبل البث (Asian Total Over 2.0)
    if ctx["is_trap_league"]:
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "انقلاب الدوريات الفخاخ المغلقة دفاعياً (Pre-Match Trap Reversal)",
            "Total Under 2.5 Goals (ادخل قبل البداية بأودز 1.65 - 1.85)",
            "Multi-Goals: 0-2 Buts في Côté Sport",
            "الدوري الاسكتلندي والجنوب أفريقي و Serie B تنتهي غالباً 0-0 أو 1-0 أو 1-1."
        )

    if ctx["is_tactical_2_3"] and not (0 < w1 <= 1.55 or 0 < w2 <= 1.55):
        return _build_verdict(
            ctx,
            odds_banner,
            lg_label,
            "قاعدة النزول + منجم نطاق الأهداف التكتيكي (2-3 Goals)",
            "Total Over 1.5 Goals (انتظر د15'-20' والنتيجة 0-0 بأودز ~1.65)",
            "Multi-Goals: 2-3 Buts (أودز 2.00 - 2.25 — متاح في Côté Sport و Linebet)",
            "المباريات المتوازنة في إيطاليا وفرنسا والبرتغال والسعودية تتمركز حول 2 أو 3 أهداف."
        )

    return _build_verdict(
        ctx,
        odds_banner,
        lg_label,
        "قاعدة النزول درجة واحدة (Step-Down Rule — Asian Over 2.0 -> Over 1.5)",
        "Total Over 1.5 Goals (انتظر د15'-20' والنتيجة 0-0 مع 3+ تسديدات، أو 2H Over 0.5 عند 0-0)",
        "Multi-Goals: 2-3 Buts (إذا كان أودز الطرفين >= 1.75)",
        "تجنب خسارة الاسترداد أو التجميد المبكر عبر انتظار أول 15 دقيقة لرفع الأودز إلى 1.65-1.85."
    )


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
        with urllib.request.urlopen(req, timeout=6) as resp:
            resp.read()
    except Exception:
        pass


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            json.dumps(
                {"status": "ok", "engine": "Constitutional Reverse-Engineering Advisor 2027"},
                ensure_ascii=False,
            ).encode("utf-8")
        )
    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8")
            update = json.loads(raw) if raw else {}
            msg = update.get("message") or update.get("edited_message") or {}

            chat_id = (msg.get("chat") or {}).get("id")
            text = str(msg.get("text") or "").strip()

            if chat_id and text:
                if text.startswith("/start"):
                    reply = (
                        "⚖️ أهلاً بك في المستشار الهندسي الدستوري (2027).\n"
                        "حول لي أي إشارة من البوت الخام وسأطبق عليها فوراً مصفوفة الهندسة العكسية، "
                        "المناجم عالية الأودز، وتوافر السوق على Linebet و Côté Sport."
                    )
                else:
                    reply = apply_constitutional_philosophy(text)
                send_telegram_reply(chat_id, reply)
        except Exception as exc:
            try:
                if "chat_id" in locals() and chat_id:
                    send_telegram_reply(chat_id, f"⚠️ تنبيه تقني في المستشار: {exc}")
            except Exception:
                pass

        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    

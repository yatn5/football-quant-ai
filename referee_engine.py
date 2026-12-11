import sqlite3
import requests

STRICT_REFEREES = {
    "gil manzano": 1.24,
    "hernandez hernandez": 1.25,
    "sanchez martinez": 1.22,
    "munuera montero": 1.20,
    "figueroa vazquez": 1.21,
    "alberola rojas": 1.16,
    "anthony taylor": 1.18,
    "michael oliver": 1.15,
    "paul tierney": 1.17,
    "simon hooper": 1.19,
    "craig pawson": 1.18,
    "jarred gillett": 1.16,
    "daniele orsato": 1.20,
    "marco guida": 1.22,
    "maurizio mariani": 1.21,
    "davide massa": 1.19,
    "fabio maresca": 1.23,
    "gianluca aureliano": 1.20,
    "clement turpin": 1.17,
    "francois letexier": 1.18,
    "benoit bastien": 1.21,
    "felix zwayer": 1.20,
    "daniel siebert": 1.19,
    "sascha stegemann": 1.17,
    "slavko vincic": 1.18,
    "szymon marciniak": 1.16,
    "istvan kovacs": 1.22,
    "wilton sampaio": 1.25,
    "anderson daronco": 1.24,
    "facundo tello": 1.26,
    "dario herrera": 1.23,
    "cesar arturo ramos": 1.21,
}

LENIENT_REFEREES = {
    "stuart attwell": 0.85,
    "andy madley": 0.86,
    "chris kavanagh": 0.88,
    "peter bankes": 0.87,
    "deniz aytekin": 0.85,
    "tobias stieler": 0.86,
    "ruddy buquet": 0.87,
    "johan hamel": 0.88,
}


class RefereeStrictnessEngine:
    def __init__(self, db_path="sent_matches.db"):
        self.db_path = db_path
        self.espn_base = "".join(
            [
                "https://",
                "site",
                ".",
                "api",
                ".",
                "espn",
                ".",
                "com",
                "/apis/site/v2/sports/",
                "soccer/",
            ]
        )
        self.headers = {"User-Agent": "Mozilla/5.0"}
        self._init_ref_table()

    def _init_ref_table(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS referee_stats (
                ref_name TEXT PRIMARY KEY,
                matches_count INTEGER DEFAULT 0,
                total_cards INTEGER DEFAULT 0,
                strictness_mult REAL DEFAULT 1.0
            )
        """)
        conn.commit()
        conn.close()

    def get_match_referee_profile(self, fixture_id, league_hint=""):
        """
        يجلب اسم الحكم من ESPN ويعيد معامل صرامته ووصفه التكتيكي
        """
        raw_id = str(fixture_id).replace("espn_", "")
        if not raw_id.isdigit():
            return {"name": "غير معلن", "multiplier": 1.0, "label": ""}

        leagues_to_try = (
            [league_hint]
            if league_hint
            else [
                "eng.1",
                "esp.1",
                "ita.1",
                "ger.1",
                "fra.1",
                "uefa.champions",
                "uefa.europa",
                "por.1",
                "ned.1",
                "bra.1",
                "arg.1",
                "mex.1",
                "ksa.1",
                "mar.1",
            ]
        )

        ref_name = ""
        for lg in leagues_to_try:
            if not lg:
                continue
            try:
                url = f"{self.espn_base}{lg}/summary?event={raw_id}"
                r = requests.get(url, headers=self.headers, timeout=5)
                if r.status_code != 200:
                    continue
                game_info = r.json().get("gameInfo") or {}
                officials = game_info.get("officials") or []
                first_off = next(iter(officials), {})
                ref_name = str(first_off.get("displayName") or "").strip()
                if ref_name:
                    break
            except Exception:
                continue

        if not ref_name:
            return {"name": "غير معلن", "multiplier": 1.0, "label": ""}

        ref_low = ref_name.lower()
        mult = 1.0
        tag = "⚖️ حكم متوازن"

        for k, v in STRICT_REFEREES.items():
            if k in ref_low:
                mult = v
                tag = f"🟥 حكم صارم جداً ({ref_name} ×{v})"
                break

        if mult == 1.0:
            for k, v in LENIENT_REFEREES.items():
                if k in ref_low:
                    mult = v
                    tag = f"🟢 حكم متساهل ({ref_name} ×{v})"
                    break

        # حفظ الحكم في قاعدة البيانات للتعلم المستقبلي
        conn = sqlite3.connect(self.db_path)
        row = conn.execute(
            "SELECT matches_count, strictness_mult FROM referee_stats WHERE ref_name = ?",
            (ref_low,),
        ).fetchone()
        if row:
            m_cnt, db_mult = row
            if m_cnt >= 3 and mult == 1.0:
                mult = db_mult
                tag = f"⚖️ سجل الحكم ({ref_name} ×{mult})"
        else:
            conn.execute(
                "INSERT OR IGNORE INTO referee_stats VALUES (?, 0, 0, ?)",
                (ref_low, mult),
            )
            conn.commit()
        conn.close()

        return {"name": ref_name, "multiplier": mult, "label": tag}

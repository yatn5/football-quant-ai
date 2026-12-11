import json
import sqlite3
import requests
from datetime import datetime, timedelta


class SelfLearningQuantEngine:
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
        self.leagues = [
            "eng.1",
            "esp.1",
            "ita.1",
            "ger.1",
            "fra.1",
            "uefa.champions",
            "uefa.europa",
            "por.1",
            "ned.1",
            "bel.1",
            "tur.1",
            "eng.2",
            "bra.1",
            "arg.1",
            "mex.1",
            "usa.1",
            "ksa.1",
        ]
        self._init_history_table()

    def _init_history_table(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS historical_picks (
                id TEXT PRIMARY KEY,
                match_date TEXT,
                home TEXT,
                away TEXT,
                league TEXT,
                market_category TEXT,
                market_ar TEXT,
                market_en TEXT,
                bayesian_prob REAL,
                min_odds REAL,
                outcome TEXT DEFAULT 'PENDING',
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS loss_autopsy (
                pick_id TEXT PRIMARY KEY,
                loss_type TEXT,
                penalty_weight REAL,
                reason TEXT
            )
        """)
        conn.commit()
        conn.close()

    def record_selection(
        self, match_id, home, away, league, market_ar, market_en, prob, odds
    ):
        m_low = market_en.lower()
        if "corner" in m_low:
            cat = "CORNERS"
        elif "card" in m_low:
            cat = "CARDS"
        elif "2nd half" in m_low:
            cat = "GOALS_2H"
        else:
            cat = "GOALS_FT"

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT OR IGNORE INTO historical_picks
            (id, match_date, home, away, league, market_category, market_ar, market_en, bayesian_prob, min_odds, outcome, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
        """,
            (
                f"{match_id}_{cat}",
                datetime.now().strftime("%Y-%m-%d"),
                home,
                away,
                league,
                cat,
                market_ar,
                market_en,
                float(prob),
                float(odds),
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
        conn.commit()
        conn.close()

    def _extract_stat(self, stats_list, stat_name):
        for s in stats_list:
            if s.get("name") == stat_name:
                try:
                    return float(s.get("displayValue", 0))
                except Exception:
                    return 0.0
        return 0.0

    def _perform_causal_autopsy(self, home, away, market_en):
        h_key = home.lower()[:6]
        a_key = away.lower()[:6]
        m_low = market_en.lower()

        for lg in self.leagues:
            try:
                url = f"{self.espn_base}{lg}/scoreboard"
                r = requests.get(url, headers=self.headers, timeout=6)
                if r.status_code != 200:
                    continue
                for ev in r.json().get("events") or []:
                    if ev.get("status", {}).get("type", {}).get("state") != "post":
                        continue
                    comp = next(iter(ev.get("competitions") or []), {})
                    competitors = comp.get("competitors") or []
                    h_obj = next(
                        (c for c in competitors if c.get("homeAway") == "home"), {}
                    )
                    a_obj = next(
                        (c for c in competitors if c.get("homeAway") == "away"), {}
                    )
                    hn = h_obj.get("team", {}).get("displayName", "").lower()
                    an = a_obj.get("team", {}).get("displayName", "").lower()

                    if h_key in hn or a_key in an:
                        hs = h_obj.get("statistics") or []
                        as_ = a_obj.get("statistics") or []
                        tot_shots = self._extract_stat(
                            hs, "totalShots"
                        ) + self._extract_stat(as_, "totalShots")
                        tot_sot = self._extract_stat(
                            hs, "shotsOnTarget"
                        ) + self._extract_stat(as_, "shotsOnTarget")
                        tot_cor = self._extract_stat(
                            hs, "wonCorners"
                        ) + self._extract_stat(as_, "wonCorners")
                        tot_reds = self._extract_stat(
                            hs, "redCards"
                        ) + self._extract_stat(as_, "redCards")

                        if (
                            "over" in m_low
                            and "corner" not in m_low
                            and "card" not in m_low
                        ):
                            if tot_shots >= 16 or tot_sot >= 6:
                                return (
                                    "BAD_BEAT",
                                    0.50,
                                    f"سوء حظ عابر ({int(tot_shots)} تسديدة و {int(tot_sot)} على المرمى)",
                                )
                            elif tot_reds >= 1:
                                return (
                                    "BAD_BEAT",
                                    0.60,
                                    "تأثير طرد غير متوقع غيّر نسق المباراة",
                                )
                            else:
                                return (
                                    "MODEL_MISS",
                                    1.00,
                                    f"خطأ تقدير هجومي ({int(tot_shots)} تسديدة فقط)",
                                )
                        elif "corner" in m_low and "over" in m_low:
                            if tot_cor >= 8:
                                return (
                                    "BAD_BEAT",
                                    0.55,
                                    f"قريبة جداً ({int(tot_cor)} ركنيات مسجلة)",
                                )
                        return "MODEL_MISS", 1.00, "تقدير قياسي"
            except Exception:
                continue
        return "STANDARD_LOSS", 1.00, "خسارة قياسية"

    def sync_outcomes_and_learn(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("DELETE FROM historical_picks WHERE match_date < '2026-11-30'")
        conn.execute(
            "DELETE FROM loss_autopsy WHERE pick_id NOT IN (SELECT id FROM historical_picks)"
        )
        conn.commit()

        conn.execute("""
            UPDATE historical_picks
            SET outcome = (
                SELECT status FROM audit_log
                WHERE (
                    historical_picks.id LIKE audit_log.rec_id || '_%'
                    OR (LOWER(historical_picks.home) = LOWER(audit_log.home) AND LOWER(historical_picks.away) = LOWER(audit_log.away))
                )
                AND audit_log.status IN ('WON', 'LOST', 'VOID')
                LIMIT 1
            )
            WHERE outcome IN ('PENDING', 'VOID')
            AND EXISTS (
                SELECT 1 FROM audit_log
                WHERE (
                    historical_picks.id LIKE audit_log.rec_id || '_%'
                    OR (LOWER(historical_picks.home) = LOWER(audit_log.home) AND LOWER(historical_picks.away) = LOWER(audit_log.away))
                )
                AND audit_log.status IN ('WON', 'LOST', 'VOID')
            )
        """)
        conn.commit()

        unautopsied = conn.execute("""
            SELECT id, home, away, market_en FROM historical_picks
            WHERE outcome = 'LOST' AND id NOT IN (SELECT pick_id FROM loss_autopsy)
        """).fetchall()

        for pid, hm, aw, m_en in unautopsied:
            l_type, p_weight, rsn = self._perform_causal_autopsy(hm, aw, m_en)
            conn.execute(
                "INSERT OR IGNORE INTO loss_autopsy VALUES (?, ?, ?, ?)",
                (pid, l_type, p_weight, rsn),
            )
        conn.commit()

        rows = conn.execute("""
            SELECT h.id, h.match_date, h.home, h.away, h.league, h.market_category, h.outcome, COALESCE(a.penalty_weight, 1.0)
            FROM historical_picks h
            LEFT JOIN loss_autopsy a ON h.id = a.pick_id
            WHERE h.outcome IN ('WON', 'LOST')
            ORDER BY h.rowid ASC
        """).fetchall()

        clv_rows = []
        try:
            clv_rows = conn.execute(
                "SELECT clv_pct FROM clv_records WHERE clv_pct IS NOT NULL ORDER BY rowid DESC LIMIT 25"
            ).fetchall()
        except Exception:
            pass
        conn.close()

        recent_8 = rows[-8:] if len(rows) >= 8 else []
        recent_losses = sum(1 for r in recent_8 if r[6] == "LOST")
        drawdown_shield = 0.93 if len(recent_8) == 8 and recent_losses >= 5 else 1.00

        stats = {}
        league_market_stats = {}
        team_recent_losses = {}
        cutoff_12d = (datetime.now() - timedelta(days=12)).strftime("%Y-%m-%d")

        for _, m_date, home, away, league, cat, out, pen_w in rows:
            stats.setdefault(cat, {"won": 0, "lost_raw": 0, "lost_weighted": 0.0})
            lg_clean = str(league or "").strip()
            lm_key = f"{lg_clean}|{cat}"
            league_market_stats.setdefault(
                lm_key, {"won": 0, "lost": 0, "league": lg_clean, "cat": cat}
            )

            if out == "WON":
                stats[cat]["won"] += 1
                league_market_stats[lm_key]["won"] += 1
                if str(m_date) >= cutoff_12d:
                    team_recent_losses[home.lower()] = 0
                    team_recent_losses[away.lower()] = 0
            else:
                stats[cat]["lost_raw"] += 1
                stats[cat]["lost_weighted"] += float(pen_w)
                league_market_stats[lm_key]["lost"] += 1
                if str(m_date) >= cutoff_12d and float(pen_w) >= 0.8:
                    team_recent_losses[home.lower()] = (
                        team_recent_losses.get(home.lower(), 0) + 1
                    )
                    team_recent_losses[away.lower()] = (
                        team_recent_losses.get(away.lower(), 0) + 1
                    )

        goldmine_edges = {}
        weak_leagues = {}
        for lm_key, d in league_market_stats.items():
            tot = d["won"] + d["lost"]
            if tot >= 3 and d["league"] and d["league"] != "ALL":
                wr = round((d["won"] / tot) * 100, 1)
                if wr >= 72.0:
                    goldmine_edges[lm_key] = {
                        "win_rate": wr,
                        "samples": tot,
                        "boost": 1.12,
                    }
                elif wr <= 45.0:
                    weak_leagues[lm_key] = {
                        "win_rate": wr,
                        "samples": tot,
                        "penalty": 0.88,
                    }

        trap_teams = [tm for tm, cnt in team_recent_losses.items() if cnt >= 2]
        avg_clv = (
            sum(float(r[0]) for r in clv_rows) / len(clv_rows) if clv_rows else 0.0
        )
        market_agent_weight = (
            1.15 if avg_clv > 1.5 else (0.92 if avg_clv < -3.0 else 1.00)
        )
        agent_weights = {
            "quant_xg": 1.05,
            "sharp_market": market_agent_weight,
            "context_weather": 1.00,
            "gemini_critic": 1.00,
        }

        learned_weights = {}
        for cat, s in stats.items():
            total_raw = s["won"] + s["lost_raw"]
            eff_total = s["won"] + s["lost_weighted"]
            adj_win_rate = (
                round((s["won"] / eff_total) * 100, 1) if eff_total > 0 else 0.0
            )

            if total_raw >= 5 and adj_win_rate < 55.0:
                multiplier = round(0.88 * drawdown_shield, 2)
                advice = "تشديد الصرامة تلقائياً (بعد التشريح السببي)"
            elif total_raw >= 5 and adj_win_rate >= 70.0:
                multiplier = round(1.05 * drawdown_shield, 2)
                advice = "سوق عالي الكفاءة"
            else:
                multiplier = round(1.00 * drawdown_shield, 2)
                advice = (
                    "درع الحماية نشط"
                    if drawdown_shield < 1.0
                    else "قيد المعايرة المستمرة"
                )

            learned_weights[cat] = {
                "won": s["won"],
                "lost": s["lost_raw"],
                "total": total_raw,
                "win_rate": adj_win_rate,
                "multiplier": multiplier,
                "status_note": advice,
            }

        with open("ai_learned_weights.json", "w", encoding="utf-8") as f:
            json.dump(
                {
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M UTC"),
                    "drawdown_shield": drawdown_shield,
                    "categories": learned_weights,
                    "goldmine_edges": goldmine_edges,
                    "weak_leagues": weak_leagues,
                    "trap_teams": trap_teams,
                    "agent_weights": agent_weights,
                },
                f,
                ensure_ascii=False,
                indent=2,
            )

        return learned_weights

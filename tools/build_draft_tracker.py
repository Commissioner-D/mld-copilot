"""Draft-Pick-Tracker (Test): Verlauf und Prognose der Draft-Slots.

Regel 9.2.1: Teams ohne Playoffs nach umgekehrtem Optimum (PfO) der Regular Season,
Playoff-Teams nach Ausscheide-Runde, innerhalb der Runde nach PfO. Champion zieht zuletzt.

Ausgabe: docs/data/draft_tracker.json (wird von docs/assets/tracker.js gezeichnet).
Laeuft dienstags frueh per GitHub Actions (.github/workflows/draft-tracker.yml).
"""
import json, os, random, statistics as S, time, urllib.error, urllib.request
from collections import defaultdict
from datetime import datetime, timezone

LEAGUE_ID = 294292
REG_WEEKS = 14            # Regel 5: 14 Runden Regular Season
PO_WEEKS = (15, 16, 17)   # Wildcard, Halbfinale, Finale
N_SIM = 4000
QUANT = (.025, .1, .25, .5, .75, .9, .975)
P_MIN = 0.005             # aeusserstes Band: alle Slots, die in mind. 0,5 % der Laeufe vorkommen
FLEA = "https://www.fleaflicker.com/api"
UA = {"User-Agent": "mld-copilot/1.0"}
NOW = datetime.now(timezone.utc)
SEASON = NOW.year if NOW.month >= 8 else NOW.year - 1
OUT = "docs/data/draft_tracker.json"

SHORT = {"Vienna Seahawks": "Seahawks", "Graz Moeflers": "Moeflers", "Vienna BBB": "BBB",
         "New Fernitz Dudemeisters": "New Fernitz", "Gries Goats": "Gries", "Semmel Warriors": "Semmel",
         "Tegetthoff Admirals": "Tegetthoff", "Graz Trash Pandas": "Trash Pandas",
         "Pumpkin Seed Oilers": "Pumpkin", "Ragnitz Couchpotatos": "Ragnitz", "Romo's Call": "Romo",
         "Mühlviertl Raiders": "Mühlviertl", "Stehbuffet Seagulls": "Stehbuffet", "AlohaHe": "AlohaHe",
         "Purple Cobras": "Cobras", "Styrian Sombreros": "Sombreros"}


def api(path, retries=4):
    for i in range(retries):
        try:
            req = urllib.request.Request(f"{FLEA}/{path}", headers=UA)
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if i == retries - 1:
                raise
            time.sleep(20 * (i + 1) if e.code in (403, 429) else 3)
        except urllib.error.URLError:
            if i == retries - 1:
                raise
            time.sleep(3)


def val(x):
    return (x or {}).get("value") if isinstance(x, dict) else x


# ---------------------------------------------------------------- Daten holen
def fetch():
    st = api(f"FetchLeagueStandings?sport=NFL&league_id={LEAGUE_ID}&season={SEASON}")
    teams, div = {}, {}
    for d in st.get("divisions") or []:
        for t in d.get("teams") or []:
            teams[t["id"]] = t["name"]
            div[t["id"]] = d.get("name") or d.get("id")
    weeks = {}
    for w in range(1, max(PO_WEEKS) + 1):
        sb = api(f"FetchLeagueScoreboard?sport=NFL&league_id={LEAGUE_ID}&season={SEASON}&scoring_period={w}")
        games = []
        for g in sb.get("games") or []:
            games.append({"id": g["id"], "a": g["away"]["id"], "h": g["home"]["id"],
                          "sa": val((g.get("awayScore") or {}).get("score")),
                          "sh": val((g.get("homeScore") or {}).get("score")),
                          "final": bool(g.get("isFinalScore")),
                          "playoff": bool(g.get("isPlayoffs")) and not g.get("isConsolation")})
        weeks[w] = games
        time.sleep(0.4)
    # Optimum je Team und abgeschlossener Regular-Season-Woche (aus dem Boxscore).
    # Fleaflicker setzt isFinalScore erst Tage spaeter; fertig ist eine Woche, sobald
    # alle NFL-Spiele aller Spieler im Boxscore FINAL_SCORE sind.
    opt = defaultdict(dict)
    done = []
    for w in range(1, REG_WEEKS + 1):
        if not weeks[w]:
            break
        statuses, wopt = set(), {}
        for g in weeks[w]:
            bx = api(f"FetchLeagueBoxscore?sport=NFL&league_id={LEAGUE_ID}&fantasy_game_id={g['id']}&scoring_period={w}")
            for side, key in (("a", "pointsAway"), ("h", "pointsHome")):
                wopt[g[side]] = val(val(((bx.get(key) or {}).get("total") or {}).get("optimum"))) or 0.0
            if not g["final"]:
                for grp in bx.get("lineups") or []:
                    for sl in grp.get("slots") or []:
                        for side in ("away", "home"):
                            for rg in ((sl.get(side) or {}).get("requestedGames") or []):
                                if rg.get("game"):
                                    statuses.add(rg["game"].get("status"))
            time.sleep(0.4)
        if all(g["final"] for g in weeks[w]) or (statuses and statuses <= {"FINAL_SCORE"}):
            done.append(w)
            for t, o in wopt.items():
                opt[t][w] = o
            for g in weeks[w]:
                g["final"] = True
        else:
            break
    # Playoff-Spiele: entschieden, sobald Fleaflicker final meldet oder alle NFL-Spiele
    # der Spieler im Boxscore FINAL_SCORE sind (isFinalScore kommt oft Tage spaeter).
    for w in PO_WEEKS:
        for g in weeks.get(w) or []:
            if not g["playoff"] or g["final"]:
                continue
            bx = api(f"FetchLeagueBoxscore?sport=NFL&league_id={LEAGUE_ID}&fantasy_game_id={g['id']}&scoring_period={w}")
            st = set()
            for grp in bx.get("lineups") or []:
                for sl in grp.get("slots") or []:
                    for side in ("away", "home"):
                        for rg in ((sl.get(side) or {}).get("requestedGames") or []):
                            if rg.get("game"):
                                st.add(rg["game"].get("status"))
            if st and st <= {"FINAL_SCORE"}:
                g["final"] = True
                g["sa"] = val(val(((bx.get("pointsAway") or {}).get("total") or {}).get("value"))) or g["sa"]
                g["sh"] = val(val(((bx.get("pointsHome") or {}).get("total") or {}).get("value"))) or g["sh"]
            time.sleep(0.4)
    return teams, div, weeks, done, opt


# ---------------------------------------------------------------- Liga-Logik
class Season:
    def __init__(self, teams, div):
        self.teams, self.div = teams, div
        self.rec = {t: [0, 0, 0, 0, 0] for t in teams}   # S, N, U, Div-S, Div-N
        self.pf = defaultdict(float)
        self.h2h = defaultdict(int)                       # (t, o) -> Siege minus Niederlagen
        self.pfo = defaultdict(float)

    def copy(self):
        c = Season(self.teams, self.div)
        c.rec = {t: r[:] for t, r in self.rec.items()}
        c.pf, c.h2h, c.pfo = defaultdict(float, self.pf), defaultdict(int, self.h2h), defaultdict(float, self.pfo)
        return c

    def play(self, a, h, sa, sh):
        self.pf[a] += sa; self.pf[h] += sh
        for t, o, me, ot in ((a, h, sa, sh), (h, a, sh, sa)):
            r = self.rec[t]
            r[0 if me > ot else 1 if me < ot else 2] += 1
            if self.div[t] == self.div[o] and me != ot:
                r[3 if me > ot else 4] += 1
            if me != ot:
                self.h2h[(t, o)] += 1 if me > ot else -1

    def seeds(self):
        def pct(t):
            r = self.rec[t]; g = r[0] + r[1] + r[2]
            return (r[0] + .5 * r[2]) / g if g else 0

        def ordered(group):
            same_div = len({self.div[x] for x in group}) == 1
            def key(t):
                r = self.rec[t]; g = max(1, r[0] + r[1] + r[2])
                dv = r[3] / max(1, r[3] + r[4]) if same_div else 0
                return (pct(t), dv, sum(self.h2h[(t, o)] for o in group if o != t), self.pf[t] / g)
            return sorted(group, key=key, reverse=True)

        winners = ordered([ordered([t for t in self.teams if self.div[t] == d])[0] for d in set(self.div.values())])
        rest = ordered([t for t in self.teams if t not in winners])
        return winners + rest[:3]

    def slots(self, seeds, elim=None):
        out = {}
        non = sorted([t for t in self.teams if t not in seeds], key=lambda t: self.pfo[t])
        for i, t in enumerate(non):
            out[t] = i + 1
        n = len(non) + 1
        groups = [list(seeds)] if elim is None else \
            [[t for t in seeds if elim.get(t) == r] for r in ("wc", "semi", "final", "champ")]
        for grp in groups:
            for t in sorted(grp, key=lambda t: self.pfo[t]):
                out[t] = n; n += 1
        return out


def quant(a, p):
    a = sorted(a); return a[int(p * (len(a) - 1))]


def main():
    teams, div, weeks, done, opt = fetch()
    ids = sorted(teams)
    base = Season(ids, div)
    hist = {t: [] for t in ids}
    for w in done:
        for g in weeks[w]:
            base.play(g["a"], g["h"], g["sa"] or 0, g["sh"] or 0)
        for t in ids:
            base.pfo[t] += opt[t].get(w, 0)
        s = base.slots(base.seeds())
        for t in ids:
            hist[t].append(s[t])
    last = done[-1] if done else 0

    # Modell: Mischung aus Saisonschnitt und letzten 4 Wochen, Schwankung der Saison
    pts = defaultdict(list)
    for w in done:
        for g in weeks[w]:
            pts[g["a"]].append(g["sa"] or 0); pts[g["h"]].append(g["sh"] or 0)
    def model(series):
        if len(series) < 2:
            return 120.0, 30.0
        m = .5 * S.mean(series) + .5 * S.mean(series[-4:])
        return m, S.stdev(series)
    pm = {t: model(pts[t]) for t in ids}
    om = {t: model([opt[t][w] for w in done]) for t in ids}

    future = [w for w in range(last + 1, REG_WEEKS + 1)]
    cols = [f"W{w}" for w in future] + ["Draft"]
    # Echte Playoff-Paarungen aus Fleaflicker (nur wenn Regular Season fertig).
    # Runden mit angesetzten Spielen werden 1:1 uebernommen, entschiedene Spiele fix.
    po_games, po_done = {}, 0
    if not future:
        for w, rnd in zip(PO_WEEKS, ("wc", "semi", "final")):
            gs = [g for g in weeks.get(w) or [] if g["playoff"]]
            if gs:
                po_games[rnd] = gs
        for rnd in ("wc", "semi", "final"):
            if po_games.get(rnd) and all(g["final"] for g in po_games[rnd]):
                po_done += 1
            else:
                break
    po_set = None
    if po_games.get("wc"):
        po_set = {t for g in po_games["wc"] for t in (g["a"], g["h"])}
        later = {t for r in ("semi", "final") for g in po_games.get(r, []) for t in (g["a"], g["h"])}
        po_set |= (later - po_set)

    # Verlauf um entschiedene Playoff-Runden verlaengern: Ausgeschiedene stehen fest,
    # wer noch dabei ist, wird vorerst nach PfO hinter alle Ausgeschiedenen gereiht.
    if po_done and po_set:
        ps = set(po_set)
        if len(ps) == 6:
            ps.add(next(t for t in base.seeds() if t not in ps))
        elim_k = {}
        for rnd in ("wc", "semi", "final")[:po_done]:
            for g in po_games[rnd]:
                w_ = g["a"] if (g["sa"] or 0) > (g["sh"] or 0) else g["h"]
                elim_k[g["h"] if w_ == g["a"] else g["a"]] = rnd
            sl = base.slots(sorted(ps), {t: elim_k.get(t, "champ") for t in ps})
            for t in ids:
                hist[t].append(sl[t])

    rng = random.Random(42)
    sims = {t: [[] for _ in cols] for t in ids}
    po_count = defaultdict(int)
    for _ in range(N_SIM):
        s = base.copy()
        for i, w in enumerate(future):
            for g in weeks.get(w) or []:
                s.play(g["a"], g["h"], rng.gauss(*pm[g["a"]]), rng.gauss(*pm[g["h"]]))
            for t in ids:
                s.pfo[t] += rng.gauss(*om[t])
            sl = s.slots(s.seeds())
            for t in ids:
                sims[t][i].append(sl[t])
        seeds = s.seeds()
        if po_set and len(po_set) == 6:   # Freilos noch nicht angesetzt: unser Seed-Favorit
            po_set = po_set | {next(t for t in seeds if t not in po_set)}
        if po_set and len(po_set) == 7:
            # echte Playoff-Teams; Reihenfolge fuer noch nicht angesetzte Runden nach unserem Seeding,
            # das Freilos-Team (nicht in der ersten Runde) zuerst
            wc_teams = {t for g in po_games["wc"] for t in (g["a"], g["h"])}
            rank = {t: i for i, t in enumerate(seeds)}
            seeds = sorted(po_set, key=lambda t: (t in wc_teams, rank.get(t, 99)))
        for t in seeds:
            po_count[t] += 1
        elim = {t: "champ" for t in seeds}

        def sim(a, b):
            return a if rng.gauss(*pm[a]) > rng.gauss(*pm[b]) else b

        def real(g):
            if g["final"]:
                return g["a"] if (g["sa"] or 0) > (g["sh"] or 0) else g["h"]
            return sim(g["a"], g["h"])

        def play_round(rnd, pairs):
            win = []
            if po_games.get(rnd):
                for g in po_games[rnd]:
                    w_ = real(g); win.append(w_); elim[g["h"] if w_ == g["a"] else g["a"]] = rnd
            else:
                for a, b in pairs:
                    w_ = sim(a, b); win.append(w_); elim[b if w_ == a else a] = rnd
            return win

        wc_w = play_round("wc", ((seeds[1], seeds[6]), (seeds[2], seeds[5]), (seeds[3], seeds[4])))
        adv = [seeds[0]] + sorted(wc_w, key=seeds.index)
        fin = play_round("semi", ((adv[0], adv[3]), (adv[1], adv[2])))
        play_round("final", (tuple(fin),))
        for t, v in s.slots(seeds, elim).items():
            sims[t][-1].append(v)

    out = {"generated_utc": NOW.strftime("%Y-%m-%dT%H:%MZ"), "season": SEASON, "last_week": last,
           "reg_weeks": REG_WEEKS, "po_done": po_done, "cols": cols, "quantiles": list(QUANT), "teams": []}
    for t in ids:
        q = [[quant(c, p) for p in QUANT] for c in sims[t]]
        # Aeusseres Band nicht per Quantil (schneidet bei jedem Team 2,5 % ab, dann kann der
        # Erste "noch Zweiter werden", aber niemand mehr Erster), sondern ueber die Haeufigkeit.
        for col, c in zip(q, sims[t]):
            seen = [v for v in set(c) if c.count(v) >= P_MIN * len(c)]
            col[0], col[6] = min(seen + [col[1]]), max(seen + [col[5]])
        fixed = all(len(set(c)) == 1 for c in sims[t])
        out["teams"].append({"id": t, "name": teams[t], "short": SHORT.get(teams[t], teams[t]),
                             "hist": hist[t], "q": q, "fixed": fixed,
                             "playoff_share": round(po_count[t] / N_SIM, 3)})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"Saison {SEASON}, letzte fertige Woche {last}, Spalten {cols}")


if __name__ == "__main__":
    main()

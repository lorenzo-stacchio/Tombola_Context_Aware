#!/usr/bin/env python3
"""
Tombola Context-Aware — server locale, zero dipendenze (solo libreria standard).

  python3 server.py               # http://0.0.0.0:8000
  python3 server.py --port 9000 --db tombola.db

Stato condiviso in SQLite, aggiornamenti in tempo reale via Server-Sent Events.
Lo stile e i numeri di ogni "casa" vengono da un file JSON (cartella themes/ o
caricato a runtime da interfaccia / POST /api/themes).
"""
import argparse
import json
import mimetypes
import os
import queue
import random
import re
import secrets
import socket
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(ROOT, "static")
THEMES_DIR = os.path.join(ROOT, "themes")
DOCS_DIR = os.path.join(ROOT, "docs")

DB_LOCK = threading.Lock()
DB: sqlite3.Connection = None  # type: ignore

DEFAULT_PRIZES = [
    {"id": "ambo", "name": "Ambo", "count": 2},
    {"id": "terno", "name": "Terno", "count": 3},
    {"id": "quaterna", "name": "Quaterna", "count": 4},
    {"id": "cinquina", "name": "Cinquina", "count": 5},
    {"id": "tombola", "name": "Tombola", "count": "full"},
]


# --------------------------------------------------------------------------- DB
def init_db(path):
    global DB
    DB = sqlite3.connect(path, check_same_thread=False)
    DB.row_factory = sqlite3.Row
    DB.execute("PRAGMA journal_mode=WAL")
    DB.execute("PRAGMA foreign_keys=ON")
    DB.executescript(
        """
        CREATE TABLE IF NOT EXISTS themes (
            id TEXT PRIMARY KEY, json TEXT NOT NULL, updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS games (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, theme_id TEXT NOT NULL,
            host_token TEXT NOT NULL, created_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS draws (
            game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            seq INTEGER NOT NULL, number INTEGER NOT NULL, drawn_at REAL NOT NULL,
            PRIMARY KEY (game_id, seq), UNIQUE (game_id, number));
        CREATE TABLE IF NOT EXISTS players (
            id TEXT PRIMARY KEY,
            game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            name TEXT NOT NULL, created_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS cards (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id TEXT NOT NULL REFERENCES players(id) ON DELETE CASCADE,
            game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            grid TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS wins (
            game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
            prize_id TEXT NOT NULL, card_id INTEGER NOT NULL, seq INTEGER NOT NULL,
            PRIMARY KEY (game_id, prize_id, card_id));
        """
    )
    DB.commit()


def q(sql, args=(), one=False):
    with DB_LOCK:
        cur = DB.execute(sql, args)
        rows = cur.fetchall()
    return (rows[0] if rows else None) if one else rows


def ex(sql, args=()):
    with DB_LOCK:
        cur = DB.execute(sql, args)
        DB.commit()
        return cur


# ---------------------------------------------------------------- Theme config
class ThemeError(ValueError):
    pass


HEX_OR_CSS = re.compile(r"^[#(),.%\w\s-]{1,200}$")


def normalize_theme(t):
    """Valida un tema e lo completa con i default. Solleva ThemeError."""
    if not isinstance(t, dict):
        raise ThemeError("Il tema deve essere un oggetto JSON")
    errs = []
    tid = str(t.get("id", "")).strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", tid):
        errs.append("'id' obbligatorio: minuscole, numeri, '-' o '_' (max 64)")
    if not str(t.get("name", "")).strip():
        errs.append("'name' obbligatorio")

    nums = t.get("numbers") or {}
    nmin, nmax = nums.get("min", 1), nums.get("max", 90)
    card = t.get("card") or {}
    rows, cols, per_row = card.get("rows", 3), card.get("cols", 9), card.get("perRow", 5)
    for k, v in (("numbers.min", nmin), ("numbers.max", nmax), ("card.rows", rows),
                 ("card.cols", cols), ("card.perRow", per_row)):
        if not isinstance(v, int) or isinstance(v, bool):
            errs.append(f"'{k}' deve essere un intero")
    if not errs:
        total = nmax - nmin + 1
        if total < 10 or total > 500:
            errs.append("l'intervallo numeri deve contenere tra 10 e 500 valori")
        if not (1 <= rows <= 6 and 1 <= cols <= 12 and 1 <= per_row <= cols):
            errs.append("card: rows 1-6, cols 1-12, perRow tra 1 e cols")
        elif total // cols < rows:
            errs.append(f"troppi pochi numeri per {cols} colonne da {rows} righe")

    labels = t.get("labels") or {}
    if not isinstance(labels, dict):
        errs.append("'labels' deve essere un oggetto { \"numero\": \"testo\" | {text, emoji} }")
        labels = {}
    clean_labels = {}
    for k, v in labels.items():
        if not str(k).lstrip("-").isdigit():
            continue
        if isinstance(v, str):
            v = {"text": v}
        if isinstance(v, dict):
            clean_labels[str(int(k))] = {
                "text": str(v.get("text", ""))[:120],
                "emoji": str(v.get("emoji", ""))[:16],
            }

    prizes = t.get("prizes") or DEFAULT_PRIZES
    clean_prizes = []
    if not isinstance(prizes, list) or not prizes:
        errs.append("'prizes' deve essere una lista non vuota")
    else:
        seen = set()
        for p in prizes:
            if not isinstance(p, dict):
                errs.append("ogni premio deve essere un oggetto"); continue
            pid = str(p.get("id", "")).strip()
            cnt = p.get("count")
            if not pid or pid in seen:
                errs.append(f"premio con id mancante o duplicato: {pid!r}"); continue
            seen.add(pid)
            if cnt != "full" and not (isinstance(cnt, int) and 1 <= cnt <= (per_row if isinstance(per_row, int) else 5)):
                errs.append(f"premio {pid}: 'count' deve essere 1..perRow oppure \"full\"")
                continue
            clean_prizes.append({"id": pid, "name": str(p.get("name", pid))[:40], "count": cnt})

    style = t.get("style") or {}
    colors = style.get("colors") or {}
    clean_colors = {}
    for k, v in colors.items():
        if isinstance(v, str) and HEX_OR_CSS.match(v):
            clean_colors[str(k)] = v
    if errs:
        raise ThemeError("; ".join(errs))

    def s(v, n=200):
        return str(v)[:n] if v is not None else ""

    return {
        "id": tid,
        "name": s(t.get("name"), 80),
        "subtitle": s(t.get("subtitle"), 160),
        "house": s(t.get("house"), 80),
        "locale": s(t.get("locale") or "it-IT", 16),
        "numbers": {"min": nmin, "max": nmax},
        "card": {"rows": rows, "cols": cols, "perRow": per_row},
        "labels": clean_labels,
        "prizes": clean_prizes,
        "style": {
            "colors": clean_colors,
            "fonts": {k: s(v, 120) for k, v in (style.get("fonts") or {}).items()},
            "fontUrl": s(style.get("fontUrl"), 300),
            "background": s(style.get("background"), 400),
            "backgroundImage": s(style.get("backgroundImage"), 500),
            "radius": s(style.get("radius") or "14px", 20),
            "ornaments": [s(x, 8) for x in (style.get("ornaments") or [])][:8],
            "ballShape": s(style.get("ballShape") or "circle", 20),
        },
        "messages": {
            "draw": s((t.get("messages") or {}).get("draw") or "È uscito il {n}! {label}", 200),
            "win": s((t.get("messages") or {}).get("win") or "{player} ha fatto {prize}!", 200),
            "welcome": s((t.get("messages") or {}).get("welcome"), 200),
        },
        "speech": bool((t.get("speech") if t.get("speech") is not None else True)),
    }


def save_theme(raw):
    theme = normalize_theme(raw)
    ex("INSERT INTO themes(id, json, updated_at) VALUES(?,?,?) "
       "ON CONFLICT(id) DO UPDATE SET json=excluded.json, updated_at=excluded.updated_at",
       (theme["id"], json.dumps(theme, ensure_ascii=False), time.time()))
    # i giochi che usano questo tema ricevono subito il nuovo stile
    for g in q("SELECT id FROM games WHERE theme_id=?", (theme["id"],)):
        broadcast(g["id"])
    return theme


def get_theme(tid):
    r = q("SELECT json FROM themes WHERE id=?", (tid,), one=True)
    return json.loads(r["json"]) if r else None


def load_theme_files():
    if not os.path.isdir(THEMES_DIR):
        return
    for fn in sorted(os.listdir(THEMES_DIR)):
        if fn.endswith(".json"):
            try:
                with open(os.path.join(THEMES_DIR, fn), encoding="utf-8") as f:
                    save_theme(json.load(f))
                print(f"  tema caricato: {fn}")
            except (ThemeError, json.JSONDecodeError) as e:
                print(f"  ! tema {fn} non valido: {e}")


# --------------------------------------------------------------- Game logic
def generate_card(theme):
    nmin, nmax = theme["numbers"]["min"], theme["numbers"]["max"]
    rows, cols, per_row = theme["card"]["rows"], theme["card"]["cols"], theme["card"]["perRow"]
    total = nmax - nmin + 1
    # suddivide l'intervallo in `cols` colonne (come le decine della tombola classica)
    bounds = [nmin + (total * c) // cols for c in range(cols + 1)]
    while True:
        layout = [sorted(random.sample(range(cols), per_row)) for _ in range(rows)]
        need = [sum(c in r for r in layout) for c in range(cols)]
        if all(need[c] <= bounds[c + 1] - bounds[c] for c in range(cols)):
            break
    grid = [[None] * cols for _ in range(rows)]
    for c in range(cols):
        picked = sorted(random.sample(range(bounds[c], bounds[c + 1]), need[c]))
        for r in range(rows):
            if c in layout[r]:
                grid[r][c] = picked.pop(0)
    return grid


def check_wins(game_id, theme, seq):
    """Assegna i premi non ancora vinti a tutte le cartelle che li completano ora."""
    drawn = {r["number"] for r in q("SELECT number FROM draws WHERE game_id=?", (game_id,))}
    awarded = {r["prize_id"] for r in q("SELECT DISTINCT prize_id FROM wins WHERE game_id=?", (game_id,))}
    cards = [(r["id"], json.loads(r["grid"])) for r in q("SELECT id, grid FROM cards WHERE game_id=?", (game_id,))]
    new = []
    for p in theme["prizes"]:
        if p["id"] in awarded:
            continue
        winners = []
        for cid, grid in cards:
            if p["count"] == "full":
                ok = all(n in drawn for row in grid for n in row if n is not None)
            else:
                ok = any(sum(1 for n in row if n is not None and n in drawn) >= p["count"] for row in grid)
            if ok:
                winners.append(cid)
        for cid in winners:
            ex("INSERT OR IGNORE INTO wins(game_id, prize_id, card_id, seq) VALUES(?,?,?,?)",
               (game_id, p["id"], cid, seq))
            new.append((p["id"], cid))
    return new


def game_state(game_id):
    g = q("SELECT * FROM games WHERE id=?", (game_id,), one=True)
    if not g:
        return None
    theme = get_theme(g["theme_id"])
    draws = [r["number"] for r in q("SELECT number FROM draws WHERE game_id=? ORDER BY seq", (game_id,))]
    players = [
        {"id": r["id"], "name": r["name"], "cards": r["n"]}
        for r in q("SELECT p.id, p.name, COUNT(c.id) n FROM players p LEFT JOIN cards c ON c.player_id=p.id "
                   "WHERE p.game_id=? GROUP BY p.id ORDER BY p.created_at", (game_id,))
    ]
    wins = [
        {"prize": r["prize_id"], "card": r["card_id"], "player": r["name"], "seq": r["seq"]}
        for r in q("SELECT w.prize_id, w.card_id, w.seq, p.name FROM wins w JOIN cards c ON c.id=w.card_id "
                   "JOIN players p ON p.id=c.player_id WHERE w.game_id=? ORDER BY w.seq", (game_id,))
    ]
    return {"id": g["id"], "name": g["name"], "theme": theme, "draws": draws,
            "players": players, "wins": wins, "ts": time.time()}


# ------------------------------------------------------------ SSE broadcast
SUBS: dict = {}
SUBS_LOCK = threading.Lock()


def broadcast(game_id):
    state = game_state(game_id)
    if state is None:
        return
    data = json.dumps(state, ensure_ascii=False)
    with SUBS_LOCK:
        for qu in SUBS.get(game_id, []):
            qu.put(data)


# ------------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "TombolaCA/1.0"

    def log_message(self, fmt, *args):
        if "/events" not in (args[0] if args else ""):
            super().log_message(fmt, *args)

    # -- helpers
    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def err(self, msg, status=400):
        self.send_json({"error": msg}, status)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2_000_000:
            raise ValueError("body troppo grande")
        raw = self.rfile.read(n) if n else b"{}"
        return json.loads(raw or b"{}")

    def send_file(self, path, ctype=None):
        if not os.path.isfile(path):
            return self.err("non trovato", 404)
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype or (mimetypes.guess_type(path)[0] or "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def host_game(self, gid, data):
        g = q("SELECT * FROM games WHERE id=?", (gid,), one=True)
        if not g:
            self.err("partita non trovata", 404); return None
        if not secrets.compare_digest(str(data.get("host_token", "")), g["host_token"]):
            self.err("solo chi ha creato la partita può farlo", 403); return None
        return g

    # -- routing
    def do_GET(self):
        path = urlparse(self.path).path
        parts = [p for p in path.split("/") if p]
        try:
            if path in ("/", "/index.html"):
                return self.send_file(os.path.join(STATIC, "index.html"), "text/html; charset=utf-8")
            if parts[:1] == ["static"] and len(parts) == 2 and ".." not in parts[1]:
                return self.send_file(os.path.join(STATIC, parts[1]))
            if path == "/api/schema":
                return self.send_file(os.path.join(DOCS_DIR, "theme.schema.json"), "application/json; charset=utf-8")
            if path == "/api/prompt":
                return self.send_file(os.path.join(DOCS_DIR, "PROMPT_LLM.md"), "text/plain; charset=utf-8")
            if path == "/api/themes":
                out = []
                for r in q("SELECT json FROM themes ORDER BY updated_at DESC"):
                    t = json.loads(r["json"])
                    out.append({"id": t["id"], "name": t["name"], "subtitle": t["subtitle"], "house": t["house"],
                                "ornaments": t["style"]["ornaments"]})
                return self.send_json(out)
            if parts[:2] == ["api", "themes"] and len(parts) == 3:
                t = get_theme(parts[2])
                return self.send_json(t) if t else self.err("tema non trovato", 404)
            if path == "/api/games":
                return self.send_json([
                    {"id": r["id"], "name": r["name"], "theme_id": r["theme_id"], "draws": r["n"]}
                    for r in q("SELECT g.*, (SELECT COUNT(*) FROM draws d WHERE d.game_id=g.id) n "
                               "FROM games g ORDER BY created_at DESC LIMIT 50")])
            if parts[:2] == ["api", "games"] and len(parts) == 3:
                s = game_state(parts[2])
                return self.send_json(s) if s else self.err("partita non trovata", 404)
            if parts[:2] == ["api", "games"] and len(parts) == 4 and parts[3] == "events":
                return self.sse(parts[2])
            if parts[:2] == ["api", "players"] and len(parts) == 3:
                p = q("SELECT * FROM players WHERE id=?", (parts[2],), one=True)
                if not p:
                    return self.err("giocatore non trovato", 404)
                cards = [{"id": r["id"], "grid": json.loads(r["grid"])}
                         for r in q("SELECT * FROM cards WHERE player_id=? ORDER BY id", (p["id"],))]
                return self.send_json({"id": p["id"], "name": p["name"], "game_id": p["game_id"], "cards": cards})
            self.err("non trovato", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            data = self.body()
        except (ValueError, json.JSONDecodeError) as e:
            return self.err(f"JSON non valido: {e}")
        try:
            if parts == ["api", "themes"]:
                try:
                    t = save_theme(data)
                except ThemeError as e:
                    return self.err(str(e), 422)
                return self.send_json({"ok": True, "id": t["id"], "theme": t})

            if parts == ["api", "games"]:
                theme = get_theme(str(data.get("theme_id", "")))
                if not theme:
                    return self.err("tema non trovato", 404)
                gid = secrets.token_urlsafe(5).replace("-", "x").replace("_", "y")
                token = secrets.token_urlsafe(16)
                name = str(data.get("name") or "").strip()[:80]  # vuoto = usa il nome del tema
                ex("INSERT INTO games(id,name,theme_id,host_token,created_at) VALUES(?,?,?,?,?)",
                   (gid, name, theme["id"], token, time.time()))
                return self.send_json({"id": gid, "host_token": token})

            if parts[:2] == ["api", "games"] and len(parts) == 4:
                gid, action = parts[2], parts[3]

                if action == "players":
                    g = q("SELECT * FROM games WHERE id=?", (gid,), one=True)
                    if not g:
                        return self.err("partita non trovata", 404)
                    name = str(data.get("name", "")).strip()[:40]
                    if not name:
                        return self.err("serve un nome")
                    n = max(1, min(6, int(data.get("cards") or 1)))
                    theme = get_theme(g["theme_id"])
                    pid = secrets.token_urlsafe(9)
                    ex("INSERT INTO players(id,game_id,name,created_at) VALUES(?,?,?,?)", (pid, gid, name, time.time()))
                    for _ in range(n):
                        ex("INSERT INTO cards(player_id,game_id,grid) VALUES(?,?,?)",
                           (pid, gid, json.dumps(generate_card(theme))))
                    seq = (q("SELECT MAX(seq) m FROM draws WHERE game_id=?", (gid,), one=True)["m"]) or 0
                    if seq:
                        check_wins(gid, theme, seq)
                    broadcast(gid)
                    return self.send_json({"player_id": pid})

                g = self.host_game(gid, data)
                if not g:
                    return
                theme = get_theme(g["theme_id"])

                if action == "draw":
                    drawn = {r["number"] for r in q("SELECT number FROM draws WHERE game_id=?", (gid,))}
                    pool = [n for n in range(theme["numbers"]["min"], theme["numbers"]["max"] + 1) if n not in drawn]
                    if not pool:
                        return self.err("tutti i numeri sono già usciti")
                    n = random.choice(pool)
                    seq = len(drawn) + 1
                    ex("INSERT INTO draws(game_id,seq,number,drawn_at) VALUES(?,?,?,?)", (gid, seq, n, time.time()))
                    new = check_wins(gid, theme, seq)
                    broadcast(gid)
                    return self.send_json({"number": n, "seq": seq, "new_wins": new})

                if action == "undo":
                    last = q("SELECT MAX(seq) m FROM draws WHERE game_id=?", (gid,), one=True)["m"]
                    if last:
                        ex("DELETE FROM draws WHERE game_id=? AND seq=?", (gid, last))
                        ex("DELETE FROM wins WHERE game_id=? AND seq=?", (gid, last))
                    broadcast(gid)
                    return self.send_json({"ok": True})

                if action == "reset":
                    ex("DELETE FROM draws WHERE game_id=?", (gid,))
                    ex("DELETE FROM wins WHERE game_id=?", (gid,))
                    if data.get("new_cards"):
                        for c in q("SELECT id FROM cards WHERE game_id=?", (gid,)):
                            ex("UPDATE cards SET grid=? WHERE id=?", (json.dumps(generate_card(theme)), c["id"]))
                    broadcast(gid)
                    return self.send_json({"ok": True})

                if action == "theme":
                    new = get_theme(str(data.get("theme_id", "")))
                    if not new:
                        return self.err("tema non trovato", 404)
                    same_shape = new["numbers"] == theme["numbers"] and new["card"] == theme["card"]
                    has_draws = q("SELECT 1 FROM draws WHERE game_id=? LIMIT 1", (gid,), one=True)
                    if not same_shape:
                        if has_draws:
                            return self.err("il nuovo tema ha numeri/cartelle diversi: azzera la partita prima di cambiarlo", 409)
                        for c in q("SELECT id FROM cards WHERE game_id=?", (gid,)):
                            ex("UPDATE cards SET grid=? WHERE id=?", (json.dumps(generate_card(new)), c["id"]))
                    ex("UPDATE games SET theme_id=? WHERE id=?", (new["id"], gid))
                    broadcast(gid)
                    return self.send_json({"ok": True, "cards_regenerated": not same_shape})

            self.err("non trovato", 404)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def sse(self, gid):
        state = game_state(gid)
        if state is None:
            return self.err("partita non trovata", 404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        qu = queue.Queue()
        with SUBS_LOCK:
            SUBS.setdefault(gid, []).append(qu)
        try:
            self.wfile.write(f"data: {json.dumps(state, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
            while True:
                try:
                    msg = qu.get(timeout=15)
                    self.wfile.write(f"data: {msg}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with SUBS_LOCK:
                SUBS.get(gid, []).remove(qu)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main():
    ap = argparse.ArgumentParser(description="Tombola Context-Aware")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--db", default=os.path.join(ROOT, "tombola.db"))
    a = ap.parse_args()
    init_db(a.db)
    print("Caricamento temi da themes/ ...")
    load_theme_files()
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    print(f"\n🎲 Tombola pronta!  Su questo PC: http://localhost:{a.port}")
    print(f"   Dagli altri dispositivi in casa: http://{lan_ip()}:{a.port}\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nCiao!")


if __name__ == "__main__":
    main()

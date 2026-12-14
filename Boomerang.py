"""
Boomerang Save System
Passive, event-driven, multi-game save file backup.
"""

import os
import sys
import json
import shutil
import time
import threading
import logging
from datetime import datetime
from pathlib import Path

import psutil
from flask import Flask, jsonify, render_template, request

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────
DEFAULT_CONFIG = {
    "backup_dir": r"C:\Users\Prowler\Desktop\Boomerang",
    "grace_period": 60,
    "auto_detect": True,
    "port": 5000,
    "games": [
        {
            "name": "VotV",
            "exe": "VotV.exe",
            "max_backups": 10,
            "settle_delay": 30,
            "manual": False,
            "saves": [
                r"C:\Users\Prowler\AppData\Local\VotV\Saved\SaveGames\s_Prowl_1.sav",
                r"C:\Users\Prowler\AppData\Local\VotV\Saved\SaveGames\data.sav"
            ]
        }
    ]
}

CONFIG_FILE = Path(__file__).parent / "config.json"


def load_config():
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            cfg = json.load(f)
        return {**DEFAULT_CONFIG, **cfg}
    return json.loads(json.dumps(DEFAULT_CONFIG))


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


# ─────────────────────────────────────────────
# STATE
# ─────────────────────────────────────────────
cfg = load_config()
_state = {
    "active_game": None,
    "last_seen": {},
    "watching": False,
    "last_backup": {},
}
_lock = threading.Lock()
_observer = None
_settling_global = {}
_active_saves = set()


def update_active_saves():
    global _active_saves
    _active_saves = set()
    if _state["active_game"] is not None:
        idx = _state["active_game"]
        if 0 <= idx < len(cfg["games"]):
            _active_saves = {sf.lower() for sf in cfg["games"][idx]["saves"]}


# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
os.makedirs(cfg["backup_dir"], exist_ok=True)
LOG_FILE = os.path.join(cfg["backup_dir"], "backup.log")

from logging.handlers import RotatingFileHandler
_fmt = logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S")
_fh = RotatingFileHandler(LOG_FILE, maxBytes=1_000_000, backupCount=3)
_fh.setFormatter(_fmt)
_ch = logging.StreamHandler()
_ch.setFormatter(_fmt)
logging.basicConfig(level=logging.INFO, handlers=[_fh, _ch])
log = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# BACKUP LOGIC
# ─────────────────────────────────────────────


def game_backup_dir(game_name):
    """Per-game subfolder inside the backup home."""
    d = Path(cfg["backup_dir"]) / game_name
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_backups(game_name, save_path):
    p = Path(save_path)
    return sorted(
        game_backup_dir(game_name).glob(f"{p.stem}_*{p.suffix}"),
        key=lambda f: f.stat().st_mtime
    )


def get_orphans(game_name, saves):
    """Return backup files in this game's folder that don't match any current save."""
    watched = [(Path(sf).stem, Path(sf).suffix) for sf in saves]
    suffixes = {s for _, s in watched}
    orphans = []
    gdir = Path(cfg["backup_dir"]) / game_name
    if not gdir.exists():
        return []
    for f in gdir.iterdir():
        if f.suffix not in suffixes:
            continue
        if not any(f.name.startswith(stem + "_") for stem, _ in watched):
            orphans.append(f)
    return sorted(orphans, key=lambda f: f.stat().st_mtime)


def _all_watched_saves():
    saves = []
    for game in cfg["games"]:
        saves.extend(game["saves"])
    return saves


def do_backup(game_name, save_path, max_backups):
    p = Path(save_path)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = game_backup_dir(game_name) / f"{p.stem}_{ts}{p.suffix}"
    shutil.copy2(save_path, dest)
    log.info(f"Backup: {dest.name}")

    with _lock:
        _state["last_backup"][save_path] = ts

    backups = get_backups(game_name, save_path)
    while len(backups) > max_backups:
        oldest = backups.pop(0)
        oldest.unlink()
        log.info(f"Removed: {oldest.name}")


def settle_and_backup(game_name, save_path, settle_delay, max_backups):
    time.sleep(settle_delay)
    try:
        size1 = os.path.getsize(save_path)
        time.sleep(1)
        size2 = os.path.getsize(save_path)
        if size1 != size2 or size1 == 0:
            log.info(f"File still changing after settle — skipping: {Path(save_path).name}")
            return
    except OSError:
        return
    do_backup(game_name, save_path, max_backups)


# ─────────────────────────────────────────────
# PROCESS DETECTION
# ─────────────────────────────────────────────


def process_loop(stop_event):
    while not stop_event.is_set():
        try:
            if not cfg["auto_detect"]:
                # Auto-detect OFF: only manual toggles matter
                active = None
                for i, game in enumerate(cfg["games"]):
                    if game.get("manual"):
                        active = i
                        break
                if active != _state["active_game"]:
                    _state["active_game"] = active
                    update_active_saves()
                    if active is not None:
                        log.info(f"Active (manual): {cfg['games'][active]['name']}")
                    else:
                        log.info("No active game.")
                time.sleep(5)
                continue

            running = {p.info["name"].lower() for p in psutil.process_iter(["name"])}
        except Exception:
            time.sleep(5)
            continue

        now = time.time()

        for i, game in enumerate(cfg["games"]):
            if game["exe"].lower() in running:
                _state["last_seen"][i] = now

        # Priority 1: manual toggle
        active = None
        for i, game in enumerate(cfg["games"]):
            if game.get("manual"):
                active = i
                break

        # Priority 2: running exe (within grace period)
        if active is None:
            for i, game in enumerate(cfg["games"]):
                last = _state["last_seen"].get(i, 0)
                if cfg["grace_period"] > 0:
                    if (now - last) <= cfg["grace_period"]:
                        active = i
                        break
                else:
                    if game["exe"].lower() in running:
                        active = i
                        break

        if active != _state["active_game"]:
            old = _state["active_game"]
            _state["active_game"] = active
            update_active_saves()
            if active is not None:
                log.info(f"Active game: {cfg['games'][active]['name']}")
            elif old is not None:
                log.info("No active game.")

        time.sleep(5)


# ─────────────────────────────────────────────
# WATCHDOG
# ─────────────────────────────────────────────


def run_watchdog(stop_event):
    global _observer
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler

    dirs = set()
    for game in cfg["games"]:
        for sf in game["saves"]:
            dirs.add(os.path.dirname(sf))

    class Handler(FileSystemEventHandler):
        def on_modified(self, event):
            if event.src_path.lower() not in _active_saves:
                return
            full = event.src_path
            if _settling_global.get(full):
                return
            _settling_global[full] = True
            try:
                # Find which game owns this save
                for game in cfg["games"]:
                    if full.lower() in {sf.lower() for sf in game["saves"]}:
                        settle_and_backup(game["name"], full, game["settle_delay"], game["max_backups"])
                        break
            finally:
                _settling_global[full] = False

    observer = Observer()
    for d in dirs:
        observer.schedule(Handler(), d, recursive=False)
    observer.start()
    _observer = observer

    with _lock:
        _state["watching"] = True
    log.info(f"Watching {len(dirs)} director(y/ies)")

    try:
        while not stop_event.is_set():
            time.sleep(0.5)
    finally:
        observer.stop()
        observer.join()
        with _lock:
            _state["watching"] = False
        log.info("Stopped.")


# ─────────────────────────────────────────────
# FLASK APP
# ─────────────────────────────────────────────
app = Flask(__name__)


# ── PAGE 1: GAMES ────────────────────────────


@app.route("/")
def page_games():
    games_data = []
    running = set()
    if cfg["auto_detect"]:
        try:
            running = {p.info["name"].lower() for p in psutil.process_iter(["name"])}
        except Exception:
            pass

    for i, game in enumerate(cfg["games"]):
        is_running = game["exe"].lower() in running
        is_active = (i == _state["active_game"])
        games_data.append({
            "name": game["name"],
            "exe": game["exe"],
            "running": is_running,
            "active": is_active,
            "manual": game.get("manual", False),
            "save_count": len(game["saves"]),
        })

    return render_template("games.html",
        games=games_data,
        active_idx=_state["active_game"],
        cfg=cfg,
        state=_state
    )


# ── PAGE 2: SAVES ────────────────────────────


@app.route("/game/<int:idx>")
def page_saves(idx):
    if idx < 0 or idx >= len(cfg["games"]):
        return "Game not found", 404

    game = cfg["games"][idx]
    saves = game["saves"]

    backups_raw = {sf: get_backups(game["name"], sf) for sf in saves}
    backups_json = {
        sf: [{"name": f.name, "size": f.stat().st_size} for f in files]
        for sf, files in backups_raw.items()
    }
    orphans = get_orphans(game["name"], saves)
    orphans_json = [{"name": f.name, "size": f.stat().st_size} for f in orphans]

    return render_template("saves.html",
        game=game,
        game_idx=idx,
        cfg=cfg,
        state=_state,
        backups=backups_raw,
        backups_json=backups_json,
        orphans=orphans,
        orphans_json=orphans_json
    )


# ── API: GAMES ───────────────────────────────


@app.route("/api/add_game", methods=["POST"])
def api_add_game():
    data = request.json
    name = data.get("name", "").strip()
    exe = data.get("exe", "").strip()
    if not name or not exe:
        return jsonify(error="Name and exe required"), 400
    if any(g["name"].lower() == name.lower() for g in cfg["games"]):
        return jsonify(error="Game already exists"), 400

    cfg["games"].append({
        "name": name,
        "exe": exe,
        "max_backups": 10,
        "settle_delay": 30,
        "manual": False,
        "saves": []
    })
    save_config(cfg)
    log.info(f"Added game: {name}")
    return jsonify(ok=True)


@app.route("/api/remove_game", methods=["POST"])
def api_remove_game():
    data = request.json
    idx = data.get("idx", -1)
    if idx < 0 or idx >= len(cfg["games"]):
        return jsonify(error="Invalid index"), 400
    name = cfg["games"][idx]["name"]
    cfg["games"].pop(idx)
    if _state["active_game"] == idx:
        _state["active_game"] = None
        update_active_saves()
    save_config(cfg)
    log.info(f"Removed game: {name}")
    return jsonify(ok=True)


@app.route("/api/toggle_manual", methods=["POST"])
def api_toggle_manual():
    data = request.json
    idx = data.get("idx", -1)
    if idx < 0 or idx >= len(cfg["games"]):
        return jsonify(error="Invalid index"), 400

    turning_on = not cfg["games"][idx].get("manual", False)

    if turning_on:
        for i, g in enumerate(cfg["games"]):
            g["manual"] = (i == idx)
    else:
        cfg["games"][idx]["manual"] = False

    save_config(cfg)
    log.info(f"Manual {'ON' if turning_on else 'OFF'}: {cfg['games'][idx]['name']}")
    return jsonify(ok=True, manual=turning_on)


# ── API: SAVES ───────────────────────────────


@app.route("/api/add_save", methods=["POST"])
def api_add_save():
    data = request.json
    idx = data.get("game_idx", -1)
    path = data.get("path", "").strip()
    if idx < 0 or idx >= len(cfg["games"]):
        return jsonify(error="Invalid game"), 400
    if not path:
        return jsonify(error="Empty path"), 400
    if path in cfg["games"][idx]["saves"]:
        return jsonify(error="Already watching this file"), 400

    cfg["games"][idx]["saves"].append(path)
    save_config(cfg)
    update_active_saves()
    log.info(f"Added save: {path}")
    return jsonify(ok=True)


@app.route("/api/remove_save", methods=["POST"])
def api_remove_save():
    data = request.json
    idx = data.get("game_idx", -1)
    path = data.get("path", "")
    if idx < 0 or idx >= len(cfg["games"]):
        return jsonify(error="Invalid game"), 400
    if path not in cfg["games"][idx]["saves"]:
        return jsonify(error="Not found"), 400
    cfg["games"][idx]["saves"].remove(path)
    save_config(cfg)
    update_active_saves()
    log.info(f"Removed save: {path}")
    return jsonify(ok=True)


# ── API: BACKUPS ─────────────────────────────


@app.route("/api/backup", methods=["POST"])
def api_backup():
    data = request.json
    game_idx = data.get("game_idx", -1)
    save_idx = data.get("save_idx", -1)
    if game_idx < 0 or game_idx >= len(cfg["games"]):
        return jsonify(error="Invalid game"), 400
    game = cfg["games"][game_idx]
    if save_idx < 0 or save_idx >= len(game["saves"]):
        return jsonify(error="Invalid index"), 400
    sf = game["saves"][save_idx]
    if not os.path.exists(sf):
        return jsonify(error="File not found"), 404
    threading.Thread(
        target=do_backup,
        args=(game["name"], sf, game["max_backups"]),
        daemon=True
    ).start()
    return jsonify(ok=True)   


@app.route("/api/restore", methods=["POST"])
def api_restore():
    data = request.json
    filename = data.get("filename", "")
    target = data.get("target", "")
    # Find the game's backup subfolder
    game_name = data.get("game_name", "")
    src = Path(cfg["backup_dir"]) / game_name / filename
    if not src.exists():
        return jsonify(error="Backup not found"), 404
    if not target or not os.path.exists(target):
        return jsonify(error="Target not found"), 404
    shutil.copy2(src, target)
    log.info(f"Restored {filename} -> {Path(target).name}")
    return jsonify(ok=True)


@app.route("/api/delete_backup", methods=["POST"])
def api_delete_backup():
    data = request.json
    filename = data.get("filename", "")
    game_name = data.get("game_name", "")
    if not filename:
        return jsonify(error="Empty filename"), 400
    target = Path(cfg["backup_dir"]) / game_name / filename
    if not target.exists() or not target.is_file():
        return jsonify(error="File not found"), 404
    target.unlink()
    log.info(f"Deleted backup: {filename}")
    return jsonify(ok=True)


# ── API: SETTINGS ────────────────────────────


@app.route("/api/config", methods=["POST"])
def api_config():
    data = request.json
    allowed = ["backup_dir", "grace_period", "auto_detect", "port"]
    for k in allowed:
        if k in data:
            cfg[k] = data[k]
    save_config(cfg)
    os.makedirs(cfg["backup_dir"], exist_ok=True)
    return jsonify(ok=True)


@app.route("/api/game_config", methods=["POST"])
def api_game_config():
    data = request.json
    idx = data.get("game_idx", -1)
    if idx < 0 or idx >= len(cfg["games"]):
        return jsonify(error="Invalid game"), 400
    allowed = ["max_backups", "settle_delay"]
    for k in allowed:
        if k in data:
            cfg["games"][idx][k] = data[k]
    save_config(cfg)
    return jsonify(ok=True)


# ─────────────────────────────────────────────
if __name__ == "__main__":
    stop_event = threading.Event()

    t_proc = threading.Thread(target=process_loop, args=(stop_event,), daemon=True)
    t_proc.start()

    t_watch = threading.Thread(target=run_watchdog, args=(stop_event,), daemon=True)
    t_watch.start()

    app.run(host="127.0.0.1", port=cfg["port"], debug=False)   
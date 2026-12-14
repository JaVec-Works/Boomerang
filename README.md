# Boomerang Save System

*sits idle, catches every save*

A lightweight, event-driven save file backup tool. Watches your save files,
creates timestamped copies on every change, keeps the last N, deletes the rest.

No service. No installer. No system tray. You launch it, it runs, you close it.

## Why

Most modern games have cloud saves and rolling autosaves. Retro titles,
indie games, and stubborn engines do not. One bad write and 40 hours are gone.

Boomerang fills that gap. It's also useful for any file you want a passive
rolling backup of — documents, spreadsheets, code, whatever.

## Features

- **Passive / event-driven** — sits at ~0% CPU until the file actually changes
- **Settle delay** — waits for the game to finish flushing before copying
- **Grace period** — keeps watching briefly after the game exits (crash-restart safe)
- **Auto-detect or Manual** — process detection via `psutil`, or you toggle it yourself
- **Per-game subfolders** — organized, no cross-contamination
- **Orphan detection** — renamed or removed save files surface for cleanup
- **Local web console** — status, restore, delete, settings. No native GUI.
- **3 dependencies** — Flask, watchdog, psutil. That's it.

## Quick Start

```bash
# 1. Clone
git clone https://github.com/JaVec-Works/Boomerang.git
cd Boomerang

# 2. Install (one-time)
Install.bat

# 3. Run
Boomerang.bat
````

Open `http://localhost:5000` in your browser.

Add a game, add its save files, play. That's it.

## How It Works

1. You launch a game (or toggle Manual mode)
    
2. Boomerang detects the process and activates that game's save files
    
3. When a save file changes, it waits `settle_delay` seconds, verifies stability, copies
    
4. Keeps the last `max_backups` copies per file, deletes older
    
5. Game exits → grace period counts down → monitoring stops → ~0% CPU
    

## Configuration

All settings live in `config.json` (created on first run). You can also  
edit everything from the web console.

|   |   |   |
|---|---|---|
|Setting|Scope|Description|
|`backup_dir`|Global|Tool home. Each game gets a subfolder inside.|
|`grace_period`|Global|Seconds to keep watching after game exits. 0 = immediate.|
|`auto_detect`|Global|ON = psutil process detection. OFF = manual toggles only.|
|`max_backups`|Per-game|Rolling backup count per save file.|
|`settle_delay`|Per-game|Seconds to wait after change before copying.|

## Requirements

- Python 3.10+
    
- Windows (uses `ReadDirectoryChangesW` via watchdog)
    

## Philosophy

- **Foreground, not a service.** You control when it lives and dies.
    
- **No phone home.** No telemetry, no updates, no accounts.
    
- **No hidden tricks.** 3 dependencies, one config file, readable code.
    
- **Local only.** Everything stays on your machine.
    

## License

MIT — free for personal and non-commercial use.

If you want to use Boomerang commercially (selling it, bundling it,  
offering it as a service), reach out via GitHub Issues.

Donations are appreciated and go toward keeping this alive:  
[GitHub Sponsors](https://github.com/sponsors/JaVec-Works)

## Credits

Built by [JaVec-Works](https://github.com/JaVec-Works).  
AI-assisted by Brave.


---

**Repo structure:**

```
Boomerang/  
├── .gitignore  
├── LICENSE  
├── README.md  
├── requirements.txt  
├── Install.bat  
├── Boomerang.bat  
├── Boomerang.py  
└── templates/  
├── games.html  
└── saves.html
```

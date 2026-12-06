# lichess-stat-grabber

A small local web server that pulls a Lichess player's public stats — a
dashboard **and** transparent, OBS-ready overlay URLs. Data is fetched with the
official [`berserk`](https://pypi.org/project/berserk/) Lichess API client.

## What it shows

- Profile: title, patron status, country, join date, last seen, time played
- Game counts: total / wins / losses / draws
- Ratings per time control (bullet, blitz, rapid, ...) with progress and game counts
- A rating-history sparkline for the variant with the most recorded days

Data comes from the public [Lichess API](https://lichess.org/api). No account or
API token is required.

## Requirements

- Python 3.10+ and [uv](https://docs.astral.sh/uv/)

## Install

```bash
uv sync
```

## Run

```bash
uv run main.py
```

This opens a small **launcher window** where you can:

- set or change your **Lichess username** (validated against Lichess, saved for
  next time),
- see and start/stop the local web **server** (auto-starts on launch),
- open the dashboard or settings in your browser.

Open <http://127.0.0.1:5000/> in your browser (the launcher can do this for you).

### Headless mode

Prefer the terminal (e.g. on a server, or just no window)? Use `--no-gui`:

```bash
uv run main.py --no-gui
```

On the **first launch** it prompts for your username, validates it, and remembers
it for later runs:

```
No Lichess username is configured yet.
(Your saved username is stored locally and can be changed later.)

Lichess username: DrNykterstein
  OK Using Lichess user 'DrNykterstein'.

Dashboard running at http://127.0.0.1:5000/
Press Ctrl+C to stop.
```

## Build a standalone executable

A [PyInstaller](https://pyinstaller.org/) spec is included, so you can build a
single `lichess-stat-grabber.exe` that needs no Python installed:

```bash
uv run pyinstaller --noconfirm lichess-stat-grabber.spec
```

(with [mise](https://mise.jdx.dev/): `mise run package`)

The executable is written to `dist/lichess-stat-grabber.exe`. Double-clicking it
opens the launcher window. The spec bundles `templates/` and `static/`, marks the
app as windowed (no console), and collects the Flask/`berserk` dependency data.

## OBS overlays

Every stat is also available as its own tiny page (transparent background, no
chrome) that you can add to OBS as a **Browser** source. Combine several stats by
joining their tokens with `+`:

| URL | Shows |
| --- | --- |
| `http://127.0.0.1:5000/puzzle_rating` | just the puzzle rating |
| `http://127.0.0.1:5000/blitz_rating` | just the blitz rating |
| `http://127.0.0.1:5000/puzzle_rating+blitz_rating` | puzzle **and** blitz rating |
| `http://127.0.0.1:5000/wins+losses+draws` | win / loss / draw counts |
| `http://127.0.0.1:5000/username+win_rate` | username and win rate |

Overlays update **live**: the server watches your stats in the background and pushes
new values the instant they change (Server-Sent Events), so there's no timer and
no page reload.

### Tokens

A token is either `<perf>_<field>` or a profile field.

- **`<perf>`**: `ultraBullet`, `bullet`, `blitz`, `rapid`, `classical`,
  `correspondence`, `chess960`, `crazyhouse`, `antichess`, `atomic`, `horde`,
  `kingOfTheHill`, `racingKings`, `threeCheck`, `puzzle`, `storm`, `racer`,
  `streak`. Matching ignores case/underscores, so `ultra_bullet_rating` works.
- **`<field>`**: `rating`, `games`, `prog`, `rd`, `prov`.
- **Profile fields**: `username`, `title`, `patron`, `country`, `joined`, `seen`,
  `play_time`, `total_games`, `rated_games`, `wins`, `losses`, `draws`,
  `win_rate`, `url`.

### Options (query string)

```
/puzzle_rating+blitz_rating?size=48&color=%23ffcc00&layout=row&label=1&refresh=30&bg=transparent
```

| Option    | Default       | Description                                             |
| --------- | ------------- | ------------------------------------------------------- |
| `size`    | `36`          | Font size in px (8–200)                                 |
| `color`   | `%23ffffff`   | Text colour (URL-encoded, e.g. `%23ff0000` for red)     |
| `layout`  | `row`         | `row` (side by side) or `column`                        |
| `label`   | `1`           | `1` shows labels (`Blitz: 1761`), `0` shows value only   |
| `refresh` | `0`           | Optional safety-net poll in seconds; `0` = live push only |
| `hold`    | `1`           | Puzzle values held until a puzzle is completed; `0` = off |
| `fit`     | `1`           | Auto-shrink so everything fits the source box; `0` = off  |
| `bg`      | `transparent` | Page background (keep transparent for OBS)              |

### How updates work

Overlays don't poll. Each page opens a persistent **Server-Sent Events** stream
(`/events/<spec>`); a background monitor re-checks the configured user's stats
every 5 seconds, and the moment anything changes it pushes the new values to
every connected overlay (updates are applied in place, so there's no flicker).
`EventSource` reconnects automatically if the stream drops, and the browser
falls back to polling if SSE isn't available.

### Puzzle ratings hold until you finish

Lichess only ever exposes your rating for **completed** puzzles, so a puzzle
overlay (`puzzle_rating`, `puzzle_games`, ...) is **held steady while you solve**
and only ticks over once you complete a puzzle — it can't change mid-solve.
Pass `?hold=0` to turn the hold off and update on every change instead.

## Change the username

Three ways:

1. **From the launcher window** - type a new name and click **Save** (it's
   validated against Lichess before being stored).
2. **From the web UI** - click **Change user** in the top bar, or visit
   <http://127.0.0.1:5000/settings>, enter a new name, and save.
3. **From the command line** - pass `--user`:

   ```bash
   uv run main.py --user penguingim1
   ```

## Command-line options

| Option        | Default     | Description                                         |
| ------------- | ----------- | --------------------------------------------------- |
| `--user NAME` | *(saved)*   | Lichess username to use; saved for future launches  |
| `--host HOST` | `127.0.0.1` | Interface to bind                                   |
| `--port PORT` | `5000`      | Port to bind                                        |
| `--no-gui`    | off         | Run the web server in the terminal (no launcher)    |
| `--debug`     | off         | Run Flask in debug mode (`--no-gui` only)           |

## JSON API

```
GET /api/stats                      ->  {"user": {...}, "rating_history": [...]}
GET /api/overlay/puzzle_rating      ->  {"items": [{"token": "...", "label": "...", "value": "..."}], "error": null}
GET /api/overlay/blitz_rating+rapid_rating  ->  the same shape, one item per token
GET /events/blitz_rating            ->  text/event-stream; pushes an update on every change
```

## Where settings are stored

Just one value (your username) is persisted as JSON in your OS config directory:

- **Windows:** `%APPDATA%\lichess-stat-grabber\config.json`
- **macOS:** `~/Library/Application Support/lichess-stat-grabber/config.json`
- **Linux:** `$XDG_CONFIG_HOME/lichess-stat-grabber/config.json` (or `~/.config/...`)

Delete that file to be prompted again.

## Project layout

```
main.py            # entry point (GUI by default; --no-gui for terminal mode)
gui.py             # Tkinter launcher window
server.py          # runs the Flask app on a background thread (start/stop)
config.py          # load/save the remembered username
lichess_client.py  # Lichess API access via the official berserk client (+ cache)
monitor.py         # background watcher that pushes stat changes to overlays (SSE)
overlay.py         # resolve overlay stat specs like puzzle_rating+blitz_rating
formatting.py      # shared date / play-time formatting helpers
webapp.py          # Flask app (routes + view helpers)
templates/         # Jinja templates (dashboard, settings, overlay)
static/style.css   # dashboard styles
lichess-stat-grabber.spec  # PyInstaller build recipe
```


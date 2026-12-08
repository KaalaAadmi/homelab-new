# Sherpa

The household's media request bot for Discord, and the request service YETI calls.
Setup, Discord server layout and commands: see "Discord server and Sherpa" in the main README.

```
sherpa/
  config.py    settings from environment variables (docker/sherpa/.env)
  models.py    Kind (movie, series, anime, music, book, comic, manga), Result, Requester
  clients.py   one client per app: Seerr, Radarr, Sonarr, Lidarr, Chaptarr, Mylar3, Suwayomi, yubal
  db.py        who asked for what (Postgres database "sherpa")
  service.py   search, request, sync (status, sizes, deletions), downloads, space
  bot.py       Discord slash commands, menus, buttons, "it's ready" posts
  api.py       HTTP API for YETI (bearer token)
```

Choosing a version ("Choose size…" for films, series and anime): Sherpa adds the item to
Radarr/Sonarr the way Seerr would (it reads Seerr's own Radarr/Sonarr settings for profile and
folder), but unmonitored and without searching. It asks for releases (`GET /api/v3/release`), keeps
only the ones the profile accepts, and grabs the picked one (`POST /api/v3/release`). The request is
recorded under the same Seerr reference as a normal request, so sync and "it's ready" work the same.
If someone opens the picker and walks away, the item stays in Radarr/Sonarr unmonitored and nothing
downloads.

Manga searches every Suwayomi source in SUWAYOMI_LANGS in parallel (20 s each; a slow or broken
source is skipped) and merges the results, exact title matches first.

`/youtube <link>` hands the link to yubal (YUBAL_URL, default `http://yubal:8000`). A link with
`list=` becomes a yubal subscription (re-synced on yubal's schedule, synced once straight away),
recorded as `yubal:sub:<id>`; it counts as available once yubal has synced it, and as deleted once
the subscription is removed in yubal. Anything else (a song, a video, or a mix/radio yubal can't
subscribe to) is a one-off job, `yubal:job:<id>`, available when the job completes. yubal keeps jobs in
memory, so a job it no longer knows is marked failed unless it had already finished. Sizes aren't
tracked for YouTube downloads.

Music requests through Lidarr: a new artist is added monitored, with `albumsToMonitor` set to the
requested album, so only that album is monitored and searched (the rest of the discography stays off).
The monitor type is "missing", not "none": with "none" Lidarr unmonitors the artist too, and then RSS
and automatic searches skip its albums. Sync monitors (and searches) any requested album whose album
or artist Lidarr still has unmonitored.

Rules the code keeps:
- Search, request and read only. No client has a delete or settings call (yubal's sync button
  and subscribing to a playlist are requests).
- The first person to request an item owns it until it's deleted from the app.
- Household requests are never held for approval (Seerr requests left pending are approved).

Tests (need a local Postgres; the DSN is in tests/conftest.py, or set SHERPA_TEST_DSN):
```bash
pip install -r requirements-dev.txt
pytest
```

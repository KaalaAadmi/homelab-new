# HomeLab

Docker Compose stacks for the homelab. One folder per stack under `docker/`.
Secrets live in a local `.env` per stack (never committed); each stack has a `.env.example`.

The box runs **Ubuntu Server 26.04 LTS**. To set it up again from nothing (or move it off Fedora),
see [Rebuilding the box](#rebuilding-the-box).

## Where everything lives

```
~/homelab/                      this git repo
  docker/<stack>/compose.yaml   + your local .env
~/volumes/                      app settings and databases (backed up)
~/data/                         downloads and media, one folder so moves are instant
  torrents/{movies,tv,anime,music,comics,books,audiobooks}   Deluge downloads here
  media/{movies,tv,anime,music,comics,manga,books,audiobooks,podcasts}
                                the *arr apps file finished downloads here;
                                Jellyfin, Audiobookshelf and Kavita read it
  tdarr-cache/                  Tdarr's scratch space while it re-encodes
  nextcloud/                    Nextcloud files
~/immich/                       Immich photos and videos (on this disk; second copy on /mnt/data)
~/projects/                     your code (code-server can see it)
~/vault/                        Markdown copy of your Obsidian vault (livesync-bridge, YETI)
/opt/yeti/                      YETI's repo (deployed by its own runbook)
/mnt/data/                      the second disk (2 TB, ext4, label "data")
  data/                         bind-mounted onto ~/data
  backups/{postgres,yeti}/      nightly dumps, which Backrest sends to Google Drive
  backups/immich-library/       the second copy of the photos (never sent to Drive)
  backups/wardrobe/             the second copy of the wardrobe pictures (never sent to Drive)
```

`~` is resolved with `${HOME}`, so **always run `docker compose` as your own user, never with `sudo`**
(with `sudo`, `${HOME}` becomes `/root` and every path points to the wrong place).

## One-time setup

The Ansible playbook does all of this (`ansible/README.md`). By hand:

```bash
# Let your user run docker without sudo (log out and back in afterwards)
sudo usermod -aG docker $USER

# Shared networks: "homelab" for Caddy, cloudflared, Glance, Prometheus and YETI to reach services,
# "db" for apps to reach the shared Postgres, "yeti-memory" (no way out) for YETI's memory.
docker network create --subnet 172.20.0.0/16 --ip-range 172.20.128.0/17 --gateway 172.20.0.1 homelab
docker network create db
docker network create --internal yeti-memory

# Folders, owned by you
mkdir -p ~/volumes ~/volumes/{n8n,suwayomi,recyclarr,diun,vaultwarden} ~/volumes/opengym/data ~/volumes/models ~/projects
mkdir -p ~/volumes/livesync-bridge/dat ~/vault
mkdir -p ~/data/{torrents,media}/{movies,tv,anime,music,comics,books,audiobooks} ~/data/media/{podcasts,manga}
mkdir -p ~/data/tdarr-cache ~/data/nextcloud ~/immich/backups
sudo install -d -o $USER -g $USER /mnt/data/backups/postgres
```

Docker creates any other folder it needs inside `~/volumes` by itself.
The `:z` / `:Z` flags on bind mounts are for SELinux (Fedora); Ubuntu ignores them.

### Fixed addresses on `homelab`

Docker hands out addresses from `172.20.128.0/17` only, so these are never given to anything else:

| Address | Container | Why |
|---|---|---|
| `172.20.0.2` | `caddy` | the only source of `X-Forwarded-For` YETI believes (`YETI_TRUSTED_PROXY`) |
| `172.20.0.3` | `cloudflared` | tells tunnel visitors from everyone else (`YETI_TUNNEL_ADDRESS`) |
| `172.20.0.4` | reserved for YETI's Discord bot | `YETI_BOT_ADDRESS` in YETI's `.env` |

A network's subnet can't be changed: take its containers down, remove it and create it again.

### No raw sockets (`NET_RAW`)

YETI trusts some callers by address alone, so every container on `homelab`, `db` or `yeti-memory`
has `cap_drop: [NET_RAW]`. `python3 scripts/check_net_raw.py` fails if one doesn't (run it after
adding a service; needs PyYAML). Exceptions:

- **uptime-kuma**: its Ping monitors. The `ping` binary carries the `NET_RAW` file capability, so
  without it ping does not start at all.

cAdvisor is `privileged`, which keeps every capability whatever `cap_drop` says, so it is on its own
`monitoring` network with Prometheus instead of `homelab`. Home Assistant and the other host-network
containers are not on these networks.

## Stacks

Every web UI is also at `https://<name>.<HOME_DOMAIN>` through Caddy (see "Local HTTPS names").

| Stack | What | Port(s) | Name(s) |
|---|---|---|---|
| `postgres` | Shared Postgres 17 + pgvector: one database and login per app | – (Docker network `db` only) | – |
| `media` | Gluetun (NordVPN), Deluge, Prowlarr, FlareSolverr, Radarr, Sonarr, Lidarr, Mylar3, Bazarr, Seerr, Jellyfin | 8112, 9696, 7878, 8989, 8686, 8090, 6767, 5055, 8096 | deluge, prowlarr, radarr, sonarr, lidarr, mylar, bazarr, seerr, jellyfin |
| `media` (books) | Chaptarr (ebooks + audiobooks), Audiobookshelf (audiobooks, ebooks), Kavita (comics, manga) | 8789, 13378, 5001 | chaptarr, audiobooks, comics |
| `media` (manga) | Suwayomi (downloads manga, behind the VPN), Komf (series details for Kavita) | 4567, 8086 | manga, komf |
| `media` (YouTube) | yubal (YouTube Music songs, albums and synced playlists) | – | yubal |
| `media` (profiles) | Recyclarr (TRaSH Guides quality profiles for Sonarr and Radarr, daily) | – | – |
| `media` (queue) | Cleanuparr (replaces stalled or crawling downloads with another release) | 11011 | cleanuparr |
| `media` (discovery) | SuggestArr, Boxarr, Blockbusterr | 5000, 8888, 9091 | suggestarr, boxarr, blockbusterr |
| `media` (extras) | Tdarr (re-encode), Jellydash (Jellyfin stats), arr-readonly (YETI's download status) | 8265, 8094, – | tdarr, jellydash |
| `sherpa` | Sherpa: the Discord bot for media requests (all seven kinds), and YETI's way to request | 8320 (YETI's API, Tailscale only) | – |
| `ai` | LiteLLM, OmniRoute, llama-swap (small local models), SearXNG, Open WebUI | 4000, 20128, 8099, 8089, 3010 | litellm, omniroute, llama, search, chat |
| `homeassistant` | Home Assistant, Music Assistant (music player), ESPHome (Voice PE firmware), Mosquitto, Matter server, Zigbee2MQTT | 8123, 8095, 8097, 6052, 1883, 8080 | ha, music, esphome, zigbee |
| `caddy` | Reverse proxy with a wildcard HTTPS certificate | 80, 443 | – |
| `adguard` | AdGuard Home (DNS + ad blocking) | 53, 3000 | adguard |
| `monitoring` | Prometheus, Grafana, node-exporter, cAdvisor | 1234, 9898, 8282 | grafana, prometheus |
| `dashboard` | Glance + read-only Docker socket proxy | 8081 | glance |
| `portainer` | Portainer | 9443 | portainer |
| `authentik` | Authentik SSO | 9000, 9444 | auth |
| `cloudflared` | Cloudflare Tunnel (public access for chosen apps) | – | – |
| `backrest` | Encrypted backups to Google Drive (restic through rclone) | none (only via `backrest`) | backrest |
| `nextcloud` | Nextcloud + Redis (database on the shared Postgres) | 9875, 9876 | nextcloud |
| `firefly` | Firefly III + importer + cron (database on the shared Postgres) | 1212, 1313 | firefly, importer |
| `immich` | Immich | 2283 | immich |
| `miniflux` | Miniflux RSS reader (YETI's news feeds) | 8085 | miniflux |
| `speedtest-tracker` | Speedtest Tracker | 8070 | speedtest |
| `uptime-kuma` | Uptime Kuma: phone alerts when a service stops answering | 3001 | uptime |
| `kan` | Kan boards (Trello-style) | 3005 | kan |
| `paperless` | Paperless-ngx: searchable scans and PDFs (bills, letters, warranties) | 8010 | docs |
| `mealie` | Mealie: recipes, meal plans, shopping lists | 9925 | recipes |
| `convertx` | ConvertX: convert images, video, audio, documents and ebooks in the browser | 3030 | convert |
| `shotlisted` | ShotListed: reel plans and captions (code in `~/projects/shot-listed`, built here) | 3020 | shotlisted |
| `wardrobe` | Wardrobe Engine: outfits from your Immich wardrobe album and buy-or-skip second opinions, for YETI (code in `~/projects/wardrobe-engine`, built here) | none (YETI calls `wardrobe-engine:8000` on `homelab`) | – |
| `twogether-ai` | TwoGether's AI worker: bedtime stories and cards on your own model (code in `~/projects/twogether`, built here) | none (outgoing only) | – |
| `n8n` | n8n automations | 5678 | n8n |
| `opengym` | openGym workout tracker | 8283 | gym |
| `neohabit` | Neohabit habit tracker | 8284 | habits |
| `code-server` | VS Code in the browser (sees `~/homelab` and `~/projects` only) | 8443 | code |
| `vaultwarden` | Vaultwarden password manager (Bitwarden apps) | 8222 | vault |
| `ops` | Dozzle (container logs), Diun (update alerts to Discord), read-only socket proxy | none (only via `logs`) | logs |
| `scrutiny` | Scrutiny: SSD health, warns before a drive fails | 8087 | disks |
| `obsidian-livesync` | CouchDB + livesync-bridge (Markdown copy of the vault in `~/vault`) | 5984 | couchdb |

**Must run on the box in Dublin:** `homeassistant` (the Zigbee dongle and devices must be in the same house)
and `adguard` + `caddy` if they're your home network's DNS. Everything else can run on either box.

## Addresses from inside Docker

A container on a shared network is called by name and the port **inside** the container. Calling it at
`host.docker.internal:<published port>` from the same network meets ufw and times out;
`python3 scripts/check_host_internal.py` fails on that (run it with the other checks after adding a
stack; needs PyYAML). These are also Uptime Kuma's HTTP check addresses, as Kuma is on `homelab`.
Generated: `python3 scripts/reach_table.py --readme`.

`python3 scripts/check_caddy_aliases.py` does the same job for the `https://<name>.<HOME_DOMAIN>` names
("Local HTTPS names").

<!-- reach_table: start -->
| Stack | Container | Networks | From `homelab` | Health path |
|---|---|---|---|---|
| adguard | adguardhome | homelab | `adguardhome:3000` |  |
| ai | litellm | ai_ai, db, homelab, yeti-memory | `litellm:4000` |  |
| ai | omniroute | ai_ai | `host.docker.internal:20128` |  |
| ai | omniroute-valkey | ai_ai | not reachable from homelab |  |
| ai | llama-swap | ai_ai | `host.docker.internal:8099` |  |
| ai | searxng | ai_ai, homelab | `searxng:8080` |  |
| ai | open-webui | ai_ai, homelab | `open-webui:8080` |  |
| authentik | authentik-server | db, homelab | `authentik-server:9000` |  |
| authentik | authentik-worker-1 | db | not reachable from homelab |  |
| backrest | backrest | homelab | `backrest:9898` |  |
| caddy | caddy | homelab | `caddy:80` |  |
| cloudflared | cloudflared | homelab | not reachable from homelab |  |
| code-server | code-server | code-server_default | `host.docker.internal:8443` |  |
| convertx | convertx | convertx_default | `host.docker.internal:3030` |  |
| dashboard | glance | dashboard_dashboard, homelab | `glance:8080` |  |
| dashboard | socket-proxy | dashboard_dashboard | not reachable from homelab |  |
| firefly | firefly_iii_core | db, firefly_firefly | `host.docker.internal:1212` |  |
| firefly | firefly_iii_importer | firefly_firefly | `host.docker.internal:1313` |  |
| firefly | firefly_iii_cron | firefly_firefly | not reachable from homelab |  |
| homeassistant | homeassistant | host | `host.docker.internal:8123` |  |
| homeassistant | music-assistant | host | `host.docker.internal:8095` |  |
| homeassistant | yt-po-token | homeassistant_homeassistant, media | not reachable from homelab |  |
| homeassistant | esphome | host | `host.docker.internal:6052` |  |
| homeassistant | mosquitto | homeassistant_homeassistant | `host.docker.internal:1883` |  |
| homeassistant | matter-server | host | not reachable from homelab |  |
| homeassistant | zigbee2mqtt | homeassistant_homeassistant, homelab | `zigbee2mqtt:8080` |  |
| immich | immich_server | immich_default | `host.docker.internal:2283` |  |
| immich | immich_machine_learning | immich_default | not reachable from homelab |  |
| immich | immich_redis | immich_default | not reachable from homelab |  |
| immich | immich_postgres | immich_default | not reachable from homelab |  |
| kan | kan-migrate-1 | db | not reachable from homelab |  |
| kan | kan | db | `host.docker.internal:3005` |  |
| mealie | mealie | db, homelab | `mealie:9000` |  |
| media | gluetun | media | not reachable from homelab |  |
| media | deluge | media | `host.docker.internal:8112` |  |
| media | prowlarr | media | `host.docker.internal:9696` |  |
| media | flaresolverr | media | not reachable from homelab |  |
| media | suwayomi | media | `host.docker.internal:4567` |  |
| media | radarr | media | `host.docker.internal:7878` |  |
| media | sonarr | media | `host.docker.internal:8989` |  |
| media | lidarr | media | `host.docker.internal:8686` |  |
| media | mylar3 | homelab, media | `mylar3:8090` |  |
| media | bazarr | homelab, media | `bazarr:6767` |  |
| media | seerr | homelab, media | `seerr:5055` |  |
| media | jellyfin | media | `host.docker.internal:8096` |  |
| media | chaptarr | media | `host.docker.internal:8789` |  |
| media | audiobookshelf | media | `host.docker.internal:13378` |  |
| media | kavita | media | `host.docker.internal:5001` |  |
| media | komf | homelab, media | `komf:8085` |  |
| media | recyclarr | media | not reachable from homelab |  |
| media | suggestarr | homelab, media | `suggestarr:5000` |  |
| media | cleanuparr | homelab, media | `cleanuparr:11011` |  |
| media | yubal | homelab, media | `yubal:8000` |  |
| media | boxarr | homelab, media | `boxarr:8888` |  |
| media | blockbusterr | homelab, media | `blockbusterr:9090` |  |
| media | tdarr | homelab, media | `tdarr:8265` |  |
| media | jellydash | media | `host.docker.internal:8094` |  |
| media | arr-readonly | homelab, media | `arr-readonly:8080` |  |
| miniflux | miniflux | db, homelab | `miniflux:8080` |  |
| monitoring | prometheus | homelab, monitoring_monitoring | `prometheus:9090` |  |
| monitoring | grafana | homelab | `grafana:3000` |  |
| monitoring | node-exporter | homelab | `node-exporter:9100` |  |
| monitoring | cadvisor | monitoring_monitoring | `host.docker.internal:8282` |  |
| n8n | n8n | db, homelab | `n8n:5678` |  |
| neohabit | neohabit-backend-1 | db, neohabit_neohabit | not reachable from homelab |  |
| neohabit | neohabit-frontend-1 | neohabit_neohabit | not reachable from homelab |  |
| neohabit | neohabit-web-1 | neohabit_neohabit | `host.docker.internal:8284` |  |
| nextcloud | nextcloud-redis-1 | nextcloud_nextcloud | not reachable from homelab |  |
| nextcloud | nextcloud | db, homelab, nextcloud_nextcloud | `nextcloud:80` |  |
| obsidian-livesync | obsidian-livesync | obsidian-livesync_default | `host.docker.internal:5984` | `/_up` |
| obsidian-livesync | livesync-bridge | obsidian-livesync_default | not reachable from homelab |  |
| opengym | opengym-api-1 | opengym_opengym | not reachable from homelab |  |
| opengym | opengym-web-1 | opengym_opengym | `host.docker.internal:8283` |  |
| ops | ops-socket-proxy | ops_ops | not reachable from homelab |  |
| ops | dozzle | homelab, ops_ops | `dozzle:8080` |  |
| ops | diun | ops_ops, ops_outbound | not reachable from homelab |  |
| paperless | paperless-broker | paperless_default | not reachable from homelab |  |
| paperless | paperless | db, homelab, paperless_default | `paperless:8000` |  |
| portainer | portainer | portainer_default | `host.docker.internal:9443` |  |
| postgres | postgres | db, yeti-memory | not reachable from homelab |  |
| scrutiny | scrutiny | homelab | `scrutiny:8080` |  |
| sherpa | sherpa | db, media | `host.docker.internal:8320` |  |
| shotlisted | shotlisted-web | db, homelab | `shotlisted-web:3000` |  |
| shotlisted | shotlisted-worker | homelab | not reachable from homelab |  |
| speedtest-tracker | speedtest-tracker | db | `host.docker.internal:8070` |  |
| twogether-ai | twogether-ai-worker | twogether-ai_default | not reachable from homelab |  |
| uptime-kuma | uptime-kuma | homelab, uptime-kuma_kuma | `uptime-kuma:3001` |  |
| uptime-kuma | kuma-socket-proxy | uptime-kuma_kuma | not reachable from homelab |  |
| vaultwarden | vaultwarden | db | `host.docker.internal:8222` |  |
| wardrobe | wardrobe-engine | db, homelab, wardrobe-browser | `wardrobe-engine:8000` |  |
| wardrobe | wardrobe-browserless | wardrobe-browser | not reachable from homelab |  |
<!-- reach_table: end -->

## Start a stack

First create every `.env` at once. The script fills in all passwords, secret keys, matching
database passwords and web addresses, then lists what's left for you
(**ENV-SETUP.md** explains every value and where to get it):
```bash
cd ~/homelab && python3 scripts/make-env.py
```
To see which `.env` files or keys are still missing (for instance keys a `git pull` added to an
example; names only, never values): `python3 scripts/env-missing.py`. It also warns about an address in
a `.env` that uses a host name other than this box's, such as the one from before a reinstall.

Then, for each stack:
```bash
cd ~/homelab/docker/<stack>
nano .env                   # fill in anything the script listed for this stack
docker compose up -d
docker compose ps           # everything should say "running" / "healthy"
docker compose logs -f      # if not
```

Suggested order: `adguard`, `caddy`, `postgres`, `monitoring`, `dashboard`, `portainer`, `media`,
`homeassistant`, `ai`, then the rest. `cloudflared` last, once the services it points at are up.
The full order is in `scripts/rebuild/stacks.txt`.
Every stack that uses a database needs `postgres` running first.

**Never put a comment on the same line as a value in `.env`.** Compose reads
`KEY=   # note` as the value `# note`, not as empty. The examples keep comments on their own lines.

## Who can reach what

Docker opens every published port in its own firewall rules, which skip ufw and firewalld.
Without the steps below, anyone on your home Wi-Fi (flatmates, guests) can open Tdarr,
Prometheus, llama-swap and the rest directly. Three layers fix that:

**1. Limit Docker's ports to Tailscale** (`host/firewall`). From the home network only Caddy
(80/443), DNS (53), Jellyfin (8096, for TV apps) and MQTT (1883) stay open; everything else is
reachable only from your Tailscale devices and from other containers.
```bash
sudo install -m 755 host/firewall/docker-user-firewall.sh /usr/local/sbin/
sudo install -m 644 host/firewall/docker-user-firewall.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now docker-user-firewall.service
sudo iptables -S DOCKER-USER          # check the rules are there
```
(Assumes your home network isn't in 172.16.0.0/12; most routers use 192.168.x.x. To open
another port to the home network, add it to `LAN_ALLOWED_TCP` in the script and re-run it.)

**2. Firewall the box itself** (ufw, for SSH and Home Assistant, which uses the host network).
Replace 192.168.1.0/24 with your home network (run it again after moving to another network):
```bash
sudo ufw default deny incoming && sudo ufw default allow outgoing
sudo ufw allow in on tailscale0                                   # first, so you don't lock yourself out
sudo ufw allow from 192.168.1.0/24 to any port 22 proto tcp       # SSH from home, key-only
sudo ufw allow from 192.168.1.0/24 to any port 8123 proto tcp     # Home Assistant
sudo ufw allow from 192.168.1.0/24 to any port 5353 proto udp     # mDNS, device discovery
sudo ufw allow from 192.168.1.0/24 to any port 5540 proto udp     # Matter
sudo ufw allow from 192.168.1.0/24 to any port 8097 proto tcp     # Music Assistant: speakers fetch the audio here
sudo ufw allow from 172.16.0.0/12 to any port 8123 proto tcp comment 'containers to Home Assistant'
sudo ufw allow from 172.16.0.0/12 to any port 8095 proto tcp comment 'containers to Music Assistant'
sudo ufw allow from 172.16.0.0/12 to any port 6052 proto tcp comment 'containers to ESPHome'
sudo ufw enable
```
The last three are for Caddy, Glance, Uptime Kuma and YETI, which reach the host-network apps at
`host.docker.internal`: that traffic meets ufw. So does a **published** port when the calling and
the target container share a network (both on `homelab`): these rules don't open those, and such a
URL times out. Use the container's name there ("Addresses from inside Docker").
If a smart-home device stops being found, its integration may need one more port from the LAN.
(Still on Fedora: it uses firewalld, not ufw; never run both. Put `tailscale0` in the `trusted`
zone and open the same ports in the `home` zone.)

**3. A login in front of apps that have none.** Caddy asks for an Authentik login before showing
Glance, Prometheus, Tdarr, llama-swap, SearXNG, Komf, Bazarr, Mylar3, Boxarr, Blockbusterr,
SuggestArr, Zigbee2MQTT, Dozzle, Scrutiny and Backrest (`import protected` in the Caddyfile). Set it up once:
1. Authentik → Applications → Providers → Create → **Proxy Provider** named `homelab-forward-auth`,
   mode **Forward auth (domain level)**, Authentication URL `https://auth.<HOME_DOMAIN>`,
   Cookie domain `<HOME_DOMAIN>`.
2. Applications → Create an application `Homelab` using that provider. Under its Policy bindings,
   allow only your own account (or a `homelab-admins` group), so flatmates' accounts can't get in.
3. Outposts → edit **authentik Embedded Outpost** → add the `Homelab` application. In the same
   dialog open **Advanced settings** and set `authentik_host: https://auth.<HOME_DOMAIN>/`
   (a full URL). Authentik can't tell its own address, and if this stays `http://localhost`, every
   protected page sends you to `http://localhost/application/o/authorize/...`, which doesn't load.
4. `cd ~/homelab/docker/caddy && docker compose restart`. Opening e.g. `https://tdarr.<HOME_DOMAIN>`
   should now show the Authentik login first.

Apps with their own login (the *arr apps, Seerr, Jellyfin, Nextcloud, Grafana, Portainer and so on)
are left alone, so you don't log in twice.

## fail2ban

Bans an address for an hour after 5 failed logins. It watches SSH and Vaultwarden (where a
password guesser would go). Authentik has its own lockout for repeated failures.
```bash
sudo apt install -y fail2ban
sudo cp host/fail2ban/filter.d/vaultwarden*.conf /etc/fail2ban/filter.d/
sed "s/YOUR_USER/$USER/" host/fail2ban/jail.d/homelab.local | sudo tee /etc/fail2ban/jail.d/homelab.local >/dev/null
sudo systemctl enable --now fail2ban && sudo systemctl restart fail2ban
sudo fail2ban-client status                # should list sshd, vaultwarden, vaultwarden-admin
```
Your own Tailscale and container addresses are never banned. Start Vaultwarden once before
fail2ban, so its log file exists. Unban an address: `sudo fail2ban-client unban <ip>`.

## Shared Postgres

One Postgres 17 (with pgvector) serves Authentik, Miniflux, Speedtest Tracker, Nextcloud, Firefly,
LiteLLM, Kan, n8n, Neohabit and later YETI. Each app has its own database and login and can't
open anyone else's. Immich keeps its own database; CouchDB stays for Obsidian.

1. `cd ~/homelab/docker/postgres && cp .env.example .env && nano .env`: set `POSTGRES_PASSWORD`
   and one password per app (`openssl rand -hex 24` for each).
2. `docker compose up -d`. On the first start it creates every database that has a password.
3. Put each app's password in that app's own `.env` too (each example says which line).
4. Adding an app later: add its line to `init/10-app-databases.sh` and its password to `.env`, then
   ```bash
   docker compose up -d
   docker exec postgres bash /docker-entrypoint-initdb.d/10-app-databases.sh
   ```

**Every container.** The playbook (`--tags user_timers`) runs `docker/uptime-kuma/container-check.sh`
every 2 minutes. In Uptime Kuma add a **Push** monitor named `Every container` (heartbeat interval
`300`) and put its URL in `docker/uptime-kuma/.env` as `CONTAINERS_PUSH_URL`, with `localhost:3001` as
the host.

**Backups.** `./backup.sh` dumps every database to `/mnt/data/backups/postgres` (`BACKUP_DIR` in
`.env`; change it and `docker compose up -d`) and keeps 14 days. To run it nightly at 03:30:
```bash
mkdir -p ~/.config/systemd/user
cat > ~/.config/systemd/user/postgres-backup.service <<EOF
[Service]
Type=oneshot
ExecStart=%h/homelab/docker/postgres/backup.sh
EOF
cat > ~/.config/systemd/user/postgres-backup.timer <<EOF
[Timer]
OnCalendar=*-*-* 03:30
Persistent=true
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload && systemctl --user enable --now postgres-backup.timer
sudo loginctl enable-linger $USER     # so it runs even when you're not logged in
```
Check it worked: `systemctl --user list-timers postgres-backup.timer` shows the next run, and
`journalctl --user -u postgres-backup` shows the last one.

**Get told when a backup fails.** Uptime Kuma can't see a backup from outside, so the script checks
in with it instead (a *Push* monitor). It reports "down" straight away if a dump fails, and if it
doesn't check in at all for 25 hours (box off, timer broken), Uptime Kuma marks it down by itself.
Either way you get a message in `#alerts`.
1. Set up Uptime Kuma's Discord notification for `#alerts` first (Discord → Wiring `#alerts`,
   below), so the new monitor can use it.
2. Uptime Kuma → **+ Add New Monitor**: Monitor Type **Push**, Friendly Name `Postgres backup`,
   **Heartbeat Interval `90000`** seconds (25 hours), Retries `0`. Under Notifications, tick the
   `#alerts` Discord one. Copy the **Push URL**, then Save.
3. In `docker/postgres/.env`, set `BACKUP_PUSH_URL` to that URL with `localhost:3001` as the host:
   `BACKUP_PUSH_URL=http://localhost:3001/api/push/<token>`. Leave off the `?status=up...` part
   or keep it; the script adds its own.
4. Run it once by hand: `~/homelab/docker/postgres/backup.sh`. The monitor turns green with
   "N databases backed up". (Until the first check-in it shows Pending, not Down.)
5. Optional test of the alert: Pause the monitor, set Heartbeat Interval to `60`, Resume, wait two
   minutes: `#alerts` gets a "down" message. Run the script again to clear it, and put the
   interval back to `90000`.

Upgrading Postgres to a new major version upgrades every app's database at once: dump first,
and read the release notes.

## AI stack (LiteLLM, OmniRoute, local models, SearXNG)

1. Download the two small models (about 1.1 GB together):
   ```bash
   cd ~/volumes/models
   curl -LO https://huggingface.co/Qwen/Qwen3-Embedding-0.6B-GGUF/resolve/main/Qwen3-Embedding-0.6B-Q8_0.gguf
   curl -LO https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/main/Qwen3-4B-Q4_K_M.gguf
   ```
2. `cd ~/homelab/docker/ai`, copy both examples (`.env` and `omniroute.env`), fill them in, then
   `docker compose up -d`.
3. **OmniRoute** (`https://omniroute.<HOME_DOMAIN>`): sign in with `INITIAL_PASSWORD` and change it.
   Add only API-key providers (Groq, Cerebras, NVIDIA NIM, Cloudflare). Don't connect any
   subscription login, and leave its stealth mode and no-account pools off. Create an API key
   and put it in `OMNIROUTE_API_KEY` in `.env`, then `docker compose up -d` again.
4. **LiteLLM** (`https://litellm.<HOME_DOMAIN>/ui`, sign in with the master key): create one virtual
   key per caller with its own budget: `yeti-core`, `yeti-coding`, `shotlisted`, `suggestarr`, `wardrobe`
   (that one by command: ENV-SETUP.md → wardrobe).
   The model roles are in `litellm/config.yaml`; `yeti-private`, `yeti-vision`, `yeti-embed`,
   `wardrobe-vision` and `wardrobe-text` never go to the cloud. There is no `yeti-stt` or `yeti-tts`
   model yet, so YETI's voice is off.
5. Test it:
   ```bash
   curl -s http://localhost:4000/v1/chat/completions -H "Authorization: Bearer <a virtual key>" \
     -H 'Content-Type: application/json' -d '{"model":"yeti-fast","messages":[{"role":"user","content":"hi"}]}'
   curl -s 'http://localhost:8089/search?q=dublin+weather&format=json' | head -c 300
   ```

## Vault copy for YETI (livesync-bridge)

livesync-bridge keeps `~/vault` (plain Markdown) and your Obsidian vault in sync in both
directions, through CouchDB. YETI reads and writes the Markdown copy.
1. The bridge runs as user 1993 inside its container, so give it and you access to `~/vault`:
   ```bash
   sudo apt install -y acl
   sudo setfacl -R -m u:1993:rwX -m d:u:1993:rwX -m u:$USER:rwX -m d:u:$USER:rwX ~/vault
   ```
2. Copy `docker/obsidian-livesync/livesync-bridge.config.example.json` to
   `~/volumes/livesync-bridge/dat/config.json` and fill in the CouchDB password, the database name
   your LiveSync plugin uses, and your end-to-end encryption passphrase (Obsidian → LiveSync settings).
   It holds secrets, which is why it lives in `~/volumes`, not in the repo.
3. `cd ~/homelab/docker/obsidian-livesync && docker compose up -d --build`. The first build takes
   a few minutes. `docker compose logs -f livesync-bridge` should show notes arriving in `~/vault`.
4. Hourly git commits of `~/vault`, so any change (yours or YETI's) can be undone:
   ```bash
   mkdir -p ~/.config/systemd/user
   cp host/vault-git/vault-git.{service,timer} ~/.config/systemd/user/
   systemctl --user daemon-reload && systemctl --user enable --now vault-git.timer
   ```

## Vaultwarden

1. Add `VAULTWARDEN_DB_PASSWORD` to `docker/postgres/.env`, then run the database script
   (Shared Postgres, step 4). Put the same password in `docker/vaultwarden/.env`.
2. `docker compose up -d`, open `https://vault.<HOME_DOMAIN>`, create your account.
3. Set `SIGNUPS_ALLOWED=false` and `docker compose up -d`. Invite anyone else from `/admin`.
4. In the Bitwarden apps, choose **Self-hosted** and enter `https://vault.<HOME_DOMAIN>`.
   Away from home your phone needs Tailscale on to sync; the apps keep an offline copy meanwhile.
5. Turn on two-step login for your account (Settings → Security → Two-step login).

Your passwords now live on this box, so the nightly Postgres backup matters more than ever.

## Ops: Dozzle, Diun, Scrutiny

- **Dozzle** (`https://logs.<HOME_DOMAIN>`, behind the Authentik login): live logs for every
  container. It reads Docker through a read-only proxy and can't start, stop or enter containers.
- **Diun** posts to a Discord channel when an image you run has a newer version, every 6 hours.
  Create a webhook in a private Discord channel and put its URL in `docker/ops/.env`. It never
  updates anything: read the release notes, then `docker compose pull && docker compose up -d`.
- **Scrutiny** (`https://disks.<HOME_DOMAIN>`): SSD health. Check your drive name with
  `lsblk -d -o NAME,MODEL,SIZE` and set `DISK_1` and `DISK_2` in `.env` (usually `/dev/nvme0` and
  `/dev/nvme1`; adding a disk can change which is which). For Discord alerts, fill `SCRUTINY_NOTIFY_URLS`.

## AdGuard Home: freeing port 53

Ubuntu (and Fedora) run a local DNS stub on port 53, which blocks AdGuard. Turn the stub off
(the box keeps using its normal DNS servers):

```bash
sudo mkdir -p /etc/systemd/resolved.conf.d
printf '[Resolve]\nDNSStubListener=no\n' | sudo tee /etc/systemd/resolved.conf.d/adguardhome.conf
sudo mv /etc/resolv.conf /etc/resolv.conf.backup
sudo ln -s /run/systemd/resolve/resolv.conf /etc/resolv.conf
sudo systemctl restart systemd-resolved
getent hosts github.com     # must still print an address before you go on
```

Then `docker compose up -d` in `docker/adguard`, open `http://<box>:3000`, and in the wizard set the
**admin web interface to port 3000** (port 80 belongs to Caddy) and DNS to port 53.

## Local HTTPS names (Caddy + AdGuard + Tailscale)

Result: `https://jellyfin.home.<domain>` (and the rest) with a real certificate, from any of your
devices on Tailscale, and nothing exposed to the internet.

1. **Cloudflare:** create an API token with *Zone → DNS → Edit* for your domain only. Put it, your
   email and `HOME_DOMAIN` in `docker/caddy/.env`. Then `docker compose up -d --build` in `docker/caddy`.
2. **AdGuard** → Filters → DNS rewrites: add `*.home.<domain>` → this box's Tailscale IP
   (`tailscale ip -4`).
3. **Tailscale admin console** → DNS → Add nameserver → Custom → this box's Tailscale IP,
   tick **Restrict to domain** and enter `home.<domain>`. Only those names go to AdGuard; the rest of
   your DNS is untouched. (To use AdGuard's ad blocking on all your devices, add it without the
   restriction later.)

**From inside Docker:** ufw drops a container on `homelab` that reaches these names through the box's
address, so Caddy's service lists each one as a network alias (`docker/caddy/compose.yaml`) and such
containers reach Caddy directly. After adding a site to the Caddyfile, add its alias, run
`python3 scripts/check_caddy_aliases.py` (needs PyYAML) and `docker compose up -d` in `docker/caddy`
(a reload or restart doesn't apply aliases).

### YETI and Authentik from outside (Cloudflare Tunnel)

YETI is `yeti.arnavbhattacharya.com`, and the household signs in at `auth.arnavbhattacharya.com`.
Both are first-level names on purpose: Cloudflare's free certificate covers `*.arnavbhattacharya.com`
only, so `yeti.home.…` would fail through the tunnel. In Cloudflare Zero Trust → the tunnel →
Public Hostname:

| Hostname | Service | Also set |
|---|---|---|
| `yeti.arnavbhattacharya.com` | `https://caddy:443` (never YETI itself) | Origin Server Name `yeti.arnavbhattacharya.com` |
| `auth.arnavbhattacharya.com` | `http://authentik-server:9000` | |

Inside the tailnet, that one YETI name must give the box's Tailscale address, so your own devices
don't come in through the tunnel (where only the join pages work):

1. AdGuard → Filters → DNS rewrites: `yeti.arnavbhattacharya.com` → the box's `100.x` address.
2. Tailscale admin → DNS → Add nameserver → Custom → the same address, **Restrict to domain**
   `yeti.arnavbhattacharya.com`.
3. Check: `nslookup yeti.arnavbhattacharya.com` on a Tailscale device gives the `100.x` address. On
   the home Wi-Fi with Tailscale off it must **not**. If it does (AdGuard is also the house's DNS),
   delete the rewrite and add this under Filters → Custom filtering rules instead, which answers
   tailnet clients only, then check both again:
   `|yeti.arnavbhattacharya.com^$client=100.64.0.0/10,dnsrewrite=NOERROR;A;<box's 100.x address>`

The rest of what YETI needs (database logins, its LiteLLM key, its `.env`) is in yeti-assistant's
`docs/RUNBOOK.md`.

## Backups to Google Drive (Backrest)

Backrest runs restic, which encrypts everything before it leaves the box.

1. **On the Mac**, make the rclone remote: `rclone config` → new remote `gdrive`, type Google Drive.
   Then `rclone config show gdrive`, and paste that block into
   `~/volumes/backrest/config/rclone.conf` on the box (`chmod 600`). It holds a token: never in git.
2. `cd ~/homelab/docker/backrest && docker compose up -d`, then `https://backrest.<HOME_DOMAIN>`.
   Create Backrest's own login (other containers on `homelab` can reach it without Authentik).
3. **Add a repository:** URI `rclone:gdrive:homelab-restic`. Make a long password, and put it in
   your password manager **and on the printed sheet**, never in this repo. Without it the backups
   can't be read.
4. **Add the two plans** (paths exactly as they are on the box; `~` is `/home/<you>`):

| Plan | Paths | Excludes |
|---|---|---|
| `main` | `/mnt/data/backups/yeti`, `/mnt/data/backups/postgres`, `/mnt/data/backups/sqlite`, `/mnt/data/backups/volumes`, `~/homelab`, `~/volumes`, `~/vault`, `~/immich/backups` | `~/volumes/postgres/data`, `~/volumes/immich/postgres` (raw databases; the dumps cover them), `~/volumes/models` (downloaded again), `~/volumes/jellyfin/cache`, `~/volumes/tdarr/logs`, `~/volumes/backrest/cache`, `~/volumes/backrest/restore`, `~/volumes/wardrobe`, `.partial-*` (YETI's unfinished dumps) |
| `data` | `~/data/nextcloud`, `~/data/paperless` | – |

   Both: schedule cron `0 4 * * *` (after YETI's backup at 02:30, Immich's dump at 02:00, the
   Postgres dump at 03:30 and the nightly copies at 03:45), retention **daily 7, weekly 4, monthly 6**. `data` is separate so you
   can turn it off if Drive is too small.

**The Immich library never goes to Google Drive**, by choice: of `~/immich` only Immich's database
dumps (`backups`) are uploaded. The photos are on the box twice (below) and on the phones.
**Wardrobe pictures never leave the house:** nothing under `~/volumes/wardrobe` goes to Drive, encrypted
or not. The 03:45 nightly copies mirror the folder to `/mnt/data/backups/wardrobe` on the data disk and
never delete there. In Backrest's page, replace the `main` plan's `~/volumes/wardrobe/...` excludes with
`~/volumes/wardrobe`; snapshots already in Drive keep the buy-check photos until you forget and prune them.
In Backrest's page, change `~/data/immich/backups` to `~/immich/backups`, and if the `data` plan still
lists `~/data/immich`, remove it; snapshots already in Drive keep photos until you forget and prune them.

### Immich's photos

The library is in `~/immich` on the system disk. The 03:45 nightly copies add to a second copy in
`/mnt/data/backups/immich-library` on the data disk: `library`, `upload`, `profile` and the database
`backups` (the folders Immich says to back up; `thumbs` and `encoded-video` are made again). Photos are
only ever added, so one deleted by mistake stays there; delete it there by hand if you meant it.
`backups` is a true mirror, because Immich rotates its own dumps (an empty folder deletes nothing).

`docker/backrest/plans.yml` is the same list; `python3 scripts/check_backup_plan.py` fails if a
compose file mounts a folder that is neither in a plan nor excluded there (run it after adding a
stack). Restore to `/restore` in Backrest (`~/volumes/backrest/restore` on the box).

**Not covered, on purpose: `~/projects`.** The code is on GitHub, so **uncommitted or unpushed work
there is not backed up.**

### Nightly copies: SQLite databases and named volumes

A file copy of a database in use can be broken, and Docker's named volumes aren't folders Backrest
sees. So at 03:45 a root timer (`host/nightly-copies/`, installed by
`ansible-playbook site.yml --tags nightly_copies`) makes these, and the second copy of the photos and of the wardrobe pictures (above):

- **SQLite:** finds every SQLite database under `~/volumes` (never in `wardrobe`) and in the named volumes (by its content,
  whatever it is called), copies each with SQLite's online backup (`sqlite3 <db> ".backup '<copy>'"`),
  checks the copy with `PRAGMA integrity_check`, and keeps it at
  `/mnt/data/backups/sqlite/<folder under ~/volumes, or volume name>/...`. The live files are in the
  plan too, but **restore from the copies**.
  Left out: any `cache/` or `.cache/` folder and the test databases shipped inside Nextcloud's apps.
  A locked database fails the run after a few seconds, except Music Assistant's `auth.db` and
  `audio_analysis.db`: it locks them for as long as it runs, so they are only logged, and what Drive has
  is Backrest's copy of the raw files, which may be inconsistent (stop the container for a sure one).
  The list is at the top of `sqlite-copy.py`.
- **Volumes:** writes each named volume to `/mnt/data/backups/volumes/<volume>.tar` (the latest
  only; restic keeps the history). Left out, as caches: `immich_model-cache`,
  `media_jellydash-cache`, `media_jellydash-runtime`, `neohabit_frontend-dist` (the list and reasons
  are in `export-volumes.sh`).

Sonarr, Radarr, Lidarr and Prowlarr also write their own weekly backup zips into
`~/volumes/<app>/Backups` (in the `main` plan). The nightly copy is newer.

Run it by hand: `sudo systemctl start nightly-copies`; see it: `journalctl -u nightly-copies`.

**Get told when it fails.** Uptime Kuma → **+ Add New Monitor**: Monitor Type **Push**, Friendly Name
`Nightly copies`, **Heartbeat Interval `90000`**, Retries `0`, the `#alerts` Discord notification
ticked. Copy the Push URL and add it to `~/homelab/docker/postgres/.env` with `localhost:3001` as the
host: `NIGHTLY_COPIES_PUSH_URL=http://localhost:3001/api/push/<token>`. Run it once by hand: the
monitor turns green. Either half failing sends one "down" message.

### Restore after losing the box

You need the rclone config for `gdrive` and the restic password. Restore in this order, **before any
stack is started**:

1. Set up the new box with the playbook (`ansible/README.md`, `restore_from` empty, `--skip-tags stacks`),
   then stop the 03:45 job, so it can't overwrite the copies while you restore them:
   `sudo systemctl stop nightly-copies.timer`.
   **Photos are not in Drive.** They come back only if the data disk survived, from
   `/mnt/data/backups/immich-library`:
   ```bash
   sudo rsync -aHAX --numeric-ids /mnt/data/backups/immich-library/ ~/immich/
   sudo mkdir -p ~/immich/{thumbs,encoded-video} && sudo touch ~/immich/{thumbs,encoded-video}/.immich
   ```
   (Immich won't start without those marker files. Afterwards, run its thumbnail and transcoding jobs.)
   **Wardrobe pictures aren't in Drive either.** Same disk:
   ```bash
   mkdir -p ~/volumes/wardrobe
   sudo rsync -aHAX --numeric-ids /mnt/data/backups/wardrobe/ ~/volumes/wardrobe/
   ```
2. Get the files back onto the data disk, as root so owners are kept:
   ```bash
   sudo apt install restic rclone
   R="sudo restic -r rclone:gdrive:homelab-restic"
   sudo mkdir -p /root/.config/rclone && sudo nano /root/.config/rclone/rclone.conf   # paste the block
   $R snapshots                                   # note the newest "plan:main" and "plan:data" IDs
   $R restore <main id> --target /mnt/data/restore
   $R restore <data id> --target /mnt/data/restore
   ```
3. Put the folders back:
   ```bash
   F=/mnt/data/restore$HOME
   sudo rsync -aHAX $F/homelab/ ~/homelab/          # the .env files included
   sudo rsync -aHAX $F/volumes/ ~/volumes/
   sudo rsync -aHAX $F/vault/ ~/vault/
   sudo rsync -aHAX $F/data/ ~/data/
   sudo rsync -aHAX $F/immich/ ~/immich/            # Immich's database dumps (step 7)
   sudo rsync -aHAX /mnt/data/restore/mnt/data/backups/ /mnt/data/backups/
   ```
4. **Named volumes**, from their tars:
   ```bash
   for t in $(sudo find /mnt/data/backups/volumes -name '*.tar'); do
     v=$(basename "$t" .tar)     # <stack>_<volume>
     docker volume create --label com.docker.compose.project="${v%%_*}" \
       --label com.docker.compose.volume="${v#*_}" "$v"
     docker run --rm --network none -v "$v:/v" -v /mnt/data/backups/volumes:/in:ro alpine:3 \
       tar -C /v -xf "/in/$v.tar"
   done
   ```
5. **SQLite databases**, over the live files that came back with the folders and volumes. A leftover
   `-wal` file would damage the restored database, so the old files are moved aside first
   (`*.before-restore`; delete them once the apps are fine):
   ```bash
   sudo bash -c '
     cd /mnt/data/backups/sqlite || exit 1
     for app in *; do
       dest='"$HOME"'/volumes/$app
       docker volume inspect "$app" >/dev/null 2>&1 && dest=$(docker volume inspect -f "{{.Mountpoint}}" "$app")
       (cd "$app" && find . -type f -print0) | while IFS= read -r -d "" f; do
         mkdir -p "$(dirname "$dest/$f")"
         for s in "" -wal -shm -journal; do
           if [ -e "$dest/$f$s" ]; then mv "$dest/$f$s" "$dest/$f$s.before-restore"; fi
         done
         cp -p "$app/$f" "$dest/$f"       # -p: the owner and mode the app had
       done
     done'
   ```
   To restore **one app** later: stop its stack, copy its file the same way (move the old file, `-wal`
   and `-shm` aside first), start it.
6. **Postgres:** `--tags postgres`, then for each database the newest dump in
   `/mnt/data/backups/postgres`:
   `docker exec postgres pg_restore -U postgres --clean --if-exists -d <db> /backups/<db>-<date>.dump`.
7. **Immich:** start its stack and restore the newest dump in `~/immich/backups` as Immich's
   "Backup and Restore" page describes. The dump is the albums and dates only: the photo files are the
   ones step 1 copied back.
8. The other stacks: `ansible-playbook site.yml ... --tags stacks`.
9. Turn the nightly copies back on: `sudo systemctl start nightly-copies.timer`.

## Rebuilding the box

Two disks: the 1 TB one holds Ubuntu, Docker, `~/homelab`, `~/volumes`, `~/vault`, `~/projects`,
`~/immich` and `/opt/yeti`; the 2 TB one (`/mnt/data`) holds `~/data`, the backups and the old system's copy.

1. **On the old system** (Fedora), with the 2 TB disk in the second slot. Formatting is the only
   step that destroys anything, so check the name with `lsblk` first:
   ```bash
   lsblk -o NAME,SIZE,MODEL,FSTYPE,MOUNTPOINTS          # the empty 2 TB disk, usually nvme1n1
   sudo mkfs.ext4 -L data /dev/nvme1n1
   sudo mkdir -p /mnt/data && sudo mount /dev/disk/by-label/data /mnt/data
   sudo dnf install rsync age
   ```
2. Get the script without touching the running stacks (**don't `docker compose up` with these
   files on Fedora**: the fixed addresses need the new network):
   ```bash
   cd ~/homelab && git fetch && git checkout origin/main -- scripts/rebuild docker/postgres/backup.sh
   ```
3. `scripts/rebuild/backup.sh`: the long copy, while everything runs. Then
   `scripts/rebuild/backup.sh --verify`.
4. **On the day:** `scripts/rebuild/backup.sh --final` stops every stack, tops the copy up and
   **leaves everything stopped**, so nothing can be saved that the backup misses. Verify again. (Not
   reinstalling after all? `scripts/rebuild/backup.sh --start` brings back what it stopped.)
   Copy `essentials-<date>.tar.age` to the Mac and Google Drive, and check it opens:
   `age -d essentials-*.tar.age | tar -tzf - | head`.
5. Install Ubuntu Server 26.04 on the **1 TB** disk (unplug the 2 TB one if the installer makes you
   unsure which is which), with the same username. Turn on OpenSSH.
6. From the Mac, run the playbook: `ansible/README.md`.

The restore also moves the photos: it copies the library from `~/data` to `~/immich`, checks that file
count and bytes match, then renames the old one to `/mnt/data/backups/immich-library` (the second copy).
It stops before changing anything if the 1 TB disk lacks room for the library plus 100 GB. No phone
uploads anything again. After it, `backup.sh --verify` lists the moved files as missing: that's expected.

Restoring refuses to go on if your user's UID or GID differ from Fedora's (`/mnt/data/rebuild/ids`).

## Home Assistant

1. Create the MQTT login before the first start (Mosquitto refuses to start without it):
   ```bash
   cd ~/homelab/docker/homeassistant && cp .env.example .env && nano .env   # set MQTT_PASSWORD
   docker compose run --rm mosquitto sh -c \
     'mosquitto_passwd -c -b /mosquitto/data/passwd homeassistant "YOUR_MQTT_PASSWORD" &&
      chown mosquitto:mosquitto /mosquitto/data/passwd && chmod 0700 /mosquitto/data/passwd'
   docker compose up -d
   ```
2. Open `http://<box>:8123` and create your account.
3. So it works through Caddy (otherwise `https://ha.<HOME_DOMAIN>` answers "400: Bad Request"): in
   Home Assistant go to **Settings → System → Network → HTTP server**, turn on **Trust X-Forwarded-For**,
   add `172.16.0.0/12` (Docker's networks, where Caddy is) to **Trusted proxies**, save and restart.
   Since 2026.8 this is set there, not with `http:` in `configuration.yaml`: a YAML block is imported
   once on the first start after upgrading and ignored afterwards.
4. Integrations: **MQTT** (broker `localhost`, port 1883, the MQTT login) and **Matter**
   (`ws://localhost:5580/ws`).
5. When the ZBT-2 dongle arrives: plug it in, put the path from `ls /dev/serial/by-id/` in
   `ZIGBEE_DEVICE` in `.env`, then `docker compose --profile zigbee up -d`.
6. **Homelab dashboard** (every container by stack, host graphs, light/dark): follow
   `docker/homeassistant/README.md`.

## Media stack: wiring inside the apps

Deluge, Prowlarr, FlareSolverr and Suwayomi run inside Gluetun's network, so all their traffic goes
through the VPN (NordVPN over WireGuard), and they stop if the VPN drops. Their web UIs are published on Gluetun.

Apps behind the VPN can't look up other containers by name, so the *arr apps have fixed
addresses on the `media` network and Gluetun's firewall allows that subnet:

| App | Address for Prowlarr |
|---|---|
| Radarr | `http://172.30.0.11:7878` |
| Sonarr | `http://172.30.0.12:8989` |
| Lidarr | `http://172.30.0.15:8686` |
| Mylar3 | `http://172.30.0.16:8090` |
| Chaptarr | `http://172.30.0.18:8789` (add it in Prowlarr as a Readarr app) |

1. **Deluge** (port 8112, default password `deluge`: change it).
   Preferences → Downloads: download to `/data/torrents`. Plugins → enable **Label**.
   Preferences → Queue → Seeding: set a share ratio (for example 1.0), tick **Share Ratio Reached**
   and choose **Pause**, so finished torrents stop seeding by themselves. Pause, not Remove: Deluge's
   Remove keeps the files, so nothing would ever delete them. A paused torrent is deleted with its files
   by the app's **Remove Completed** or by Cleanuparr's Download Cleaner (step 22); the library copy is a
   hardlink and stays. (On a private tracker, follow its own ratio rules instead, or you can get banned.)
   Preferences → Bandwidth: set **Maximum Download Speed** to about 80% of your line and **Maximum Upload
   Speed** to about 50% of your upload. A saturated line makes everything else on the box slow (Discord
   gives up on Sherpa's commands after 3 seconds, Seerr's film searches time out).
2. **Prowlarr** (port 9696). Add indexers. Settings → Apps: add Radarr, Sonarr, Lidarr
   and Mylar with the addresses above, and Prowlarr server `http://gluetun:9696` in each.
   Indexer proxy FlareSolverr (only if an indexer needs it): `http://localhost:8191`.
   For anime, add the **Nyaa.si** indexer (public, no account) and let Prowlarr sync it to Sonarr;
   in Sonarr, check its categories include **Anime** (5070).
3. **Radarr / Sonarr / Lidarr**. Root folders `/data/media/movies`, `/data/media/tv`, `/data/media/music`.
   In Sonarr also add `/data/media/anime` as a second root folder. When you add an anime show, pick
   that folder, **Series Type: Anime** (it then uses absolute episode numbers) and the
   **[Anime] Remux-1080p** profile that Recyclarr creates.
   Download client Deluge: host `gluetun`, port `8112`, label `radarr` / `sonarr` / `lidarr`,
   and tick **Remove Completed** so the app clears finished downloads after importing them.
4. **Mylar3** (port 8090). Comic location `/data/media/comics`. Mylar3 talks to Deluge's daemon,
   not its web page, so it needs a daemon login: in Deluge → Preferences → Daemon tick **Allow Remote
   Connections**; then on the box run `echo "mylar:$(openssl rand -hex 16):10" >> ~/volumes/deluge/auth`,
   note the password (`tail -1 ~/volumes/deluge/auth`) and `docker restart deluge`.
   Mylar3 download client Deluge: host `gluetun:58846`, user `mylar`, that password, label `mylar`.
5. **Bazarr** (port 6767). Radarr `radarr:7878`, Sonarr `sonarr:8989` (API keys from each app's
   Settings → General). It sees the same `/data/media` paths, so no path mapping is needed.
6. **Jellyfin** (port 8096). Libraries: `/data/media/movies`, `/data/media/tv`, `/data/media/music`.
   In the Music library also add the folder `/data/media/youtube-music` (yubal's downloads, step 23) and
   tick **Use non-standard artists tags**, so songs with several artists link to each of them.
7. **Seerr** (port 5055). Jellyfin `http://jellyfin:8096`, Radarr `http://radarr:7878`,
   Sonarr `http://sonarr:8989`. If it warns that `/app/config` isn't mounted: the named volume
   copied the image's empty `DOCKER` marker file. Data is saved; clear the warning with
   `docker exec seerr rm /app/config/DOCKER && docker restart seerr`.
8. **Chaptarr** (port 8789). Root folders `/data/media/books` (ebooks) and `/data/media/audiobooks`.
   Download client Deluge: host `gluetun`, port `8112`, label `chaptarr`, **Remove Completed** on.
   It's beta software: expect the odd rough edge.
9. **Audiobookshelf** (port 13378). Create libraries: Audiobooks → `/audiobooks`,
   Books → `/books`, Podcasts → `/podcasts`. Comics and manga go to Kavita instead.
10. **Mylar3 and ComicVine.** Get a free API key at comicvine.gamespot.com/api and paste it into
    Mylar3 → Settings → Web Interface / ComicVine API. Mylar3 can't search or tag comics without it.
    (Mylar3 is for Western comics only; manga comes from Suwayomi.) Put the same key in `.env` as
    `COMICVINE_API_KEY` for Komf.
11. **Kavita** (port 5001, `https://comics.<HOME_DOMAIN>`). Create your admin account, then a library
    of type **Manga** → `/manga` and one of type **Comic** → `/comics` (Mylar3 fills `comics`,
    Suwayomi fills `manga`). In the reader, set manga to right-to-left.
    - **Laptop:** just the browser.
    - **iPhone:** open it in Safari → Share → Add to Home Screen, and it behaves like an app. For a
      native app, Panels or Komic connect to Kavita directly (or use the OPDS link from your Kavita
      user settings). Reading progress syncs between devices because it's kept on the server.
    - Away from home it works over Tailscale, like everything else here.
12. **Suwayomi** (port 4567, `https://manga.<HOME_DOMAIN>`, log in with `SUWAYOMI_USER` /
    `SUWAYOMI_PASSWORD`). It runs inside the VPN, like Deluge.
    - Settings → Browse → Extension repositories: add the extension repository you want to use;
      Suwayomi ships with none. Then install the source extensions.
    - Settings → Library: turn on automatic updates and **download new chapters** for the
      categories you follow, so new chapters arrive by themselves.
    - Chapters land in `~/data/media/manga` as `.cbz` files and show up in Kavita's Manga library
      after its next scan. Read in Kavita; Suwayomi is only the downloader.
13. **Komf** (port 8086). Put `KAVITA_API_KEY` (Kavita → Settings → Auth Keys / OPDS → + New, named `komf`) and
    `COMICVINE_API_KEY` in `.env`, then `docker compose up -d`. It fills in summaries, genres and
    covers for new series automatically (MangaUpdates first, then AniList, then ComicVine for
    comics). If it picks the wrong series, its browser extension lets you fix the match from
    Kavita's page. Settings: `docker/media/komf/application.yml`.
14. **Recyclarr** (no web page). Once `SONARR_API_KEY` and `RADARR_API_KEY` are in `.env`:
    ```bash
    docker exec recyclarr recyclarr sync --preview   # shows what it would change
    docker exec recyclarr recyclarr sync             # does it now (then daily on its own)
    ```
    It creates the profiles listed in `docker/media/recyclarr/recyclarr.yml`; choose them per show and film.
15. **Jellyfin anime library.** Dashboard → Libraries → Add: type **Shows**, name Anime,
    folder `/data/media/anime`. Keep your TV library on `/data/media/tv` only, so anime
    isn't listed twice.
16. **SuggestArr** (port 5000). Jellyfin `http://jellyfin:8096`, Seerr `http://seerr:5055`.
    For AI suggestions use an OpenAI-compatible endpoint: `http://litellm:4000/v1`, model `yeti-fast`,
    key = the `suggestarr` virtual key from LiteLLM.
17. **Boxarr** (port 8888). Radarr `http://radarr:7878` and its API key.
18. **Blockbusterr** (port 9091). Trakt app credentials (trakt.tv → Settings → Your API Apps), then
    Radarr `http://radarr:7878`, Sonarr `http://sonarr:8989` (or Seerr `http://seerr:5055` if you want
    to approve each title first). Preview a job before scheduling it. YETI's suggestions read the
    same Trakt lists.
19. **Tdarr** (port 8265). It re-encodes your real files. First make a test library that points at
    a folder with copies of two or three titles, run your flow there, check the results play, and only
    then add `/media/movies` and `/media/tv`. Use a VAAPI (`hevc_vaapi`) flow so the iGPU does the work.
20. **Jellydash** (port 8094). Create a Jellyfin API key (Dashboard → API Keys) and put it, Seerr's API
    key and an admin password in `.env`, then `docker compose up -d`.
21. **YETI's download status** (`arr-readonly`). Put the Radarr, Sonarr, Lidarr and Chaptarr API keys
    in `.env` and `docker compose up -d`. YETI reads `http://arr-readonly:8080/radarr/queue` (and
    `/sonarr/queue`, `/lidarr/queue`, `/chaptarr/queue`). Anything other than a GET to those paths is
    refused, so YETI can see what's downloading but can't add, delete or change anything.
22. **Cleanuparr** (`https://cleanuparr.<HOME_DOMAIN>`, port 11011). Create the login, then in the sidebar
    under **Settings**:
    - **Download Clients → Add → Deluge**: host `http://gluetun:8112` (the web UI, not the daemon port)
      and Deluge's web password. Click **Test**.
    - **Media Managers**: Radarr `http://radarr:7878`, Sonarr `http://sonarr:8989`,
      Lidarr `http://lidarr:8686`, Chaptarr `http://chaptarr:8789`, each with its API key. Test each one.
    - **General**: turn **Dry Run** on for the first hour, so it only logs what it would remove
      (see **Logs** and **Strikes**). Turn it off once that looks right.
    - **Queue Cleaner** (runs every 5 minutes; each run that finds a problem gives the download one strike):

      | Section | Setting |
      |---|---|
      | General | **Enabled** on, every **5 Minutes**, leave the rest |
      | Failed Import | Max Strikes **3**, **Pattern Mode: Exclude** with no patterns (= every failed import). "Include" with an empty list is what blocks **Save Settings** |
      | Downloading Metadata | **0** (qBittorrent only) |
      | Errored Downloads | **0**. If the disk ever filled up, every torrent would error and all of them would be deleted and blocklisted |
      | Stalled Download Rules → **Add Stall Rule** | Name `Stalled`, Max Strikes **6** (about 30 minutes at 0 KB/s), Privacy Type **Both**, Applies to **All**, Min/Max Completion **0 / 100**, **Reset Strikes on Progress** on, the rest off |
      | Slow Download Rules → **Add Slow Rule** | Name `Slow`, Max Strikes **6**, Min Speed **100 KB/s**, Maximum Time **0**, Privacy Type **Both**, Applies to **All**, Min/Max Completion **0 / 100**, Ignore Above Size empty, **Reset Strikes on Progress** on, the rest off |

      **Both** + **All** + **0–100** covers every torrent, so the "Coverage Gaps" warnings go away. Click
      **Create** on each rule, then **Save Settings** at the bottom. If good-but-slowish releases keep being
      swapped out, lower Min Speed to 50 KB/s or raise the strikes.
    - **Download Cleaner** (deletes finished torrents and their files; the library copies are hardlinks and stay):
      General **Enabled**, every **1 Hours**. Under **Deluge → Seeding Rules → Add Seeding Rule**: name
      `Finished`, Privacy Type **Public**, Categories = the Deluge labels exactly as Deluge shows them
      (`radarr`, `sonarr`, `lidarr`, `chaptarr`, `mylar`), Tracker Patterns empty, Max Ratio **1**,
      Max Seed Time **24** hours, Min Seeders **0**, Action **Delete**, **Delete Source Files** on.
      It removes a torrent once it has reached ratio 1, or after 24 hours whatever the ratio.
      Turn **Unlinked Downloads**, **Dead Torrents** and **Orphaned Files** off: they read the download
      folder, which Cleanuparr doesn't mount, and the Queue Cleaner already handles dead downloads.
    - **Blacklist Sync**: off. It only works with qBittorrent.
    - **Seeker**: keep **Search Enabled** and **Enable Replacement Search** on (that is the "search again
      after removing" part). Turn **Proactive Search** off: the apps already look for missing items
      themselves, and upgrade searches would swap small files for bigger ones and load the indexers.
      Set **Search Interval** to **5 minutes** and **Save Settings**.

    Cleanuparr removes only the download: the film or series stays in Radarr/Sonarr (under **Wanted →
    Missing**) and in Seerr as requested. It blocklists that release and tells the app *not* to search by
    itself; the Seeker then searches for a replacement, **one item per run** (every Search Interval). After
    it removes many downloads at once, the replacements trickle in over hours. To catch up straight away:
    Radarr and Sonarr → **Wanted → Missing → Search All**. If an item still gets nothing, its only
    release was the one blocklisted: Radarr/Sonarr → the item → **Interactive Search** shows why the
    others are rejected (usually the size limits).

23. **YouTube music.** Two ways, both using the YouTube token server (`yt-po-token`, homeassistant stack):
    - **yubal** (`https://yubal.<HOME_DOMAIN>`, Authentik login) downloads a YouTube or YouTube Music
      link into `/data/media/youtube-music`: songs and albums once, playlists as **subscriptions** that
      it checks every 6 hours (`YUBAL_SCHEDULER_CRON`) for new songs. Sherpa's `/youtube <link>` does
      the same from Discord. Nothing to set up; if downloads fail with "sign in to confirm you're not a
      bot", upload YouTube cookies in yubal's settings (cookies.txt from a logged-in browser).
    - **Lidarr falls back to YouTube** with the Tubifarry plugin, for albums no torrent has. Lidarr
      runs the `develop` image for this (plugins aren't in `latest`). **Back up first**: a database
      that has run `develop` can't go back to `latest`:
      `docker stop lidarr && sudo cp -a ~/volumes/lidarr ~/volumes/lidarr.bak && docker compose up -d lidarr`.
      Then in Lidarr:
      1. **System → Plugins**: paste `https://github.com/TypNull/Tubifarry`, **Install**, restart Lidarr
         when it asks (`docker restart lidarr`).
      2. **Settings → Indexers → Add → Youtube** (under *Other*; the plugin adds several there, and
         **Youtube** is the one to use). **Generator URL** `http://yt-po-token:4416`. Click **Show
         Advanced** and set **Indexer Priority** to **50** (lower than your torrent indexers' 25), so
         Lidarr prefers torrents when both offer the same quality. **Test**, then **Save**.
      3. **Settings → Download Clients → Add → Youtube** (under *Other*). **Download Path**
         `/data/torrents/youtube`, **Trusted Session Generator URL** `http://yt-po-token:4416`,
         **ReEncode** *Disabled* (keeps YouTube's original audio). FFmpeg is fetched by the plugin.
      4. **Settings → Profiles**: tick the **AAC** qualities (AAC-128 up to AAC-320) in the music quality
         profile. YouTube releases are AAC (128 kbps, 256 with Premium cookies), so without them Lidarr
         rejects every one. MP3-320 and FLAC rank higher, so YouTube is only used when no torrent turns up.
      YouTube audio is lossy and lower quality than a proper album release; it's a last resort.

Check the VPN: `docker logs gluetun 2>&1 | grep -i "public ip" | tail -1` and
`docker exec deluge curl -s https://ipinfo.io/ip` should both show the VPN's address, not your home IP.

Deluge, Prowlarr, FlareSolverr and Suwayomi use Gluetun's network, so they have to be recreated whenever
Gluetun is. `docker compose up -d` and `docker compose restart gluetun` do that by themselves
(`restart: true` in their `depends_on`). If one of them is stuck after a Gluetun restart
("cannot join network namespace", "no such file or directory"), recreate them:
`docker compose up -d --force-recreate prowlarr deluge flaresolverr suwayomi`.

## Music Assistant, ESPHome and Open WebUI

- **Music Assistant** (`https://music.<HOME_DOMAIN>`, port 8095, in the `homeassistant` stack). Create your
  login within 15 minutes of it starting (otherwise `docker compose restart music-assistant` and try again). Add the **Filesystem (local disk)** music provider with the path `/media/music`
  (Lidarr's folder, read-only), a second one with `/media/youtube-music` (yubal's downloads), and any
  streaming service you use. In Home Assistant add the
  **Music Assistant** integration (server `http://localhost:8095`): Home Assistant's speakers, including the
  Voice PE with the Acton III on its jack, then show up as players, and YETI can play music through Home
  Assistant. Speakers fetch the audio from port 8097, which is why ufw allows it from the home network.
  On your phone, listen to the same library through Jellyfin (Finamp on iPhone and Android).
  - **Connecting Home Assistant**: Home Assistant sends you to Music Assistant's login page at the address it
    found, e.g. `http://192.168.x.x:8095/login?return_url=…`, which a browser can't open (port 8095 is only
    reachable through Caddy). In the address bar, replace everything before `/login` with
    `https://music.<HOME_DOMAIN>`, keep the rest, and log in. If my.home-assistant.io asks for your
    Home Assistant address, give it `https://ha.<HOME_DOMAIN>`.
  - **YouTube Music** needs a **YouTube Music Premium** account (free accounts aren't supported) and the
    `yt-po-token` container, which starts with the stack. Add the **YouTube Music** provider, leave its
    PO token server address as it is (`http://127.0.0.1:4416`), and paste your login cookie: open
    music.youtube.com in a private window and log in, open the developer tools → **Network**, filter for
    `browse`, open your library, click a `browse` request and copy the whole **Cookie** request header.
    It must contain `__Secure-3PAPISID`. The cookie expires now and then; paste a new one when songs stop.
- **ESPHome** (`https://esphome.<HOME_DOMAIN>`, port 6052, behind the Authentik login). Used to build and flash
  the Voice PE's firmware, including the custom "Hey Yeti" wake word once it's trained. Adopt the Voice PE
  here after it's set up in Home Assistant.
- **Open WebUI** (`https://chat.<HOME_DOMAIN>`, port 3010, in the `ai` stack). A chat page for trying the
  models. Make a LiteLLM virtual key for it (the command is in `ai/.env.example`), put it in
  `OPENWEBUI_API_KEY`, `docker compose up -d`, create your account, then set
  `OPENWEBUI_ENABLE_SIGNUP=false` and `docker compose up -d` again. Once YETI runs, point
  `OPENWEBUI_API_BASE_URL` at YETI instead and you're chatting with YETI.

## Discord server and Sherpa (media requests)

Sherpa is the one bot the household uses to get things downloaded. It searches the right app for
each kind of thing and sends the request there:

| Command | Searches | Downloads with |
|---|---|---|
| `/movie`, `/series`, `/anime` | TMDB, through Seerr | Radarr / Sonarr (anime goes to Sonarr's anime folder) |
| `/music` | MusicBrainz, through Lidarr. A song request adds the album or single it's on. | Lidarr |
| `/book` (choose ebook or audiobook) | Chaptarr | Chaptarr |
| `/comic` | ComicVine, through Mylar3 | Mylar3 |
| `/manga` | every installed English Suwayomi source at once (each result says which) | Suwayomi, then new chapters by themselves |
| `/youtube <link>` | – (paste a YouTube or YouTube Music link) | yubal. A playlist stays synced: songs added to it later are downloaded too. A song, video or album is downloaded once |
| `/downloads`, `/mine` | what's downloading; what you've asked for and how much space it takes | – |
| `/space`, `/link` (Admin) | disk use per person and what to delete first; tie someone to their Seerr account | – |

You pick a result from a menu and press **Request**. Nothing waits for your approval. For films,
series and anime there's also **Choose size…**: Sherpa asks Radarr/Sonarr for every version your
quality profile accepts (size caps included) and lists them smallest first, with quality, source and
seeders; ⭐ marks the one Radarr/Sonarr would pick. Series pick a season first (whole-season packs);
Sonarr gets the other seasons by itself. Searching the indexers takes up to a minute. When it's
downloaded, Sherpa posts in #now-available and mentions whoever asked. Sherpa can search, request
and read; it has no code that deletes anything, so nobody (YETI included) can remove files through it.

**1. Make the server.** Discord → + → Create My Own → For me and my friends → name it `Base Camp`
(any name works: Sherpa only uses IDs). Delete the default channels. User Settings → Advanced →
turn on **Developer Mode** (so right-click shows Copy ID). Turn on two-factor login for your own
Discord account (User Settings → My Account), since the owner account can do everything.

Roles (Server Settings → Roles), in this order from the top:

| Role | Who | Permissions |
|---|---|---|
| **Admin** | you | none needed: as the owner you already have every permission. Don't tick **Administrator**: the role only unlocks Sherpa's admin commands and the Admin channels, and anyone you ever gave it to would get the whole server |
| **Bots** | Sherpa | none: each bot's permissions come from its invite link (a role named after the bot). The role is only a label. Don't give it to the YETI bot: its access is set channel by channel (below) |
| **Household** | girlfriend, flatmates | View Channels, Send Messages, Send Messages in Threads, Read Message History, Embed Links, Attach Files, Add Reactions, Use External Emoji, **Use Application Commands** (without it the slash commands don't show) |
| **@everyone** | anyone who joins | turn **everything** off, including View Channels and Create Invite: a newcomer sees only `#welcome` until you give them Household, and only you can invite |

Channels (Edit Channel → Permissions for each override):

- **`#welcome`**, at the top, outside any category. Override for @everyone: View Channel and Read
  Message History on, Send Messages off. Post and pin: what Sherpa does and how to request, that
  YETI (later) reads the channels it can see but doesn't store them, that private answers come by
  DM, and that `/link` ties their Discord to their YETI account.
- Category **Media** (override: Household View Channel on): `#requests` (use the commands here),
  `#now-available` (Sherpa posts; override Household Send Messages off).
- Category **House** (Household View Channel on): `#yeti`, for shared house things with YETI
  (shopping list, music, "is the washer done"). Everyone in Household reads everything here,
  questions and answers alike: Discord can't hide channel messages from members, and private
  threads don't help (the server owner and anyone with Manage Threads still sees them). Anything
  personal goes in a **DM to the YETI bot**; private answers (health, money, notes) only ever go by
  DM. For that, each person turns on Base Camp → Privacy Settings → **Allow direct messages from
  server members**, or the bot can't DM them (Discord error 50007). Add a `#general` only if the
  house would really use it instead of its group chat.
- Category **Admin** (no override for Household; Admin View Channel on): `#alerts` (Uptime
  Kuma and Scrutiny webhooks), `#updates` (Diun's webhook, `DISCORD_WEBHOOK_URL` in `ops/.env`),
  `#homelab` (you and YETI: homelab questions and triage, later).
  Mute `#updates` (frequent, never urgent) and keep notifications on for `#alerts` (rare, act on it).

**Wiring `#alerts`.** Nothing posts there until you do this:
- **Uptime Kuma:** in `#alerts`, Edit Channel → Integrations → Webhooks → New Webhook `Uptime Kuma`
  → Copy URL. Uptime Kuma → Settings → Notifications → Setup Notification → type **Discord**,
  paste the URL, turn on **Default enabled** and **Apply on all existing monitors**, Test, Save.
  It only alerts on monitors you have added (Other apps → Uptime Kuma), plus the backup check
  (Postgres → Backups).
- **Scrutiny:** a second webhook in `#alerts` named `Scrutiny`. From its URL
  `https://discord.com/api/webhooks/<id>/<token>`, set `SCRUTINY_NOTIFY_URLS=discord://<token>@<id>`
  in `docker/scrutiny/.env` (token first), `docker compose up -d`, then test from the box:
  `curl -X POST http://localhost:8087/api/health/notify`.
- Speedtest Tracker: leave it out. Its Discord channel is deprecated and its plain webhook doesn't
  format for Discord; YETI reads its results instead.

**The YETI bot sees only the channels you choose** (when you add it later):
1. Server Settings → Roles → **YETI** (the role Discord made for the bot) → turn **View Channels** off.
   It now sees nothing, because @everyone can't either.
2. In `#welcome`: Permissions → + → YETI → View Channel **✗** (otherwise it inherits @everyone's view).
3. In each channel it should use (for example `#yeti`, `#homelab`, `#requests`): Permissions → + →
   YETI → ✓ View Channel, Read Message History, Send Messages, Send Messages in Threads, Embed
   Links, Add Reactions.
4. Check: Server Settings → Roles → YETI → ⋯ → **View Server As Role** lists only those channels.
5. Put the same channel IDs in YETI's `DISCORD_ALLOWED_CHANNEL_IDS`: the bot also ignores every
   other channel in code, in case a permission is ever changed by mistake.

**2. Make the bot.** discord.com/developers/applications → New Application `Sherpa` →
- **Bot**: Reset Token, copy it into `sherpa/.env` as `DISCORD_TOKEN`. Turn **Public Bot** off.
  Leave all three Privileged Gateway Intents off: Sherpa doesn't read messages.
- **OAuth2 → URL Generator**: scopes `bot` and `applications.commands`; bot permissions
  **View Channels**, **Send Messages**, **Embed Links**. Open the URL, pick Base Camp, then give
  Sherpa the Bots role.
- Optional: Server Settings → Integrations → Sherpa → Manage: allow its commands only in `#requests`,
  so requests stay in one place. (`/downloads` and `/mine` answer privately anyway.)

**3. Fill in `sherpa/.env`.** Right-click → Copy ID for the server, yourself, the Admin and
Household roles and `#now-available`. In Mylar3: Settings → Web Interface → API → enable,
generate, copy into `MYLAR_API_KEY`. Run `python3 scripts/make-env.py` again: it copies the Seerr,
*arr and Suwayomi keys from `media/.env`. Then:
```bash
cd ~/homelab/docker/sherpa && docker compose up -d --build
docker compose logs -f          # look for "YETI API listening" and no errors
```
The commands appear in Discord within a minute. Type `/movie` in `#requests` to try one.

**4. Seerr.**
- Sherpa sends film and series requests as the API key's user (you), and approves anything Seerr
  holds, so household requests never wait. To have them show under each person's own name in Seerr
  too, create their Seerr accounts and run `/link @member` (it suggests the Seerr users).
- If someone also requests in Seerr's own page, give their Seerr account **Auto-Approve**
  (Users → edit → Permissions). Sherpa picks those requests up within 15 minutes, so they're
  tracked as well.
- If you set up a Discord notification in Seerr for "Media Available", turn it off: Sherpa already
  posts, and for all seven kinds, not only films and series.

**5. Who asked for what, and running low on space.** Every request is kept with the person who made
it, the first person to ask for an item owns it, and Sherpa updates its size every 15 minutes until
the item is deleted. `/space` shows free space, how much each person's requests take, and a "delete
first" list: other people's items before yours, oldest first. Delete in Radarr, Sonarr, Lidarr,
Chaptarr, Mylar3 or Suwayomi (with "delete files"); Sherpa sees it's gone on its next check and
stops counting it. YouTube playlists: unsubscribe in yubal and delete the files from
`media/youtube-music` yourself (yubal doesn't delete them); YouTube downloads don't count towards sizes. If someone asks for it again later, it's theirs.

YETI uses the same thing through Sherpa's API (`http://<k8plus>:8320`, Tailscale only,
`Authorization: Bearer $SHERPA_API_TOKEN`): `GET /v1/search?kind=movie&q=…`, `POST /v1/request`,
`GET /v1/requests`, `/v1/downloads`, `/v1/space`. Code and tests: `apps/sherpa`.

## ShotListed

Turns saved Instagram reels into shoot plans and writes captions for your final cuts. Photos and videos
come from Immich; its database is `shotlisted` on the shared Postgres. The code lives in its own repo
and the images are built on this box.

1. Clone it next to your other code (the repo is private, so the box needs your GitHub login: an SSH key
   added to GitHub, or `gh auth login`):
   ```bash
   git clone git@github.com:KaalaAadmi/shot-listed.git ~/projects/shot-listed
   ```
2. Database: `SHOTLISTED_DB_PASSWORD` is in `postgres/.env` once `make-env.py` has run; create it with
   ```bash
   cd ~/homelab/docker/postgres && docker compose up -d
   docker exec postgres bash /docker-entrypoint-initdb.d/10-app-databases.sh
   ```
3. Fill in `docker/shotlisted/.env` (ENV-SETUP.md → shotlisted), then
   ```bash
   mkdir -p ~/volumes/shotlisted
   cd ~/homelab/docker/shotlisted && docker compose up -d --build
   docker compose logs -f          # web: "Ready"; worker: "models: OpenRouter (...)"
   ```
   The first build takes several minutes. Restart Caddy once so it picks up the new name:
   `cd ~/homelab/docker/caddy && docker compose restart`.
4. Open `https://shotlisted.<HOME_DOMAIN>`, sign in, and check Settings: Immich connected, OpenRouter key set.
5. **The iOS Shortcut** is the only thing that comes in from outside. Cloudflare Zero Trust → the tunnel →
   Public Hostname: `shotlisted.<your domain>` (not under `home.`) → `http://shotlisted-web:3000`. Then
   Cloudflare → your domain → Security → WAF → Custom rules → **Block** when Hostname equals
   `shotlisted.<your domain>` and NOT (URI Path equals `/api/inspirations` and Request Method equals `POST`).
   Build the Shortcut as in the shot-listed README, pointing at `https://shotlisted.<your domain>/api/inspirations`.

6. **Board in Kan (optional):** make an API key in Kan (Settings → API), put it in `KAN_API_KEY`, and
   `docker compose up -d`. Within 30 seconds Kan has a `ShotListed` board with every plan and idea; move,
   rename, tick shots or add cards on either side and the other follows (shot-listed `docs/KAN.md`).

Updating: `cd ~/projects/shot-listed && git pull && cd ~/homelab/docker/shotlisted && docker compose up -d --build`.
Database changes are applied when the web container starts.

## Wardrobe Engine

Builds outfits from the clothes in your Immich wardrobe album and gives buy-or-skip second opinions on
things you're thinking of buying. Only YETI talks to it (`http://wardrobe-engine:8000` on `homelab`, with
`API_TOKEN`); it has no published port and no Caddy name. Its database is `wardrobe` on the shared Postgres.
The code lives in its own repo and the image is built on this box (setup details: the wardrobe-engine README).

1. Clone it: `git clone git@github.com:KaalaAadmi/wardrobe-engine.git ~/projects/wardrobe-engine`
2. Database: `WARDROBE_DB_PASSWORD` is in `postgres/.env` once `make-env.py` has run; create it with
   ```bash
   cd ~/homelab/docker/postgres && docker compose up -d
   docker exec postgres bash /docker-entrypoint-initdb.d/10-app-databases.sh
   ```
3. Models: add the `wardrobe-vision`, `wardrobe-text` and `wardrobe-review` routes to
   `docker/ai/litellm/config.yaml`, `docker compose restart litellm`, then make the key (ENV-SETUP.md → wardrobe).
   The two local routes have no fallback, so your photos never leave the house.
4. Fill in `docker/wardrobe/.env` (ENV-SETUP.md → wardrobe), then
   ```bash
   mkdir -p ~/volumes/wardrobe
   cd ~/homelab/docker/wardrobe && docker compose up -d --build
   docker compose logs -f wardrobe-engine        # "Immich 3.x.y", then "Application startup complete"
   ```
5. First sync (catalogues every photo in the album, a few minutes on the AI box):
   `docker exec wardrobe-engine sh -c 'curl -s -X POST localhost:8000/sync -H "Authorization: Bearer $API_TOKEN"'`

Updating: `cd ~/projects/wardrobe-engine && git pull && cd ~/homelab/docker/wardrobe && docker compose up -d --build`.

## TwoGether AI worker

Runs the couples app's bedtime stories and naughty-mode cards on the AI box's model. It only calls out: it
asks Convex for a job, sends the prompt to the model server over Tailscale and posts the reply. While the
AI box is off, jobs wait. Nothing goes to a cloud model, and it is on none of the homelab networks.

1. Clone it (private repo): `git clone git@github.com:KaalaAadmi/twogether.git ~/projects/twogether`
2. `python3 scripts/make-env.py`, set `CONVEX_SITE_URL` in `docker/twogether-ai/.env`, then give Convex
   the generated secret, in the twogether repo (on the Mac):
   `npx convex env set AI_WORKER_SECRET <value>` (add `--prod` for production).
3. `cd ~/homelab/docker/twogether-ai && docker compose up -d --build`
4. **Is it connected?** `docker compose logs -f` shows `polling …` then `connected`, and in the app
   Settings → AI box says *Online*. `Convex said 401`: the two secrets differ. `Convex said 404`: wrong
   address (`.convex.cloud` instead of `.convex.site`), or the branch isn't deployed.

Do steps 1 and 2 before `ansible-playbook ... --tags stacks`, which stops at this stack without them.

Updating: `cd ~/projects/twogether && git pull && cd ~/homelab/docker/twogether-ai && docker compose up -d --build`.

## Other apps

- **Nextcloud** (`https://nextcloud.<HOME_DOMAIN>`). After the web installer, let Glance, Uptime Kuma and
  YETI call it by container name. List the trusted names, then add one at an unused number (10 here):
  ```bash
  docker exec nextcloud occ config:system:get trusted_domains
  docker exec nextcloud occ config:system:set trusted_domains 10 --value=nextcloud
  ```
- **Portainer** (`https://portainer.<HOME_DOMAIN>` or `https://<k8plus>:9443`). The first-run page needs
  the setup token Portainer prints at start: `docker logs portainer 2>&1 | grep setup_token`. Create the
  admin within 5 minutes of the container starting; after that it locks the page, and
  `docker restart portainer` gives you a new token and a new 5 minutes.
- **openGym** (`https://gym.<HOME_DOMAIN>`). Passkeys only work at the exact name in `RP_ID` and
  `ORIGIN`, over HTTPS, so always open it through Caddy. The first account becomes admin;
  Create your own profile first with `INVITE_ONLY=0` (it becomes admin), then set `INVITE_ONLY=1` and `docker compose up -d`: everyone else then needs an invite from the admin page. The AI coach is off.
- **Neohabit** (`https://habits.<HOME_DOMAIN>`). After everyone has an account, set
  `DISABLE_SIGNUP=true` and `docker compose up -d`.
- **Kan** (`https://kan.<HOME_DOMAIN>`). Same: set `DISABLE_SIGN_UP=true` once accounts exist.
  Optional Authentik sign-in: fill the three `OIDC_` lines.
- **n8n** (`https://n8n.<HOME_DOMAIN>`). Tailscale only, never through the Cloudflare Tunnel, and update
  it often (`docker compose pull && docker compose up -d`): it has had several critical security bugs.
  Keep `N8N_ENCRYPTION_KEY` safe; losing it loses every saved login.
- **code-server** (`https://code.<HOME_DOMAIN>`). It can edit `~/homelab` and `~/projects` but has
  no Docker socket and no sudo. `~/homelab` holds every stack's `.env`, so treat its password like an
  admin password.
- **Paperless-ngx** (`https://docs.<HOME_DOMAIN>`). Log in with `ADMIN_USER` / `ADMIN_PASSWORD` from `.env`
  and change the password. Create an account for each person who wants one: documents belong to
  whoever uploads them, so flatmates don't see each other's. Drop scans or PDFs into
  `~/data/paperless/consume`, upload them in the page, or use the Paperless mobile apps. For YETI,
  each person makes an API token in their own profile.
- **Mealie** (`https://recipes.<HOME_DOMAIN>`). First login `changeme@example.com` / `MyPassword`:
  change both at once, then invite the others from the admin page. Paste a recipe's link to import it.
  Optional AI help: a LiteLLM virtual key in `OPENAI_API_KEY` and `OPENAI_BASE_URL=http://litellm:4000/v1`.
- **ConvertX** (`https://convert.<HOME_DOMAIN>`). Create your account on the first visit, straight after
  `docker compose up -d`: whoever opens it first gets the first account. Registration stays off after
  that (`ACCOUNT_REGISTRATION=false`); for someone else, set it to `true`, `docker compose up -d`, let them
  sign up, then set it back. It only logs in over HTTPS, so use the `convert.` address, not port 3030.
  Files are deleted after 24 hours (`AUTO_DELETE_EVERY_N_HOURS`), and two conversions run at once
  (`MAX_CONVERT_PROCESS`) so a long video doesn't take over the box.
- **Uptime Kuma** (`https://uptime.<HOME_DOMAIN>`). Add monitors as `http://<address>` from "Addresses
  from inside Docker" (`https://` for Portainer, ignoring its certificate), and a notification (ntfy, Discord or Telegram) for your phone. Nextcloud answers
  only the names in its `trusted_domains`, so this check and Glance's need `nextcloud` added once
  (see **Nextcloud** below).
  For one monitor per container: **Settings → Docker Hosts → Setup Docker Host**, Connection Type
  **TCP / HTTP**, Docker Daemon `http://kuma-socket-proxy:2375`; then add monitors of type **Docker
  Container**. The proxy is read-only, but a container's details include its environment, so Kuma can
  now read every container's settings (passwords and keys too), as Glance and Dozzle already can.
  Kuma's login matters: use a strong password.

## Updating

Most images use `latest` (or a major tag). To update a stack: `docker compose pull && docker compose up -d`
(Caddy: `docker compose build --pull && docker compose up -d`).
Databases are pinned to a major version on purpose: don't bump those without reading the release notes.
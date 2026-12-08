# Home Assistant

Everything for the smart home and the Home Assistant dashboard of the homelab. It runs on whichever box
is in Dublin (the Zigbee dongle and the devices have to be in the same house).

## What runs here

| Service | What it's for | Reach it |
|---|---|---|
| `homeassistant` | Home Assistant (container install, host network) | `https://ha.home.arnavbhattacharya.com`, or `http://<box>:8123` |
| `music-assistant` | Music player for the library and streaming services | `https://music.…`, port 8095 |
| `yt-po-token` | Gives Music Assistant (and Lidarr's Tubifarry) the tokens YouTube needs to play/download songs | localhost:4416 only |
| `esphome` | Builds and flashes the Voice PE firmware ("Hey Yeti") | `https://esphome.…` (Authentik + its own login) |
| `mosquitto` | MQTT broker for Home Assistant and Zigbee2MQTT | `localhost:1883` |
| `matter-server` | Matter controller | `ws://localhost:5580/ws` |
| `zigbee2mqtt` | Zigbee, only with `--profile zigbee` once the ZBT-2 dongle is plugged in | `https://zigbee.…` |

```
docker/homeassistant/
  compose.yaml          the services above, plus the dashboard mounts
  configuration.yaml    lines to merge into Home Assistant's real configuration.yaml
  mosquitto/            MQTT broker settings (mosquitto.conf)
  .env.example          copy to .env: MQTT login, ESPHome login, Zigbee dongle path
  config/               the Homelab dashboard (below)
```

First start (MQTT login, the Caddy proxy lines, the MQTT and Matter integrations) is in the main
README's **Home Assistant** section. After that:

```bash
cd ~/homelab/docker/homeassistant
docker compose up -d                       # everything except Zigbee
docker compose --profile zigbee up -d      # once ZIGBEE_DEVICE is set in .env
```

---

# Homelab dashboard

A Home Assistant dashboard for the whole K8 Plus: every container grouped by stack, with live state,
memory use, start/stop, restart and image-update badges, plus host graphs. Everything lives in git and
is mounted into the Home Assistant container, so a rebuild brings it back as it was.

The dashboard has two views:

| View | Look | Needs |
|---|---|---|
| **Homelab** | Soft glass cards with a host → stack → container map, light or dark (one custom card) | Nothing extra |
| **Classic** | Dark, Bubble Card + Mushroom | Four cards from the Marketplace (step 4) |

## Dashboard files

```
config/
  www/homelab/homelab-panel.js     the Homelab view: a self-contained custom card
  custom_templates/homelab.jinja   the container catalog (stacks, titles, icons, web addresses) + Classic's card builders
  packages/homelab_dashboard.yaml  sensors: catalog, counts per stack, CPU / RAM / disk / temp / network, summary line
  themes/homelab_glass.yaml        "Homelab Mist" (Homelab view, light + dark) and "Homelab Glass" (Classic, dark)
  dashboards/homelab.yaml          the dashboard itself (YAML mode)
```

`compose.yaml` mounts each of these into `/config` read-only, and `configuration.yaml` holds the
lines Home Assistant needs to load them.

## Before you start

- Home Assistant running from this folder's `compose.yaml` (container, not Home Assistant OS).
- Portainer running (`docker/portainer`), reachable on port 9443 on the box.
- This repo cloned at `~/homelab` on the box, on a branch that has this folder.

All commands below run on the box (over SSH / Tailscale).

## Setup

### 1. Get the files

```bash
cd ~/homelab && git pull
```

### 2. Add the config lines

Home Assistant's real config is `~/volumes/homeassistant/configuration.yaml` (or wherever `APPDATA`
points in `docker/homeassistant/.env`). The container runs as root, so that file is owned by root:
take ownership once so you can edit it.

```bash
sudo chown $USER: ~/volumes/homeassistant/configuration.yaml
nano ~/volumes/homeassistant/configuration.yaml
```

Add this (it's also at the bottom of `docker/homeassistant/configuration.yaml`). If the file already
has a `homeassistant:`, `frontend:` or `lovelace:` section, put these lines inside it rather than
adding a second one, because YAML doesn't allow the same key twice.

```yaml
homeassistant:
  packages: !include_dir_named packages

frontend:
  themes: !include_dir_merge_named themes
  extra_module_url:
    - /local/homelab/homelab-panel.js?v=1.3.0

lovelace:
  dashboards:
    dashboard-homelab:
      mode: yaml
      filename: dashboards/homelab.yaml
      title: Homelab
      icon: mdi:server-network
      show_in_sidebar: true
```

> The mounts cover `packages/`, `themes/`, `dashboards/`, `custom_templates/` and `www/homelab/`
> inside `~/volumes/homeassistant`. If you already had files in any of those, move them into this
> `config/` folder first or they'll be hidden.

### 3. Recreate the container

```bash
cd ~/homelab/docker/homeassistant
docker compose up -d
```

`up -d` (not `restart`) is what picks up the new mounts. Give it a minute, then open Home Assistant:
**Homelab** is now in the sidebar.

### 4. Add the cards for the Classic view (optional)

Skip this if you only want the Homelab view.

HACS doesn't install on Home Assistant 2026.11 and later; it has been replaced by the built-in
Marketplace. Go to **Settings → Marketplace**, accept the community-content warning, and install:

- Bubble Card
- Mushroom
- auto-entities
- mini-graph-card

Reload the browser afterwards. If a repair notice asks for a restart (because `www` didn't exist yet),
restart Home Assistant. If a card isn't in the catalog, add it as a custom repository (needs the GitHub
connection): `Clooos/Bubble-Card`, `piitaya/lovelace-mushroom`, `thomasloven/lovelace-auto-entities`,
`kalkih/mini-graph-card`.

### 5. Connect Portainer (all the container data)

1. In Portainer: **My account → Access tokens → Add access token**. Copy it.
2. In Home Assistant: **Settings → Devices & services → Add integration → Portainer**.
3. URL `https://127.0.0.1:9443` (Home Assistant uses the host network), paste the token, and turn
   off SSL verification (Portainer's certificate is self-signed).

Each container becomes a device with a State sensor, a start/stop switch, a restart button, memory
sensors and an image-update entity. Keep Home Assistant's language set to English: the dashboard
finds these by their entity ids (`sensor.radarr_state` and so on).

### 6. Add System Monitor (the host graphs)

**Add integration → System Monitor**, then open its device and enable these entities (most start
disabled): Processor use, Memory usage, Disk usage /, Processor temperature, Last boot, and Network
throughput in and out for the real interface (the Wi-Fi or Ethernet one, not `docker0` or `veth…`).

### 7. Open it

Click **Homelab** in the sidebar. To land on it by default: your profile (bottom left) →
**Dashboard** → Homelab. The Classic view is the second tab at the top.

## Using the Homelab view

- **Pills and tiles** at the top: CPU, memory, temperature, disk, DNS blocked (once AdGuard is added),
  and how many containers are running, stopped or have a newer image. Tap the yellow banner or a
  tile with problems to see just those containers.
- **Homelab map**: tap a stack to fan out its containers; tap it again, or tap a container, to open
  the stack's sheet. The map fits the card's width: on a wide screen you see K8 Plus → stacks →
  containers; with the sidebar open or on a laptop the K8 Plus drawing drops out; on a phone the stacks
  become a row you scroll sideways.
- **Sheet**: one tile per container. The switch starts or stops it, **Restart** restarts it, **Open**
  goes to its web page (`https://<name>.home.arnavbhattacharya.com`), **Update** shows the new image.
  The switch and Restart need a second tap within 4 seconds, so a stray tap does nothing. Core
  containers (Home Assistant, Portainer, Caddy, AdGuard, Postgres, Mosquitto, Gluetun, Cloudflared,
  Authentik, the socket proxies) show a lock instead of a switch: restart only.
- **Details**: tap any number (a pill, a "Right now" row, a resource bar) or a container's icon or
  name for its detail panel: a history chart with 6 h / 24 h / 7 d (hover or drag for exact values),
  now / average / lowest / peak, and for containers the start/stop, restart, open and update controls.
  **More in Home Assistant** at the bottom opens Home Assistant's own dialog. That dialog (and the
  Update one) uses your Home Assistant profile theme, not the dashboard's.

## Light and dark mode

The Homelab view has a light and a dark palette. By default it follows Home Assistant's own mode, and
the **Auto / Light / Dark** switch in its top-right corner changes that mode:

- **Auto** follows your device (dark at night if your phone or Mac switches).
- **Light** / **Dark** lock it.

The switch sets the same preference as **Profile → Theme → Light/Dark/Auto**, so the sidebar, top bar
and dialogs change with the dashboard, and the choice is saved on your Home Assistant account.

To lock the dashboard itself regardless of that setting, set `theme:` on the card in
`dashboards/homelab.yaml` (the switch hides when you do):

```yaml
- type: custom:homelab-panel
  name: Arnav
  theme: dark              # auto | light | dark
  show_theme_switch: true  # false hides the switch but keeps following Home Assistant
```

The view uses the **Homelab Mist** theme, which has matching light and dark modes, so the top bar
blends in either way.

## Changing things

| To… | Edit | Then |
|---|---|---|
| Add a container | its group in `custom_templates/homelab.jinja`: `['container_name', 'Title', 'mdi:icon', 'caddy-name']` (`''` = no web page) | reload templates (below) |
| Change the domain | `'domain':` at the top of the catalog in `homelab.jinja` | reload templates |
| Change the greeting name | `name:` under `custom:homelab-panel` in `dashboards/homelab.yaml` | refresh the browser |
| Change the Homelab view's design | `www/homelab/homelab-panel.js`, then bump `?v=` in `extra_module_url` | restart Home Assistant, hard-refresh |
| Change Classic colours | each stack button's `styles` in `dashboards/homelab.yaml`, or the theme | refresh the browser |

A container that's running but missing from the catalog still shows up, under **Unsorted**.

**Reload templates** after editing `homelab.jinja`: Developer tools → Actions →
"Reload custom Jinja2 templates", then Developer tools → YAML → **Template entities**.

`git pull` on the box updates everything; the mounts are read-only so Home Assistant never writes back.

## Updating the dashboard

After `git pull` (or applying a patch), only the card file needs the extra steps:

1. In `~/volumes/homeassistant/configuration.yaml`, set the version in `extra_module_url` to the one in
   this folder's `configuration.yaml` (currently `?v=1.3.0`). The new number makes browsers fetch the
   new file instead of a cached one.
2. `docker compose restart homeassistant`
3. Hard-refresh the browser (Cmd+Shift+R). On the phone app: Settings → Companion app → Debugging →
   Reset frontend cache, or close and reopen the app.

The version is printed at the bottom of the Homelab view (`homelab-panel 1.3.0`), so you can check
which one is loaded.

## Troubleshooting

| Problem | Fix |
|---|---|
| `E212: Can't open file for writing` when saving `configuration.yaml` | The file is owned by root: `sudo chown $USER: ~/volumes/homeassistant/configuration.yaml`. In vim you can still save with `:w !sudo tee % > /dev/null`. |
| `HACS does not work on Home Assistant 2026.11 and newer` | Expected. Use Settings → Marketplace (step 4). |
| No **Homelab** in the sidebar | Check Settings → System → Logs for a YAML error in `configuration.yaml`, and that you ran `docker compose up -d`. |
| Blank page, or "Custom element doesn't exist: homelab-panel" | The card didn't load. Open `https://ha.home.arnavbhattacharya.com/local/homelab/homelab-panel.js`: if it 404s, the `www/homelab` mount is missing (rerun step 3). Then hard-refresh (Cmd+Shift+R). |
| "Custom element doesn't exist: bubble-card" (Classic view) | Install the four cards in step 4 and reload the browser. |
| "Add the Portainer integration to see your containers" | Step 5. |
| Pills and graphs show dashes | Step 6: the System Monitor entities aren't enabled yet. The 24-hour graph fills in over the next few minutes. |
| A container says "not created" but it's running | Portainer named it differently. Developer tools → States, search `_state`, and use the name before `_state` in the catalog. |
| The map squeezes containers into icons | You're on homelab-panel 1.2.0 or older; update (above). 1.3.0 sizes the map by the card's width. |
| A container's memory looks far too high | Portainer's memory figure can include file cache that Linux frees on demand. Compare with `docker stats --no-stream` (which leaves cache out) and `free -h`. |
| Stacks or sheets are empty | Developer tools → States: `sensor.homelab_catalog` should exist. If not, check the logs for a template error and that `custom_templates/` is mounted. |
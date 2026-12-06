# Homelab dashboard

A dark, glassy Home Assistant dashboard for the whole box: every container grouped by stack, live
state, memory, restart / start-stop buttons, image updates, host graphs and the app integrations.

Two views: **Homelab** (the light design, one custom card) and **Classic** (the first, dark Bubble Card version).

```
config/
  www/homelab/homelab-panel.js     the light design: a custom card, no other cards needed
  custom_templates/homelab.jinja   container catalog (stacks, titles, icons, web addresses) + card builders
  packages/homelab_dashboard.yaml  sensors: counts per stack, CPU / RAM / disk / temp / network, summary line
  themes/homelab_glass.yaml        the "Homelab Glass" theme
  dashboards/homelab.yaml          the dashboard (sections view + one Bubble pop-up per stack)
```
`compose.yaml` mounts these folders into Home Assistant read-only, so the dashboard lives in git.

## Homelab view (light)

Greeting and a one-line status, pills (CPU, memory, temperature, disk, DNS, updates), a yellow
"needs attention" banner when something's down, five stat tiles, then the **Homelab map**: K8 Plus →
stacks → containers, lines coloured and dashed by state. Tap a stack to fan out its containers, tap
again (or a container) for its sheet: every container as a tile with a start/stop switch, Restart,
Open and Update. Switches and Restart ask for a second tap within 4 seconds instead of a dialog.
Below: "Right now" (network, busiest containers), K8 Plus (CPU, 24-hour CPU/memory graph) and
Resources (memory, disk, temperature, memory by stack). On a phone the map turns into a stack
scroller with the containers under it.

It needs only the Portainer integration, System Monitor (step 3) and the sensors in the package.
`configuration.yaml` loads it with `frontend: extra_module_url`, so there's no resource to add.
After changing the JS, bump `?v=` in that line, restart Home Assistant, and hard-refresh.

## Classic view (dark)

- **Greeting** with a one-line summary ("80 of 82 containers running · all healthy · 2 updates") and chips
  for containers, updates, CPU, RAM, disk, temperature, uptime and AdGuard's blocked %.
- **Needs attention** appears only when a container is down or has a newer image.
- **Stacks**: Media & reading, Arr & downloads, AI, Smart home, Network & security, Monitoring & ops,
  Files & data, Apps (and Unsorted, if Portainer finds a container that isn't in the catalog).
  Each shows "All 16 up" or "2 down" in the stack's colour, or red. Tap one for its pop-up.
- **Pop-ups** list every container in the stack: icon green / amber / red by state, memory use,
  restart, start/stop (with a confirmation), and an update badge. Tap a container to open its web page
  (`https://<name>.home.arnavbhattacharya.com`), hold for details.
  Core containers (Home Assistant, Portainer, Caddy, AdGuard, Postgres, Mosquitto, Gluetun, Cloudflared,
  Authentik, the socket proxies) get restart only, no stop button.
- **K8 Plus**: CPU, memory, disk, temperature and network graphs.
- **Services**: anything playing, then a card per app integration you add (AdGuard, Jellyfin, Deluge,
  Radarr, Sonarr, Lidarr, Immich, Paperless, Nextcloud, Uptime Kuma). Cards appear as you add them.

## Setup

1. **Cards, for the Classic view only** (Home Assistant 2026.11+ has the Marketplace built in; HACS no longer installs).
   Settings → Marketplace, accept the community-content warning, then install **Bubble Card**,
   **Mushroom**, **auto-entities** and **mini-graph-card**. Reload the browser afterwards. If a repair
   asks for a restart (no `www` folder yet), restart Home Assistant. If a card isn't in the catalog,
   add its GitHub repo as a custom repository (needs the GitHub connection): `Clooos/Bubble-Card`,
   `piitaya/lovelace-mushroom`, `thomasloven/lovelace-auto-entities`, `kalkih/mini-graph-card`.

2. **Portainer integration** (all the container data). In Portainer: My account → Access tokens →
   Add access token. In Home Assistant: Add integration → Portainer, URL `https://127.0.0.1:9443`
   (Home Assistant is on the host network), paste the token, turn off SSL verification (self-signed).
   Keep Home Assistant's language English: the templates match entity ids like `sensor.radarr_state`.

3. **System Monitor integration** (host graphs). Add it, open its device, and enable these entities
   (most are off by default): Processor use, Memory usage, Disk usage /, Processor temperature,
   Last boot, Network throughput in and out for the real interface (the Wi-Fi or Ethernet one).

4. **Wire it in.** Add the block at the bottom of `docker/homeassistant/configuration.yaml` to
   `~/volumes/homeassistant/configuration.yaml` (if you already have a `homeassistant:` or `frontend:`
   section, add the line under it instead of a second copy). If `~/volumes/homeassistant` already has
   `packages/`, `themes/`, `dashboards/` or `custom_templates/` folders, move their files into
   `config/` here first: the mounts hide whatever was there. Then:
   ```bash
   cd ~/homelab/docker/homeassistant && docker compose up -d    # picks up the new mounts
   ```
   **Homelab** appears in the sidebar. The view sets the theme itself; to use it everywhere,
   pick "Homelab Glass" under your profile → Theme.

5. **Optional, for the Services section**: add the AdGuard Home, Jellyfin, Deluge, Radarr, Sonarr,
   Lidarr, Immich, Paperless-ngx, Nextcloud and Uptime Kuma integrations as you get to them.

## Changing things

- **New container**: add a line to its group in `custom_templates/homelab.jinja`:
  `['container_name', 'Title', 'mdi:icon', 'caddy-name']` (use `''` when it has no web page).
  Until you do, it shows under Unsorted.
- **Reload** after editing the Jinja file: Developer tools → Actions →
  "Reload custom Jinja2 templates", then Developer tools → YAML → Template entities.
  Dashboard YAML changes show on a browser refresh.
- **Domain** is set once, at the top of the catalog (`'domain': ...`).
- **Colours**: the stack colours are in `dashboards/homelab.yaml` (each button's `styles`), the
  rest is in the theme.

## If something looks off

- *A container says "not created" but it's running*: Portainer names that device differently.
  Developer tools → States, search `_state`, and use the name before `_state` in the catalog.
- *Pop-ups are empty*: check the template in Developer tools → Template:
  `{% from 'homelab.jinja' import stack_cards %}{{ stack_cards('media') | from_json }}`
- *CPU / RAM chips say "unavailable"*: the System Monitor entities in step 3 aren't enabled yet.

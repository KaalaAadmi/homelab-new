/*
 * homelab-panel: a custom Home Assistant card for the whole homelab.
 * Soft light "glass" design: greeting, status pills, stat tiles, a host → stack → container map,
 * a "right now" list, host graphs, and a sheet per stack with every container's controls.
 *
 * Data: Portainer integration (containers), System Monitor via the sensor.homelab_* templates (host),
 * and sensor.homelab_catalog (stacks, titles, icons, web addresses, from custom_templates/homelab.jinja).
 *
 *   type: custom:homelab-panel
 *   name: Arnav                      # optional, for the greeting
 */
const HLP_VERSION = "1.0.0";

const STACK_COLORS = {
  media: "#d9822b", arr: "#4d9fc4", ai: "#8b7bd8", smarthome: "#4f9a8b",
  network: "#5b7fd6", ops: "#c29a21", data: "#6c74c9", apps: "#3fa58f", other: "#8a8f98",
};
const ST = { ok: "#3f9a7d", warn: "#d9952b", bad: "#c4664f", idle: "#9aa3a0", ghost: "#b9c0bd" };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const slugify = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
const num = (v) => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const TO_MB = { B: 1e-6, kB: 1e-3, KB: 1e-3, KiB: 0.001024, MB: 1, MiB: 1.048576, GB: 1000, GiB: 1073.741824 };

function ensureFont() {
  if (document.getElementById("hlp-inter")) return;
  const l = document.createElement("link");
  l.id = "hlp-inter"; l.rel = "stylesheet";
  l.href = "https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap";
  document.head.appendChild(l);
}

class HomelabPanel extends HTMLElement {
  setConfig(config) {
    this._config = { name: "", portainer_url: "", ...config };
    this._sel = null;          // selected stack on the map
    this._sheet = null;        // open sheet: stack id or "attention"
    this._armed = null;        // control waiting for a second tap: "toggle:switch.x"
    this._hist = null;
    this._lastKey = "";
  }

  static getStubConfig() { return {}; }
  getCardSize() { return 20; }
  getGridOptions() { return { columns: "full" }; }

  set hass(hass) {
    this._hass = hass;
    if (!this._root) this._init();
    const now = Date.now();
    if (!this._lastRender || now - this._lastRender > 1500) this._render();
    else if (!this._pending) this._pending = setTimeout(() => { this._pending = null; this._render(); }, 1500);
    if (!this._histAt || now - this._histAt > 300000) this._loadHistory();
  }

  connectedCallback() {
    if (this._ro || !this._root) return;
  }

  disconnectedCallback() {
    clearTimeout(this._pending); this._pending = null;
    if (this._ro) { this._ro.disconnect(); this._ro = null; }
  }

  _init() {
    ensureFont();
    this._root = this.attachShadow({ mode: "open" });
    this._root.innerHTML = `<style>${CSS}</style><div class="wrap"></div>`;
    this._wrap = this._root.querySelector(".wrap");
    this._root.addEventListener("click", (e) => this._onClick(e));
    this._ro = new ResizeObserver(() => this._drawLines());
    this._ro.observe(this);
    this._clock = setInterval(() => this._render(true), 60000);
  }

  // ------------------------------------------------------------------------------------ data
  _s(id) { return id ? this._hass.states[id] : undefined; }
  _v(id) { const s = this._s(id); return s && !["unknown", "unavailable"].includes(s.state) ? s.state : null; }
  _fmt(id) {
    const s = this._s(id);
    if (!s || ["unknown", "unavailable"].includes(s.state)) return "–";
    try { return this._hass.formatEntityState ? this._hass.formatEntityState(s) : s.state; } catch (_) { return s.state; }
  }

  _model() {
    const h = this._hass;
    const ents = h.entities || {}, devs = h.devices || {};
    const cat = this._s("sensor.homelab_catalog")?.attributes || {};
    const domain = cat.domain || this._config.domain || "";
    const protectedSet = new Set(cat.protected || []), oneshot = new Set(cat.oneshot || []);

    // Portainer: one device per container, each with a "State" sensor
    const byDev = {};
    for (const [id, e] of Object.entries(ents)) {
      if (e.platform !== "portainer" || !e.device_id) continue;
      (byDev[e.device_id] ||= []).push(id);
    }
    const found = [];
    for (const [dev, ids] of Object.entries(byDev)) {
      const stateId = ids.find((i) => /^sensor\..+_state(_\d+)?$/.test(i));
      if (!stateId) continue;
      const slug = stateId.slice(7).replace(/_state(_\d+)?$/, "");
      const d = devs[dev] || {};
      const name = String(d.name || slug).replace(/^\//, "");
      found.push({
        dev, stateId, slug, name, key: name.toLowerCase(),
        sw: ids.find((i) => i.startsWith("switch.")),
        restart: ids.find((i) => /^button\..*restart/.test(i)),
        mem: ids.find((i) => /^sensor\..*_memory_usage$/.test(i)),
        upd: ids.find((i) => i.startsWith("update.")),
        started: ids.find((i) => /^sensor\..*_started$/.test(i)),
      });
    }
    const byKey = {};
    for (const c of found) { byKey[c.key] = c; byKey[c.slug] = c; }
    const used = new Set();

    const item = (name, title, icon, sub, c) => {
      const raw = c ? this._v(c.stateId) : null;
      const shot = oneshot.has(name);
      let level = "ghost";
      if (c) {
        if (raw === "running") level = "ok";
        else if (shot && raw === "exited") level = "idle";
        else if (["restarting", "paused", "created"].includes(raw)) level = "warn";
        else level = "bad";
      }
      const memRaw = c?.mem ? num(this._v(c.mem)) : null;
      const memUnit = c?.mem ? this._s(c.mem)?.attributes?.unit_of_measurement : null;
      const memMB = memRaw == null ? null : memRaw * (TO_MB[memUnit] ?? 1);
      return {
        name, title, icon, c, level, raw, oneshot: shot, protected: protectedSet.has(name),
        url: sub && domain ? `https://${sub}.${domain}` : "",
        stateText: c ? this._fmt(c.stateId) : "not created",
        memMB, memText: c?.mem ? this._fmt(c.mem) : "",
        update: !!(c?.upd && this._v(c.upd) === "on"),
      };
    };

    const stacks = [];
    for (const st of cat.stacks || []) {
      const groups = [];
      for (const g of st.groups || []) {
        const items = (g.items || []).map(([n, t, i, s]) => {
          const c = byKey[n.toLowerCase()] || byKey[slugify(n)];
          if (c) used.add(c.stateId);
          return item(n, t, i, s, c);
        }).filter((x) => x.c || x.name !== "zigbee2mqtt");
        groups.push({ name: g.name, icon: g.icon, items });
      }
      stacks.push({ id: st.id, name: st.name, icon: st.icon, groups });
    }
    const rest = found.filter((c) => !used.has(c.stateId)).map((c) => item(c.name, c.name, "mdi:docker", "", c));
    if (rest.length) stacks.push({ id: "other", name: "Unsorted", icon: "mdi:docker", groups: [{ name: "Unsorted", icon: "mdi:docker", items: rest }] });

    const all = [];
    for (const st of stacks) {
      st.items = st.groups.flatMap((g) => g.items);
      const counted = st.items.filter((x) => x.c && !x.oneshot);
      st.total = counted.length;
      st.up = counted.filter((x) => x.level === "ok").length;
      st.down = counted.filter((x) => x.level === "bad" || x.level === "warn");
      st.updates = st.items.filter((x) => x.update).length;
      st.level = st.down.some((x) => x.level === "bad") ? "bad" : st.down.length ? "warn" : st.total ? "ok" : "ghost";
      st.color = STACK_COLORS[st.id] || STACK_COLORS.other;
      all.push(...st.items);
    }
    const live = all.filter((x) => x.c && !x.oneshot);
    return {
      domain, stacks, all,
      total: live.length,
      up: live.filter((x) => x.level === "ok").length,
      down: live.filter((x) => x.level === "bad" || x.level === "warn"),
      updates: all.filter((x) => x.update),
      memTotal: live.reduce((a, x) => a + (x.memMB || 0), 0),
      hasPortainer: found.length > 0,
    };
  }

  async _loadHistory() {
    this._histAt = Date.now();
    const ids = ["sensor.homelab_cpu", "sensor.homelab_ram"].filter((i) => this._hass.states[i]);
    if (!ids.length || !this._hass.callWS) return;
    try {
      const start = new Date(Date.now() - 24 * 3600e3).toISOString();
      const res = await this._hass.callWS({
        type: "history/history_during_period", start_time: start, entity_ids: ids,
        minimal_response: true, no_attributes: true, significant_changes_only: false,
      });
      const out = {};
      for (const id of ids) {
        out[id] = (res[id] || []).map((p) => [
          (p.lu ?? (Date.parse(p.last_updated || p.last_changed) / 1000)) * 1000, num(p.s ?? p.state),
        ]).filter((p) => p[1] != null);
      }
      this._hist = out;
      this._render(true);
    } catch (e) { /* history is optional */ }
  }

  // ------------------------------------------------------------------------------------ render
  _render(force) {
    if (!this._hass || !this._wrap) return;
    this._lastRender = Date.now();
    const m = this._model();
    this._m = m;
    if (!this._sel || !m.stacks.find((s) => s.id === this._sel)) {
      this._sel = (m.stacks.find((s) => s.level === "bad") || m.stacks.find((s) => s.level === "warn") || m.stacks[0] || {}).id || null;
    }
    const html = this._html(m);
    if (!force && html === this._lastKey) return;
    this._lastKey = html;
    const scroller = this._root.querySelector(".sheet-body");
    const keep = scroller ? scroller.scrollTop : 0;
    this._wrap.innerHTML = html;
    const ns = this._root.querySelector(".sheet-body");
    if (ns) ns.scrollTop = keep;
    requestAnimationFrame(() => this._drawLines());
  }

  _greeting() {
    const h = new Date().getHours();
    const g = h >= 5 && h < 12 ? "Good morning" : h >= 12 && h < 18 ? "Good afternoon" : "Good evening";
    return this._config.name ? `${g}, ${this._config.name}` : g;
  }

  _time() { return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }

  _html(m) {
    const v = (id) => this._v(id);
    const cpu = num(v("sensor.homelab_cpu")), ram = num(v("sensor.homelab_ram")), disk = num(v("sensor.homelab_disk"));
    const temp = num(v("sensor.homelab_cpu_temperature")), dns = num(v("sensor.homelab_dns_blocked"));

    // one sentence under the greeting
    const bits = [];
    if (!m.hasPortainer) bits.push("Add the Portainer integration to see your containers.");
    else {
      bits.push(`${m.up} of ${m.total} containers running.`);
      if (m.down.length) bits.push(m.down.slice(0, 3).map((x) => `${x.title} ${String(x.stateText).toLowerCase()}`).join(", ") + (m.down.length > 3 ? ` and ${m.down.length - 3} more` : "") + ".");
      else bits.push("Everything is healthy.");
      if (m.updates.length) bits.push(`${m.updates.length} image ${m.updates.length === 1 ? "update" : "updates"} waiting.`);
    }

    const pill = (content, cls = "", action = "") => `<div class="pill ${cls}" ${action}>${content}</div>`;
    const pills = [
      pill(`<span class="dot live"></span>Live, ${this._time()}`),
      cpu != null ? pill(`CPU <b>${cpu} %</b>`, "", `data-more="sensor.homelab_cpu"`) : "",
      ram != null ? pill(`Memory <b>${ram} %</b>`, "", `data-more="sensor.homelab_ram"`) : "",
      temp != null ? pill(`${temp} °C`, "", `data-more="sensor.homelab_cpu_temperature"`) : "",
      disk != null ? pill(`Disk <b>${disk} %</b>`, "", `data-more="sensor.homelab_disk"`) : "",
      dns != null ? pill(`DNS <b>${dns} %</b> blocked`, "", `data-more="sensor.homelab_dns_blocked"`) : "",
      m.updates.length ? pill(`<span class="bars">${"<i></i>".repeat(Math.min(m.updates.length, 6))}</span>${m.updates.length} updates`, "accent", `data-sheet="attention"`) : "",
    ].join("");

    const banner = m.down.length || m.updates.length ? `
      <div class="banner" data-sheet="attention">
        <div class="banner-ic"><ha-icon icon="mdi:shield-alert-outline"></ha-icon></div>
        <div class="banner-tx">
          <div class="banner-t">Needs attention: ${m.down.length + m.updates.length} ${m.down.length + m.updates.length === 1 ? "item" : "items"}</div>
          <div class="banner-s">${esc([m.down.length ? `${m.down.length} down: ${m.down.map((x) => x.title).join(", ")}` : "", m.updates.length ? `newer image for ${m.updates.map((x) => x.title).join(", ")}` : ""].filter(Boolean).join(" · "))}</div>
        </div>
        <div class="banner-a">view ›</div>
      </div>` : "";

    const healthy = m.stacks.filter((s) => s.level === "ok").length;
    const memGB = m.memTotal / 1000;
    const tile = (n, label, color, action = "") => `
      <div class="stat" ${action}><div class="stat-n">${n}</div><div class="stat-l"><span class="dot" style="background:${color}"></span>${label}</div></div>`;
    const stats = `
      <div class="stats">
        ${tile(m.up, "running", ST.ok)}
        ${tile(m.down.length, "stopped or restarting", m.down.length ? ST.bad : ST.idle, m.down.length ? `data-sheet="attention"` : "")}
        ${tile(m.updates.length, "image updates", "#5b8fd6", m.updates.length ? `data-sheet="attention"` : "")}
        ${tile(`${healthy}<small>/${m.stacks.length}</small>`, "stacks healthy", ST.ok)}
        ${tile(memGB >= 1 ? `${memGB.toFixed(1)}<small> GB</small>` : `${Math.round(m.memTotal)}<small> MB</small>`, "memory in containers", "#8b7bd8")}
      </div>`;

    return `
      <div class="page">
        <header class="hero">
          <div>
            <h1>${esc(this._greeting())}</h1>
            <p class="sub">${esc(bits.join(" "))}</p>
          </div>
        </header>
        <div class="pills">${pills}</div>
        ${banner}
        ${stats}
        <div class="row main">
          ${this._mapCard(m)}
          ${this._nowCard(m)}
        </div>
        <div class="row bottom">
          ${this._hostCard(cpu, ram, temp, disk)}
          ${this._resCard(m, ram, disk, temp)}
        </div>
        <div class="foot">homelab-panel ${HLP_VERSION}</div>
      </div>
      ${this._sheet ? this._sheetHtml(m) : ""}`;
  }

  _mapCard(m) {
    const sel = m.stacks.find((s) => s.id === this._sel);
    const stackRows = m.stacks.map((s) => `
      <div class="node ${s.id === this._sel ? "sel" : ""}" data-select="${s.id}" data-anchor="s-${s.id}" style="--c:${s.color}">
        <div class="node-ic"><ha-icon icon="${esc(s.icon)}"></ha-icon></div>
        <div class="node-tx"><div class="node-t">${esc(s.name)}</div>
          <div class="node-s" style="color:${s.level === "ok" ? "var(--muted)" : ST[s.level]}">${s.total ? (s.down.length ? `${s.down.length} down` : `all ${s.total} up`) : "not deployed"}</div></div>
        <div class="badge" style="background:${s.level === "ok" || s.level === "ghost" ? s.color : ST[s.level]}">${s.total}</div>
      </div>`).join("");
    const chips = sel ? sel.items.map((x, i) => `
      <div class="chip lv-${x.level}" data-anchor="c-${i}" data-lv="${x.level}" data-sheet="${sel.id}">
        <div class="chip-ic"><ha-icon icon="${esc(x.icon)}"></ha-icon></div>
        <div class="chip-tx"><div class="chip-t">${esc(x.title)}</div><div class="chip-s">${esc(x.c ? (x.memText && x.level === "ok" ? x.memText : x.stateText) : "not created")}</div></div>
        ${x.update ? `<span class="upd" title="Image update"></span>` : ""}
        <span class="sd" style="background:${ST[x.level]}"></span>
      </div>`).join("") : "";
    return `
      <section class="card map">
        <div class="card-h">
          <div class="card-t"><span class="ic"><ha-icon icon="mdi:lan"></ha-icon></span>Homelab map</div>
          <div class="seg">${sel ? `<span class="on">${esc(sel.name)}</span><span data-sheet="${sel.id}">Open ›</span>` : ""}</div>
        </div>
        <div class="card-note">${esc(m.domain || "")} · tap a stack, then a container for controls</div>
        <div class="map-body">
          <svg class="lines"></svg>
          <div class="col host">
            <div class="hostnode" data-anchor="host">
              ${ISO_BOX("#7fbfae")}
              <div class="host-t">K8 Plus</div>
              <div class="host-s">${m.total} containers</div>
            </div>
          </div>
          <div class="col stacks">${stackRows}</div>
          <div class="col chips">${chips}</div>
        </div>
        <div class="legend">
          <span><i class="ln solid" style="--c:${ST.ok}"></i>running</span>
          <span><i class="ln dash" style="--c:${ST.warn}"></i>restarting / paused</span>
          <span><i class="ln dot" style="--c:${ST.bad}"></i>stopped</span>
          <span><i class="ln dot" style="--c:${ST.ghost}"></i>not created</span>
        </div>
      </section>`;
  }

  _nowCard(m) {
    const top = m.all.filter((x) => x.memMB != null && x.level === "ok").sort((a, b) => b.memMB - a.memMB).slice(0, 9);
    const max = top[0]?.memMB || 1;
    const down = this._v("sensor.homelab_network_down"), up = this._v("sensor.homelab_network_up");
    return `
      <section class="card now">
        <div class="card-h"><div class="card-t"><span class="ic"><ha-icon icon="mdi:pulse"></ha-icon></span>Right now</div></div>
        <div class="kv"><span>Network</span><b>↓ ${down ?? "–"} ↑ ${up ?? "–"} <small>Mbit/s</small></b></div>
        <div class="kv plain"><span>Busiest by memory</span><b></b></div>
        ${top.map((x, i) => `
          <div class="mem ${i >= 5 ? "extra" : ""}" data-more="${esc(x.c.mem)}">
            <div class="mem-r"><span>${esc(x.title)}</span><b>${esc(x.memText)}</b></div>
            <div class="track"><div class="fill" style="width:${Math.max(4, (x.memMB / max) * 100)}%"></div></div>
          </div>`).join("") || `<div class="empty">Memory sensors appear once Portainer is added.</div>`}
        <div class="card-note">Tap a row for its history.</div>
      </section>`;
  }

  _spark(points, color, w = 560, h = 120) {
    if (!points || points.length < 2) return `<div class="empty spark-empty">History appears after a few minutes.</div>`;
    const t0 = Date.now() - 24 * 3600e3, t1 = Date.now();
    const vals = points.map((p) => p[1]);
    const lo = 0, hi = Math.max(100, ...vals);
    const X = (t) => ((Math.max(t, t0) - t0) / (t1 - t0)) * w, Y = (v) => h - 6 - ((v - lo) / (hi - lo)) * (h - 14);
    let d = "";
    points.forEach((p, i) => { d += `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`; });
    d += `L${w},${Y(points[points.length - 1][1]).toFixed(1)}`;
    const last = points[points.length - 1];
    return `<svg class="spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
      <defs><linearGradient id="g${color.slice(1)}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".22"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
      <path d="${d}L${w},${h}L0,${h}Z" fill="url(#g${color.slice(1)})"/>
      <path d="${d}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/>
      <circle cx="${w}" cy="${Y(last[1])}" r="0"/></svg>`;
  }

  _hostCard(cpu, ram, temp, disk) {
    const boot = this._v("sensor.homelab_last_boot");
    let uptime = "–";
    if (boot) {
      const s = (Date.now() - Date.parse(boot)) / 1000;
      uptime = s > 86400 ? `${Math.floor(s / 86400)} d ${Math.floor((s % 86400) / 3600)} h` : `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
    }
    const mini = (v, l) => `<div class="mini"><div class="mini-n">${v}</div><div class="mini-l">${l}</div></div>`;
    return `
      <section class="card host-card">
        <div class="card-h">
          <div class="card-t"><span class="ic"><ha-icon icon="mdi:server"></ha-icon></span>K8 Plus</div>
          <div class="ok-pill"><span class="dot" style="background:${ST.ok}"></span>up ${uptime}</div>
        </div>
        <div class="host-grid">
          <div>
            <div class="big" data-more="sensor.homelab_cpu">${cpu ?? "–"}<small>% CPU</small></div>
            <div class="minis">
              ${mini(ram != null ? `${ram} %` : "–", "memory")}
              ${mini(temp != null ? `${temp} °C` : "–", "CPU temperature")}
              ${mini(disk != null ? `${disk} %` : "–", "disk used")}
              ${mini(uptime, "since boot")}
            </div>
          </div>
          <div class="chart">
            <div class="chart-h"><span>CPU and memory, 24 hours</span><span><i class="key" style="background:#4f9a8b"></i>CPU <i class="key" style="background:#8b7bd8"></i>memory</span></div>
            <div class="spark-wrap">
              ${this._spark(this._hist?.["sensor.homelab_ram"], "#8b7bd8")}
              <div class="overlay">${this._spark(this._hist?.["sensor.homelab_cpu"], "#4f9a8b")}</div>
            </div>
            <div class="chart-f"><span>yesterday ${this._time()}</span><span>now</span></div>
          </div>
        </div>
      </section>`;
  }

  _resCard(m, ram, disk, temp) {
    const bar = (label, val, unit, max, color, more) => `
      <div class="res" ${more ? `data-more="${more}"` : ""}>
        <div class="mem-r"><span>${label}</span><b>${val == null ? "–" : `${val} ${unit}`}</b></div>
        <div class="track"><div class="fill" style="width:${val == null ? 0 : Math.min(100, (val / max) * 100)}%;background:${color}"></div></div>
      </div>`;
    const tempColor = temp == null ? ST.ok : temp > 80 ? ST.bad : temp > 65 ? ST.warn : ST.ok;
    return `
      <section class="card res-card">
        <div class="card-h"><div class="card-t"><span class="ic"><ha-icon icon="mdi:gauge"></ha-icon></span>Resources</div>
          <div class="link" data-sheet="${esc(this._sel || "")}">Stacks ›</div></div>
        <div class="big">${(m.memTotal / 1000).toFixed(1)}<small> GB in containers</small></div>
        ${bar("Memory", ram, "%", 100, ram > 85 ? ST.bad : "#8b7bd8", "sensor.homelab_ram")}
        ${bar("Disk (1 TB SSD)", disk, "%", 100, disk > 85 ? ST.bad : "#4d9fc4", "sensor.homelab_disk")}
        ${bar("CPU temperature", temp, "°C", 100, tempColor, "sensor.homelab_cpu_temperature")}
        ${(() => {
          const rows = m.stacks.map((s) => ({ s, mb: s.items.reduce((a, x) => a + (x.memMB || 0), 0) })).filter((r) => r.mb > 0);
          const tot = rows.reduce((a, r) => a + r.mb, 0) || 1;
          const fmt = (mb) => (mb >= 1000 ? (mb / 1000).toFixed(1) + " GB" : Math.round(mb) + " MB");
          return `<div class="seg-l">Memory by stack</div>
            <div class="stackbar">${rows.map((r) => `<i data-sheet="${r.s.id}" title="${esc(r.s.name)}" style="flex:${r.mb};background:${r.s.color}"></i>`).join("")}</div>
            <div class="seg-legend">${rows.map((r) => `<div data-sheet="${r.s.id}"><span><i class="key" style="background:${r.s.color}"></i>${esc(r.s.name)}</span><b>${fmt(r.mb)}</b></div>`).join("")}</div>`;
        })()}
      </section>`;
  }

  // ------------------------------------------------------------------------------------ sheet
  _sheetHtml(m) {
    const att = this._sheet === "attention";
    const st = att ? null : m.stacks.find((s) => s.id === this._sheet);
    if (!att && !st) return "";
    const color = att ? ST.warn : st.color;
    const groups = att
      ? [{ name: "Down", items: m.down }, { name: "Image updates", items: m.updates }].filter((g) => g.items.length)
      : st.groups;
    const items = groups.flatMap((g) => g.items);
    const running = items.filter((x) => x.level === "ok").length;
    const stopped = items.filter((x) => x.level === "bad" || x.level === "warn").length;
    const ghost = items.filter((x) => x.level === "ghost").length;
    const title = att ? "Needs attention" : st.name;
    const subtitle = att ? `${m.down.length} down · ${m.updates.length} image updates`
      : `${st.total} containers · ${st.down.length ? `${st.down.length} not running` : "all running"}`;

    const tiles = (list) => list.map((x) => {
      const c = x.c;
      const canToggle = c?.sw && !x.protected && !x.oneshot;
      const on = c?.sw ? this._v(c.sw) === "on" : false;
      const armedT = this._armed === `toggle:${c?.sw}`, armedR = this._armed === `restart:${c?.restart}`;
      const sub = !c ? "not created" : x.level === "ok" ? [x.stateText, x.memText].filter(Boolean).join(" · ") : x.stateText;
      return `
        <div class="tile lv-${x.level}">
          <div class="tile-top">
            <div class="tile-ic" style="--c:${color}" ${c ? `data-more="${esc(c.stateId)}"` : ""}><ha-icon icon="${esc(x.icon)}"></ha-icon></div>
            ${canToggle ? `<div class="sw ${on ? "on" : ""} ${armedT ? "armed" : ""}" data-toggle="${esc(c.sw)}" title="${on ? "Stop" : "Start"}"><i></i></div>` : x.protected && c ? `<div class="lock" title="Core service: restart only"><ha-icon icon="mdi:lock-outline"></ha-icon></div>` : ""}
          </div>
          <div class="tile-t" ${c ? `data-more="${esc(c.stateId)}"` : ""}>${esc(x.title)}</div>
          <div class="tile-s">${esc(sub)}</div>
          ${armedT ? `<div class="confirm">Tap the switch again to ${on ? "stop" : "start"}</div>` : armedR ? `<div class="confirm">Tap restart again to confirm</div>` : ""}
          <div class="tile-a">
            ${c?.restart && !x.oneshot ? `<button class="btn ${armedR ? "armed" : ""}" data-restart="${esc(c.restart)}"><ha-icon icon="mdi:restart"></ha-icon>Restart</button>` : ""}
            ${x.url ? `<button class="btn" data-url="${esc(x.url)}"><ha-icon icon="mdi:open-in-new"></ha-icon>Open</button>` : ""}
            ${x.update ? `<button class="btn gold" data-more="${esc(c.upd)}"><ha-icon icon="mdi:arrow-up-bold-circle-outline"></ha-icon>Update</button>` : ""}
          </div>
        </div>`;
    }).join("");

    const portainer = this._config.portainer_url || (m.domain ? `https://portainer.${m.domain}` : "");
    return `
      <div class="scrim" data-close="1"></div>
      <div class="sheet" role="dialog">
        <div class="grab"></div>
        <div class="sheet-head" style="--c:${color}">
          <button class="x" data-close="1"><ha-icon icon="mdi:close"></ha-icon></button>
          <div class="sheet-art">${ISO_SLAB(color)}</div>
          <h2>${esc(title)}</h2>
          <div class="sheet-sub">${esc(subtitle)}</div>
          <div class="sheet-pills">
            ${running ? `<span class="sp ok"><ha-icon icon="mdi:check-circle-outline"></ha-icon>${running} running</span>` : ""}
            ${stopped ? `<span class="sp warn"><ha-icon icon="mdi:alert-circle-outline"></ha-icon>${stopped} not running</span>` : ""}
            ${ghost ? `<span class="sp">${ghost} not created</span>` : ""}
            ${!att && st.updates ? `<span class="sp blue"><ha-icon icon="mdi:arrow-up-bold-circle-outline"></ha-icon>${st.updates} ${st.updates === 1 ? "update" : "updates"}</span>` : ""}
          </div>
        </div>
        <div class="sheet-body">
          ${(() => {
            const bad = items.filter((x) => x.level === "bad" || x.level === "warn");
            if (!bad.length || !m.domain) return "";
            const names = bad.map((x) => `${x.title} is ${String(x.stateText).toLowerCase()}`).join(", ");
            return `<div class="hint"><span>${esc(names)}. Dozzle has the logs.</span><button class="btn goldfill" data-url="https://logs.${esc(m.domain)}">Open logs</button></div>`;
          })()}
          ${groups.map((g) => {
            const up = g.items.filter((x) => x.level === "ok").length;
            return `<div class="grp"><div class="grp-h"><span>${esc(g.name)}</span><span>${up} of ${g.items.length} running</span></div>
              <div class="tiles">${tiles(g.items)}</div></div>`;
          }).join("")}
          <div class="sheet-foot"><span>Live, ${this._time()}</span>${portainer ? `<button class="btn ghost" data-url="${esc(portainer)}">More in Portainer</button>` : ""}</div>
        </div>
      </div>`;
  }

  // ------------------------------------------------------------------------------------ lines
  _drawLines() {
    const body = this._root?.querySelector(".map-body");
    const svg = body?.querySelector("svg.lines");
    if (!body || !svg) return;
    if (getComputedStyle(body.querySelector(".col.host")).display === "none") {
      svg.innerHTML = "";
      const sc = body.querySelector(".col.stacks"), el = body.querySelector(".node.sel");
      if (sc && el && this._scrolledTo !== this._sel) { sc.scrollLeft = el.offsetLeft - sc.offsetLeft - 8; this._scrolledTo = this._sel; }
      return;
    }
    const box = body.getBoundingClientRect();
    svg.setAttribute("viewBox", `0 0 ${box.width} ${box.height}`);
    const pt = (el, side) => {
      const r = el.getBoundingClientRect();
      return [side === "r" ? r.right - box.left : r.left - box.left, r.top - box.top + r.height / 2];
    };
    const curve = ([x1, y1], [x2, y2]) => { const dx = (x2 - x1) * 0.55; return `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`; };
    const host = body.querySelector('[data-anchor="host"]');
    let out = "";
    const m = this._m;
    for (const s of m.stacks) {
      const el = body.querySelector(`[data-anchor="s-${s.id}"]`);
      if (!el || !host) continue;
      const sel = s.id === this._sel;
      const col = s.level === "ok" ? s.color : ST[s.level] || ST.ghost;
      out += `<path d="${curve(pt(host, "r"), pt(el, "l"))}" stroke="${col}" stroke-width="${sel ? 2.2 : 1.4}" stroke-opacity="${sel ? 0.9 : 0.4}" fill="none" ${sel ? "" : 'stroke-dasharray="4 5"'}/>`;
    }
    const selEl = body.querySelector(`[data-anchor="s-${this._sel}"]`);
    if (selEl) {
      const from = pt(selEl, "r");
      const chips = [...body.querySelectorAll(".chip")];
      const left = chips.length ? Math.min(...chips.map((c) => c.getBoundingClientRect().left)) : 0;
      chips.forEach((c, i) => {
        const lv = c.dataset.lv;
        const dash = lv === "ok" ? "6 4" : lv === "warn" ? "3 4" : "1.5 4";
        const isLeft = Math.abs(c.getBoundingClientRect().left - left) < 4;
        const start = isLeft ? from : pt(chips[i - 1], "r");
        const d = isLeft ? curve(start, pt(c, "l")) : `M${start[0]},${start[1]} L${pt(c, "l")[0]},${pt(c, "l")[1]}`;
        out += `<path d="${d}" stroke="${ST[lv]}" stroke-width="1.6" stroke-opacity=".75" fill="none" stroke-dasharray="${dash}" stroke-linecap="round"/>`;
      });
      out += `<circle cx="${from[0]}" cy="${from[1]}" r="3.5" fill="#fff" stroke="${this._m.stacks.find((s) => s.id === this._sel)?.color}" stroke-width="2"/>`;
    }
    svg.innerHTML = out;
  }

  // ------------------------------------------------------------------------------------ actions
  _onClick(e) {
    const t = e.target.closest("[data-select],[data-sheet],[data-close],[data-more],[data-toggle],[data-restart],[data-url]");
    if (!t) return;
    const d = t.dataset;
    if (d.toggle) {
      if (this._armed === `toggle:${d.toggle}`) {
        const on = this._v(d.toggle) === "on";
        this._hass.callService("switch", on ? "turn_off" : "turn_on", { entity_id: d.toggle });
        this._armed = null;
      } else this._arm(`toggle:${d.toggle}`);
    } else if (d.restart) {
      if (this._armed === `restart:${d.restart}`) { this._hass.callService("button", "press", { entity_id: d.restart }); this._armed = null; }
      else this._arm(`restart:${d.restart}`);
    } else if (d.url) window.open(d.url, "_blank", "noopener");
    else if (d.more) this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: d.more }, bubbles: true, composed: true }));
    else if (d.close) { this._sheet = null; this._armed = null; }
    else if (d.select) { if (this._sel === d.select) this._sheet = d.select; this._sel = d.select; }
    else if (d.sheet !== undefined) { if (d.sheet) this._sheet = d.sheet; }
    this._render(true);
  }

  _arm(key) {
    this._armed = key;
    clearTimeout(this._armTimer);
    this._armTimer = setTimeout(() => { this._armed = null; this._render(true); }, 4000);
  }
}

// Isometric art: a small mini-PC for the host, a glowing slab for the sheet headers
const ISO_BOX = (c) => `
<svg class="iso" viewBox="0 0 140 110" aria-hidden="true">
  <ellipse cx="70" cy="86" rx="54" ry="14" fill="#1d3a33" opacity=".08"/>
  <path d="M70 18 L124 44 L70 70 L16 44 Z" fill="#f4faf8" stroke="#cfe3dd"/>
  <path d="M16 44 L70 70 L70 92 L16 66 Z" fill="${c}" opacity=".55"/>
  <path d="M124 44 L70 70 L70 92 L124 66 Z" fill="${c}" opacity=".85"/>
  <ellipse cx="70" cy="44" rx="22" ry="10" fill="none" stroke="#8b7bd8" stroke-width="2" opacity=".7"/>
  <ellipse cx="70" cy="44" rx="12" ry="5.5" fill="none" stroke="#8b7bd8" stroke-width="1.5" opacity=".45"/>
  <circle cx="108" cy="70" r="2.4" fill="#3f9a7d"/><circle cx="100" cy="74" r="2.4" fill="#fff" opacity=".9"/>
</svg>`;
const ISO_SLAB = (c) => `
<svg viewBox="0 0 220 140" aria-hidden="true">
  <path d="M110 22 L200 64 L110 106 L20 64 Z" fill="#f3faf7" stroke="#d5e8e1"/>
  <path d="M20 64 L110 106 L110 124 L20 82 Z" fill="${c}" opacity=".30"/>
  <path d="M200 64 L110 106 L110 124 L200 82 Z" fill="${c}" opacity=".50"/>
  <ellipse cx="110" cy="64" rx="44" ry="20" fill="none" stroke="${c}" stroke-width="3" opacity=".85"/>
  <ellipse cx="110" cy="64" rx="26" ry="11" fill="none" stroke="${c}" stroke-width="2" opacity=".45"/>
</svg>`;

const CSS = `
:host { display:block; --bg:#eef2f0; --card:rgba(255,255,255,.72); --line:rgba(30,50,45,.07);
  --text:#1f2a27; --muted:#7f8a87; --soft:#f6f8f7; --accent:#3f9a7d;
  font-family: Inter, -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif; color:var(--text); }
* { box-sizing:border-box; }
ha-icon { --mdc-icon-size:18px; display:inline-flex; }
.wrap { background:
  radial-gradient(900px 500px at 0% 0%, rgba(124,200,180,.16), transparent 60%),
  radial-gradient(800px 500px at 100% 10%, rgba(139,123,216,.10), transparent 55%), var(--bg);
  min-height:100%; border-radius:0; position:relative; }
.page { max-width:1320px; margin:0 auto; padding:28px 28px 18px; }
.hero h1 { font-size:30px; font-weight:600; letter-spacing:-.02em; margin:0 0 6px; }
.sub { margin:0; color:#5d6866; font-size:14px; }
.pills { display:flex; flex-wrap:wrap; gap:8px; margin:18px 0 16px; }
.pill { background:var(--card); border:1px solid var(--line); border-radius:999px; padding:7px 13px; font-size:12.5px; color:#4c5755;
  display:flex; align-items:center; gap:7px; box-shadow:0 1px 2px rgba(20,40,35,.04); cursor:default; }
.pill[data-more], .pill[data-sheet] { cursor:pointer; }
.pill b { color:var(--text); font-weight:600; }
.pill.accent { background:rgba(77,159,196,.10); border-color:rgba(77,159,196,.35); color:#2f6f8c; }
.bars { display:inline-flex; gap:2px; } .bars i { width:6px; height:11px; border:1.5px solid #4d9fc4; border-radius:2px; }
.dot { width:7px; height:7px; border-radius:50%; display:inline-block; flex:none; }
.dot.live { background:var(--accent); box-shadow:0 0 0 3px rgba(63,154,125,.15); }
.banner { display:flex; align-items:center; gap:14px; background:linear-gradient(90deg, rgba(246,226,180,.55), rgba(250,240,215,.5));
  border:1px solid rgba(217,149,43,.25); border-radius:18px; padding:13px 18px; margin-bottom:14px; cursor:pointer; }
.banner-ic { color:#c4862b; } .banner-ic ha-icon { --mdc-icon-size:22px; }
.banner-t { font-weight:600; font-size:14px; } .banner-s { font-size:12px; color:#7b6f5a; margin-top:2px; }
.banner-tx { flex:1; min-width:0; } .banner-a { font-size:12px; color:#8a7a5c; font-weight:600; }
.stats { display:grid; grid-template-columns:repeat(5, 1fr); gap:12px; margin-bottom:14px; }
.stat { background:var(--card); border:1px solid var(--line); border-radius:20px; padding:14px 18px; box-shadow:0 1px 2px rgba(20,40,35,.04), 0 8px 24px rgba(20,40,35,.04); }
.stat[data-sheet] { cursor:pointer; }
.stat-n { font-size:34px; font-weight:300; letter-spacing:-.02em; line-height:1.1; }
.stat-n small, .big small { font-size:14px; color:var(--muted); font-weight:400; margin-left:2px; }
.stat-l { font-size:12px; color:var(--muted); display:flex; align-items:center; gap:6px; margin-top:4px; }
.row { display:grid; gap:14px; margin-bottom:14px; }
.row.main { grid-template-columns: minmax(0, 1fr) 300px; }
.row.bottom { grid-template-columns: minmax(0, 1fr) 360px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:24px; padding:18px 20px; position:relative;
  box-shadow:0 1px 2px rgba(20,40,35,.04), 0 10px 30px rgba(20,40,35,.05); backdrop-filter:blur(12px); -webkit-backdrop-filter:blur(12px); min-width:0; }
.card-h { display:flex; align-items:center; justify-content:space-between; gap:10px; }
.card-t { display:flex; align-items:center; gap:10px; font-weight:600; font-size:15px; }
.ic { width:30px; height:30px; border-radius:50%; background:#fff; border:1px solid var(--line); display:grid; place-items:center; color:#5d6866; }
.ic ha-icon { --mdc-icon-size:16px; }
.card-note { font-size:12px; color:var(--muted); margin-top:8px; }
.seg { display:flex; background:rgba(0,0,0,.035); border-radius:999px; padding:3px; font-size:12px; }
.seg span { padding:5px 12px; border-radius:999px; color:var(--muted); cursor:pointer; }
.seg span.on { background:#fff; color:var(--text); font-weight:600; box-shadow:0 1px 3px rgba(0,0,0,.08); cursor:default; }
.link { font-size:12px; color:var(--muted); cursor:pointer; background:rgba(0,0,0,.035); padding:5px 12px; border-radius:999px; }

/* map */
.map-body { position:relative; display:grid; grid-template-columns: 150px 200px minmax(0,1fr); column-gap:70px; margin-top:14px; min-height:470px; }
svg.lines { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; overflow:visible; }
.col { position:relative; z-index:1; display:flex; flex-direction:column; justify-content:center; gap:9px; }
.hostnode { text-align:center; }
.iso { width:140px; height:110px; display:block; margin:0 auto; filter:drop-shadow(0 10px 14px rgba(40,80,70,.12)); }
.host-t { font-weight:600; font-size:14px; margin-top:2px; } .host-s { font-size:11.5px; color:var(--muted); font-family:ui-monospace, "SF Mono", Menlo, monospace; }
.node { display:flex; align-items:center; gap:10px; background:rgba(255,255,255,.6); border:1px solid var(--line); border-radius:16px; padding:7px 10px 7px 7px; cursor:pointer;
  transition:transform .15s, box-shadow .15s, background .15s; position:relative; }
.node:hover { background:#fff; }
.node.sel { background:#fff; box-shadow:0 0 0 2px color-mix(in srgb, var(--c) 45%, transparent), 0 8px 22px rgba(20,40,35,.10); transform:translateX(4px); }
.node-ic { width:32px; height:32px; border-radius:50%; display:grid; place-items:center; color:var(--c);
  background:color-mix(in srgb, var(--c) 14%, white); border:1px solid color-mix(in srgb, var(--c) 30%, white); flex:none; }
.node-tx { min-width:0; flex:1; } .node-t { font-size:12.5px; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.node-s { font-size:11px; }
.badge { position:absolute; top:-6px; left:26px; min-width:18px; height:18px; padding:0 5px; border-radius:9px; color:#fff; font-size:10px; font-weight:700;
  display:grid; place-items:center; border:2px solid #fff; }
.col.chips { display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:9px 12px; align-content:center; }
.chip { display:flex; align-items:center; gap:9px; background:#fff; border:1px solid var(--line); border-radius:14px; padding:7px 10px 7px 7px; cursor:pointer;
  box-shadow:0 1px 2px rgba(20,40,35,.04), 0 6px 16px rgba(20,40,35,.04); position:relative; min-width:0; }
.chip:hover { box-shadow:0 0 0 1px rgba(63,154,125,.25), 0 8px 20px rgba(20,40,35,.08); }
.chip-ic { width:28px; height:28px; border-radius:50%; background:var(--soft); border:1px solid var(--line); display:grid; place-items:center; color:#6c7876; flex:none; }
.chip-ic ha-icon { --mdc-icon-size:15px; }
.chip-tx { min-width:0; } .chip-t { font-size:12px; font-weight:600; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.chip-s { font-size:10.5px; color:var(--muted); font-family:ui-monospace, "SF Mono", Menlo, monospace; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.sd { position:absolute; top:6px; right:7px; width:6px; height:6px; border-radius:50%; }
.upd { position:absolute; top:5px; right:17px; width:8px; height:8px; border-radius:50%; background:#4d9fc4; box-shadow:0 0 0 2px #fff; }
.chip.lv-bad, .chip.lv-warn { border:1px dashed rgba(196,102,79,.55); background:#fffaf7; }
.chip.lv-warn { border-color:rgba(217,149,43,.55); }
.chip.lv-bad .chip-s { color:${ST.bad}; } .chip.lv-warn .chip-s { color:${ST.warn}; }
.chip.lv-ghost { opacity:.55; } .chip.lv-idle .chip-s { color:var(--muted); }
.legend { display:flex; flex-wrap:wrap; gap:16px; margin-top:16px; font-size:11.5px; color:var(--muted); }
.legend span { display:flex; align-items:center; gap:6px; }
.ln { width:18px; height:0; border-top:2px solid var(--c); display:inline-block; } .ln.dash { border-top-style:dashed; } .ln.dot { border-top-style:dotted; }

/* right now */
.kv { display:flex; justify-content:space-between; align-items:baseline; font-size:12.5px; color:var(--muted); background:var(--soft);
  border-radius:12px; padding:10px 12px; margin-top:10px; } .kv b { color:var(--text); font-weight:600; } .kv b small { color:var(--muted); font-weight:400; }
.kv.plain { background:none; padding:12px 2px 2px; }
.mem, .res { padding:8px 2px; cursor:pointer; } .mem-r { display:flex; justify-content:space-between; font-size:12.5px; gap:8px; }
.mem-r span { color:#4c5755; display:flex; align-items:center; gap:7px; min-width:0; } .mem-r b { font-weight:600; white-space:nowrap; }
.track { height:5px; border-radius:3px; background:rgba(0,0,0,.05); margin-top:7px; overflow:hidden; }
.fill { height:100%; border-radius:3px; background:linear-gradient(90deg, #6fb7a4, #3f9a7d); }
.seg-l { font-size:10.5px; color:var(--muted); letter-spacing:.06em; text-transform:uppercase; margin-top:12px; }
.stackbar { display:flex; gap:3px; height:10px; margin-top:8px; } .stackbar i { border-radius:3px; cursor:pointer; min-width:4px; }
.seg-legend { display:grid; grid-template-columns:1fr 1fr; gap:6px 16px; margin-top:12px; font-size:11.5px; }
.seg-legend div { display:flex; justify-content:space-between; gap:6px; cursor:pointer; color:#4c5755; min-width:0; }
.seg-legend span { display:flex; align-items:center; gap:6px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; } .seg-legend b { font-weight:600; white-space:nowrap; }
.key { width:8px; height:8px; border-radius:2px; display:inline-block; flex:none; }
.empty { font-size:12px; color:var(--muted); padding:16px 2px; }

/* host */
.ok-pill { font-size:12px; color:#3a7c66; background:rgba(63,154,125,.1); border-radius:999px; padding:5px 11px; display:flex; align-items:center; gap:6px; }
.host-grid { display:grid; grid-template-columns: 260px minmax(0,1fr); gap:20px; margin-top:12px; }
.big { font-size:44px; font-weight:300; letter-spacing:-.03em; line-height:1.1; cursor:pointer; }
.minis { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:12px; }
.mini { background:var(--soft); border-radius:14px; padding:10px 12px; } .mini-n { font-size:15px; font-weight:500; } .mini-l { font-size:11px; color:var(--muted); margin-top:2px; }
.chart { border-left:1px solid var(--line); padding-left:20px; min-width:0; }
.chart-h, .chart-f { display:flex; justify-content:space-between; font-size:10.5px; color:var(--muted); letter-spacing:.06em; text-transform:uppercase; gap:8px; }
.chart-h span:last-child { text-transform:none; letter-spacing:0; display:flex; align-items:center; gap:5px; }
.chart-f { margin-top:6px; text-transform:none; letter-spacing:0; }
.spark-wrap { position:relative; height:150px; margin-top:10px; } .spark-wrap .overlay { position:absolute; inset:0; }
.spark { width:100%; height:100%; display:block; } .spark-empty { padding-top:50px; text-align:center; }
.res-card .big { font-size:34px; margin:10px 0 6px; cursor:default; }
.foot { text-align:center; font-size:10.5px; color:#a7b0ad; padding:6px 0 4px; }

/* sheet */
.scrim { position:fixed; inset:0; background:rgba(30,40,38,.28); backdrop-filter:blur(6px); -webkit-backdrop-filter:blur(6px); z-index:10; animation:fade .2s; }
.sheet { position:fixed; z-index:11; left:50%; bottom:0; transform:translateX(-50%); width:min(900px, 100vw); max-height:92vh; display:flex; flex-direction:column;
  background:rgba(244,247,246,.96); border-radius:34px 34px 0 0; box-shadow:0 -10px 50px rgba(20,40,35,.2); animation:up .28s cubic-bezier(.2,.9,.3,1); overflow:hidden; }
@keyframes up { from { transform:translate(-50%, 40px); opacity:0; } } @keyframes fade { from { opacity:0; } }
.grab { width:44px; height:5px; border-radius:3px; background:rgba(0,0,0,.15); margin:10px auto 0; flex:none; }
.sheet-head { position:relative; padding:26px 32px 18px; background:linear-gradient(180deg, color-mix(in srgb, var(--c) 16%, transparent), transparent); flex:none; }
.sheet-head h2 { font-size:34px; font-weight:600; letter-spacing:-.02em; margin:16px 0 6px; }
.sheet-sub { color:#5d6866; font-size:14px; }
.sheet-art { position:absolute; right:70px; top:14px; width:200px; opacity:.95; } .sheet-art svg { width:100%; }
.x { position:absolute; top:14px; right:18px; width:42px; height:42px; border-radius:50%; border:1px solid var(--line); background:#fff; cursor:pointer; display:grid; place-items:center; color:var(--text); z-index:2; }
.sheet-pills { display:flex; gap:8px; flex-wrap:wrap; margin-top:18px; }
.sp { display:inline-flex; align-items:center; gap:6px; font-size:13px; padding:8px 14px; border-radius:999px; background:#fff; border:1px solid var(--line); color:#4c5755; }
.sp ha-icon { --mdc-icon-size:16px; } .sp.ok { color:#3a7c66; background:rgba(63,154,125,.1); border-color:rgba(63,154,125,.2); }
.sp.warn { color:#b06a1f; background:rgba(246,226,180,.6); border-color:rgba(217,149,43,.3); } .sp.blue { color:#2f6f8c; background:rgba(77,159,196,.1); }
.sheet-body { overflow:auto; padding:6px 32px 22px; }
.grp { margin-top:16px; } .grp-h { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); margin-bottom:10px; }
.grp-h span:first-child { text-transform:uppercase; letter-spacing:.12em; font-weight:600; color:#8a9491; }
.tiles { display:grid; grid-template-columns:repeat(3, minmax(0,1fr)); gap:12px; }
.tile { background:#fff; border:1px solid var(--line); border-radius:22px; padding:14px 16px; box-shadow:0 1px 2px rgba(20,40,35,.04), 0 8px 20px rgba(20,40,35,.05); display:flex; flex-direction:column; min-width:0; }
.tile.lv-bad, .tile.lv-warn { border:1.5px dashed rgba(217,149,43,.6); background:#fffaf5; }
.tile.lv-ghost { opacity:.55; }
.tile-top { display:flex; justify-content:space-between; align-items:flex-start; }
.tile-ic { width:40px; height:40px; border-radius:50%; display:grid; place-items:center; color:color-mix(in srgb, var(--c) 80%, black);
  background:color-mix(in srgb, var(--c) 12%, white); border:1px solid color-mix(in srgb, var(--c) 22%, white); cursor:pointer; }
.tile-ic ha-icon { --mdc-icon-size:20px; }
.tile.lv-bad .tile-ic, .tile.lv-warn .tile-ic { color:#c4862b; background:#fdf1df; border-color:#f3dcb6; }
.tile-t { font-size:15px; font-weight:600; margin-top:12px; cursor:pointer; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.tile-s { font-size:12.5px; color:var(--muted); margin-top:3px; min-height:16px; }
.tile.lv-bad .tile-s, .tile.lv-warn .tile-s { color:#c4762b; }
.tile-a { display:flex; gap:6px; flex-wrap:wrap; margin-top:12px; }
.btn { display:inline-flex; align-items:center; gap:5px; font:inherit; font-size:12px; font-weight:500; color:#4c5755; background:var(--soft); border:1px solid var(--line);
  border-radius:999px; padding:6px 11px; cursor:pointer; } .btn ha-icon { --mdc-icon-size:14px; }
.btn:hover { background:#fff; }
.btn.armed { background:linear-gradient(180deg, #f3c86a, #e3a83c); color:#4a3510; border-color:transparent; box-shadow:0 4px 12px rgba(227,168,60,.35); }
.btn.gold { color:#2f6f8c; background:rgba(77,159,196,.1); }
.btn.ghost { background:#fff; padding:10px 18px; font-size:13px; box-shadow:0 1px 3px rgba(0,0,0,.06); }
.sw { width:46px; height:28px; border-radius:14px; background:#e4e8e7; position:relative; cursor:pointer; transition:background .2s; flex:none; }
.sw i { position:absolute; top:3px; left:3px; width:22px; height:22px; border-radius:50%; background:#fff; box-shadow:0 1px 3px rgba(0,0,0,.2); transition:left .2s; }
.sw.on { background:linear-gradient(90deg, #6fb7a4, #3f9a7d); } .sw.on i { left:21px; }
.sw.armed { box-shadow:0 0 0 3px rgba(227,168,60,.45); }
.lock { color:#a7b0ad; } .lock ha-icon { --mdc-icon-size:16px; }
.hint { display:flex; align-items:center; justify-content:space-between; gap:14px; margin-top:14px; padding:14px 18px; border-radius:18px;
  border:1.5px dashed rgba(217,149,43,.5); background:linear-gradient(90deg, rgba(246,226,180,.35), rgba(250,240,215,.25)); font-size:13.5px; color:#5d4c2c; }
.btn.goldfill { background:linear-gradient(180deg, #f3cf7e, #e2ac45); color:#4a3510; border-color:transparent; padding:9px 16px; font-size:13px; box-shadow:0 4px 12px rgba(227,168,60,.3); white-space:nowrap; }
.confirm { font-size:11.5px; color:#b07a1f; margin-top:6px; }
.sheet-foot { display:flex; justify-content:space-between; align-items:center; margin-top:22px; font-size:12px; color:var(--muted); }

/* tablet */
@media (max-width: 1100px) {
  .row.main, .row.bottom { grid-template-columns: minmax(0,1fr); }
  .map-body { grid-template-columns: 130px 190px minmax(0,1fr); column-gap:44px; }
}
/* phone: no lines, stacks become a scroller */
@media (max-width: 760px) {
  .hint { flex-direction:column; align-items:flex-start; }
  .mem.extra { display:none; }
  .page { padding:20px 14px 12px; }
  .hero h1 { font-size:26px; }
  .stats { grid-template-columns:repeat(2, 1fr); } .stats .stat:last-child { grid-column:span 2; }
  .stat-n { font-size:28px; }
  .map-body { display:block; min-height:0; }
  .col.host { display:none; }
  .col.stacks { flex-direction:row; overflow-x:auto; gap:8px; padding:4px 2px 12px; scrollbar-width:none; }
  .node { flex:none; } .node.sel { transform:none; }
  .col.chips { grid-template-columns:1fr 1fr; gap:8px; }
  .host-grid { grid-template-columns:1fr; } .chart { border-left:none; padding-left:0; }
  .sheet-head { padding:22px 20px 14px; } .sheet-head h2 { font-size:28px; margin-top:44px; }
  .sheet-art { width:130px; right:64px; top:10px; }
  .sheet-body { padding:4px 16px 20px; }
  .tiles { grid-template-columns:1fr 1fr; gap:10px; }
  .tile { padding:12px; border-radius:18px; } .tile-t { font-size:14px; }
}
`;

customElements.define("homelab-panel", HomelabPanel);
window.customCards = window.customCards || [];
window.customCards.push({ type: "homelab-panel", name: "Homelab panel", description: "Every container, by stack, in a soft light layout." });
console.info(`%c HOMELAB-PANEL %c ${HLP_VERSION} `, "background:#3f9a7d;color:#fff;border-radius:3px 0 0 3px", "background:#eef2f0;color:#1f2a27;border-radius:0 3px 3px 0");

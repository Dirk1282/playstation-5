/**
 * PlayStation 5 card for Home Assistant dashboards.
 *
 * Plain web component without a build step or extra cards. It is served and loaded by the integration itself
 * (frontend.py). It finds its entities by device and translation key, so renamed entities and any language work.
 * Texts from Sony (games, trophies, online IDs) are only ever written with textContent.
 */

const MODEL_CONSOLE = "PlayStation 5";

// "domain.translation_key" of every entity the card reads; tests/test_card.py checks them against strings.json
const CONSOLE_KEYS = [
  "switch.power",
  "sensor.status",
  "sensor.game",
  "sensor.active_player",
  "sensor.on_since",
  "sensor.last_session",
  "sensor.playtime_today",
  "sensor.playtime_week",
  "sensor.playtime_month",
  "sensor.playtime_remaining",
  "number.daily_limit",
  "sensor.game_total",
  "sensor.game_progress",
  "sensor.latest_trophy",
  "sensor.trophy_level",
  "sensor.trophies_platinum",
  "sensor.trophies_gold",
  "sensor.trophies_silver",
  "sensor.trophies_bronze",
  "update.firmware",
];
const PROFILE_KEYS = [
  "binary_sensor.on_console",
  "sensor.online_status",
  "sensor.game",
  "sensor.playtime_today",
  "number.daily_limit",
  "binary_sensor.limit_reached",
  "image.avatar",
];
const GRADES = ["platinum", "gold", "silver", "bronze"];

const TEXTS = {
  en: {
    on: "On",
    rest: "Rest mode",
    off: "Off",
    starting: "Starting …",
    stopping: "Entering rest mode …",
    turn_on: "Turn on",
    turn_off: "Put into rest mode",
    no_game: "No game running",
    since: "since {time}",
    last_on: "Last session {when}, {duration}",
    just_now: "just now",
    play_time: "Play time",
    today: "Today",
    week: "This week",
    month: "This month",
    left: "{time} of {limit} left",
    reached: "Daily limit of {limit} reached",
    played_today: "Played today",
    more: "{count} more",
    trophies: "Trophies",
    level: "Level {level}",
    progress: "{earned} of {available} trophies",
    total: "{time} played in total",
    platinum: "Platinum",
    gold: "Gold",
    silver: "Silver",
    bronze: "Bronze",
    latest: "Latest trophy",
    profiles: "Players",
    here: "On this PS5",
    limit_reached: "Daily limit reached",
    update: "System software {version} available",
    missing: "No PlayStation 5 found. Set up the PlayStation 5 integration or choose the console in the card.",
    description: "Game, play time and trophies of your PS5, with a power button",
    form_device: "Console",
    form_name: "Name",
    form_show_play_time: "Show play time",
    form_show_trophies: "Show trophies",
    form_show_profiles: "Show further PSN profiles",
  },
  de: {
    on: "An",
    rest: "Ruhemodus",
    off: "Aus",
    starting: "Startet …",
    stopping: "Geht in den Ruhemodus …",
    turn_on: "Einschalten",
    turn_off: "In den Ruhemodus versetzen",
    no_game: "Kein Spiel läuft",
    since: "seit {time}",
    last_on: "Letzte Sitzung {when}, {duration}",
    just_now: "gerade eben",
    play_time: "Spielzeit",
    today: "Heute",
    week: "Diese Woche",
    month: "Dieser Monat",
    left: "Noch {time} von {limit}",
    reached: "Tageslimit von {limit} erreicht",
    played_today: "Heute gespielt",
    more: "{count} weitere",
    trophies: "Trophäen",
    level: "Stufe {level}",
    progress: "{earned} von {available} Trophäen",
    total: "Insgesamt {time} gespielt",
    platinum: "Platin",
    gold: "Gold",
    silver: "Silber",
    bronze: "Bronze",
    latest: "Letzte Trophäe",
    profiles: "Spieler",
    here: "An dieser PS5",
    limit_reached: "Tageslimit erreicht",
    update: "Systemsoftware {version} verfügbar",
    missing: "Keine PlayStation 5 gefunden. Richte die Integration PlayStation 5 ein oder wähle die Konsole in der Karte.",
    description: "Spiel, Spielzeit und Trophäen deiner PS5, mit Ein/Aus-Knopf",
    form_device: "Konsole",
    form_name: "Name",
    form_show_play_time: "Spielzeit anzeigen",
    form_show_trophies: "Trophäen anzeigen",
    form_show_profiles: "Weitere PSN-Profile anzeigen",
  },
};

const language = (hass) => hass?.locale?.language || hass?.language || document.documentElement.lang || "en";

function text(hass, key, values = {}) {
  const table = language(hass).startsWith("de") ? TEXTS.de : TEXTS.en;
  return table[key].replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
}

/** 84 -> "1 h 24 min" */
function duration(minutes) {
  const total = Math.max(0, Math.round(minutes));
  const hours = Math.floor(total / 60);
  const rest = total % 60;
  if (!hours) return `${rest} min`;
  return rest ? `${hours} h ${rest} min` : `${hours} h`;
}

function number(hass, value, digits = 0) {
  return new Intl.NumberFormat(language(hass), { maximumFractionDigits: digits }).format(value);
}

/** The user's clock: 12/24 hours and time zone as set in the Home Assistant profile. */
function clock(hass, date) {
  const options = { hour: "numeric", minute: "2-digit" };
  const format = hass.locale?.time_format;
  if (format === "12" || format === "24") options.hourCycle = format === "12" ? "h12" : "h23";
  if (hass.locale?.time_zone === "server") options.timeZone = hass.config?.time_zone;
  const locale = format === "system" ? undefined : language(hass);
  return new Intl.DateTimeFormat(locale, options).format(date);
}

function ago(hass, date) {
  const seconds = (date.getTime() - Date.now()) / 1000;
  const format = new Intl.RelativeTimeFormat(language(hass), { numeric: "auto" });
  for (const [unit, size] of [
    ["day", 86400],
    ["hour", 3600],
    ["minute", 60],
  ]) {
    if (Math.abs(seconds) >= size) return format.format(Math.trunc(seconds / size), unit);
  }
  return text(hass, "just_now");
}

function parseDate(value) {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date : null;
}

const isConsole = (hass, device) =>
  device?.model === MODEL_CONSOLE &&
  Object.values(hass.entities).some((entity) => entity.platform === "ps5" && entity.device_id === device.id);

const findConsole = (hass) => Object.values(hass?.devices ?? {}).find((device) => isConsole(hass, device));

/** "domain.translation_key" -> entity ID, for one device of this integration. The media player has no key. */
function entitiesOf(hass, deviceId) {
  const found = {};
  for (const entity of Object.values(hass.entities)) {
    if (entity.platform !== "ps5" || entity.device_id !== deviceId) continue;
    const domain = entity.entity_id.split(".", 1)[0];
    found[entity.translation_key ? `${domain}.${entity.translation_key}` : domain] = entity.entity_id;
  }
  return found;
}

const STYLE = `
  :host { display: block; }
  ha-card {
    container-type: inline-size;
    overflow: hidden;
    height: 100%;
    box-sizing: border-box;
    color: var(--primary-text-color);
    font-variant-numeric: tabular-nums;
  }
  [hidden] { display: none !important; }
  button {
    font: inherit;
    color: inherit;
    background: none;
    border: 0;
    margin: 0;
    padding: 0;
    text-align: start;
    cursor: pointer;
    min-width: 0;
  }
  button:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 2px; border-radius: 8px; }
  .clip { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .muted { color: var(--secondary-text-color); }
  .missing { padding: 16px; }

  /* Console and game */
  .hero { position: relative; isolation: isolate; padding: 16px; }
  .backdrop, .scrim { position: absolute; inset: 0; z-index: -1; }
  .backdrop { width: 100%; height: 100%; object-fit: cover; transform: scale(1.3); filter: blur(28px) saturate(1.3); }
  .scrim { background: linear-gradient(180deg, rgb(8 12 22 / 0.5), rgb(8 12 22 / 0.74)); }
  .hero.playing { color: #fff; background: #111a2e; overflow: hidden; }
  .hero.playing .muted { color: rgb(255 255 255 / 0.82); }
  .hero.playing button:focus-visible { outline-color: #fff; }
  .top { display: flex; align-items: center; gap: 12px; }
  .badge {
    flex: none;
    display: grid;
    place-items: center;
    width: 44px;
    height: 44px;
    border-radius: 12px;
    color: var(--secondary-text-color);
    background: var(--secondary-background-color);
    --mdc-icon-size: 26px;
  }
  .hero.on .badge { color: var(--primary-color); }
  .hero.playing .badge { color: #fff; background: rgb(255 255 255 / 0.16); }
  .console { flex: 1; display: block; }
  .console .name { font-size: 16px; font-weight: 500; line-height: 1.35; }
  .console .state { font-size: 14px; line-height: 1.35; }
  .power {
    position: relative;
    flex: none;
    display: grid;
    place-items: center;
    width: 48px;
    height: 48px;
    border-radius: 50%;
    color: var(--primary-text-color);
    background: var(--secondary-background-color);
    transition: background-color 0.2s, color 0.2s;
    --mdc-icon-size: 24px;
  }
  .power:focus-visible { border-radius: 50%; }
  .hero.on .power { color: var(--text-primary-color, #fff); background: var(--primary-color); }
  .hero.playing .power { color: #111a2e; background: #fff; }
  .power:disabled { cursor: progress; }
  .power:disabled::after {
    content: "";
    position: absolute;
    inset: -4px;
    border-radius: 50%;
    border: 2px solid transparent;
    border-top-color: var(--primary-color);
    animation: turn 0.9s linear infinite;
  }
  .hero.playing .power:disabled::after { border-top-color: #fff; }
  @keyframes turn { to { transform: rotate(1turn); } }
  .game { display: flex; align-items: center; gap: 16px; width: 100%; margin-top: 20px; }
  .cover {
    flex: none;
    width: 112px;
    height: 112px;
    object-fit: cover;
    border-radius: 12px;
    box-shadow: 0 6px 20px rgb(0 0 0 / 0.45);
  }
  .about { flex: 1; min-width: 0; }
  .title {
    font-size: 22px;
    font-weight: 600;
    line-height: 1.2;
    overflow-wrap: anywhere;
    text-wrap: balance;
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
    overflow: hidden;
  }
  .line { display: flex; align-items: center; gap: 6px; margin-top: 6px; font-size: 14px; line-height: 1.35; --mdc-icon-size: 16px; }
  .line ha-icon { flex: none; }

  /* Sections */
  section { padding: 16px; border-top: 1px solid var(--divider-color); }
  .head { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 12px; }
  h3 { margin: 0; font-size: 14px; font-weight: 500; line-height: 1.35; }
  .head .muted { font-size: 14px; }
  .figures { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
  .grades { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; }
  .figure .value { font-size: 18px; font-weight: 600; line-height: 1.3; }
  .figure .label { font-size: 12px; line-height: 1.35; }
  .meter { height: 8px; margin-top: 14px; border-radius: 4px; overflow: hidden; background: color-mix(in srgb, var(--fill) 22%, transparent); --fill: var(--primary-color); }
  .meter.warning { --fill: var(--warning-color, #ffa600); }
  .meter.danger { --fill: var(--error-color, #db4437); }
  .meter i { display: block; height: 100%; width: 0; border-radius: 4px; background: var(--fill); transition: width 0.4s ease-out; }
  .note { display: flex; align-items: center; gap: 6px; margin-top: 8px; font-size: 13px; line-height: 1.4; --mdc-icon-size: 16px; }
  .note ha-icon { flex: none; color: var(--error-color, #db4437); }
  .today { margin-top: 12px; font-size: 13px; line-height: 1.5; }
  .today h4 { margin: 0; font: inherit; font-weight: 500; }
  .today div div { display: flex; justify-content: space-between; gap: 12px; }
  .today span:last-child { flex: none; }

  .ingame { display: block; width: 100%; margin-bottom: 16px; }
  .ingame .row { display: flex; justify-content: space-between; gap: 12px; font-size: 14px; line-height: 1.4; }
  .ingame .row span:last-child { flex: none; font-weight: 600; }
  .ingame .meter { margin-top: 8px; }
  .latest { display: flex; align-items: center; gap: 12px; width: 100%; margin-bottom: 16px; }
  .latest img, .latest .nopic { flex: none; width: 48px; height: 48px; border-radius: 8px; object-fit: cover; }
  .latest .nopic { display: grid; place-items: center; background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .latest .name { font-size: 14px; font-weight: 500; line-height: 1.4; }
  .latest .muted { font-size: 13px; line-height: 1.4; }
  .grade { display: flex; align-items: center; gap: 8px; --mdc-icon-size: 22px; }
  .grade ha-icon { flex: none; }
  .platinum { color: #6f9fc4; }
  .gold { color: #c9971c; }
  .silver { color: #8d99a6; }
  .bronze { color: #b0703c; }

  .profile { display: flex; align-items: center; gap: 12px; width: 100%; }
  .profile + .profile { margin-top: 12px; }
  .avatar { position: relative; flex: none; width: 40px; height: 40px; }
  .avatar img, .avatar .nopic { width: 100%; height: 100%; border-radius: 50%; object-fit: cover; }
  .avatar .nopic { display: grid; place-items: center; background: var(--secondary-background-color); color: var(--secondary-text-color); }
  .profile.here .avatar::after {
    content: "";
    position: absolute;
    right: -1px;
    bottom: -1px;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--success-color, #43a047);
    border: 2px solid var(--ha-card-background, var(--card-background-color, #fff));
  }
  .who { flex: 1; min-width: 0; }
  .who .name { font-size: 14px; font-weight: 500; line-height: 1.4; }
  .who .muted { font-size: 13px; line-height: 1.4; }
  .spent { flex: none; text-align: end; font-size: 14px; line-height: 1.4; --mdc-icon-size: 16px; }
  .spent .muted { font-size: 12px; }
  .spent.reached { color: var(--error-color, #db4437); }

  .update { display: flex; align-items: center; gap: 8px; width: 100%; padding: 12px 16px; border-top: 1px solid var(--divider-color); font-size: 14px; --mdc-icon-size: 20px; }
  .update ha-icon { color: var(--primary-color); flex: none; }

  @container (max-width: 340px) {
    .cover { width: 80px; height: 80px; }
    .title { font-size: 18px; }
    .grades { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .figure .value { font-size: 16px; }
  }
  @media (prefers-reduced-motion: reduce) {
    .meter i, .power { transition: none; }
    .power:disabled::after { animation-duration: 3s; }
  }
`;

// Static markup only: everything that comes from Home Assistant or Sony is filled in through data-ref elements
const MARKUP = `
  <ha-card>
    <div class="missing" data-ref="missing" hidden></div>
    <div data-ref="body">
      <div class="hero" data-ref="hero">
        <img class="backdrop" data-ref="backdrop" alt="" aria-hidden="true" hidden>
        <div class="scrim" data-ref="scrim" hidden></div>
        <div class="top">
          <div class="badge"><ha-icon icon="mdi:sony-playstation"></ha-icon></div>
          <button class="console" data-ref="console">
            <div class="name clip" data-ref="name"></div>
            <div class="state muted" data-ref="state"></div>
          </button>
          <button class="power" data-ref="power"><ha-icon icon="mdi:power"></ha-icon></button>
        </div>
        <button class="game" data-ref="game" hidden>
          <img class="cover" data-ref="cover" alt="" hidden>
          <div class="about">
            <div class="title" data-ref="title"></div>
            <div class="line muted" data-ref="player" hidden><ha-icon icon="mdi:account"></ha-icon><span class="clip" data-ref="playerName"></span></div>
            <div class="line muted" data-ref="since" hidden><ha-icon icon="mdi:clock-outline"></ha-icon><span data-ref="sinceText"></span></div>
          </div>
        </button>
      </div>
      <section data-ref="time" hidden>
        <div class="head"><h3 data-ref="timeHead"></h3></div>
        <div class="figures">
          <button class="figure" data-ref="today"><div class="value"></div><div class="label muted"></div></button>
          <button class="figure" data-ref="week"><div class="value"></div><div class="label muted"></div></button>
          <button class="figure" data-ref="month"><div class="value"></div><div class="label muted"></div></button>
        </div>
        <button data-ref="limit" hidden style="display: block; width: 100%">
          <div class="meter" data-ref="limitMeter" role="progressbar" aria-valuemin="0" aria-valuemax="100"><i></i></div>
          <div class="note"><ha-icon icon="mdi:alert-circle" data-ref="limitIcon" hidden></ha-icon><span data-ref="limitText"></span></div>
        </button>
        <div class="today" data-ref="games" hidden>
          <h4 data-ref="gamesHead"></h4>
          <div class="muted" data-ref="gameList"></div>
        </div>
      </section>
      <section data-ref="trophies" hidden>
        <div class="head"><h3 data-ref="trophyHead"></h3><span class="muted" data-ref="level"></span></div>
        <button class="ingame" data-ref="ingame" hidden>
          <div class="row"><span class="clip" data-ref="ingameName"></span><span data-ref="ingameValue"></span></div>
          <div class="meter" data-ref="ingameMeter" role="progressbar" aria-valuemin="0" aria-valuemax="100"><i></i></div>
          <div class="note muted" data-ref="ingameNote"></div>
        </button>
        <button class="latest" data-ref="latest" hidden>
          <img data-ref="latestIcon" alt="" hidden>
          <div class="nopic" data-ref="latestNoIcon"><ha-icon icon="mdi:trophy"></ha-icon></div>
          <div class="who">
            <div class="muted" data-ref="latestHead"></div>
            <div class="name clip" data-ref="latestName"></div>
            <div class="muted clip" data-ref="latestGame"></div>
          </div>
        </button>
        <div class="grades" data-ref="grades"></div>
      </section>
      <section data-ref="profiles" hidden>
        <div class="head"><h3 data-ref="profileHead"></h3></div>
        <div data-ref="profileList"></div>
      </section>
      <button class="update" data-ref="update" hidden><ha-icon icon="mdi:package-up"></ha-icon><span data-ref="updateText"></span></button>
    </div>
  </ha-card>
`;

function setText(element, value) {
  if (element.textContent !== value) element.textContent = value;
}

/** Show an image or hide it while there is none or it does not load. */
function setImage(image, url, fallback) {
  if (image.getAttribute("src") !== (url || null)) {
    image.hidden = !url;
    if (fallback) fallback.hidden = !!url;
    image.onerror = () => {
      image.hidden = true;
      if (fallback) fallback.hidden = false;
    };
    if (url) image.src = url;
    else image.removeAttribute("src");
  }
}

function setMeter(meter, percent, label, level = "") {
  const value = Math.min(100, Math.max(0, percent));
  meter.className = `meter ${level}`;
  meter.firstElementChild.style.width = `${value}%`;
  meter.setAttribute("aria-valuenow", String(Math.round(value)));
  meter.setAttribute("aria-label", label);
}

class PS5Card extends HTMLElement {
  static getStubConfig(hass) {
    const device = findConsole(hass);
    return device ? { device: device.id } : {};
  }

  static getConfigForm() {
    const hass = document.querySelector("home-assistant")?.hass;
    return {
      schema: [
        { name: "device", selector: { device: { filter: { integration: "ps5", model: MODEL_CONSOLE } } } },
        { name: "name", selector: { text: {} } },
        { name: "show_play_time", default: true, selector: { boolean: {} } },
        { name: "show_trophies", default: true, selector: { boolean: {} } },
        { name: "show_profiles", default: true, selector: { boolean: {} } },
      ],
      computeLabel: (field) => text(hass, `form_${field.name}`),
    };
  }

  setConfig(config) {
    if (config.device !== undefined && typeof config.device !== "string") throw new Error("device: expected a device ID");
    this._config = { show_play_time: true, show_trophies: true, show_profiles: true, ...config };
    this._seen = undefined;
    this._update();
  }

  set hass(hass) {
    this._hass = hass;
    this._update();
  }

  getCardSize() {
    return 8;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    // "1 h 12 min" and "2 hours ago" move on without a new state
    this._timer = setInterval(() => {
      this._seen = undefined;
      this._update();
    }, 30000);
    this._update();
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  _build() {
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STYLE}</style>${MARKUP}`;
    this._ref = {};
    for (const element of root.querySelectorAll("[data-ref]")) this._ref[element.dataset.ref] = element;
    const ref = this._ref;
    const moreInfo = (element, key) => element.addEventListener("click", () => this._moreInfo(this._ids[key]));
    moreInfo(ref.console, "sensor.status");
    moreInfo(ref.game, "media_player");
    moreInfo(ref.today, "sensor.playtime_today");
    moreInfo(ref.week, "sensor.playtime_week");
    moreInfo(ref.month, "sensor.playtime_month");
    moreInfo(ref.limit, "number.daily_limit");
    moreInfo(ref.ingame, "sensor.game_progress");
    moreInfo(ref.latest, "sensor.latest_trophy");
    moreInfo(ref.update, "update.firmware");
    ref.power.addEventListener("click", () => this._toggle());
    this._grades = {};
    for (const grade of GRADES) {
      const button = document.createElement("button");
      button.className = "grade figure";
      const icon = document.createElement("ha-icon");
      icon.setAttribute("icon", "mdi:trophy");
      icon.className = grade;
      const about = document.createElement("div");
      about.style.minWidth = "0";
      const value = document.createElement("div");
      value.className = "value";
      const label = document.createElement("div");
      label.className = "label muted clip";
      about.append(value, label);
      button.append(icon, about);
      moreInfo(button, `sensor.trophies_${grade}`);
      ref.grades.append(button);
      this._grades[grade] = { button, value, label };
    }
    this._rows = new Map();
  }

  _moreInfo(entityId) {
    if (!entityId) return;
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true }));
  }

  _toggle() {
    const entityId = this._ids["switch.power"];
    const state = this._hass.states[entityId]?.state;
    if (!state) return;
    // Home Assistant shows the error itself (for example: console does not answer)
    this._hass.callService("switch", state === "on" ? "turn_off" : "turn_on", {}, { entity_id: entityId })?.catch?.(() => {});
  }

  /** State object of an entity, or undefined while it has no value. */
  _state(ids, key) {
    const state = this._hass.states[ids[key]];
    return state && !["unavailable", "unknown"].includes(state.state) ? state : undefined;
  }

  _number(ids, key) {
    const value = Number.parseFloat(this._state(ids, key)?.state);
    return Number.isFinite(value) ? value : undefined;
  }

  _update() {
    const hass = this._hass;
    if (!hass || !this._config || !this.isConnected) return;
    if (!this._ref) this._build();

    // Only the entities of this console matter; hass is set anew for every state change in the house
    if (this._entities !== hass.entities || this._devices !== hass.devices || this._seen === undefined) {
      this._entities = hass.entities;
      this._devices = hass.devices;
      const device = this._config.device ? hass.devices[this._config.device] : findConsole(hass);
      this._device = device && isConsole(hass, device) ? device : undefined;
      this._ids = this._device ? entitiesOf(hass, this._device.id) : {};
      this._profiles = this._device
        ? Object.values(hass.devices)
            .filter((other) => other.via_device_id === this._device.id)
            .map((other) => ({ device: other, ids: entitiesOf(hass, other.id) }))
            .filter((profile) => profile.ids["binary_sensor.on_console"])
        : [];
      this._seen = undefined;
    }
    const seen = [this._ids, ...this._profiles.map((profile) => profile.ids)]
      .flatMap((ids) => Object.values(ids))
      .map((id) => hass.states[id]);
    seen.push(hass.locale);
    if (this._seen?.length === seen.length && seen.every((state, index) => state === this._seen[index])) return;
    this._seen = seen;

    const ref = this._ref;
    ref.missing.hidden = !!this._device;
    ref.body.hidden = !this._device;
    if (!this._device) {
      setText(ref.missing, text(hass, "missing"));
      return;
    }
    this._updateHero();
    this._updateTime();
    this._updateTrophies();
    this._updateProfiles();
    const update = this._state(this._ids, "update.firmware");
    ref.update.hidden = update?.state !== "on";
    if (!ref.update.hidden) setText(ref.updateText, text(hass, "update", { version: update.attributes.latest_version }));
  }

  _updateHero() {
    const hass = this._hass;
    const ref = this._ref;
    const ids = this._ids;
    const status = this._state(ids, "sensor.status");
    const on = status?.state === "on";
    const changing = !!status?.attributes.changing;
    const game = on ? this._state(ids, "sensor.game") : undefined;
    const since = on ? parseDate(this._state(ids, "sensor.on_since")?.state) : null;

    ref.hero.classList.toggle("on", on);
    ref.hero.classList.toggle("playing", !!game);
    setText(ref.name, this._config.name || this._device.name_by_user || this._device.name || MODEL_CONSOLE);

    const running = since ? (Date.now() - since.getTime()) / 60000 : 0;
    const sinceText = since ? `${text(hass, "since", { time: clock(hass, since) })} · ${duration(running)}` : "";
    let state = text(hass, status ? status.state : "off");
    if (changing) state = text(hass, on ? "starting" : "stopping");
    else if (on && !game) {
      // Without the PSN login the game is simply not known
      if (this._state(ids, "sensor.active_player")) state = text(hass, "no_game");
      if (sinceText) state += ` · ${sinceText}`;
    } else if (!on) {
      const last = this._state(ids, "sensor.last_session");
      const end = parseDate(last?.attributes.end);
      if (end) state += ` · ${text(hass, "last_on", { when: ago(hass, end), duration: duration(Number(last.state)) })}`;
    }
    setText(ref.state, state);

    ref.power.hidden = !ids["switch.power"];
    ref.power.disabled = changing;
    const action = text(hass, on ? "turn_off" : "turn_on");
    ref.power.title = action;
    ref.power.setAttribute("aria-label", action);

    ref.game.hidden = !game;
    const cover = game?.attributes.cover;
    setImage(ref.cover, cover);
    setImage(ref.backdrop, cover);
    ref.scrim.hidden = !cover;
    if (!game) return;
    setText(ref.title, game.state);
    const player = this._state(ids, "sensor.active_player")?.state;
    ref.player.hidden = !player;
    setText(ref.playerName, player ?? "");
    ref.since.hidden = !since;
    setText(ref.sinceText, sinceText);
  }

  _updateTime() {
    const hass = this._hass;
    const ref = this._ref;
    const ids = this._ids;
    const today = this._number(ids, "sensor.playtime_today");
    ref.time.hidden = !this._config.show_play_time || today === undefined;
    if (ref.time.hidden) return;
    setText(ref.timeHead, text(hass, "play_time"));
    for (const period of ["today", "week", "month"]) {
      const value = this._number(ids, `sensor.playtime_${period}`);
      ref[period].hidden = value === undefined;
      setText(ref[period].children[0], duration(value ?? 0));
      setText(ref[period].children[1], text(hass, period));
    }

    const limit = this._number(ids, "number.daily_limit") ?? 0;
    ref.limit.hidden = limit <= 0;
    if (limit > 0) {
      const left = this._number(ids, "sensor.playtime_remaining") ?? Math.max(0, limit - today);
      const reached = left <= 0;
      const label = text(hass, reached ? "reached" : "left", { time: duration(left), limit: duration(limit) });
      const percent = ((limit - left) / limit) * 100;
      setMeter(ref.limitMeter, percent, label, reached ? "danger" : percent >= 80 ? "warning" : "");
      ref.limitIcon.hidden = !reached;
      setText(ref.limitText, label);
    }

    const games = Object.entries(this._state(ids, "sensor.playtime_today")?.attributes.games ?? {})
      .filter(([, minutes]) => minutes >= 1)
      .sort((a, b) => b[1] - a[1]);
    ref.games.hidden = !games.length;
    const rows = games.slice(0, 3).map(([name, minutes]) => [name, duration(minutes)]);
    if (games.length > 3) {
      const rest = games.slice(3);
      rows.push([text(hass, "more", { count: rest.length }), duration(rest.reduce((sum, [, minutes]) => sum + minutes, 0))]);
    }
    setText(ref.gamesHead, text(hass, "played_today"));
    ref.gameList.replaceChildren(
      ...rows.map(([name, minutes]) => {
        const row = document.createElement("div");
        const label = document.createElement("span");
        label.className = "clip";
        label.textContent = name;
        const value = document.createElement("span");
        value.textContent = minutes;
        row.append(label, value);
        return row;
      }),
    );
  }

  _updateTrophies() {
    const hass = this._hass;
    const ref = this._ref;
    const ids = this._ids;
    const level = this._state(ids, "sensor.trophy_level");
    const progress = this._state(ids, "sensor.game_progress");
    const latest = this._state(ids, "sensor.latest_trophy");
    ref.trophies.hidden = !this._config.show_trophies || !(level || progress || latest);
    if (ref.trophies.hidden) return;
    setText(ref.trophyHead, text(hass, "trophies"));
    setText(ref.level, level ? text(hass, "level", { level: number(hass, Number(level.state)) }) : "");

    ref.ingame.hidden = !progress;
    if (progress) {
      const { game, earned, available } = progress.attributes;
      const percent = Number(progress.state);
      const notes = [];
      const count = (grades) => Object.values(grades ?? {}).reduce((sum, value) => sum + (Number(value) || 0), 0);
      if (count(available)) notes.push(text(hass, "progress", { earned: count(earned), available: count(available) }));
      // Both sensors follow the same game: the running one, else the last played one
      const hours = this._number(ids, "sensor.game_total");
      if (hours !== undefined) {
        notes.push(text(hass, "total", { time: hours < 10 ? duration(hours * 60) : `${number(hass, hours)} h` }));
      }
      setText(ref.ingameName, game ?? "");
      setText(ref.ingameValue, `${number(hass, percent)} %`);
      setMeter(ref.ingameMeter, percent, `${text(hass, "trophies")}: ${game ?? ""}`);
      setText(ref.ingameNote, notes.join(" · "));
    }

    ref.latest.hidden = !latest;
    if (latest) {
      const { grade, game, icon_url: icon, earned_at: earnedAt, description } = latest.attributes;
      const earned = parseDate(earnedAt);
      setImage(ref.latestIcon, icon, ref.latestNoIcon);
      const head = [text(hass, "latest"), GRADES.includes(grade) && text(hass, grade), earned && ago(hass, earned)];
      setText(ref.latestHead, head.filter(Boolean).join(" · "));
      setText(ref.latestName, latest.state);
      setText(ref.latestGame, game ?? "");
      ref.latest.title = description ?? "";
    }

    let any = false;
    for (const grade of GRADES) {
      const value = this._number(ids, `sensor.trophies_${grade}`);
      const { button, value: figure, label } = this._grades[grade];
      button.hidden = value === undefined;
      any ||= value !== undefined;
      setText(figure, number(hass, value ?? 0));
      setText(label, text(hass, grade));
    }
    ref.grades.hidden = !any;
  }

  _updateProfiles() {
    const hass = this._hass;
    const ref = this._ref;
    const profiles = this._config.show_profiles ? this._profiles : [];
    ref.profiles.hidden = !profiles.length;
    setText(ref.profileHead, text(hass, "profiles"));
    const entries = profiles.map(({ device, ids }) => ({
      device,
      ids,
      here: this._state(ids, "binary_sensor.on_console")?.state === "on",
      name: device.name_by_user || device.name || "",
    }));
    entries.sort((a, b) => b.here - a.here || a.name.localeCompare(b.name));

    const order = [];
    for (const { device, ids, here, name } of entries) {
      const row = this._rows.get(device.id) ?? this._buildProfile(device.id);
      row.ids = ids;
      row.element.classList.toggle("here", here);
      const avatar = hass.states[ids["image.avatar"]];
      setImage(row.image, this._state(ids, "image.avatar") && avatar.attributes.entity_picture, row.noImage);
      setText(row.name, name);
      const game = this._state(ids, "sensor.game")?.state;
      const online = this._state(ids, "sensor.online_status");
      const status = here ? text(hass, "here") : online && (hass.formatEntityState?.(online) ?? online.state);
      setText(row.status, [status, game].filter(Boolean).join(" · "));

      const today = this._number(ids, "sensor.playtime_today");
      const limit = this._number(ids, "number.daily_limit") ?? 0;
      const reached = this._state(ids, "binary_sensor.limit_reached")?.state === "on";
      row.spent.hidden = today === undefined;
      row.spent.classList.toggle("reached", reached);
      row.icon.hidden = !reached;
      row.spent.title = reached ? text(hass, "limit_reached") : "";
      setText(row.minutes, duration(today ?? 0));
      setText(row.period, limit > 0 ? `/ ${duration(limit)}` : text(hass, "today"));
      order.push(row.element);
    }
    for (const id of this._rows.keys()) {
      if (!entries.some((entry) => entry.device.id === id)) this._rows.delete(id);
    }
    const list = ref.profileList;
    if (order.length !== list.children.length || order.some((element, index) => element !== list.children[index])) {
      list.replaceChildren(...order);
    }
  }

  _buildProfile(id) {
    const element = document.createElement("button");
    element.className = "profile";
    element.innerHTML = `
      <div class="avatar"><img alt="" hidden><div class="nopic"><ha-icon icon="mdi:account"></ha-icon></div></div>
      <div class="who"><div class="name clip"></div><div class="muted clip"></div></div>
      <div class="spent"><div><ha-icon icon="mdi:alert-circle"></ha-icon> <span></span></div><div class="muted"></div></div>`;
    const spent = element.querySelector(".spent");
    const row = {
      element,
      image: element.querySelector("img"),
      noImage: element.querySelector(".nopic"),
      name: element.querySelector(".name"),
      status: element.querySelector(".who .muted"),
      spent,
      icon: spent.querySelector("ha-icon"),
      minutes: spent.querySelector("span"),
      period: spent.querySelector(".muted"),
    };
    element.addEventListener("click", () => this._moreInfo(row.ids["sensor.playtime_today"]));
    this._rows.set(id, row);
    return row;
  }
}

if (!customElements.get("ps5-card")) {
  customElements.define("ps5-card", PS5Card);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "ps5-card",
    name: "PlayStation 5",
    description: text(undefined, "description"),
    preview: true,
    // "Add to dashboard" by entity: offer this card for the console itself
    getEntitySuggestion: (hass, entityId) => {
      const entity = hass.entities[entityId];
      const main = entity?.platform === "ps5" && (!entity.translation_key || ["power", "status"].includes(entity.translation_key));
      return main && isConsole(hass, hass.devices[entity.device_id])
        ? { config: { type: "custom:ps5-card", device: entity.device_id } }
        : null;
    },
    documentationURL: "https://github.com/Dirk1282/playstation-5#card",
  });
}

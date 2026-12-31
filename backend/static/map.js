// Windows tries another address first for "localhost", which delays every update.
if (location.hostname === "localhost") location.hostname = "127.0.0.1";

const $ = id => document.getElementById(id);
const ROW_NAMES = { one: "", left: "Left row", right: "Right row" };
const seen = new Set();
let drive = null;
let selected = null;
let lastBody = "";

// The control link carries a key. Keep it, but take it out of the address bar
// so that sharing the page from here doesn't share control.
const given = new URLSearchParams(location.search).get("key");
if (given) {
  sessionStorage.setItem("key", given);
  history.replaceState(null, "", location.pathname);
}
const headers = { "X-Key": sessionStorage.getItem("key") || "" };

const lean = spot => Math.round(Math.abs(spot.angle - 90));
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const spotName = s => (ROW_NAMES[s.row] ? `${ROW_NAMES[s.row]}, spot ` : "Spot ") + s.number;

const CROPS = { tomato: "Tomato", brinjal: "Brinjal", chilli: "Chilli" };
const crop = spot => CROPS[spot.crop] || "";
const named = spot => [crop(spot), result(spot)].filter(Boolean).join(", ");

function result(spot) {
  if (spot.health !== "dry") return tilt(spot);
  return spot.status === "tilted" ? `${tilt(spot)}, dry` : "Dry";
}

function tilt(spot) {
  if (spot.status === "upright") return "Upright";
  if (spot.status === "tilted") return `Tilted ${lean(spot)}°`;
  if (spot.status === "empty") return "No plant";
  return spot.settled ? "Unclear" : "Checking";
}

// Tilt decides the colour first, because a tilted plant can be put right on the spot.
const mark = spot => spot.health === "dry" && spot.status !== "tilted" ? "dry" : spot.status;

function place(spot) {
  const parts = [];
  if (spot.distance_m !== null) parts.push(`${spot.distance_m.toFixed(1)} m from the start`);
  if (spot.lat !== null && spot.lon !== null) parts.push(`GPS ${spot.lat.toFixed(6)}, ${spot.lon.toFixed(6)}`);
  return parts.join(", ");
}

const SIGNS = {
  upright: '<path class="badge-sign" d="M-6 0l4 5 8-10"/>',
  attention: '<path class="badge-sign" d="M0-7v8M0 6.5v.1"/>',
  unclear: '<path class="badge-sign" d="M-5 0h10"/>',
};

const LEAVES = "M60 78C40 80 28 70 24 56c18-2 32 6 36 22zM60 66c20 0 32-10 35-25-18-1-31 9-35 25zM60 42C48 36 46 22 56 10c12 8 13 22 4 32z";
const DRY_LEAVES = "M60 70C44 66 34 78 33 98c14-3 24-12 27-28zM60 58c16-4 26 8 27 28-14-3-24-12-27-28zM60 38C50 32 40 38 38 54c12 1 20-5 22-16z";

function drawing(spot) {
  const sign = (spot.health !== "dry" && SIGNS[spot.status]) || SIGNS.attention;
  const badge = `<g transform="translate(60 122)"><circle class="badge" r="13"/>${sign}</g>`;
  if (spot.status === "empty") {
    return `<svg viewBox="0 0 120 130" preserveAspectRatio="xMidYMax" aria-hidden="true"><ellipse class="pit" cx="60" cy="122" rx="38" ry="14"/>${badge}</svg>`;
  }
  // Clamped so a plant lying flat still shows above the soil.
  const turn = spot.angle === null ? 0 : Math.max(-80, Math.min(80, spot.angle - 90));
  const leaves = spot.health === "dry" ? DRY_LEAVES : LEAVES;
  return `<svg viewBox="0 0 120 130" preserveAspectRatio="xMidYMax" aria-hidden="true"><g class="stem" style="transform:rotate(${turn}deg)">
    <line x1="60" y1="122" x2="60" y2="36"/>
    <path d="${leaves}"/>
  </g>${badge}</svg>`;
}

const BUGGY = `<li class="buggy" role="img" aria-label="Buggy"><svg viewBox="0 0 120 130" preserveAspectRatio="xMidYMax" aria-hidden="true">
  <path d="M14 100l10-24 26-6 16-28h24l14 34 6 24z" fill="none" stroke="#14251b" stroke-width="6" stroke-linejoin="round"/>
  <path d="M50 70h52M66 42l-6 28" stroke="#14251b" stroke-width="5"/>
  <circle cx="30" cy="104" r="17" fill="#14251b"/><circle cx="30" cy="104" r="6" fill="#dcebf3"/>
  <circle cx="94" cy="104" r="17" fill="#14251b"/><circle cx="94" cy="104" r="6" fill="#dcebf3"/></svg></li>`;

// Everything put into HTML here is a number or one of our own fixed words.
function drawRows() {
  const rows = drive.layout === "two" && drive.state !== "idle" ? ["left", "right"] : ["one"];
  $("rows").innerHTML = rows.map(row => {
    const spots = drive.spots.filter(s => s.row === row).map(s => {
      const fresh = seen.has(s.id) ? "" : " new";
      seen.add(s.id);
      return `<li class="spot ${mark(s)}${fresh}" aria-current="${s.id === selected}">
        <button data-spot="${s.id}" aria-label="${spotName(s)}, ${named(s)}">${drawing(s)}
        <b>${s.number}</b><span class="label">${crop(s) ? `<i>${crop(s)}</i>` : ""}${result(s)}</span></button></li>`;
    }).join("");
    const heading = ROW_NAMES[row] ? `<h2>${ROW_NAMES[row]}</h2>` : "";
    return `<section class="row">${heading}<ul class="spots">${spots}${drive.state === "driving" ? BUGGY : ""}</ul></section>`;
  }).join("");
}

function drawText() {
  const { state, checked, needs_attention: bad, unclear, camera } = drive;
  const driving = state === "driving";
  const count = `${plural(checked, "spot")} checked, ${bad} ${bad === 1 ? "needs" : "need"} attention`;
  $("headline").textContent =
    state === "idle" ? "Ready to check the row" : checked ? count : driving ? "Looking for the first sapling" : "No saplings found";
  $("subline").textContent =
    state === "idle" ? (drive.can_control ? "Start a drive, then go past the plants." : "The map fills in when the buggy starts driving.") :
    !checked && !driving ? "Check that the camera can see whole plants, then drive the row again." :
    unclear && !driving ? `${plural(unclear, "spot")} could not be read clearly. Look at ${unclear === 1 ? "it" : "them"} by hand.` :
    driving && drive.distance_m !== null ? `${drive.distance_m.toFixed(1)} m along the row` : "";

  $("demo-note").hidden = drive.source !== "demo";
  $("start").hidden = $("demo").hidden = $("setup").hidden = driving;
  $("start").textContent = state === "finished" ? "Start new drive" : "Start drive";
  $("start").disabled = !["live", "ready"].includes(camera.status);
  $("finish").hidden = !driving;
  $("download").hidden = driving || !checked;
  $("spacing-field").hidden = drive.distance_m === null || drive.source === "demo";

  const list = drive.spots.filter(s => ["tilted", "empty"].includes(s.status) || s.health === "dry" || (s.status === "unclear" && s.settled));
  $("attention-list").innerHTML = list.map(s =>
    `<li class="${mark(s)}"><button data-spot="${s.id}"><b>${spotName(s)}</b><span>${named(s)}${place(s) ? `, ${place(s)}` : ""}</span></button></li>`).join("");
  $("attention-empty").textContent = list.length ? "" :
    unclear ? "Nothing so far. Some plants are still being checked." :
    checked ? "Nothing so far. Every plant checked is upright." : "Tilted plants, dry plants and empty spots will be listed here.";

  const spot = drive.spots.find(s => s.id === selected);
  $("detail").hidden = !spot;
  if (spot) {
    const confidence = spot.confidence === null ? "" : `Detection confidence ${Math.round(spot.confidence * 100)}%.`;
    $("detail-text").textContent = [`${spotName(spot)}: ${named(spot)}.`, place(spot) && place(spot) + ".", confidence].filter(Boolean).join(" ");
  }

  const live = camera.status === "live";
  if (live && $("video").hidden) playVideo();
  if (!live && !$("video").hidden) $("video").removeAttribute("src");
  $("video").hidden = !live;
  $("camera-text").textContent = live ? (driving || !drive.can_control ? "" : "Not counting yet. Press Start drive to put plants on the map.") : camera.status === "off" ? `No camera is connected.${drive.can_control ? " You can still run the demo." : ""}` : camera.message;
}

// Phones that only watch get a lighter picture, so a hotspot can carry many.
function playVideo() {
  $("video").src = `/video?${drive.can_control ? "" : "watch&"}t=${Date.now()}`;
}
const replayVideo = () => { if (drive && !$("video").hidden) playVideo(); };
$("video").onerror = () => setTimeout(replayVideo, 2000);
// A phone drops the picture while its screen is off.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) $("video").removeAttribute("src");
  else replayVideo();
});

async function openWatch() {
  let address = null;
  try { address = (await (await fetch("/api/watch")).json()).address; } catch { /* shown below */ }
  $("watch-how").textContent = address
    ? "Join the same Wi-Fi or hotspot as this computer, then scan the code or type the address."
    : "This computer is not on a network. Connect it to Wi-Fi or a hotspot, then open this again.";
  $("watch-address").textContent = address || "";
  $("watch-code").hidden = !address;
  if (address) $("watch-code").src = "/watch.svg?" + Date.now();
  $("watch").showModal();
}

function draw() {
  document.body.classList.toggle("watching", !drive.can_control);
  $("watchers").textContent = drive.watchers ? `${plural(drive.watchers, "phone")} watching now` : "";
  // Redrawing replaces the buttons, so put keyboard focus back where it was.
  const focused = document.activeElement.closest?.("[data-spot]");
  const area = focused?.closest("#rows, #attention-list")?.id;
  drawRows();
  drawText();
  if (area) document.querySelector(`#${area} [data-spot="${focused.dataset.spot}"]`)?.focus({ preventScroll: true });
}

async function refresh() {
  try {
    const response = await fetch("/api/drive", { headers, cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error();
    const body = await response.text();
    if (!$("offline-note").hidden) { $("offline-note").hidden = true; replayVideo(); }
    if (body !== lastBody) {
      lastBody = body;
      const next = JSON.parse(body);
      if (drive && next.started_at !== drive.started_at) { seen.clear(); selected = null; }
      drive = next;
      draw();
    }
  } catch {
    $("offline-note").hidden = false;
  }
}

async function send(path, method = "POST", data = {}) {
  $("error").hidden = true;
  try {
    const response = await fetch(path, { method, headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(data) });
    if (!response.ok) throw new Error((await response.json()).error);
  } catch (error) {
    $("error").textContent = error.message || "That did not work. Try again.";
    $("error").hidden = false;
  }
  await refresh();
}

$("start").onclick = () => send("/api/drive/start", "POST", {
  layout: $("setup").elements.layout.value,
  spacing_m: $("spacing-field").hidden ? null : $("setup").elements.spacing.value,
});
$("demo").onclick = () => send("/api/drive/start", "POST", { demo: true });
$("finish").onclick = () => send("/api/drive/finish");
$("remove").onclick = () => send(`/api/spots/${selected}`, "DELETE");
$("share").onclick = openWatch;
$("watch-close").onclick = () => $("watch").close();
$("watch-code").onerror = () => { $("watch-code").hidden = true; };
$("setup").onsubmit = event => event.preventDefault();
document.addEventListener("click", event => {
  const button = event.target.closest("[data-spot]");
  if (!button) return;
  const id = Number(button.dataset.spot);
  selected = selected === id ? null : id;
  draw();
});

(async function poll() {
  await refresh();
  setTimeout(poll, drive?.can_control ? 100 : 500);
})();

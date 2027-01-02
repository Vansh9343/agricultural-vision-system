// Windows tries another address first for "localhost", which delays every update.
if (location.hostname === "localhost") location.hostname = "127.0.0.1";

// The public site gets everything over one connection, from the laptop.
const PUBLIC = "public" in document.documentElement.dataset;

const $ = id => document.getElementById(id);
const ROW_NAMES = { one: "", left: "Left row", right: "Right row" };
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

const STATUS = [["upright", "Upright"], ["tilted", "Tilted"], ["dry", "Dry"], ["empty", "No plant"], ["unclear", "Unclear"]];
let shownList = "";

// Everything put into HTML here is a number or one of our own fixed words.
function drawTally() {
  $("tally").innerHTML = STATUS.map(([kind, word]) => {
    const count = drive.spots.filter(s => mark(s) === kind).length;
    return count ? `<li class="tag ${kind}"><b>${count}</b>${word}</li>` : "";
  }).join("");
}

function drawList(list) {
  const html = list.map(s => `<li><button data-spot="${s.id}"${s.id === selected ? ' aria-current="true"' : ""}>
    <b class="tag ${mark(s)}">${s.number}</b><span><strong>${named(s)}</strong> ${[ROW_NAMES[s.row], place(s)].filter(Boolean).join(", ")}</span></button></li>`).join("");
  if (html === shownList) return;
  shownList = html;
  // Redrawing replaces the buttons, so put keyboard focus back where it was.
  const focused = document.activeElement.closest?.("#attention-list [data-spot]")?.dataset.spot;
  $("attention-list").innerHTML = html;
  if (focused) $("attention-list").querySelector(`[data-spot="${focused}"]`)?.focus({ preventScroll: true });
}

function drawText() {
  const { state, checked, needs_attention: bad, unclear, camera } = drive;
  const driving = state === "driving";
  $("headline").textContent =
    state === "idle" ? "Ready" : !checked ? (driving ? "Looking" : "None found") :
    bad ? `${bad} ${bad === 1 ? "needs" : "need"} help` : `${checked} checked`;
  $("subline").textContent =
    state === "idle" ? (drive.can_control ? "Start a drive, then go past the plants." : "The map fills in when the buggy starts driving.") :
    !checked && !driving ? "Check that the camera can see whole plants, then drive the row again." :
    !checked ? "Drive past the first sapling." :
    unclear && !driving ? `${plural(unclear, "spot")} could not be read clearly. Look at ${unclear === 1 ? "it" : "them"} by hand.` :
    [bad ? `${plural(checked, "spot")} checked` : "", driving && drive.distance_m !== null ? `${drive.distance_m.toFixed(1)} m along the row` : ""].filter(Boolean).join(", ");

  $("demo-note").hidden = drive.source !== "demo";
  $("setup").hidden = driving;
  // A button that is showing its tick stays until that is over.
  const busy = id => $(id).classList.contains("done");
  for (const id of ["start", "demo"]) $(id).hidden = driving && !busy(id);
  if (!busy("start")) $("start").textContent = state === "finished" ? "Start new drive" : "Start drive";
  $("start").disabled = !["live", "ready"].includes(camera.status);
  $("finish").hidden = !busy("finish") && (!driving || busy("start") || busy("demo"));
  $("download").hidden = driving || !checked;
  $("spacing-field").hidden = drive.distance_m === null || drive.source === "demo";

  const list = drive.spots.filter(s => ["tilted", "empty"].includes(s.status) || s.health === "dry" || (s.status === "unclear" && s.settled));
  drawTally();
  drawList(list);
  $("attention").hidden = !checked;
  $("attention-empty").textContent = list.length ? "" :
    unclear ? "Some plants are still being checked." :
    checked ? "Every plant checked is upright." : "";

  const spot = drive.spots.find(s => s.id === selected);
  $("detail").hidden = !spot && !busy("remove");
  if (spot) {
    const confidence = spot.confidence === null ? "" : `Detection confidence ${Math.round(spot.confidence * 100)}%.`;
    $("detail-text").textContent = [`${spotName(spot)}: ${named(spot)}.`, place(spot) && place(spot) + ".", confidence].filter(Boolean).join(" ");
  }

  const live = camera.status === "live";
  if (live && $("video").hidden) playVideo();
  if (!PUBLIC && !live && !$("video").hidden) $("video").removeAttribute("src");
  $("video").hidden = !live;
  $("camera-text").textContent = live ? (driving || !drive.can_control ? "" : "Not counting yet. Start a drive.") : camera.status === "off" ? `No camera is connected.${drive.can_control ? " You can still run the demo." : ""}` : camera.message;
}

// Phones that only watch get a lighter picture, so a hotspot can carry many.
function playVideo() {
  if (PUBLIC) return; // Its pictures arrive one by one instead.
  $("video").src = `/video?${drive.can_control ? "" : "watch&"}t=${Date.now()}`;
}
const replayVideo = () => { if (drive && !$("video").hidden) playVideo(); };
$("video").onerror = () => setTimeout(replayVideo, 2000);
// A phone drops the picture while its screen is off.
document.addEventListener("visibilitychange", () => {
  if (PUBLIC) return;
  if (document.hidden) $("video").removeAttribute("src");
  else replayVideo();
});

async function openWatch() {
  let address = null;
  let anywhere = false;
  try { ({ address, public: anywhere } = await (await fetch("/api/watch")).json()); } catch { /* shown below */ }
  $("watch-how").textContent = anywhere ? "Scan the code or type the address. It works on any internet connection." : address
    ? "Join the same Wi-Fi or hotspot as this computer, then scan the code or type the address."
    : "This computer is not on a network. Connect it to Wi-Fi or a hotspot, then open this again.";
  $("watch-address").textContent = address || "";
  $("watch-code").hidden = !address;
  if (address) $("watch-code").src = "/watch.svg?" + Date.now();
  $("watch").showModal();
}

function draw() {
  document.body.classList.toggle("watching", !drive.can_control);
  document.body.classList.toggle("finished", drive.state === "finished");
  $("watchers").textContent = drive.watchers ? `${plural(drive.watchers, "phone")} watching now` : "";
  drawField(drive, selected);
  drawText();
}

// Show a new state of the drive, given as JSON text.
function show(body) {
  if (body === lastBody) return;
  lastBody = body;
  const next = JSON.parse(body);
  if (drive && next.started_at !== drive.started_at) selected = null;
  drive = next;
  draw();
}

async function refresh() {
  try {
    const response = await fetch("/api/drive", { headers, cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (!response.ok) throw new Error();
    const body = await response.text();
    if (!$("offline-note").hidden) { $("offline-note").hidden = true; replayVideo(); }
    show(body);
  } catch {
    $("offline-note").hidden = false;
  }
}

// The button that asked shows that it worked.
async function send(button, text, path, method = "POST", data = {}) {
  $("error").hidden = true;
  let ok = true;
  try {
    const response = await fetch(path, { method, headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(data) });
    if (!response.ok) throw new Error((await response.json()).error);
  } catch (error) {
    ok = false;
    $("error").textContent = error.message || "That did not work. Try again.";
    $("error").hidden = false;
  }
  if (ok && button) done(button, text).then(draw);
  await refresh();
}

$("start").onclick = () => send($("start"), "Started", "/api/drive/start", "POST", {
  layout: $("setup").elements.layout.value,
  spacing_m: $("spacing-field").hidden ? null : $("setup").elements.spacing.value,
});
$("demo").onclick = () => send($("demo"), "Demo started", "/api/drive/start", "POST", { demo: true });
$("finish").onclick = () => send($("finish"), "Finished", "/api/drive/finish");
$("remove").onclick = () => send($("remove"), "Removed", `/api/spots/${selected}`, "DELETE");
$("share").onclick = async () => { await openWatch(); done($("share"), "Ready to scan"); };
$("watch-close").onclick = async () => { await done($("watch-close"), "All set", 400); $("watch").close(); };
$("download").onclick = () => { done($("download"), "Saved"); };
$("watch-code").onerror = () => { $("watch-code").hidden = true; };
$("setup").onsubmit = event => event.preventDefault();
document.addEventListener("click", event => {
  const button = event.target.closest("[data-spot]");
  if (!button) return;
  const id = Number(button.dataset.spot);
  selected = selected === id ? null : id;
  draw();
  if (selected !== null) showSpot(selected);
});

function watchPublic() {
  let socket, heardAt = 0, pictures = 0, next = null, loading = false;
  // Finish one picture before starting the newest, so a slow phone still sees them.
  const showPicture = () => {
    const picture = next, address = URL.createObjectURL(picture);
    next = null;
    loading = true;
    const done = () => {
      URL.revokeObjectURL(address);
      loading = false;
      if (pictures >= 8 && socket.readyState === WebSocket.OPEN) {
        socket.send("shown");
        pictures = 0;
      }
      if (next) showPicture();
    };
    $("video").onload = $("video").onerror = done;
    $("video").src = address;
  };
  const connect = () => {
    pictures = 0;
    socket = new WebSocket(`${location.protocol === "http:" ? "ws" : "wss"}://${location.host}/live`);
    socket.onmessage = ({ data }) => {
      if (typeof data === "string") {
        heardAt = Date.now();
        show(data);
        return;
      }
      next = data;
      pictures += 1;
      if (!loading) showPicture();
    };
    socket.onclose = () => { if (!document.hidden) setTimeout(connect, 2000); };
  };
  connect();
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) socket.close();
    else if (socket.readyState >= WebSocket.CLOSING) connect();
  });
  // The laptop sends something at least every 3 seconds while it is running.
  const openedAt = Date.now();
  setInterval(() => {
    const away = Date.now() - Math.max(heardAt, openedAt) > 8000;
    $("offline-note").hidden = !away;
    $("offline-note").textContent = drive ? "The buggy is not connected right now. These are its last results." : "The buggy has not connected yet. This page starts by itself when it does.";
    if (away && !drive) $("headline").textContent = "No buggy yet";
    if (away && drive && drive.camera.status === "live") show(JSON.stringify({ ...drive, camera: { status: "waiting", message: "The camera is not connected right now." } }));
  }, 1000);
}

if (PUBLIC) {
  watchPublic();
} else {
  (async function poll() {
    await refresh();
    setTimeout(poll, drive?.can_control ? 100 : 500);
  })();
}

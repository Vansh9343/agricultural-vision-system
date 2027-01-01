// The field: one long row seen from the side, with a drawing of each plant at
// its measured lean, a tag in the soil with its result, and the buggy.
// Plants are updated in place, so frequent updates stay cheap and smooth.

const SVG = (box, body) => `<svg viewBox="${box}" aria-hidden="true">${body}</svg>`;

// One leaf from (x, y) towards an angle, with a darker lower half.
const leaf = (x, y, angle, long, wide) => `<g transform="translate(${x} ${y}) rotate(${angle})">
  <path class="leaf-a" d="M0 0C${long * .25} ${-wide} ${long * .7} ${-wide} ${long} 0C${long * .7} ${wide} ${long * .25} ${wide} 0 0z"/>
  <path class="leaf-b" d="M0 0L${long} 0C${long * .7} ${wide} ${long * .25} ${wide} 0 0z"/></g>`;

// A tomato leaf is several small leaves along one stalk.
function tomatoLeaf(x, y, angle, long) {
  const parts = [[.45, -52], [.45, 52], [.75, -42], [.75, 42]].map(([at, turn]) => leaf(long * at, 0, turn, long * .42, 6));
  return `<g transform="translate(${x} ${y}) rotate(${angle})"><path class="stalk" d="M0 0H${long * .8}"/>${parts.join("")}${leaf(long * .72, 0, 0, long * .5, 8)}</g>`;
}

const tomato = (x, y, r, color) => `<circle cx="${x}" cy="${y}" r="${r}" fill="${color}"/>
  <circle cx="${x - r * .35}" cy="${y - r * .3}" r="${r * .25}" fill="var(--sky)" opacity=".55"/>
  <path d="M${x} ${y - r + 2}l-5-3 5 1 0-5 1 5 5-1z" fill="var(--leaf-b)"/>`;
const chilli = (x, y, color, flip = 1) => `<path d="M${x} ${y}c${5 * flip} 4 ${5 * flip} 15 ${-2 * flip} 24c${-4 * flip}-7 ${-5 * flip}-18 ${2 * flip}-24z" fill="${color}"/>
  <path d="M${x} ${y + 1}v-6" stroke="var(--leaf-b)" stroke-width="2"/>`;
const brinjal = (x, y) => `<path d="M${x} ${y}c9 2 13 14 11 23c-2 9-20 9-22 0c-2-9 2-21 11-23z" fill="var(--fruit)"/>
  <path d="M${x - 5} ${y + 9}c-2 4-2 8-1 11" stroke="var(--leaf-b)" stroke-width="2.5" fill="none" stroke-linecap="round"/>
  <path d="M${x} ${y - 7}v6m-7 6c1-6 13-6 14 0l-4-2-3 3-3-3z" stroke="var(--leaf-b)" stroke-width="2" fill="var(--leaf-b)"/>`;

const STEM = '<path class="stem" d="M70 180C68 140 73 100 70 52"/>';
const PLANTS = {
  tomato: STEM + tomatoLeaf(70, 132, 200, 50) + tomatoLeaf(70, 118, -22, 54) + tomatoLeaf(71, 90, 212, 48) + tomatoLeaf(71, 78, -40, 46) + tomatoLeaf(70, 56, -98, 42)
    + `<g class="fruit">${tomato(52, 118, 9, "var(--fruit)")}${tomato(90, 108, 9.5, "var(--fruit)")}${tomato(56, 90, 7, "var(--fruit)")}</g>`,
  brinjal: STEM + leaf(70, 140, 196, 56, 17) + leaf(70, 126, -14, 58, 18) + leaf(71, 98, 214, 54, 17) + leaf(71, 86, -36, 52, 17) + leaf(70, 58, -112, 42, 14) + leaf(70, 56, -64, 42, 14)
    + `<g class="fruit">${brinjal(50, 128)}${brinjal(94, 112)}</g>`,
  chilli: STEM + [[142, 205, 40], [134, -20, 42], [116, 212, 42], [108, -34, 42], [92, 218, 38], [84, -42, 38], [66, 230, 34], [62, -58, 34], [54, -92, 34]].map(([y, a, l]) => leaf(70, y, a, l, 7)).join("")
    + `<g class="fruit">${chilli(52, 126, "var(--fruit)")}${chilli(88, 118, "var(--fruit)", -1)}${chilli(56, 98, "var(--fruit)")}${chilli(90, 92, "var(--fruit)", -1)}</g>`,
  unknown: STEM + leaf(70, 128, 208, 46, 13) + leaf(70, 112, -28, 48, 13) + leaf(71, 84, 222, 42, 12) + leaf(71, 76, -46, 42, 12) + leaf(70, 54, -92, 40, 11),
  dry: '<path class="stem" d="M70 180C68 146 74 112 66 74C64 62 58 58 50 60"/>' + leaf(69, 134, 132, 44, 8) + leaf(70, 120, 48, 46, 8) + leaf(70, 100, 122, 42, 8) + leaf(69, 88, 58, 42, 8) + leaf(52, 60, 116, 38, 7),
};
const PIT = '<ellipse class="pit" cx="70" cy="180" rx="44" ry="11"/>';

const WHEEL = '<g class="wheel"><circle r="33" fill="var(--violet)"/><circle r="33" fill="none" stroke="var(--violet)" stroke-width="7" stroke-dasharray="9 5.8"/><circle r="17" fill="var(--sky)"/><path d="M0-16V16M-16 0H16M-11-11L11 11M-11 11L11-11" stroke="var(--violet)" stroke-width="4"/><circle r="5" fill="var(--violet)"/></g>';
const BUGGY = SVG("0 0 270 180", `
  <path class="view" d="M66 32L-64 180H40z"/>
  <g fill="none" stroke="var(--violet)" stroke-width="6" stroke-linejoin="round" stroke-linecap="round"><path d="M96 118L116 48M146 118L158 42M58 122L88 86"/></g>
  <path d="M100 118c0-22 4-34 16-34s14 14 16 22l22 4v10z" fill="var(--violet)"/>
  <circle cx="130" cy="66" r="15" fill="var(--sky)"/><path d="M131 62h15a15 15 0 0 1-2 11h-13z" fill="var(--violet)"/>
  <path d="M120 84c12-4 22 2 26 14l18 2" stroke="var(--violet)" stroke-width="10" fill="none" stroke-linecap="round"/>
  <path d="M178 88L236 106 232 124H168z" fill="var(--orange)"/><path d="M192 98l26 8-2 10h-24z" fill="var(--sky)"/>
  <g fill="none" stroke="var(--orange)" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"><path d="M46 122H232L180 86L156 36L92 40L78 122M92 40L58 118M180 86L168 122"/></g>
  <path d="M74 40V24" stroke="var(--violet)" stroke-width="5"/><rect x="58" y="14" width="30" height="19" rx="4" fill="var(--violet)"/><circle cx="61" cy="24" r="6" fill="var(--orange)"/>
  <g transform="translate(58 144)">${WHEEL}</g><g transform="translate(214 144)">${WHEEL}</g>`);

const HILLS = [
  `<path d="M0 150C120 70 230 60 350 110S560 170 690 96S960 40 1080 104S1330 160 1500 84S1840 60 2000 130V300H0z"/>`,
  `<path d="M0 190C160 130 300 140 460 176S760 200 920 150S1260 130 1420 178S1800 190 2000 150V300H0z"/>`,
];
const layer = (n, body) => `<svg class="hill hill-${n}" viewBox="0 0 2000 300" preserveAspectRatio="none" aria-hidden="true">${body}</svg>`;

const fields = new Map(); // row name -> the parts of its scene

function makeField(row) {
  const section = document.createElement("section");
  section.className = "field";
  section.setAttribute("aria-label", ROW_NAMES[row] || "Row");
  section.innerHTML = `<div class="sky">${HILLS.map((h, i) => layer(i, h)).join("")}</div>
    ${ROW_NAMES[row] ? `<h2>${ROW_NAMES[row]}</h2>` : ""}
    <div class="scroller"><div class="track"><div class="soil"></div><ul class="spots"></ul><div class="buggy">${BUGGY}</div></div></div>`;
  const find = name => section.querySelector(name);
  const field = {
    section, scroller: find(".scroller"), track: find(".track"), list: find(".spots"), buggy: find(".buggy"),
    hills: [...section.querySelectorAll(".hill")], plants: new Map(), count: -1, state: "", follow: true, row,
  };
  field.scroller.addEventListener("scroll", () => {
    field.hills.forEach((hill, i) => { hill.style.transform = `translateX(${-field.scroller.scrollLeft * (.06 + i * .1)}px)`; });
  }, { passive: true });
  // Looking back along the row stops it from jumping to the newest plant.
  const looked = () => {
    const { scrollLeft, scrollWidth, clientWidth } = field.scroller;
    field.follow = scrollWidth - clientWidth - scrollLeft < 80;
  };
  for (const kind of ["wheel", "touchend", "pointerup"]) field.scroller.addEventListener(kind, () => setTimeout(looked, 300), { passive: true });
  return field;
}

function placePlants(field) {
  const wide = field.scroller.clientWidth;
  const phone = wide < 720;
  const count = field.plants.size;
  const buggy = field.buggy.offsetWidth;
  const gap = Math.round(Math.min(phone ? 120 : 176, Math.max(phone ? 120 : 128, (wide - buggy - 60) / Math.max(count, 1))));
  const start = phone ? 8 : 24;
  field.track.style.width = `${Math.max(wide, start + count * gap + buggy + 40)}px`;
  field.track.style.setProperty("--gap", `${gap}px`);
  let i = 0;
  for (const { item } of field.plants.values()) item.style.transform = `translateX(${start + gap * i++}px)`;
  const away = field.state === "finished";
  field.buggy.style.transform = `translateX(${away ? field.track.offsetWidth + 40 : start + count * gap + 24}px)`;
}

function drawPlant(field, spot, selected) {
  let plant = field.plants.get(spot.id);
  if (!plant) {
    const item = document.createElement("li");
    item.innerHTML = `<button data-spot="${spot.id}"><div class="plant"></div><div class="tag"><b></b><span></span></div></button>`;
    plant = { item, button: item.firstChild, drawing: item.querySelector(".plant"), number: item.querySelector("b"), words: item.querySelector("span"), look: "", text: "" };
    item.className = "spot new";
    item.addEventListener("animationend", () => item.classList.remove("new"));
  }
  const kind = mark(spot);
  const look = spot.status === "empty" ? "empty" : spot.health === "dry" ? "dry" : spot.crop || "unknown";
  if (look !== plant.look) {
    plant.look = look;
    plant.drawing.innerHTML = SVG("0 0 140 180", look === "empty" ? PIT : `<ellipse class="shade" cx="70" cy="180" rx="34" ry="5"/><g class="lean">${PLANTS[look] || PLANTS.unknown}</g>`);
    plant.lean = plant.drawing.querySelector(".lean");
  }
  // Clamped so a plant lying flat still shows above the soil.
  if (plant.lean) plant.lean.style.transform = `rotate(${spot.angle === null ? 0 : Math.max(-78, Math.min(78, spot.angle - 90))}deg)`;
  if (plant.kind !== kind) {
    plant.item.classList.remove(plant.kind);
    plant.item.classList.add(plant.kind = kind);
  }
  const text = `${spot.number}|${crop(spot)}|${result(spot)}`;
  if (text !== plant.text) {
    plant.text = text;
    plant.number.textContent = spot.number;
    plant.words.textContent = [crop(spot), result(spot)].filter(Boolean).join("\n");
    plant.button.setAttribute("aria-label", `${spotName(spot)}, ${named(spot)}`);
  }
  plant.button.setAttribute("aria-current", spot.id === selected);
  return plant;
}

function drawField(drive, selected) {
  const rows = drive.layout === "two" && drive.state !== "idle" ? ["left", "right"] : ["one"];
  if ([...fields.keys()].join() !== rows.join()) {
    fields.clear();
    for (const row of rows) fields.set(row, makeField(row));
    document.getElementById("rows").replaceChildren(...[...fields.values()].map(f => f.section));
  }
  document.body.classList.toggle("two-rows", rows.length === 2);
  for (const field of fields.values()) {
    const plants = new Map(drive.spots.filter(s => s.row === field.row).map(s => [s.id, drawPlant(field, s, selected)]));
    const order = [...plants.keys()].join();
    for (const [id, old] of field.plants) if (!plants.has(id)) old.item.remove();
    field.plants = plants;
    const changed = order !== field.order || drive.state !== field.state;
    if (order !== field.order) {
      // Keep reading order the same as the order in the row, moving only what changed.
      let at = field.list.firstChild;
      for (const { item } of plants.values()) {
        if (item === at) at = at.nextSibling;
        else field.list.insertBefore(item, at);
      }
      field.order = order;
    }
    if (!changed) continue;
    const finished = drive.state === "finished" && field.state === "driving";
    if (drive.state === "driving" && field.state !== "driving") field.follow = true;
    field.state = drive.state;
    field.section.classList.toggle("driving", drive.state === "driving");
    placePlants(field);
    const behavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (finished) setTimeout(() => field.scroller.scrollTo({ left: 0, behavior }), 1400);
    else if (field.follow && drive.state === "driving") field.scroller.scrollTo({ left: field.scroller.scrollWidth, behavior });
  }
}

function showSpot(id) {
  for (const field of fields.values()) {
    const plant = field.plants.get(id);
    if (!plant) continue;
    field.follow = false;
    const left = new DOMMatrix(plant.item.style.transform).m41;
    field.scroller.scrollTo({ left: left - field.scroller.clientWidth / 2 + plant.item.offsetWidth / 2, behavior: "smooth" });
  }
}

addEventListener("resize", () => fields.forEach(placePlants));

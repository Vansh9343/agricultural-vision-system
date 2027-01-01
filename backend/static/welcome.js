// The front page: a row of saplings at dusk, a glass card that follows the
// cursor and reads the plant behind it, and a scroll that turns night to day.
import * as T from "./vendor/three.js";

const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const SKY = new T.Color(css("--sky")), VIOLET = new T.Color(css("--violet")), ORANGE = new T.Color(css("--orange"));
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const mix = (a, b, t) => a.clone().lerp(b, t);
const GAP = 2.5, TRAVEL = GAP * 6;
const CROPS = ["Tomato", "Chilli", "Brinjal"];
// How far each plant in the front row leans, in degrees. null is an empty spot.
const LEANS = [4, -3, 2, 6, 38, -5, 3, null, 2, -42, 5, 1, -4];

// Scrolling drives these three numbers, and everything is drawn from them.
const now = { day: 0, travel: 0, sun: 0 };
let wake = () => {};

gsap.registerPlugin(ScrollTrigger);
gsap.timeline({
  scrollTrigger: { trigger: "main", start: "top top", end: "bottom bottom", scrub: calm ? true : .6 },
  defaults: { ease: "none" },
  onUpdate() {
    document.body.classList.toggle("night", now.day < .5);
    wake();
  },
}).to(now, { travel: 1, duration: 1 }, 0)
  .to(now, { sun: 1, duration: .8 }, .2)
  .to(now, { day: 1, duration: .5, ease: "power1.inOut" }, .25);

for (const link of document.querySelectorAll("a.button")) {
  link.addEventListener("click", async event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    await done(link, "Opening the map", 450);
    location.href = link.href;
  });
}

try {
  await document.fonts.load('30px "League Gothic"');
  start();
} catch (error) {
  console.warn("No 3D here:", error);
  document.body.classList.add("flat");
  document.getElementById("field").remove();
}

function start() {
  const canvas = document.getElementById("field");
  const renderer = new T.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.transmissionResolutionScale = .6;
  const scene = new T.Scene();
  const camera = new T.PerspectiveCamera(32, 1, .1, 200);

  // Sky
  const sky = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({
    depthTest: false, depthWrite: false,
    uniforms: { sky: { value: SKY }, violet: { value: VIOLET }, orange: { value: ORANGE }, day: { value: 0 }, sun: { value: 0 }, horizon: { value: .3 } },
    vertexShader: "varying vec2 at; void main() { at = uv; gl_Position = vec4(position.xy, 1., 1.); }",
    fragmentShader: `uniform vec3 sky, violet, orange; uniform float day, horizon; varying vec2 at;
      void main() {
        float up = clamp((at.y - horizon) / (1. - horizon), 0., 1.);
        vec3 night = mix(violet, sky, .5 * pow(1. - up, 4.));
        vec3 dawn = mix(sky, orange, .28 * pow(1. - up, 4.));
        gl_FragColor = vec4(mix(night, dawn, day), 1.);
        #include <colorspace_fragment>
      }`,
  }));
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  scene.add(sky);

  // Stars fade as the day comes.
  let seed = 7;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;
  const stars = new T.Points(new T.BufferGeometry(), new T.PointsMaterial({ color: SKY, size: 2.5, sizeAttenuation: false, transparent: true, depthWrite: false }));
  stars.geometry.setAttribute("position", new T.Float32BufferAttribute(Array.from({ length: 260 }, () => [(random() - .5) * 110, 3 + random() * 30, -50]).flat(), 3));
  const disc = (color, size) => new T.Mesh(new T.CircleGeometry(size, 64), new T.MeshBasicMaterial({ color, transparent: true }));
  const sun = disc(ORANGE, 4.2), moon = disc(SKY, 2);
  sun.position.z = -46;
  moon.position.z = -47;
  scene.add(stars, sun, moon);

  // Ground and hills
  const flat = () => new T.MeshBasicMaterial({ color: VIOLET });
  const ground = new T.Mesh(new T.PlaneGeometry(300, 60), flat());
  ground.rotation.x = -Math.PI / 2;
  ground.position.z = -18;
  scene.add(ground);
  const hills = [[-44, 3.4, .7], [-38, 2, .4]].map(([z, high, pale]) => {
    const shape = new T.Shape().moveTo(-90, -2);
    for (let x = -90; x <= 90; x += 2) shape.lineTo(x, high * (.62 + .38 * Math.sin(x * .09 + z)) + .4 * Math.sin(x * .21));
    shape.lineTo(90, -2);
    const hill = new T.Mesh(new T.ShapeGeometry(shape), flat());
    hill.position.z = z;
    hill.userData.pale = pale;
    scene.add(hill);
    return hill;
  });

  // Saplings. Every stem and leaf is one of four instanced meshes.
  const leafShape = new T.Shape().moveTo(0, 0).bezierCurveTo(.18, .2, .55, .19, .8, 0).bezierCurveTo(.55, -.19, .18, -.2, 0, 0);
  const leaf = new T.ShapeGeometry(leafShape, 10);
  const spots = leaf.attributes.position;
  for (let i = 0; i < spots.count; i++) spots.setZ(i, -.5 * spots.getX(i) ** 2 + Math.abs(spots.getY(i)) * .5);
  leaf.computeVertexNormals();
  const stem = new T.CylinderGeometry(.028, .05, 1.7, 8).translate(0, .85, 0);
  const parts = { fine: { stems: [], leaves: [] }, help: { stems: [], leaves: [] }, far: { stems: [], leaves: [] } };
  const tool = new T.Object3D();
  function grow(x, z, lean, into, kind, size = 1) {
    const root = new T.Matrix4().makeRotationZ(-lean * Math.PI / 180).setPosition(x, 0, z).scale(new T.Vector3(size, size, size));
    const add = (list, set) => { tool.position.set(0, 0, 0); tool.rotation.set(0, 0, 0); tool.scale.setScalar(1); set(); tool.updateMatrix(); list.push(root.clone().multiply(tool.matrix)); };
    add(into.stems, () => {});
    const count = [13, 17, 10][kind], long = [.95, .68, 1.2][kind], wide = [.95, .6, 1.5][kind];
    for (let i = 0; i < count; i++) {
      const up = i / (count - 1);
      add(into.leaves, () => {
        tool.position.y = .5 + up * 1.2;
        tool.rotation.set(0, i * 2.4, .1 + up * .95, "YXZ");
        tool.scale.set(long * (1.05 - up * .4), wide * (1.05 - up * .3), 1);
      });
    }
  }
  LEANS.forEach((lean, i) => { if (lean !== null) grow(i * GAP, 0, lean, Math.abs(lean) > 30 ? parts.help : parts.fine, i % 3, 1.45); });
  for (const z of [-5, -10.5, -17]) for (let i = -6; i < 22; i++) grow(i * GAP + z * .13, z, (random() - .5) * 12, parts.far, i % 2 ? 0 : 2);
  const paint = {};
  for (const [name, { stems, leaves }] of Object.entries(parts)) {
    paint[name] = new T.MeshLambertMaterial({ color: name === "help" ? ORANGE : VIOLET, side: T.DoubleSide });
    for (const [shape, list] of [[stem, stems], [leaf, leaves]]) {
      const mesh = new T.InstancedMesh(shape, paint[name], list.length);
      list.forEach((matrix, i) => mesh.setMatrixAt(i, matrix));
      mesh.frustumCulled = false;
      scene.add(mesh);
    }
  }
  const pit = new T.Mesh(new T.CircleGeometry(.5, 40), new T.MeshBasicMaterial({ color: ORANGE }));
  pit.rotation.x = -Math.PI / 2;
  pit.position.set(LEANS.indexOf(null) * GAP, .01, 0);
  scene.add(pit);
  const light = new T.DirectionalLight(0xffffff, 2.4);
  light.position.set(3, 6, 5);
  scene.add(light, new T.AmbientLight(0xffffff, 1.5));

  // What the glass reflects: a dusk sky with one warm window.
  const room = new T.Scene();
  room.add(new T.Mesh(new T.SphereGeometry(10, 16, 12), new T.MeshBasicMaterial({ color: mix(VIOLET, SKY, .55), side: T.BackSide })));
  for (const [x, y, size, color] of [[-5, 5, 3, SKY], [6, 1, 1.6, ORANGE]]) {
    const pane = new T.Mesh(new T.PlaneGeometry(size, size * 2), new T.MeshBasicMaterial({ color: color.clone().multiplyScalar(5), side: T.DoubleSide }));
    pane.position.set(x, y, 5);
    pane.lookAt(0, 0, 0);
    room.add(pane);
  }
  const pmrem = new T.PMREMGenerator(renderer);

  // The card is made in screen pixels, so its words keep the page's text sizes.
  const W = 264, H = 360, TAG = 104;
  const card = new T.Group();
  const glass = new T.Mesh(new T.RoundedBoxGeometry(W, H, 22, 6, 11), new T.MeshPhysicalMaterial({
    color: 0xffffff, roughness: .04, metalness: 0, transmission: 1, ior: 1.35, thickness: 120, dispersion: 3,
    envMap: pmrem.fromScene(room, .03).texture, envMapIntensity: 1.1, specularIntensity: 1, clearcoat: 1, clearcoatRoughness: .05,
  }));
  const sheet = document.createElement("canvas");
  sheet.width = W * 2;
  sheet.height = H * 2;
  const pen = sheet.getContext("2d");
  const print = new T.CanvasTexture(sheet);
  print.colorSpace = T.SRGBColorSpace;
  print.anisotropy = 8;
  const words = new T.Mesh(new T.PlaneGeometry(W, H), new T.MeshBasicMaterial({ map: print, transparent: true, depthWrite: false, toneMapped: false }));
  words.position.z = 12;
  card.add(glass, words);
  scene.add(card);

  words.renderOrder = 2;

  let shown = -1;
  function read(i) {
    if (i === shown) return;
    shown = i;
    const lean = LEANS[i], help = lean === null || Math.abs(lean) > 30;
    pen.setTransform(2, 0, 0, 2, 0, 0);
    pen.clearRect(0, 0, W, H);
    pen.strokeStyle = help ? css("--orange") : css("--sky");
    pen.lineWidth = 4;
    pen.lineCap = "round";
    const l = 24, r = W - 24, t = TAG + 32, b = H - 24, c = 24;
    for (const [x, y, dx, dy] of [[l, t, 1, 1], [r, t, -1, 1], [l, b, 1, -1], [r, b, -1, -1]]) {
      pen.beginPath(); pen.moveTo(x + dx * c, y); pen.lineTo(x, y); pen.lineTo(x, y + dy * c); pen.stroke();
    }
    pen.fillStyle = help ? css("--orange") : css("--violet");
    pen.beginPath(); pen.roundRect(16, 16, W - 32, TAG - 8, 8); pen.fill();
    pen.fillStyle = help ? css("--violet") : css("--sky");
    pen.textBaseline = "middle";
    pen.font = '30px "League Gothic"';
    pen.fillText(lean === null ? "No plant" : help ? `Tilted ${Math.abs(lean)}°` : `Upright, ${Math.abs(lean)}° lean`, 32, 48);
    pen.font = '26px "League Gothic"';
    pen.fillText(lean === null ? `Spot ${i + 1}` : `${CROPS[i % 3]}, spot ${i + 1}`, 32, 88);
    print.needsUpdate = true;
  }

  // Where the card wants to be, in pixels from the middle of the screen.
  let wide = 1, high = 1, unit = 1, scale = 1, phone = false;
  const CARD_Z = 2.4, FAR = 15, EYE = 2.3;
  const cursor = { x: 0, y: 0, seen: false }, at = { x: 0, y: 0, vx: 0, vy: 0 }, turn = { x: 0, y: 0 };
  const home = () => phone ? { x: 0, y: -high / 2 + H * scale / 2 + 16 } : { x: wide * .2, y: -high * .2 };

  function resize() {
    wide = canvas.clientWidth;
    high = canvas.clientHeight;
    phone = wide < 700;
    renderer.setSize(wide, high, false);
    camera.aspect = wide / high;
    // Put the horizon in the lower part of the screen, under the words.
    camera.setViewOffset(wide, high, 0, -high * (phone ? .17 : .17), wide, high);
    sky.material.uniforms.horizon.value = phone ? .29 : .28;
    camera.updateProjectionMatrix();
    unit = 2 * Math.tan(camera.fov * Math.PI / 360) * (FAR - CARD_Z) / high; // one pixel, at the card
    scale = phone ? Math.min(.8, (high - 430) / H) : 1;
    scale = Math.max(scale, .6);
    if (!cursor.seen) Object.assign(at, home());
    wake();
  }

  addEventListener("pointermove", event => {
    cursor.x = event.clientX - wide / 2;
    cursor.y = high / 2 - event.clientY;
    cursor.seen = true;
    wake();
  }, { passive: true });
  document.documentElement.addEventListener("pointerleave", () => { cursor.seen = false; wake(); });
  addEventListener("pointerup", event => { if (event.pointerType !== "mouse") { cursor.seen = false; wake(); } });
  addEventListener("pointercancel", () => { cursor.seen = false; wake(); });

  let asleep = true, last = 0;
  wake = () => {
    if (!asleep || document.hidden) return;
    asleep = false;
    last = performance.now();
    requestAnimationFrame(frame);
  };
  document.addEventListener("visibilitychange", () => wake());

  function frame(time) {
    const dt = Math.min(.04, Math.max(.001, (time - last) / 1000));
    last = time;
    const moving = follow(dt);
    draw();
    // Nothing is drawn while nothing moves, so the page costs nothing at rest.
    if (moving && !document.hidden) requestAnimationFrame(frame);
    else asleep = true;
  }

  function follow(dt) {
    const rest = home();
    const room = { x: wide / 2 - W * scale / 2 - 8, y: high / 2 - H * scale / 2 - 8 };
    const limit = (value, most) => Math.max(-most, Math.min(most, value));
    const to = cursor.seen ? { x: limit(cursor.x, room.x), y: limit(cursor.y, room.y) } : rest;
    if (calm) { Object.assign(at, to, { vx: 0, vy: 0 }); turn.x = turn.y = 0; return false; }
    for (const [p, v] of [["x", "vx"], ["y", "vy"]]) {
      at[v] += ((to[p] - at[p]) * 70 - at[v] * 13) * dt;
      at[p] += at[v] * dt;
    }
    // It leans towards where it is going, and looks at the cursor when it stops.
    const wantY = limit(at.vx / 1500, .6) + limit((cursor.seen ? cursor.x : rest.x) / wide, .5) * .5;
    const wantX = -limit(at.vy / 1500, .5) - limit((cursor.seen ? cursor.y : rest.y) / high, .5) * .35;
    turn.y += (wantY - turn.y) * Math.min(1, dt * 9);
    turn.x += (wantX - turn.x) * Math.min(1, dt * 9);
    return Math.abs(at.vx) + Math.abs(at.vy) > .5 || Math.hypot(to.x - at.x, to.y - at.y) > .5 || Math.abs(wantY - turn.y) + Math.abs(wantX - turn.x) > .002;
  }

  const ray = new T.Vector3();
  function draw() {
    const { day, travel } = now;
    camera.position.set((phone ? 2 : .9) * GAP + travel * TRAVEL, EYE, FAR);
    camera.updateMatrixWorld();
    sky.material.uniforms.day.value = day;
    const x = camera.position.x;
    stars.position.x = x * .9;
    stars.material.opacity = (1 - day) ** 2;
    stars.visible = day < .99;
    moon.position.set(x + (phone ? 4 : 15), (phone ? 7 : 15) - now.sun * 22, -47);
    sun.position.set(x + (phone ? 3.5 : 11), -6 + now.sun * (phone ? 9 : 16), -46);
    ground.position.x = x;
    ground.material.color.copy(mix(VIOLET, SKY, .42 * day));
    for (const hill of hills) hill.material.color.copy(mix(mix(VIOLET, SKY, hill.userData.pale * .3), mix(VIOLET, SKY, hill.userData.pale), day));
    paint.fine.color.copy(mix(mix(VIOLET, SKY, .7), VIOLET, day));
    paint.far.color.copy(mix(mix(VIOLET, SKY, .3), mix(VIOLET, SKY, .55), day));
    card.scale.setScalar(unit * scale);
    // Through the same shifted view as everything else.
    ray.set(at.x / wide * 2, at.y / high * 2, .5).unproject(camera).sub(camera.position);
    card.position.copy(camera.position).addScaledVector(ray, (CARD_Z - FAR) / ray.z);
    card.rotation.set(turn.x, turn.y, -turn.y * .12);
    const behind = camera.position.x + ray.x * (-FAR / ray.z);
    // A leaning plant is beside its own roots, so look for it there.
    const off = i => Math.abs(i * GAP + 1.2 * Math.sin((LEANS[i] ?? 0) * Math.PI / 180) - behind);
    read(LEANS.reduce((best, _, i) => off(i) < off(best) ? i : best, 0));
    renderer.render(scene, camera);
  }

  new ResizeObserver(resize).observe(canvas);
  resize();
}

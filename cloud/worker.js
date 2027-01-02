// The public copy of the live map. The laptop sends its map and camera here
// once, and this passes them on to everyone watching. Watchers can't send
// anything back to the laptop.
import { DurableObject } from "cloudflare:workers";

const MAX_WATCHERS = 300;
const SAVE_EVERY = 10_000; // milliseconds
// A slow phone skips pictures instead of falling further and further behind.
const MAX_WAITING = 16;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname === "/live" || url.pathname === "/push") {
      if (request.headers.get("Upgrade") !== "websocket") return new Response("Expected a WebSocket.", { status: 426 });
      return env.FIELD.get(env.FIELD.idFromName("field"), { locationHint: "apac" }).fetch(request);
    }
    if (url.pathname === "/" || url.pathname === "/welcome") return env.ASSETS.fetch(new URL("/welcome", url));
    if (url.pathname === "/map") {
      const page = await env.ASSETS.fetch(new URL("/map", url));
      return new HTMLRewriter().on("html", { element: html => { html.setAttribute("data-public", ""); } }).transform(page);
    }
    if (url.pathname.startsWith("/static/")) {
      return env.ASSETS.fetch(new Request(new URL(url.pathname.slice("/static".length), url), request));
    }
    return new Response("Not found.", { status: 404 });
  },
};

export class Field extends DurableObject {
  state = null; // the last map, as JSON text
  picture = null;
  savedAt = 0;
  waiting = new Map(); // watcher -> pictures sent but not yet shown

  constructor(ctx, env) {
    super(ctx, env);
    ctx.blockConcurrencyWhile(async () => { 
      this.state = await ctx.storage.get("state") ?? null;
      if (!ctx.getWebSockets("laptop").length) this.cameraGone();
    });
  }

  async fetch(request) {
    const laptop = new URL(request.url).pathname === "/push";
    if (laptop && !await this.isOurLaptop(request.headers.get("X-Key") ?? "")) return new Response("Wrong key.", { status: 403 });
    if (!laptop && this.ctx.getWebSockets("watcher").length >= MAX_WATCHERS) return new Response("Too many people are watching.", { status: 503 });
    const { 0: client, 1: server } = new WebSocketPair();
    if (laptop) {
      for (const old of this.ctx.getWebSockets("laptop")) old.close(4000, "Another laptop took over.");
      this.ctx.acceptWebSocket(server, ["laptop"]);
      this.tellLaptop();
    } else {
      this.ctx.acceptWebSocket(server, ["watcher"]);
      if (this.state) server.send(this.state);
      if (this.picture) this.sendPicture(server);
      this.tellLaptop();
    }
    return new Response(null, { status: 101, webSocket: client });
  }

  // The first laptop to connect owns this site. Only a hash of its key is kept.
  async isOurLaptop(key) {
    if (key.length < 32) return false;
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key)));
    const known = await this.ctx.storage.get("key");
    if (known) return crypto.subtle.timingSafeEqual(hash, known);
    await this.ctx.storage.put("key", hash);
    return true;
  }

  async webSocketMessage(socket, message) {
    if (!this.ctx.getTags(socket).includes("laptop")) {
      if (message === "shown") this.waiting.set(socket, 0);
      return;
    }
    if (typeof message !== "string") {
      this.picture = message;
      for (const watcher of this.ctx.getWebSockets("watcher")) this.sendPicture(watcher);
      return;
    }
    const before = this.state;
    this.state = message;
    for (const watcher of this.ctx.getWebSockets("watcher")) watcher.send(message);
    if (message !== before && Date.now() - this.savedAt > SAVE_EVERY) this.save();
  }

  sendPicture(watcher) {
    const waiting = this.waiting.get(watcher) ?? 0;
    if (waiting >= MAX_WAITING) return;
    this.waiting.set(watcher, waiting + 1);
    watcher.send(this.picture);
  }

  // Nobody should see an old camera picture as if it were live.
  cameraGone() {
    this.picture = null;
    if (!this.state) return;
    const camera = { status: "waiting", message: "The camera is not connected right now." };
    this.state = JSON.stringify({ ...JSON.parse(this.state), camera });
  }

  save() {
    this.savedAt = Date.now();
    return this.ctx.storage.put("state", this.state);
  }

  async webSocketClose(socket) {
    this.waiting.delete(socket);
    if (this.ctx.getTags(socket).includes("laptop")) {
      if (this.ctx.getWebSockets("laptop").some(other => other !== socket && other.readyState === WebSocket.OPEN)) return;
      this.cameraGone();
      for (const watcher of this.ctx.getWebSockets("watcher")) if (this.state) watcher.send(this.state);
      if (this.state) await this.save();
    } else {
      this.tellLaptop(socket);
    }
  }

  webSocketError(socket) {
    return this.webSocketClose(socket);
  }

  // The laptop shows the count, and sends no pictures when nobody is watching.
  tellLaptop(leaving) {
    const count = this.ctx.getWebSockets("watcher").filter(w => w !== leaving && w.readyState === WebSocket.OPEN).length;
    for (const laptop of this.ctx.getWebSockets("laptop")) if (laptop.readyState === WebSocket.OPEN) laptop.send(String(count));
  }
}

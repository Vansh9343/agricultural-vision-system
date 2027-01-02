"""Live sapling map. Run this, then open the printed address in any browser.

    python backend/live_map.py                       built-in or USB camera
    python backend/live_map.py --camera 1            second camera
    python backend/live_map.py --camera drive.mp4    recorded drive
    python backend/live_map.py --model models/field.pt   your newly trained model
    python backend/live_map.py --no-camera           demo only
    python backend/live_map.py --public https://sapling-check.NAME.workers.dev
                                                     also show it on the public site
"""

import argparse
import hmac
import io
import os
import secrets
import socket
import sys
import threading

from flask import Flask, Response, jsonify, request, send_from_directory

from awake import keep_awake
from demo import SPACING_M, run_demo
from drive import Drive, number_or_none

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.path.join(ROOT, "models", "best1.pt")
SAVE_DIR = os.path.join(ROOT, "data", "drives")
PUBLIC_KEY_PATH = os.path.join(ROOT, "data", "public_site_key.txt")


def drive_state(drive, camera, watchers=0, can_control=False):
    status = {"status": "off", "message": ""}
    if camera:
        status = {"status": camera.status, "message": camera.message}
    return dict(**drive.snapshot(), camera=status, can_control=can_control, watchers=watchers)


def create_app(drive, camera=None, key=None, port=5000, public=None):
    """key lets another device control the drive. Without it, others only watch."""
    app = Flask(__name__)

    def can_control():
        """Only this computer, or a device opened with the control link."""
        given = request.headers.get("X-Key", "")
        if key and hmac.compare_digest(given.encode(), key.encode()):
            return True
        # Tunnels and proxies also connect from this computer, on behalf of
        # strangers, but they keep the public name or say who they forward for.
        return (request.remote_addr in ("127.0.0.1", "::1")
                and request.host.rsplit(":", 1)[0] in ("localhost", "127.0.0.1", "[::1]")
                and "X-Forwarded-For" not in request.headers)

    @app.before_request
    def watchers_only_look():
        if request.method not in ("GET", "HEAD", "OPTIONS") and not can_control():
            return jsonify(error="Only the buggy team can control the drive."), 403

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Send a JSON object.")
        return data

    @app.get("/welcome")
    def welcome():
        return send_from_directory(app.static_folder, "welcome.html")

    @app.get("/")
    @app.get("/map")
    def page():
        return send_from_directory(app.static_folder, "map.html")

    @app.get("/api/drive")
    def show():
        watchers = (camera.watchers if camera else 0) + (public.watchers if public else 0)
        return jsonify(drive_state(drive, camera, watchers, can_control()))

    @app.post("/api/drive/start")
    def start():
        data = body()
        if data.get("demo"):
            run = drive.start("demo", spacing_m=SPACING_M)
            threading.Thread(target=run_demo, args=(drive, run), daemon=True).start()
            return jsonify(ok=True)
        if not camera or camera.status not in ("live", "ready"):
            raise ValueError("The camera is not ready yet.")
        layout = data.get("layout", "one")
        if layout not in ("one", "two"):
            raise ValueError("layout must be one or two.")
        spacing = number_or_none(data.get("spacing_m"), "spacing_m", 0.05, 100)
        drive.start("video" if camera.is_file else "camera", layout, spacing)
        return jsonify(ok=True)

    @app.post("/api/drive/finish")
    def finish():
        drive.finish()
        return jsonify(ok=True)

    @app.delete("/api/spots/<int:spot_id>")
    def remove(spot_id):
        if not drive.remove(spot_id):
            return jsonify(error="That spot is already gone."), 404
        return jsonify(ok=True)

    @app.post("/api/position")
    def position():
        """For a wheel sensor or GPS: distance from the row start, lat and lon."""
        data = body()
        if drive.source == "demo" and drive.state == "driving":
            return jsonify(ok=True, ignored="demo running")
        drive.set_position(
            distance_m=number_or_none(data.get("distance_m"), "distance_m", 0),
            lat=number_or_none(data.get("lat"), "lat", -90, 90),
            lon=number_or_none(data.get("lon"), "lon", -180, 180))
        return jsonify(ok=True)

    @app.get("/api/drive.csv")
    def download():
        name = "sapling_check_demo.csv" if drive.source == "demo" else "sapling_check.csv"
        return Response(drive.to_csv(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={name}"})

    @app.get("/video")
    def video():
        if not camera:
            return jsonify(error="No camera."), 404
        return Response(camera.stream(watching="watch" in request.args), mimetype="multipart/x-mixed-replace; boundary=frame")

    def watch_address():
        if public and public.connected:
            return public.address + "/map"
        # Looked up every time, because the laptop may join the hotspot later.
        address = network_address()
        return address and f"http://{address}:{port}"

    @app.get("/api/watch")
    def watch():
        return jsonify(address=watch_address(), public=bool(public and public.connected))

    @app.get("/watch.svg")
    def watch_code():
        """QR code that opens the page on a phone."""
        address = watch_address()
        try:
            import segno
        except ImportError:
            address = None  # The page still shows the address to type.
        if not address:
            return jsonify(error="No QR code."), 404
        out = io.BytesIO()
        segno.make(address, micro=False).save(out, kind="svg", scale=10, border=4, light="#fff")
        return Response(out.getvalue(), mimetype="image/svg+xml",
                        headers={"Cache-Control": "no-store"})

    return app


def network_address():
    """This computer's address on the local network. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            pass
    # A hotspot without internet has no route out, so ask for our own addresses.
    try:
        found = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return None
    return next((a for a in found if not a.startswith(("127.", "169.254."))), None)


def main():
    parser = argparse.ArgumentParser(description="Live sapling map")
    parser.add_argument("--camera", default="0",
                        help="camera number, stream address or video file (default 0)")
    parser.add_argument("--model", default=MODEL_PATH, help="detection model (default best1.pt)")
    parser.add_argument("--dry", action="store_true",
                        help="also report healthy or dry; needs models/dry.pt or a detector trained on dry plants")
    parser.add_argument("--no-camera", action="store_true", help="demo only")
    parser.add_argument("--public", metavar="ADDRESS",
                        help="also show the map and camera on this public site")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    if sys.platform == "win32" and not keep_awake()[0]:
        print("Windows may put this laptop to sleep during a drive. "
              "Set Sleep to Never in Settings > System > Power & battery.")

    drive = Drive(SAVE_DIR)
    camera = None
    if not args.no_camera:
        from camera import Camera
        camera = Camera(args.camera, args.model, drive, args.dry)
        camera.start()

    public = None
    if args.public:
        from public import PublicSite
        public = PublicSite(args.public, PUBLIC_KEY_PATH, lambda: drive_state(drive, camera), camera)
        if camera:
            camera.public = True
        public.start()
        print(f"Anyone with the link can see the map and camera: {public.address}")

    key = secrets.token_urlsafe(9)
    print(f"To control, on this computer: http://127.0.0.1:{args.port}")
    if address := network_address():
        print(f"To watch, on the same Wi-Fi:  http://{address}:{args.port}")
        print(f"To control from a tablet:     http://{address}:{args.port}/?key={key}")
        print("Keep the control link private. Share only the watch address.")
    create_app(drive, camera, key, args.port, public).run(host="0.0.0.0", port=args.port, threaded=True)


if __name__ == "__main__":
    main()

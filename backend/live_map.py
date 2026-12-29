"""Live sapling map. Run this, then open the printed address in any browser.

    python backend/live_map.py                       built-in or USB camera
    python backend/live_map.py --camera 1            second camera
    python backend/live_map.py --camera realsense    Intel RealSense, such as the D455
    python backend/live_map.py --camera drive.mp4    recorded drive
    python backend/live_map.py --model models/field.pt   your newly trained model
    python backend/live_map.py --no-camera           demo only
"""

import argparse
import os
import socket
import threading

from flask import Flask, Response, jsonify, request, send_from_directory

from demo import SPACING_M, run_demo
from drive import Drive, number_or_none

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.path.join(ROOT, "models", "best1.pt")
SAVE_DIR = os.path.join(ROOT, "data", "drives")


def create_app(drive, camera=None):
    app = Flask(__name__)

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Send a JSON object.")
        return data

    @app.get("/")
    def page():
        return send_from_directory(app.static_folder, "map.html")

    @app.get("/api/drive")
    def show():
        status = {"status": "off", "message": ""}
        if camera:
            status = {"status": camera.status, "message": camera.message}
        return jsonify(**drive.snapshot(), camera=status)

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
        return Response(camera.stream(), mimetype="multipart/x-mixed-replace; boundary=frame")

    return app


def network_address():
    """This computer's address on the local network. Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return None


def main():
    parser = argparse.ArgumentParser(description="Live sapling map")
    parser.add_argument("--camera", default="0",
                        help="camera number, realsense, stream address or video file (default 0)")
    parser.add_argument("--model", default=MODEL_PATH, help="detection model (default best1.pt)")
    parser.add_argument("--no-camera", action="store_true", help="demo only")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()

    drive = Drive(SAVE_DIR)
    camera = None
    if not args.no_camera:
        from camera import Camera
        camera = Camera(args.camera, args.model, drive)
        camera.start()

    print(f"On this computer: http://localhost:{args.port}")
    if address := network_address():
        print(f"On a phone or tablet on the same Wi-Fi: http://{address}:{args.port}")
    create_app(drive, camera).run(host="0.0.0.0", port=args.port, threaded=True)


if __name__ == "__main__":
    main()

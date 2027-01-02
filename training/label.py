"""Label pictures in your browser. Your pictures stay on this computer.

    python training/label.py
    python training/label.py --model models/field.pt    better first guesses, once trained

Each new picture opens with the model's guesses, so you mostly correct them.
"""

import argparse
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory

from field_data import FIELD, OLD_MODEL, label_path, pictures, read_labels, write_labels

GUESS_CONFIDENCE = 0.25


def guess(model, picture):
    result = model.predict(str(picture), conf=GUESS_CONFIDENCE, agnostic_nms=True, verbose=False)[0]
    return [{"dry": result.names[int(kind)] == "dry",
             "box": box,
             "points": [p if p != [0, 0] else None for p in points]}
            for kind, box, points in zip(result.boxes.cls.tolist(), result.boxes.xyxyn.tolist(),
                                         result.keypoints.xyn.tolist())]


def create_app(field, model=None):
    app = Flask(__name__, static_folder=None)
    lock = threading.Lock()

    def find(name):
        for picture in pictures(field):
            if f"{picture.parent.name}/{picture.name}" == name:
                return picture
        raise ValueError("That picture is gone. Reload the page.")

    @app.errorhandler(ValueError)
    def bad_request(error):
        return jsonify(error=str(error)), 400

    @app.get("/")
    def page():
        return send_from_directory(Path(__file__).parent, "label.html")

    @app.get("/api/pictures")
    def names():
        return jsonify([{"name": f"{p.parent.name}/{p.name}", "done": label_path(p).exists()}
                        for p in pictures(field)])

    @app.get("/picture/<path:name>")
    def picture(name):
        return send_file(find(name).resolve())

    @app.get("/api/labels/<path:name>")
    def show(name):
        path = find(name)
        if label_path(path).exists():
            return jsonify(done=True, plants=read_labels(label_path(path)))
        with lock:
            return jsonify(done=False, plants=guess(model, path) if model else [])

    @app.put("/api/labels/<path:name>")
    def save(name):
        write_labels(label_path(find(name)), request.get_json()["plants"])
        return jsonify(ok=True)

    return app


def main():
    parser = argparse.ArgumentParser(description="Label pictures in your browser")
    parser.add_argument("--model", default=str(OLD_MODEL), help="model that makes the first guesses")
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--data", type=Path, default=FIELD)
    args = parser.parse_args()
    if not pictures(args.data):
        raise SystemExit("No pictures yet. Run python training/frames.py first.")

    from ultralytics import YOLO
    app = create_app(args.data, YOLO(args.model))
    address = f"http://localhost:{args.port}"
    print(f"Open {address}")
    threading.Timer(1, webbrowser.open, [address]).start()
    app.run(host="127.0.0.1", port=args.port, threaded=True)


if __name__ == "__main__":
    main()

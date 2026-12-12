"""مرصاد — حلقة الوصل بين الواجهة ومحرك التحليل والخزنة المحلية."""

import io
import sqlite3
import sys
import webbrowser
from pathlib import Path

from cryptography.exceptions import InvalidTag
from flask import Flask, Request, request
from werkzeug.exceptions import HTTPException
from werkzeug.serving import make_server

from detector import MAX_EML, analyze, analyze_eml
from vault import Vault, experiment

ROOT = Path(__file__).resolve().parent
HOME_DIR = Path(sys.executable).parent if getattr(sys, "frozen", False) else ROOT
HOST, PORT = "127.0.0.1", 8765
URL = f"http://{HOST}:{PORT}"


class MemoryRequest(Request):
    """Keep bounded EML uploads in memory, including files over 500 KB."""
    def _get_file_stream(self, *args, **kwargs):
        return io.BytesIO()


def create_app(folder):
    app = Flask(__name__, static_folder=str(ROOT / "static"))
    app.request_class = MemoryRequest
    app.config.update(MAX_CONTENT_LENGTH=MAX_EML + 65536, MAX_FORM_PARTS=10,
                      MAX_FORM_MEMORY_SIZE=450_000, TRUSTED_HOSTS=[HOST])
    vault = Vault(folder)

    @app.before_request
    def local_only():
        if request.host != f"{HOST}:{PORT}" or request.headers.get("Origin") not in (None, URL):
            return {"error": "الاتصال المحلي فقط."}, 403
        if request.path.startswith("/api/") and request.headers.get("X-Mirsad") != "1":
            return {"error": "افتح التطبيق من صفحته المحلية."}, 403

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.post("/api/scan")
    def scan():
        form = request.form
        bank = form.get("bank", "bank.example")
        sample = form.get("sample")
        if sample:
            if sample not in {"low", "review", "high"}:
                raise ValueError("المثال غير موجود.")
            raw = (ROOT / "examples" / (sample + ".eml")).read_bytes()
            report = analyze_eml(raw, "bank.example")
        elif "file" in request.files:
            message = request.files["file"]
            if not (message.filename or "").lower().endswith(".eml"):
                raise ValueError("اختر ملف بريد بامتداد EML.")
            report = analyze_eml(message.read(MAX_EML + 1), bank)
        else:
            report = analyze(form.get("sender", ""), form.get("subject", ""), form.get("body", ""), bank)
        return vault.save(report)

    @app.get("/api/history")
    def history():
        return vault.history()

    @app.route("/api/history/<int:number>", methods=["GET", "DELETE"])
    def record(number):
        if request.method == "DELETE":
            vault.delete(number)
            return {"ok": True}
        return vault.get(number)

    @app.post("/api/lab")
    def lab():
        values = request.get_json()
        if not isinstance(values, dict) or type(values.get("id")) is not int:
            raise ValueError("اختر فحصاً من السجل.")
        if not all(isinstance(values.get(k), bool) for k in ("chaos", "tamper")):
            raise ValueError("خيارات التجربة غير صالحة.")
        return experiment(vault.get(values["id"]), values["chaos"], values["tamper"])

    @app.errorhandler(ValueError)
    def invalid(error):
        return {"error": str(error)}, 400

    @app.errorhandler(OverflowError)
    @app.errorhandler(LookupError)
    def missing(_):
        return {"error": "تعذّر العثور على الفحص في السجل."}, 404

    @app.errorhandler(InvalidTag)
    def damaged(_):
        return {"error": "تعذّر التحقق من سلامة السجل المشفّر."}, 409

    @app.errorhandler(sqlite3.Error)
    def database_error(_):
        return {"error": "تعذّر الوصول إلى قاعدة البيانات المحلية."}, 500

    @app.errorhandler(HTTPException)
    def bad_request(error):
        if error.code == 413:
            return {"error": "تجاوز الطلب الحجم المسموح. حد ملف البريد ٢ ميغابايت."}, 413
        return {"error": "تعذّر تنفيذ الطلب. راجع المدخلات."}, error.code

    return app


def main():
    try:
        app = create_app(HOME_DIR / "data")
        server = make_server(HOST, PORT, app)
    except (OSError, RuntimeError, sqlite3.Error, ValueError, SystemExit) as error:
        print("Cannot start Mirsad. Check port 8765, the data folder and the original user account.")
        print(error)
        if getattr(sys, "frozen", False):
            input("Press Enter to close.")
        return 1
    print(f"Mirsad is running at {URL} - press Ctrl+C to stop.", flush=True)
    if "--no-browser" not in sys.argv:
        webbrowser.open(URL)
    with server:
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

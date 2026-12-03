"""Receive a Mini App card and send it to the user as a Telegram document."""
import hashlib
import hmac
import json
import os
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl
import urllib.request

TOKEN = os.environ.get("BOT_TOKEN", "")
MAX_IMAGE_BYTES = 4 * 1024 * 1024
ALLOWED_ORIGIN = "https://valneuskaya.github.io"


def telegram_user(init_data):
    if not TOKEN or not init_data:
        return None
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = fields.pop("hash", "")
    if not received_hash:
        return None
    check = "\n".join("%s=%s" % item for item in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash):
        return None
    try:
        if abs(int(time.time()) - int(fields["auth_date"])) > 86400:
            return None
        user = json.loads(fields["user"])
        user_id = int(user["id"])
        return user_id if user_id > 0 else None
    except (KeyError, TypeError, ValueError, json.JSONDecodeError):
        return None


def send_document(chat_id, image, filename):
    boundary = "----BookClubCardBoundary7MA4YWxkTrZu0gW"
    parts = []
    def field(name, value):
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" %
                      (boundary, name, value)).encode())
    field("chat_id", str(chat_id))
    field("caption", "Карточка готова. Нажмите на файл, чтобы сохранить изображение.")
    parts.append(("--%s\r\nContent-Disposition: form-data; name=\"document\"; filename=\"%s\"\r\n"
                  "Content-Type: image/png\r\n\r\n" % (boundary, filename)).encode())
    parts.append(image)
    parts.append(("\r\n--%s--\r\n" % boundary).encode())
    req = urllib.request.Request(
        "https://api.telegram.org/bot%s/sendDocument" % TOKEN,
        data=b"".join(parts),
        headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary},
    )
    with urllib.request.urlopen(req, timeout=20) as response:
        result = json.loads(response.read())
    if not result.get("ok"):
        raise RuntimeError("Telegram rejected the document")


class handler(BaseHTTPRequestHandler):
    def _headers(self):
        origin = self.headers.get("Origin", "")
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN if origin == ALLOWED_ORIGIN else "null")
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, X-File-Name")
        self.send_header("Content-Type", "application/json; charset=utf-8")

    def _reply(self, status, message):
        body = json.dumps({"ok": status == 200, "message": message}, ensure_ascii=False).encode()
        self.send_response(status)
        self._headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._headers()
        self.end_headers()

    def do_POST(self):
        try:
            if self.headers.get("Origin") != ALLOWED_ORIGIN:
                self._reply(403, "Источник запроса не разрешён.")
                return
            user_id = telegram_user(self.headers.get("Authorization", "").removeprefix("tma "))
            if not user_id:
                self._reply(401, "Не удалось подтвердить Telegram-пользователя. Закройте и снова откройте приложение из бота.")
                return
            if self.headers.get_content_type() != "image/png":
                self._reply(415, "Ожидался файл PNG.")
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > MAX_IMAGE_BYTES:
                self._reply(413, "Файл слишком большой.")
                return
            image = self.rfile.read(length)
            if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                self._reply(415, "Файл не является изображением PNG.")
                return
            filename = self.headers.get("X-File-Name", "book-club-card.png")
            filename = "".join(c for c in filename if c.isalnum() or c in "-_.")[:100] or "book-club-card.png"
            send_document(user_id, image, filename)
            self._reply(200, "Карточка отправлена в чат с ботом.")
        except Exception as error:
            print("card send failed:", error)
            self._reply(502, "Не удалось отправить карточку. Попробуйте ещё раз.")

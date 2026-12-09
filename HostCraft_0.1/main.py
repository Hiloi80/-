import json
import sqlite3
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime
import os

from kivy.app import App
from kivy.lang import Builder
from kivy.clock import Clock
from kivy.properties import StringProperty, BooleanProperty
from kivy.uix.screenmanager import ScreenManager, Screen
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.button import Button
from kivy.uix.textinput import TextInput
from kivy.uix.popup import Popup

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path.home() / ".hostcraft"
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "hostcraft.db"
DEFAULT_PORT = 8765

def db():
    con = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS rooms(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL, code TEXT UNIQUE NOT NULL,
            visibility TEXT NOT NULL DEFAULT 'public',
            created_at TEXT NOT NULL)""")
        con.execute("""CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_code TEXT NOT NULL, username TEXT NOT NULL,
            body TEXT NOT NULL, created_at TEXT NOT NULL)""")

def json_response(handler, code, payload):
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(raw)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
    handler.end_headers()
    handler.wfile.write(raw)

class HCHandler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_OPTIONS(self):
        json_response(self, 200, {"ok": True})

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(self.path)
        if parsed.path == "/api/status":
            return json_response(self, 200, {"online": True, "name": "HostCraft Server", "port": self.server.server_port})
        if parsed.path == "/api/rooms":
            with db() as con:
                rows = con.execute("""SELECT r.*, (SELECT COUNT(DISTINCT username)
                    FROM messages m WHERE m.room_code=r.code) AS active_hint
                    FROM rooms r ORDER BY id DESC""").fetchall()
                rooms = [dict(x) for x in rows]
            return json_response(self, 200, {"rooms": rooms})
        if parsed.path == "/api/messages":
            code = parse_qs(parsed.query).get("code", [""])[0]
            with db() as con:
                rows = con.execute("SELECT * FROM messages WHERE room_code=? ORDER BY id DESC LIMIT 100", (code,)).fetchall()
            return json_response(self, 200, {"messages": [dict(x) for x in reversed(rows)]})
        return json_response(self, 404, {"error": "Not found"})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            return json_response(self, 400, {"error": "Invalid JSON"})

        if self.path == "/api/rooms":
            name = str(data.get("name", "")).strip()[:40]
            visibility = data.get("visibility", "public")
            if not name:
                return json_response(self, 400, {"error": "Введите название комнаты"})
            import secrets, string
            alphabet = string.ascii_uppercase + string.digits
            code = "HC-" + "".join(secrets.choice(alphabet) for _ in range(6))
            try:
                with db() as con:
                    con.execute("INSERT INTO rooms(name,code,visibility,created_at) VALUES(?,?,?,?)",
                                (name, code, visibility, datetime.now().isoformat(timespec="seconds")))
                return json_response(self, 201, {"ok": True, "code": code, "name": name})
            except sqlite3.IntegrityError:
                return json_response(self, 409, {"error": "Повторите создание комнаты"})
        if self.path == "/api/messages":
            code = str(data.get("code", "")).strip().upper()
            username = str(data.get("username", "Гость")).strip()[:24] or "Гость"
            body = str(data.get("body", "")).strip()[:2000]
            if not code or not body:
                return json_response(self, 400, {"error": "Пустое сообщение"})
            with db() as con:
                room = con.execute("SELECT code FROM rooms WHERE code=?", (code,)).fetchone()
                if not room:
                    return json_response(self, 404, {"error": "Комната не найдена"})
                con.execute("INSERT INTO messages(room_code,username,body,created_at) VALUES(?,?,?,?)",
                            (code, username, body, datetime.now().isoformat(timespec="seconds")))
            return json_response(self, 201, {"ok": True})
        return json_response(self, 404, {"error": "Not found"})

class ServerController:
    def __init__(self):
        self.httpd = None
        self.thread = None

    @property
    def running(self):
        return self.httpd is not None

    def start(self, port=DEFAULT_PORT):
        if self.running:
            return
        init_db()
        self.httpd = ThreadingHTTPServer(("0.0.0.0", int(port)), HCHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
            self.thread = None

def api(url, method="GET", payload=None):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method,
        headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(req, timeout=4) as response:
        return json.loads(response.read().decode("utf-8"))

KV = r"""
#:import dp kivy.metrics.dp
<NavButton@Button>:
    background_normal: ''
    background_color: (0.18,0.18,0.18,1) if app.dark else (0.90,0.90,0.90,1)
    color: (1,1,1,1) if app.dark else (0.08,0.08,0.08,1)
    font_size: '13sp'
    size_hint_y: None
    height: dp(48)

<HCLabel@Label>:
    color: (1,1,1,1) if app.dark else (0.08,0.08,0.08,1)
    halign: 'left'
    valign: 'middle'
    text_size: self.size

<HCButton@Button>:
    background_normal: ''
    background_color: (0.20,0.20,0.20,1) if app.dark else (0.90,0.90,0.90,1)
    color: (1,1,1,1) if app.dark else (0.08,0.08,0.08,1)
    size_hint_y: None
    height: dp(46)

<HCInput@TextInput>:
    multiline: False
    size_hint_y: None
    height: dp(44)
    padding: dp(10), dp(12)
    foreground_color: (1,1,1,1) if app.dark else (0.08,0.08,0.08,1)
    background_color: (0.16,0.16,0.16,1) if app.dark else (0.96,0.96,0.96,1)
    cursor_color: (0.2,0.7,0.4,1)

<RootScreen>:
    BoxLayout:
        orientation: 'vertical'
        padding: dp(14)
        spacing: dp(9)
        canvas.before:
            Color:
                rgba: (0.07,0.07,0.07,1) if app.dark else (1,1,1,1)
            Rectangle:
                pos: self.pos
                size: self.size
        BoxLayout:
            size_hint_y: None
            height: dp(42)
            HCLabel:
                text: 'HostCraft'
                font_size: '23sp'
                bold: True
            HCLabel:
                id: user_label
                text: 'Гость'
                halign: 'right'
                font_size: '13sp'
        ScreenManager:
            id: pages
            HomePage:
                name: 'home'
            RoomsPage:
                name: 'rooms'
            FriendsPage:
                name: 'friends'
            SettingsPage:
                name: 'settings'
            ChatPage:
                name: 'chat'
        BoxLayout:
            size_hint_y: None
            height: dp(52)
            spacing: dp(5)
            NavButton:
                text: 'Главная'
                on_release: root.go('home')
            NavButton:
                text: 'Комнаты'
                on_release: root.go('rooms')
            NavButton:
                text: 'Друзья'
                on_release: root.go('friends')
            NavButton:
                text: 'Настройки'
                on_release: root.go('settings')

<HomePage>:
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(10)
        HCLabel:
            text: 'Мой сервер'
            font_size: '20sp'
            bold: True
            size_hint_y: None
            height: dp(32)
        BoxLayout:
            orientation: 'vertical'
            padding: dp(12)
            spacing: dp(7)
            size_hint_y: None
            height: dp(190)
            canvas.before:
                Color:
                    rgba: (0.14,0.14,0.14,1) if app.dark else (0.94,0.94,0.94,1)
                RoundedRectangle:
                    pos: self.pos
                    size: self.size
                    radius: [12]
            HCLabel:
                id: server_state
                text: 'OFFLINE'
                font_size: '24sp'
                bold: True
            HCLabel:
                id: server_info
                text: 'Сервер остановлен · порт 8765'
                font_size: '13sp'
            HCButton:
                id: server_button
                text: 'Запустить сервер'
                on_release: app.toggle_server()
            HCLabel:
                text: 'Адрес для устройств в одной Wi-Fi сети: IP этого устройства :8765'
                font_size: '11sp'
        BoxLayout:
            size_hint_y: None
            height: dp(40)
            HCLabel:
                text: 'Доступные комнаты'
                font_size: '18sp'
                bold: True
            HCButton:
                text: 'Обновить'
                size_hint_x: None
                width: dp(100)
                on_release: app.refresh_rooms()
        ScrollView:
            GridLayout:
                id: home_rooms
                cols: 1
                spacing: dp(7)
                size_hint_y: None
                height: self.minimum_height
        HCLabel:
            text: 'Подключиться к другому серверу'
            font_size: '14sp'
            size_hint_y: None
            height: dp(25)
        HCInput:
            id: server_address
            hint_text: 'Адрес сервера, например 192.168.1.25:8765'
        HCButton:
            text: 'Подключиться'
            on_release: app.connect_server(app.root.ids.pages.get_screen('home').ids.server_address.text)
        HCLabel:
            text: 'Способ подключения: локальная сеть'
            font_size: '12sp'
            size_hint_y: None
            height: dp(25)

<RoomsPage>:
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(8)
        HCLabel:
            text: 'Комнаты'
            font_size: '21sp'
            bold: True
            size_hint_y: None
            height: dp(35)
        HCInput:
            id: room_name
            hint_text: 'Название новой комнаты'
        HCButton:
            text: '＋ Создать комнату'
            on_release: app.create_room()
        HCLabel:
            text: 'Подключиться к комнате по коду'
            font_size: '14sp'
            size_hint_y: None
            height: dp(25)
        HCInput:
            id: room_code
            hint_text: 'Например, HC-A1B2C3'
        HCButton:
            text: 'Подключиться'
            on_release: app.join_room()
        HCLabel:
            text: 'Комнаты этого сервера'
            font_size: '16sp'
            bold: True
            size_hint_y: None
            height: dp(28)
        ScrollView:
            GridLayout:
                id: all_rooms
                cols: 1
                spacing: dp(7)
                size_hint_y: None
                height: self.minimum_height

<FriendsPage>:
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(10)
        HCLabel:
            text: 'Друзья'
            font_size: '21sp'
            bold: True
            size_hint_y: None
            height: dp(35)
        HCLabel:
            text: 'В первой версии список друзей будет локальным. Аккаунты и синхронизация между разными серверами появятся позже.'
            font_size: '14sp'
        HCLabel:
            text: 'Нет никого в сети'
            font_size: '17sp'
            halign: 'center'

<SettingsPage>:
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(9)
        HCLabel:
            text: 'Настройки'
            font_size: '21sp'
            bold: True
            size_hint_y: None
            height: dp(35)
        HCLabel:
            text: 'Имя пользователя'
            size_hint_y: None
            height: dp(24)
        HCInput:
            id: username
            text: app.username
            on_text_validate: app.save_username(self.text)
        HCButton:
            text: 'Сохранить имя'
            on_release: app.save_username(self.ids.username.text)
        HCLabel:
            text: 'Тема оформления'
            size_hint_y: None
            height: dp(24)
        BoxLayout:
            size_hint_y: None
            height: dp(46)
            spacing: dp(8)
            HCButton:
                text: 'Чёрная'
                on_release: app.set_theme(True)
            HCButton:
                text: 'Белая'
                on_release: app.set_theme(False)
        HCLabel:
            text: 'Язык'
            size_hint_y: None
            height: dp(24)
        Spinner:
            id: language
            text: app.language
            values: ['Русский','English','Беларуская','Қазақша','中文']
            size_hint_y: None
            height: dp(44)
            on_text: app.set_language(self.text)
        HCLabel:
            text: 'Автозапуск сервера и Google-вход будут добавлены в следующих версиях после настройки Android-службы и OAuth.'
            font_size: '12sp'
        HCLabel:
            text: 'HostCraft 0.1 · локальный режим'
            font_size: '11sp'

<ChatPage>:
    BoxLayout:
        orientation: 'vertical'
        spacing: dp(7)
        BoxLayout:
            size_hint_y: None
            height: dp(38)
            HCButton:
                text: '← Комнаты'
                size_hint_x: None
                width: dp(120)
                on_release: app.root.go('rooms')
            HCLabel:
                id: chat_title
                text: 'Комната'
                font_size: '18sp'
                bold: True
        HCLabel:
            id: chat_code
            text: ''
            font_size: '11sp'
            size_hint_y: None
            height: dp(20)
        ScrollView:
            GridLayout:
                id: messages
                cols: 1
                spacing: dp(5)
                size_hint_y: None
                height: self.minimum_height
        BoxLayout:
            size_hint_y: None
            height: dp(48)
            spacing: dp(5)
            HCInput:
                id: message_input
                hint_text: 'Сообщение...'
                on_text_validate: app.send_message(self.text)
            HCButton:
                text: 'Отправить'
                size_hint_x: None
                width: dp(105)
                on_release: app.send_message(self.ids.message_input.text)
"""

class RootScreen(Screen):
    def go(self, page):
        self.ids.pages.current = page

class HomePage(Screen): pass
class RoomsPage(Screen): pass
class FriendsPage(Screen): pass
class SettingsPage(Screen): pass
class ChatPage(Screen): pass

class HostCraftApp(App):
    dark = BooleanProperty(True)
    username = StringProperty("Гость")
    language = StringProperty("Русский")

    def build(self):
        self.title = "HostCraft"
        self.server = ServerController()
        self.connected_url = ""
        self.current_room = None
        self.rooms_cache = []
        self._load_settings()
        Builder.load_string(KV)
        self.root = RootScreen()
        init_db()
        Clock.schedule_once(lambda *_: self.refresh_rooms(), 1)
        return self.root

    def _load_settings(self):
        cfg = DATA_DIR / "settings.json"
        if cfg.exists():
            try:
                d = json.loads(cfg.read_text(encoding="utf-8"))
                self.dark = d.get("dark", True)
                self.username = d.get("username", "Гость")
                self.language = d.get("language", "Русский")
            except Exception:
                pass

    def _save_settings(self):
        (DATA_DIR / "settings.json").write_text(json.dumps({
            "dark": self.dark, "username": self.username, "language": self.language
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    def notify(self, message):
        box = BoxLayout(orientation="vertical", padding=12, spacing=10)
        box.add_widget(Label(text=message))
        btn = Button(text="OK", size_hint_y=None, height=42)
        box.add_widget(btn)
        popup = Popup(title="HostCraft", content=box, size_hint=(.85,.35))
        btn.bind(on_release=popup.dismiss)
        popup.open()

    def toggle_server(self):
        if self.server.running:
            self.server.stop()
            self.root.ids.pages.get_screen("home").ids.server_state.text = "OFFLINE"
            self.root.ids.pages.get_screen("home").ids.server_info.text = "Сервер остановлен · порт 8765"
            self.root.ids.pages.get_screen("home").ids.server_button.text = "Запустить сервер"
            self.connected_url = ""
        else:
            try:
                self.server.start(DEFAULT_PORT)
                self.connected_url = "http://127.0.0.1:%d" % DEFAULT_PORT
                home = self.root.ids.pages.get_screen("home")
                home.ids.server_state.text = "ONLINE"
                home.ids.server_info.text = "Сервер работает · порт %d" % DEFAULT_PORT
                home.ids.server_button.text = "Остановить сервер"
                self.refresh_rooms()
                self.notify("Сервер запущен. Другие устройства в той же Wi-Fi сети могут подключиться по IP этого устройства и порту 8765.")
            except OSError as e:
                self.notify("Не удалось запустить сервер: %s" % e)

    def _base_url(self):
        return self.connected_url or "http://127.0.0.1:%d" % DEFAULT_PORT

    def refresh_rooms(self):
        try:
            data = api(self._base_url() + "/api/rooms")
            self.rooms_cache = data.get("rooms", [])
            self._render_rooms()
        except Exception:
            self.rooms_cache = []
            self._render_rooms()

    def _render_rooms(self):
        if not self.root:
            return
        for screen_name, widget_id in [("home","home_rooms"),("rooms","all_rooms")]:
            try:
                container = self.root.ids.pages.get_screen(screen_name).ids[widget_id]
                container.clear_widgets()
                if not self.rooms_cache:
                    container.add_widget(Label(text="Пока нет комнат", size_hint_y=None, height=38))
                for room in self.rooms_cache:
                    b = Button(text="%s   ·   %s" % (room["name"], room["code"]),
                               size_hint_y=None, height=48)
                    b.bind(on_release=lambda inst, r=room: self.open_room(r))
                    container.add_widget(b)
            except Exception:
                pass

    def create_room(self):
        page = self.root.ids.pages.get_screen("rooms")
        name = page.ids.room_name.text.strip()
        if not name:
            return self.notify("Введите название комнаты.")
        try:
            data = api(self._base_url()+"/api/rooms", "POST", {"name": name, "visibility":"public"})
            page.ids.room_name.text = ""
            self.notify("Комната создана!\nКод: " + data["code"])
            self.refresh_rooms()
        except Exception as e:
            self.notify("Не удалось создать комнату. Сначала запустите сервер. " + str(e))

    def join_room(self):
        page = self.root.ids.pages.get_screen("rooms")
        code = page.ids.room_code.text.strip().upper()
        if not code:
            return self.notify("Введите код комнаты.")
        try:
            data = api(self._base_url()+"/api/rooms")
            room = next((r for r in data["rooms"] if r["code"] == code), None)
            if not room:
                return self.notify("Комната с таким кодом не найдена на подключённом сервере.")
            self.open_room(room)
        except Exception:
            self.notify("Не удалось подключиться. Запустите сервер или проверьте адрес.")

    def connect_server(self, address):
        address = address.strip().rstrip("/")
        if not address.startswith("http://") and not address.startswith("https://"):
            address = "http://" + address
        try:
            api(address + "/api/status")
            self.connected_url = address
            self.refresh_rooms()
            self.notify("Подключено к серверу: " + address)
        except Exception:
            self.notify("Сервер недоступен. Проверьте адрес и подключение.")

    def open_room(self, room):
        self.current_room = room
        chat = self.root.ids.pages.get_screen("chat")
        chat.ids.chat_title.text = room["name"]
        chat.ids.chat_code.text = room["code"]
        self.root.go("chat")
        self.refresh_messages()
        Clock.unschedule(self._scheduled_refresh)
        Clock.schedule_interval(self._scheduled_refresh, 3)

    def _scheduled_refresh(self, *_):
        if self.root.ids.pages.current == "chat":
            self.refresh_messages()

    def refresh_messages(self):
        if not self.current_room:
            return
        try:
            code = self.current_room["code"]
            data = api(self._base_url()+"/api/messages?code="+code)
            container = self.root.ids.pages.get_screen("chat").ids.messages
            container.clear_widgets()
            for msg in data.get("messages", []):
                label = Label(text="[%s] %s: %s" % (msg["created_at"][11:16], msg["username"], msg["body"]),
                              size_hint_y=None, height=42, halign="left", valign="middle")
                label.bind(size=lambda inst, val: setattr(inst, "text_size", val))
                container.add_widget(label)
        except Exception:
            pass

    def send_message(self, body):
        if not self.current_room or not body.strip():
            return
        try:
            api(self._base_url()+"/api/messages", "POST", {
                "code": self.current_room["code"], "username": self.username, "body": body.strip()
            })
            self.root.ids.pages.get_screen("chat").ids.message_input.text = ""
            self.refresh_messages()
        except Exception:
            self.notify("Не удалось отправить сообщение.")

    def save_username(self, value):
        self.username = value.strip()[:24] or "Гость"
        self._save_settings()
        self.notify("Имя сохранено.")

    def set_theme(self, dark):
        self.dark = dark
        self._save_settings()
        self.notify("Тема сохранена. Перезапустите приложение, если некоторые элементы не обновились.")

    def set_language(self, value):
        self.language = value
        self._save_settings()

    def on_stop(self):
        if self.server:
            self.server.stop()

if __name__ == "__main__":
    HostCraftApp().run()

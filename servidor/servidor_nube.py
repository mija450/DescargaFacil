import os
import re
import sys
import json
import html
import shutil
import threading
import uuid
from datetime import datetime
from io import BytesIO
from urllib.parse import urlparse, parse_qs
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen
import requests
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageDraw, ImageTk
import yt_dlp

try:
    import imageio_ffmpeg
    FFMPEG_RAW = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    FFMPEG_RAW = None


# ================= CONEXIÓN CON LA PÁGINA WEB =================
# La página (GitHub Pages) habla con este programa a través de un servidor
# privado que solo escucha en TU PC (127.0.0.1). Nadie de internet puede entrar.
VERSION_APP = "3.1"
PUERTO_WEB = 47821
PROTOCOLO = "descargafacil"
ORIGENES_PERMITIDOS = (
    "https://mija450.github.io",   # tu página publicada
    "null",                        # index.html abierto con doble clic (file://)
    "http://localhost",
    "http://127.0.0.1",
)


def origen_permitido(origen):
    if not origen:
        return False
    return any(origen == o or origen.startswith(o + ":") for o in ORIGENES_PERMITIDOS)


def registrar_protocolo_windows():
    """Registra descargafacil:// para que la página pueda abrir el programa con un clic.
    Se guarda en HKEY_CURRENT_USER, así que NO necesita permisos de administrador."""
    if not sys.platform.startswith("win"):
        return
    try:
        import winreg
        if getattr(sys, "frozen", False):
            comando = f'"{sys.executable}" "%1"'
        else:
            pythonw = sys.executable.replace("python.exe", "pythonw.exe")
            comando = f'"{pythonw}" "{os.path.abspath(__file__)}" "%1"'
        base = rf"Software\Classes\{PROTOCOLO}"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:DescargaFacil")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, comando)
    except Exception:
        pass


def otra_instancia_abierta():
    """True si DescargaFácil ya está abierto (responde en el puerto local)."""
    try:
        with urlopen(f"http://127.0.0.1:{PUERTO_WEB}/ping", timeout=1) as r:
            return b"DescargaFacil" in r.read()
    except Exception:
        return False


HEADERS_NAVEGADOR = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}

# 9 Plataformas en cuadrícula simétrica 3x3
PLATAFORMAS = {
    "YouTube": {"color": "#FF0033", "fg": "#ffffff", "dominios": ["youtube.com", "youtu.be"]},
    "Facebook": {"color": "#1877F2", "fg": "#ffffff", "dominios": ["facebook.com", "fb.watch", "fb.com", "share"]},
    "Instagram": {"color": "#E1306C", "fg": "#ffffff", "dominios": ["instagram.com", "instagr.am"]},
    "TikTok": {"color": "#00F2FE", "fg": "#080a0f", "dominios": ["tiktok.com", "vm.tiktok.com", "vt.tiktok.com"]},
    "X (Twitter)": {"color": "#2f3640", "fg": "#ffffff", "dominios": ["twitter.com", "x.com", "t.co"]},
    "Snapchat": {"color": "#FFFC00", "fg": "#080a0f", "dominios": ["snapchat.com", "t.snapchat.com"]},
    "Spotify": {"color": "#1DB954", "fg": "#080a0f", "dominios": ["spotify.com", "open.spotify.com"]},
    "Pinterest": {"color": "#E60023", "fg": "#ffffff", "dominios": ["pinterest.com", "pin.it", "pinterest.es", "pinterest.cl", "pinterest.com.mx"]},
    "SoundCloud": {"color": "#FF5500", "fg": "#ffffff", "dominios": ["soundcloud.com", "on.soundcloud.com"]},
}

# 5 Diseños personalizados sin bordes
TEMAS = {
    "Termux Hacker": {
        "bg_main": "#080a0d",
        "bg_card": "#10141b",
        "bg_sub": "#171d26",
        "bg_footer": "#050608",
        "fg_text": "#e2e8f0",
        "fg_muted": "#64748b",
        "accent_mp4": "#00b8d4",
        "accent_mp3": "#00e676",
        "bar_color": "#00ff66",
        "ascii_colors": ["#00e5ff", "#00b4d8", "#a855f7", "#ec4899", "#00ff66"],
    },
    "Cyberpunk": {
        "bg_main": "#0c0612",
        "bg_card": "#160d21",
        "bg_sub": "#221433",
        "bg_footer": "#07030a",
        "fg_text": "#f8fafc",
        "fg_muted": "#94a3b8",
        "accent_mp4": "#ff007f",
        "accent_mp3": "#00f0ff",
        "bar_color": "#ff007f",
        "ascii_colors": ["#00f0ff", "#ff007f", "#fcee09", "#ff007f", "#00f0ff"],
    },
    "Vyntix OLED": {
        "bg_main": "#07080a",
        "bg_card": "#111318",
        "bg_sub": "#191c24",
        "bg_footer": "#040506",
        "fg_text": "#f1f5f9",
        "fg_muted": "#64748b",
        "accent_mp4": "#6c5ce7",
        "accent_mp3": "#00b894",
        "bar_color": "#818cf8",
        "ascii_colors": ["#818cf8", "#6366f1", "#a855f7", "#38bdf8", "#34d399"],
    },
    "Crimson Red": {
        "bg_main": "#0e080a",
        "bg_card": "#180f12",
        "bg_sub": "#24161b",
        "bg_footer": "#070405",
        "fg_text": "#f8fafc",
        "fg_muted": "#9c7a82",
        "accent_mp4": "#ff1e42",
        "accent_mp3": "#ff9f1c",
        "bar_color": "#ff1e42",
        "ascii_colors": ["#ff1e42", "#ff4d6d", "#ff9f1c", "#ffbe0b", "#ff1e42"],
    },
    "Arctic Light": {
        "bg_main": "#eef2f6",
        "bg_card": "#ffffff",
        "bg_sub": "#e2e8f0",
        "bg_footer": "#dfe5ec",
        "fg_text": "#0f172a",
        "fg_muted": "#475569",
        "accent_mp4": "#2563eb",
        "accent_mp3": "#059669",
        "bar_color": "#2563eb",
        "ascii_colors": ["#2563eb", "#7c3aed", "#db2777", "#059669", "#0284c7"],
    },
}

ASCII_BANNER = [
    r" ____  _____ ____   ____    _    ____   ____    _    _____ _    ____ ___ _     ",
    r"|  _ \| ____/ ___| / ___|  / \  |  _ \ / ___|  / \  |  ___/ \  / ___|_ _| |    ",
    r"| | | |  _| \___ \| |     / _ \ | |_) | |  _  / _ \ | |_ / _ \| |    | || |    ",
    r"| |_| | |___ ___) | |___ / ___ \|  _ <| |_| |/ ___ \|  _/ ___ \ |___ | || |___ ",
    r"|____/|_____|____/ \____/_/   \_\_| \_\\____/_/   \_\_|/_/   \_\____|___|_____|",
]


def obtener_ruta_recurso(ruta_relativa, ruta_absoluta_respaldo=None):
    if hasattr(sys, "_MEIPASS"):
        ruta_empacada = os.path.join(sys._MEIPASS, ruta_relativa)
        if os.path.exists(ruta_empacada):
            return ruta_empacada
    if ruta_absoluta_respaldo and os.path.exists(ruta_absoluta_respaldo):
        return ruta_absoluta_respaldo
    return os.path.join(os.path.abspath("."), ruta_relativa)


def obtener_directorio_datos():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    ruta = os.path.join(base, "VyntixDescargaFacil")
    os.makedirs(ruta, exist_ok=True)
    return ruta


def preparar_ffmpeg_estandar():
    """Garantiza un binario llamado exactamente ffmpeg.exe para que yt-dlp nunca falle al unir MP4/MP3."""
    ffmpeg_local = obtener_ruta_recurso("ffmpeg.exe")
    if os.path.exists(ffmpeg_local):
        return ffmpeg_local

    if FFMPEG_RAW and os.path.exists(FFMPEG_RAW):
        try:
            bin_dir = os.path.join(obtener_directorio_datos(), "bin")
            os.makedirs(bin_dir, exist_ok=True)
            destino_ffmpeg = os.path.join(bin_dir, "ffmpeg.exe")
            if not os.path.exists(destino_ffmpeg):
                shutil.copy2(FFMPEG_RAW, destino_ffmpeg)
            return destino_ffmpeg
        except Exception:
            return FFMPEG_RAW
    return None


def generar_icono_plataforma(nombre, size=18):
    escala = 4
    s = size * escala
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    color_fondo = PLATAFORMAS.get(nombre, {}).get("color", "#6c5ce7")
    if nombre == "X (Twitter)":
        color_fondo = "#000000"

    draw.rounded_rectangle([4, 4, s - 4, s - 4], radius=s // 4, fill=color_fondo)

    if nombre == "YouTube":
        draw.polygon([(s * 0.36, s * 0.28), (s * 0.36, s * 0.72), (s * 0.72, s * 0.50)], fill="#ffffff")
    elif nombre == "Facebook":
        draw.line([(s * 0.55, s * 0.82), (s * 0.55, s * 0.32)], fill="#ffffff", width=s // 7)
        draw.arc([s * 0.45, s * 0.18, s * 0.80, s * 0.50], start=180, end=290, fill="#ffffff", width=s // 7)
        draw.line([(s * 0.36, s * 0.50), (s * 0.72, s * 0.50)], fill="#ffffff", width=s // 8)
    elif nombre == "Instagram":
        draw.rounded_rectangle([s * 0.22, s * 0.22, s * 0.78, s * 0.78], radius=s // 6, outline="#ffffff", width=s // 12)
        draw.ellipse([s * 0.35, s * 0.35, s * 0.65, s * 0.65], outline="#ffffff", width=s // 12)
        draw.ellipse([s * 0.64, s * 0.28, s * 0.72, s * 0.36], fill="#ffffff")
    elif nombre == "TikTok":
        draw.rounded_rectangle([4, 4, s - 4, s - 4], radius=s // 4, fill="#0b0d12")
        draw.line([(s * 0.54, s * 0.24), (s * 0.54, s * 0.65)], fill="#ff0050", width=s // 9)
        draw.ellipse([s * 0.28, s * 0.52, s * 0.58, s * 0.78], outline="#00f2fe", width=s // 9)
        draw.arc([s * 0.48, s * 0.18, s * 0.82, s * 0.52], start=90, end=180, fill="#00f2fe", width=s // 9)
    elif nombre == "X (Twitter)":
        draw.line([(s * 0.26, s * 0.25), (s * 0.74, s * 0.75)], fill="#ffffff", width=s // 9)
        draw.line([(s * 0.74, s * 0.25), (s * 0.26, s * 0.75)], fill="#ffffff", width=s // 9)
    elif nombre == "Snapchat":
        draw.ellipse([s * 0.30, s * 0.22, s * 0.70, s * 0.68], fill="#ffffff", outline="#000000", width=s // 16)
        draw.polygon([(s * 0.24, s * 0.74), (s * 0.76, s * 0.74), (s * 0.66, s * 0.52), (s * 0.34, s * 0.52)], fill="#ffffff")
    elif nombre == "Spotify":
        for idx, offset in enumerate([0.32, 0.47, 0.62]):
            ancho = max(4, (s // 10) - idx * 2)
            draw.arc([s * 0.22, s * offset, s * 0.78, s * (offset + 0.35)], start=205, end=335, fill="#080a0f", width=ancho)
    elif nombre == "Pinterest":
        draw.line([(s * 0.38, s * 0.25), (s * 0.38, s * 0.78)], fill="#ffffff", width=s // 8)
        draw.ellipse([s * 0.34, s * 0.23, s * 0.74, s * 0.58], outline="#ffffff", width=s // 8)
    elif nombre == "SoundCloud":
        draw.ellipse([s * 0.36, s * 0.32, s * 0.72, s * 0.68], fill="#ffffff")
        draw.ellipse([s * 0.52, s * 0.44, s * 0.84, s * 0.72], fill="#ffffff")
        draw.rectangle([s * 0.22, s * 0.45, s * 0.74, s * 0.72], fill="#ffffff")

    return ImageTk.PhotoImage(img.resize((size, size), Image.Resampling.LANCZOS))


def limpiar_y_normalizar_url(url):
    url = url.strip()
    if "youtube.com/watch" in url:
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        if "v" in qs:
            return f"https://www.youtube.com/watch?v={qs['v'][0]}"

    if any(c in url.lower() for c in ["pin.it/", "vm.tiktok.com/", "vt.tiktok.com/", "on.soundcloud.com/", "t.co/", "fb.watch/"]):
        try:
            resp = requests.get(url, headers=HEADERS_NAVEGADOR, allow_redirects=True, timeout=8, stream=True)
            if resp.url:
                url = resp.url
            resp.close()
        except Exception:
            pass
    return url


def detectar_plataforma_por_url(url):
    url_lower = url.lower()
    for nombre, info in PLATAFORMAS.items():
        if any(dom in url_lower for dom in info["dominios"]):
            return nombre
    return "YouTube"


def limpiar_nombre_archivo(texto):
    limpio = re.sub(r'[\\/*?:"<>|\r\n\t]+', " ", str(texto))
    limpio = re.sub(r"\s+", " ", limpio).strip()
    return limpio[:80] if limpio else f"descarga_{int(datetime.now().timestamp())}"


def extraer_datos_spotify(url):
    titulo = "Canción de Spotify"
    artista = "Spotify"
    thumb_url = None

    try:
        oembed_url = f"https://open.spotify.com/oembed?url={url}"
        r_oe = requests.get(oembed_url, headers=HEADERS_NAVEGADOR, timeout=8)
        if r_oe.status_code == 200:
            data = r_oe.json()
            titulo = data.get("title", titulo)
            thumb_url = data.get("thumbnail_url")
    except Exception:
        pass

    try:
        resp = requests.get(url, headers=HEADERS_NAVEGADOR, timeout=8)
        texto_html = resp.text
        if titulo == "Canción de Spotify":
            t_m = re.search(r'<meta property="og:title" content="([^"]+)"', texto_html)
            if t_m:
                titulo = html.unescape(t_m.group(1))
        d_m = re.search(r'<meta property="og:description" content="([^"]+)"', texto_html)
        if d_m:
            desc = html.unescape(d_m.group(1))
            artista = desc.split("·")[0].strip() if "·" in desc else desc[:40]
        if not thumb_url:
            i_m = re.search(r'<meta property="og:image" content="([^"]+)"', texto_html)
            if i_m:
                thumb_url = html.unescape(i_m.group(1))
    except Exception:
        pass

    nombre_completo = f"{artista} - {titulo}" if artista and artista != "Spotify" and artista.lower() not in titulo.lower() else titulo
    return {
        "titulo": nombre_completo,
        "canal": artista,
        "duracion": "Spotify Oficial",
        "thumb_url": thumb_url,
        "query_audio": f"ytsearch1:{nombre_completo} official audio",
        "query_video": f"ytsearch1:{nombre_completo} official music video",
    }


def extraer_opengraph_respaldo(url, plataforma):
    resp = requests.get(url, headers=HEADERS_NAVEGADOR, timeout=10)
    texto = resp.text

    t_m = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', texto)
    i_m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', texto)
    v_m = re.search(r'<meta[^>]+property=["\']og:video(?::url|:secure_url)?["\'][^>]+content=["\']([^"\']+)["\']', texto)

    if not v_m:
        v_m = re.search(r'"(?:contentUrl|video_url|playAddr)"\s*:\s*"([^"]+\.mp4[^"]*)"', texto)

    titulo = html.unescape(t_m.group(1)).strip() if t_m else f"Video de {plataforma}"
    thumb_url = html.unescape(i_m.group(1)).strip() if i_m else None
    video_url = html.unescape(v_m.group(1)).replace("\\u002F", "/").replace("\\/", "/").strip() if v_m else None

    return {
        "titulo": titulo,
        "canal": plataforma,
        "duracion": "Multimedia",
        "thumb_url": thumb_url,
        "video_directo": video_url,
    }


def formatear_duracion(segundos):
    if not segundos:
        return "N/A"
    m, s = divmod(int(segundos), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"


class DescargaFacilApp:
    def __init__(self, root):
        self.root = root
        self.root.title("DescargaFácil Pro Multi-Plataforma | Vyntix Technology")
        self.root.geometry("1100x760")
        self.root.resizable(False, False)  # Geometría fija para evitar cualquier desplazamiento visual

        self.logo_abs_path = r"C:\Users\pc\Downloads\descargafacil\img\logo.png"
        self.carpeta_destino = os.path.join(os.path.expanduser("~"), "Downloads")
        self.archivo_historial = os.path.join(obtener_directorio_datos(), "historial_descargas.json")
        self.ruta_ffmpeg = preparar_ffmpeg_estandar()

        self.tema_actual = "Termux Hacker"
        self.plataforma_actual = "YouTube"
        self.calidad_video = "MAX"
        self.calidad_audio = "320"
        self.porcentaje_actual = 0

        self.botones_plataforma = {}
        self.botones_tema = {}
        self.botones_calidad = {}
        self.iconos_plataforma = {}
        self.logo_img = None
        self.miniatura_actual_tk = None
        self.info_actual = {}
        self.historial = []
        self.paso_ascii = 0
        self.trabajos_web = {}
        self.candado_descarga = threading.Lock()
        self.servidor_web = None

        self.configurar_estilos_treeview()
        self.construir_interfaz()
        self.cargar_historial_disco()
        self.aplicar_tema("Termux Hacker")
        self.seleccionar_plataforma("YouTube")
        self.seleccionar_calidad("MAX")
        self.animar_banner_termux()
        self.iniciar_servidor_web()

    # ================= SERVIDOR LOCAL PARA LA PÁGINA WEB =================
    def iniciar_servidor_web(self):
        app = self

        class Manejador(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass  # sin mensajes en consola

            def _cors(self):
                origen = self.headers.get("Origin")
                if origen_permitido(origen):
                    self.send_header("Access-Control-Allow-Origin", origen)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Private-Network", "true")

            def _json(self, codigo, datos):
                cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
                self.send_response(codigo)
                self._cors()
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def _origen_ok(self):
                origen = self.headers.get("Origin")
                # Sin Origin = petición directa desde esta PC (ej. comprobación de instancia)
                return origen is None or origen_permitido(origen)

            def _leer_json(self):
                largo = int(self.headers.get("Content-Length") or 0)
                if largo <= 0 or largo > 20000:
                    return {}
                try:
                    return json.loads(self.rfile.read(largo).decode("utf-8"))
                except Exception:
                    return {}

            def do_OPTIONS(self):
                self.send_response(204)
                self._cors()
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                if not self._origen_ok():
                    return self._json(403, {"error": "Origen no permitido"})
                ruta = urlparse(self.path)
                if ruta.path == "/ping":
                    return self._json(200, {"app": "DescargaFacil", "version": VERSION_APP,
                                            "carpeta": app.carpeta_destino,
                                            "ffmpeg": bool(app.ruta_ffmpeg)})
                if ruta.path == "/estado":
                    tid = (parse_qs(ruta.query).get("id") or [""])[0]
                    trabajo = app.trabajos_web.get(tid)
                    if not trabajo:
                        return self._json(404, {"error": "Descarga no encontrada"})
                    return self._json(200, trabajo)
                return self._json(404, {"error": "Ruta desconocida"})

            def do_POST(self):
                if not self._origen_ok():
                    return self._json(403, {"error": "Origen no permitido"})
                ruta = urlparse(self.path).path
                datos = self._leer_json()

                if ruta == "/descargar":
                    url = str(datos.get("url", "")).strip()
                    formato = "mp3" if datos.get("formato") == "mp3" else "mp4"
                    if not re.match(r"^https?://", url):
                        return self._json(400, {"error": "Enlace no válido"})
                    cal_v = str(datos.get("calidad_video", "MAX")).lower().replace("p", "").upper()
                    if cal_v not in ("MAX", "1080", "720", "480"):
                        cal_v = "MAX"
                    cal_a = str(datos.get("calidad_audio", "320"))
                    if cal_a not in ("320", "256", "192", "128"):
                        cal_a = "320"
                    tid = uuid.uuid4().hex[:12]
                    app.trabajos_web[tid] = {
                        "id": tid, "estado": "en_cola", "porcentaje": 0,
                        "texto": "En cola...", "formato": formato.upper(),
                        "titulo": "", "archivo": "", "carpeta": app.carpeta_destino, "error": "",
                    }
                    threading.Thread(target=app.descarga_desde_web,
                                     args=(tid, url, formato, cal_v, cal_a), daemon=True).start()
                    return self._json(200, {"id": tid})

                if ruta == "/abrir":
                    destino = str(datos.get("ruta", ""))
                    permitidas = {app.carpeta_destino}
                    for it in app.historial:
                        permitidas.add(it.get("archivo", ""))
                        permitidas.add(it.get("carpeta", ""))
                    for t in app.trabajos_web.values():
                        permitidas.add(t.get("archivo", ""))
                        permitidas.add(t.get("carpeta", ""))
                    permitidas.discard("")
                    # Solo abre archivos/carpetas que este programa descargó (seguridad)
                    if destino in permitidas and os.path.exists(destino):
                        try:
                            os.startfile(destino)
                            return self._json(200, {"ok": True})
                        except Exception as e:
                            return self._json(500, {"error": str(e)})
                    return self._json(404, {"error": "Archivo no encontrado"})

                if ruta == "/mostrar":
                    app.root.after(0, app.traer_al_frente)
                    return self._json(200, {"ok": True})

                return self._json(404, {"error": "Ruta desconocida"})

        try:
            self.servidor_web = ThreadingHTTPServer(("127.0.0.1", PUERTO_WEB), Manejador)
            self.servidor_web.daemon_threads = True
            threading.Thread(target=self.servidor_web.serve_forever, daemon=True).start()
            self.lbl_estado.config(text="Motor listo • Conectado con la página web")
        except OSError:
            self.lbl_estado.config(text="Motor listo (puerto web ocupado: la página no podrá conectarse)")

    def traer_al_frente(self):
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(300, lambda: self.root.attributes("-topmost", False))
        except Exception:
            pass

    def descarga_desde_web(self, tid, url, formato, cal_v, cal_a):
        trabajo = self.trabajos_web[tid]

        def hook(d):
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                hecho = d.get("downloaded_bytes", 0)
                vel = d.get("speed") or 0
                if total > 0:
                    trabajo["porcentaje"] = max(1, min(99, int(hecho / total * 100)))
                    trabajo["texto"] = (f"Descargando {formato.upper()} "
                                        f"({vel / 1048576:.2f} MB/s - {total / 1048576:.1f} MB)...")
            elif d["status"] == "finished":
                trabajo["porcentaje"] = 99
                trabajo["texto"] = "Procesando con FFmpeg..."
            self.hook_progreso(d)

        with self.candado_descarga:  # una descarga a la vez, las demás esperan en cola
            trabajo["estado"] = "descargando"
            trabajo["texto"] = "Iniciando descarga..."
            self.root.after(0, lambda: self.entry_url.delete(0, tk.END))
            self.root.after(0, lambda: self.entry_url.insert(0, url))
            self.root.after(0, lambda: self.btn_mp4.config(state="disabled"))
            self.root.after(0, lambda: self.btn_mp3.config(state="disabled"))
            self.root.after(0, self.actualizar_ui_progreso, 1, f"[WEB] Iniciando {formato.upper()}...")
            try:
                item = self.realizar_descarga(url, formato, cal_v, cal_a, hook)
                trabajo.update({
                    "estado": "listo", "porcentaje": 100,
                    "texto": "¡Descarga completada!",
                    "titulo": item["titulo"], "archivo": item["archivo"], "carpeta": item["carpeta"],
                })
                self.root.after(0, self.agregar_al_historial, item)
                self.root.after(0, self.actualizar_ui_progreso, 100, f"[WEB] ¡{formato.upper()} descargado al 100%!")
            except Exception as e:
                trabajo.update({"estado": "error", "texto": "Error en la descarga", "error": str(e)[:300]})
                self.root.after(0, self.actualizar_ui_progreso, 0, "[WEB] Error durante la descarga")
            finally:
                self.root.after(0, lambda: self.btn_mp4.config(state="normal"))
                self.root.after(0, lambda: self.btn_mp3.config(state="normal"))

    def configurar_estilos_treeview(self):
        self.style = ttk.Style()
        self.style.theme_use("clam")
        # Elimina el borde blanco nativo de Treeview de forma permanente
        self.style.layout("Historial.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        self.style.configure(
            "Historial.Treeview",
            borderwidth=0,
            relief="flat",
            rowheight=30,
            font=("Segoe UI", 9)
        )
        self.style.configure(
            "Historial.Treeview.Heading",
            borderwidth=0,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            padding=(6, 6)
        )

    def construir_interfaz(self):
        # ================= 1. BARRA SUPERIOR (ALTURA FIJA 38px) =================
        self.frame_top_bar = tk.Frame(self.root, height=38, bd=0, highlightthickness=0)
        self.frame_top_bar.pack(side="top", fill="x", padx=20, pady=(8, 0))
        self.frame_top_bar.pack_propagate(False)

        self.lbl_prompt_top = tk.Label(
            self.frame_top_bar,
            text=">_ root@vyntix:~# ./descargafacil --pro-engine",
            font=("Consolas", 9, "bold")
        )
        self.lbl_prompt_top.pack(side="left", pady=6)

        self.frame_temas = tk.Frame(self.frame_top_bar, bd=0, highlightthickness=0)
        self.frame_temas.pack(side="right", pady=4)

        self.lbl_tema_txt = tk.Label(
            self.frame_temas, text="DISEÑO:", font=("Segoe UI", 8, "bold")
        )
        self.lbl_tema_txt.pack(side="left", padx=(0, 6))

        for nombre_tema in TEMAS:
            btn_t = tk.Button(
                self.frame_temas, text=nombre_tema, font=("Segoe UI", 8, "bold"),
                relief="flat", bd=0, highlightthickness=0, padx=10, pady=4,
                cursor="hand2", command=lambda t=nombre_tema: self.aplicar_tema(t)
            )
            btn_t.pack(side="left", padx=2)
            self.botones_tema[nombre_tema] = btn_t

        # ================= 2. PIE DE PÁGINA (ALTURA FIJA 28px) =================
        self.frame_footer = tk.Frame(self.root, height=28, bd=0, highlightthickness=0)
        self.frame_footer.pack(side="bottom", fill="x")
        self.frame_footer.pack_propagate(False)

        self.lbl_footer = tk.Label(
            self.frame_footer,
            text="CREATED BY: VYNTIX TECHNOLOGY 2026 COPYRIGHT",
            font=("Consolas", 8, "bold")
        )
        self.lbl_footer.pack(expand=True)

        # ================= 3. CONTENEDOR CENTRAL BLOQUEADO =================
        self.contenedor = tk.Frame(self.root, bd=0, highlightthickness=0)
        self.contenedor.pack(side="top", fill="both", expand=True, padx=20, pady=8)
        self.contenedor.pack_propagate(False)

        # --- COLUMNA IZQUIERDA (ANCHO FIJO 570px - CERO MOVIMIENTO) ---
        self.col_izq = tk.Frame(self.contenedor, width=570, bd=0, highlightthickness=0)
        self.col_izq.pack(side="left", fill="y", padx=(0, 14))
        self.col_izq.pack_propagate(False)

        # A. Cabecera con Logo y Banner Termux ASCII (Altura fija 136px)
        self.frame_header = tk.Frame(self.col_izq, height=136, bd=0, highlightthickness=0)
        self.frame_header.pack(fill="x", pady=(0, 4))
        self.frame_header.pack_propagate(False)

        ruta_logo = obtener_ruta_recurso("logo.png", self.logo_abs_path)
        self.lbl_logo = None
        if os.path.exists(ruta_logo):
            try:
                img = Image.open(ruta_logo)
                img.thumbnail((54, 54), Image.Resampling.LANCZOS)
                self.logo_img = ImageTk.PhotoImage(img)
                self.lbl_logo = tk.Label(self.frame_header, image=self.logo_img, bd=0)
                self.lbl_logo.pack(pady=(0, 2))
                self.root.iconphoto(False, self.logo_img)
            except Exception:
                pass

        self.canvas_ascii = tk.Canvas(
            self.frame_header, width=560, height=76, bd=0, highlightthickness=0
        )
        self.canvas_ascii.pack()

        # B. Selector 3x3 de las 9 Plataformas (Altura fija 122px)
        self.frame_plat = tk.Frame(self.col_izq, height=122, bd=0, highlightthickness=0)
        self.frame_plat.pack(fill="x", pady=(2, 4))
        self.frame_plat.pack_propagate(False)

        self.lbl_sel_plat = tk.Label(
            self.frame_plat, text="PLATAFORMA ACTIVA (AUTO-DETECCIÓN INTELIGENTE):",
            font=("Segoe UI", 8, "bold")
        )
        self.lbl_sel_plat.pack(anchor="w", pady=(0, 3))

        self.grid_plat = tk.Frame(self.frame_plat, height=98, bd=0, highlightthickness=0)
        self.grid_plat.pack(fill="x")
        self.grid_plat.grid_propagate(False)

        for idx, nombre in enumerate(PLATAFORMAS.keys()):
            fila, col = divmod(idx, 3)
            self.grid_plat.columnconfigure(col, weight=1, uniform="col3x3")
            self.grid_plat.rowconfigure(fila, weight=1, uniform="row3x3")

            icono = generar_icono_plataforma(nombre, size=17)
            self.iconos_plataforma[nombre] = icono

            btn = tk.Button(
                self.grid_plat, text=f"  {nombre}", image=icono, compound="left",
                font=("Segoe UI", 9, "bold"), relief="flat", bd=0, highlightthickness=0,
                anchor="w", padx=10, cursor="hand2",
                command=lambda n=nombre: self.seleccionar_plataforma(n)
            )
            btn.grid(row=fila, column=col, sticky="nsew", padx=2, pady=2)
            self.botones_plataforma[nombre] = btn

        # C. Barra de Enlace con Botones Pegar, Limpiar y Detectar (Altura fija 40px)
        self.frame_input = tk.Frame(self.col_izq, height=40, bd=0, highlightthickness=0)
        self.frame_input.pack(fill="x", pady=4)
        self.frame_input.pack_propagate(False)

        self.entry_url = tk.Entry(
            self.frame_input, font=("Segoe UI", 10), relief="flat", bd=0, highlightthickness=0
        )
        self.entry_url.pack(side="left", fill="both", expand=True, padx=(12, 6), pady=6)
        self.entry_url.bind("<Return>", lambda e: self.iniciar_deteccion())
        self.entry_url.bind("<KeyRelease>", self.auto_detectar_plataforma_input)

        self.btn_limpiar = tk.Button(
            self.frame_input, text="✖", font=("Segoe UI", 9, "bold"),
            relief="flat", bd=0, highlightthickness=0, width=3,
            cursor="hand2", command=self.limpiar_campo_url
        )
        self.btn_limpiar.pack(side="right", fill="y", padx=(2, 4), pady=4)

        self.btn_detectar = tk.Button(
            self.frame_input, text="🔍 Detectar", font=("Segoe UI", 9, "bold"),
            relief="flat", bd=0, highlightthickness=0, padx=14,
            cursor="hand2", command=self.iniciar_deteccion
        )
        self.btn_detectar.pack(side="right", fill="y", padx=2, pady=4)

        self.btn_pegar = tk.Button(
            self.frame_input, text="📋 Pegar", font=("Segoe UI", 9, "bold"),
            relief="flat", bd=0, highlightthickness=0, padx=10,
            cursor="hand2", command=self.pegar_portapapeles
        )
        self.btn_pegar.pack(side="right", fill="y", padx=2, pady=4)

        # D. Tarjeta de Vista Previa Horizontal Profesional (Altura fija 145px)
        self.card_preview = tk.Frame(self.col_izq, height=145, bd=0, highlightthickness=0)
        self.card_preview.pack(fill="x", pady=4)
        self.card_preview.pack_propagate(False)

        self.frame_thumb_box = tk.Frame(self.card_preview, width=220, height=125, bd=0, highlightthickness=0)
        self.frame_thumb_box.pack(side="left", padx=10, pady=10)
        self.frame_thumb_box.pack_propagate(False)

        self.lbl_miniatura = tk.Label(
            self.frame_thumb_box, text="SIN MINIATURA",
            font=("Consolas", 8, "bold"), bd=0
        )
        self.lbl_miniatura.pack(fill="both", expand=True)

        self.frame_info_box = tk.Frame(self.card_preview, bd=0, highlightthickness=0)
        self.frame_info_box.pack(side="left", fill="both", expand=True, padx=(4, 12), pady=12)
        self.frame_info_box.pack_propagate(False)

        self.lbl_badge_plat = tk.Label(
            self.frame_info_box, text="PLATAFORMA: YOUTUBE",
            font=("Consolas", 8, "bold"), anchor="w"
        )
        self.lbl_badge_plat.pack(fill="x", pady=(0, 4))

        self.lbl_titulo = tk.Label(
            self.frame_info_box,
            text="Pega un enlace o usa el botón 'Pegar' para detectar el video o canción automáticamente.",
            font=("Segoe UI", 9, "bold"), wraplength=310, justify="left", anchor="w"
        )
        self.lbl_titulo.pack(fill="x", pady=(0, 6))

        self.lbl_meta = tk.Label(
            self.frame_info_box, text="Autor: --\nDuración: --   •   Estado: Listo",
            font=("Segoe UI", 8), justify="left", anchor="w"
        )
        self.lbl_meta.pack(fill="x")

        # E. Selector de Calidad de Descarga (Altura fija 36px)
        self.frame_calidad = tk.Frame(self.col_izq, height=36, bd=0, highlightthickness=0)
        self.frame_calidad.pack(fill="x", pady=3)
        self.frame_calidad.pack_propagate(False)

        self.lbl_calidad_txt = tk.Label(
            self.frame_calidad, text="CALIDAD / RESOLUCIÓN:",
            font=("Segoe UI", 8, "bold")
        )
        self.lbl_calidad_txt.pack(side="left", padx=(8, 8))

        opciones_calidad = [
            ("MAX (Mejor)", "MAX"),
            ("1080p FHD", "1080"),
            ("720p HD", "720"),
            ("480p SD", "480"),
        ]
        for etiqueta, valor in opciones_calidad:
            btn_c = tk.Button(
                self.frame_calidad, text=etiqueta, font=("Segoe UI", 8, "bold"),
                relief="flat", bd=0, highlightthickness=0, padx=10,
                cursor="hand2", command=lambda v=valor: self.seleccionar_calidad(v)
            )
            btn_c.pack(side="left", fill="y", padx=2, pady=4)
            self.botones_calidad[valor] = btn_c

        # F. Barra de Progreso Canvas Personalizada (1% - 100%, Altura fija 46px)
        self.frame_prog = tk.Frame(self.col_izq, height=46, bd=0, highlightthickness=0)
        self.frame_prog.pack(fill="x", pady=3)
        self.frame_prog.pack_propagate(False)

        self.sub_prog = tk.Frame(self.frame_prog, height=22, bd=0, highlightthickness=0)
        self.sub_prog.pack(fill="x")
        self.sub_prog.pack_propagate(False)

        self.lbl_estado = tk.Label(
            self.sub_prog, text="Motor listo (FFmpeg integrado activo)", font=("Segoe UI", 8, "bold")
        )
        self.lbl_estado.pack(side="left")

        self.lbl_porcentaje = tk.Label(
            self.sub_prog, text="0%", font=("Consolas", 11, "bold")
        )
        self.lbl_porcentaje.pack(side="right")

        self.canvas_progreso = tk.Canvas(
            self.frame_prog, width=570, height=12, bd=0, highlightthickness=0
        )
        self.canvas_progreso.pack(fill="x", pady=(4, 0))

        # G. Botones Principales: DESCARGAR MP4 y DESCARGAR MP3 (Altura fija 44px)
        self.frame_dl_btns = tk.Frame(self.col_izq, height=44, bd=0, highlightthickness=0)
        self.frame_dl_btns.pack(fill="x", pady=4)
        self.frame_dl_btns.pack_propagate(False)

        self.btn_mp4 = tk.Button(
            self.frame_dl_btns, text="⬇ DESCARGAR MP4 (VIDEO)", font=("Segoe UI", 10, "bold"),
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            command=lambda: self.iniciar_descarga("mp4")
        )
        self.btn_mp4.pack(side="left", fill="both", expand=True, padx=(0, 5))

        self.btn_mp3 = tk.Button(
            self.frame_dl_btns, text="🎵 DESCARGAR MP3 (AUDIO 320k)", font=("Segoe UI", 10, "bold"),
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            command=lambda: self.iniciar_descarga("mp3")
        )
        self.btn_mp3.pack(side="right", fill="both", expand=True, padx=(5, 0))

        # H. Botones de Carpeta Debajo: SELECCIONAR CARPETA y MOSTRAR CARPETA (Altura fija 70px)
        self.frame_folder_btns = tk.Frame(self.col_izq, height=70, bd=0, highlightthickness=0)
        self.frame_folder_btns.pack(fill="x", pady=(2, 0))
        self.frame_folder_btns.pack_propagate(False)

        self.btn_sel_carpeta = tk.Button(
            self.frame_folder_btns, text="📁 SELECCIONAR CARPETA DE GUARDADO", font=("Segoe UI", 9, "bold"),
            relief="flat", bd=0, highlightthickness=0, height=1, cursor="hand2",
            command=self.seleccionar_carpeta
        )
        self.btn_sel_carpeta.pack(fill="x", ipady=5, pady=(0, 4))

        self.btn_mostrar_carpeta = tk.Button(
            self.frame_folder_btns, text=f"📂 MOSTRAR CARPETA ({self.carpeta_destino})", font=("Segoe UI", 9, "bold"),
            relief="flat", bd=0, highlightthickness=0, height=1, cursor="hand2",
            command=self.mostrar_carpeta
        )
        self.btn_mostrar_carpeta.pack(fill="x", ipady=5)

        # --- COLUMNA DERECHA: HISTORIAL COMPLETO + ACCIONES (ANCHO FIJO 476px) ---
        self.col_der = tk.Frame(self.contenedor, width=476, bd=0, highlightthickness=0)
        self.col_der.pack(side="right", fill="y")
        self.col_der.pack_propagate(False)

        self.header_hist = tk.Frame(self.col_der, height=36, bd=0, highlightthickness=0)
        self.header_hist.pack(fill="x", padx=14, pady=(10, 4))
        self.header_hist.pack_propagate(False)

        self.lbl_hist_title = tk.Label(
            self.header_hist, text="HISTORIAL DE DESCARGAS",
            font=("Segoe UI", 10, "bold")
        )
        self.lbl_hist_title.pack(side="left")

        self.lbl_contador_hist = tk.Label(
            self.header_hist, text="Total: 0 archivos",
            font=("Consolas", 8, "bold")
        )
        self.lbl_contador_hist.pack(side="right")

        # Tabla Treeview bloqueada sin bordes blancos
        self.frame_tree = tk.Frame(self.col_der, height=430, bd=0, highlightthickness=0)
        self.frame_tree.pack(fill="x", padx=14, pady=4)
        self.frame_tree.pack_propagate(False)

        columnas = ("hora", "plataforma", "formato", "titulo")
        self.tree_historial = ttk.Treeview(
            self.frame_tree, columns=columnas, show="headings",
            style="Historial.Treeview", selectmode="browse"
        )
        self.tree_historial.heading("hora", text="Hora")
        self.tree_historial.heading("plataforma", text="Red")
        self.tree_historial.heading("formato", text="Tipo")
        self.tree_historial.heading("titulo", text="Canción / Video Descargado")

        self.tree_historial.column("hora", width=65, anchor="center", stretch=False)
        self.tree_historial.column("plataforma", width=80, anchor="center", stretch=False)
        self.tree_historial.column("formato", width=55, anchor="center", stretch=False)
        self.tree_historial.column("titulo", width=240, anchor="w", stretch=True)

        self.tree_historial.pack(fill="both", expand=True)
        self.tree_historial.bind("<<TreeviewSelect>>", self.al_seleccionar_historial)
        self.tree_historial.bind("<Double-1>", lambda e: self.reproducir_seleccionado())

        # Ficha técnica del archivo seleccionado (Altura fija 105px)
        self.frame_detalle_hist = tk.Frame(self.col_der, height=105, bd=0, highlightthickness=0)
        self.frame_detalle_hist.pack(fill="x", padx=14, pady=6)
        self.frame_detalle_hist.pack_propagate(False)

        self.lbl_hist_detalle = tk.Label(
            self.frame_detalle_hist,
            text="Haz clic en cualquier elemento descargado para ver su miniatura,\nautor, hora exacta, calidad y ruta completa en disco.",
            font=("Segoe UI", 8), justify="left", anchor="w", wraplength=425
        )
        self.lbl_hist_detalle.pack(fill="both", expand=True, padx=10, pady=8)

        # Botones de acción rápida del Historial (Altura fija 38px)
        self.frame_acciones_hist = tk.Frame(self.col_der, height=38, bd=0, highlightthickness=0)
        self.frame_acciones_hist.pack(fill="x", padx=14, pady=(2, 10))
        self.frame_acciones_hist.pack_propagate(False)

        self.btn_reproducir = tk.Button(
            self.frame_acciones_hist, text="▶ Reproducir Archivo", font=("Segoe UI", 8, "bold"),
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            command=self.reproducir_seleccionado
        )
        self.btn_reproducir.pack(side="left", fill="both", expand=True, padx=(0, 4))

        self.btn_abrir_ubicacion = tk.Button(
            self.frame_acciones_hist, text="📂 Ver en Carpeta", font=("Segoe UI", 8, "bold"),
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            command=self.abrir_carpeta_seleccionado
        )
        self.btn_abrir_ubicacion.pack(side="left", fill="both", expand=True, padx=4)

        self.btn_limpiar_hist = tk.Button(
            self.frame_acciones_hist, text="🗑 Limpiar Lista", font=("Segoe UI", 8, "bold"),
            relief="flat", bd=0, highlightthickness=0, cursor="hand2",
            command=self.limpiar_historial
        )
        self.btn_limpiar_hist.pack(side="right", fill="both", expand=True, padx=(4, 0))

    def dibujar_barra_progreso(self, porcentaje):
        """Dibuja la barra de progreso en Canvas sin provocar recálculos de tamaño en Tkinter."""
        self.porcentaje_actual = max(0, min(100, int(porcentaje)))
        self.canvas_progreso.delete("all")
        t = TEMAS[self.tema_actual]

        ancho_total = 570
        alto = 12
        self.canvas_progreso.create_rectangle(0, 0, ancho_total, alto, fill=t["bg_card"], width=0)

        if self.porcentaje_actual > 0:
            ancho_lleno = int((self.porcentaje_actual / 100.0) * ancho_total)
            self.canvas_progreso.create_rectangle(0, 0, ancho_lleno, alto, fill=t["bar_color"], width=0)

    def aplicar_tema(self, nombre_tema):
        """Cambia colores instantáneamente sin mover ningún widget de lugar."""
        self.tema_actual = nombre_tema
        t = TEMAS[nombre_tema]

        self.root.configure(bg=t["bg_main"])
        self.frame_top_bar.configure(bg=t["bg_main"])
        self.frame_temas.configure(bg=t["bg_main"])
        self.lbl_prompt_top.configure(bg=t["bg_main"], fg=t["bar_color"])
        self.lbl_tema_txt.configure(bg=t["bg_main"], fg=t["fg_muted"])

        for n_t, btn_t in self.botones_tema.items():
            if n_t == nombre_tema:
                btn_t.configure(bg=t["accent_mp4"], fg="#ffffff")
            else:
                btn_t.configure(bg=t["bg_card"], fg=t["fg_muted"])

        self.contenedor.configure(bg=t["bg_main"])
        self.col_izq.configure(bg=t["bg_main"])
        self.frame_header.configure(bg=t["bg_main"])
        if self.lbl_logo:
            self.lbl_logo.configure(bg=t["bg_main"])
        self.canvas_ascii.configure(bg=t["bg_main"])

        self.frame_plat.configure(bg=t["bg_main"])
        self.lbl_sel_plat.configure(bg=t["bg_main"], fg=t["fg_muted"])
        self.grid_plat.configure(bg=t["bg_main"])

        self.frame_input.configure(bg=t["bg_card"])
        self.entry_url.configure(bg=t["bg_card"], fg=t["fg_text"], insertbackground=t["bar_color"])
        self.btn_pegar.configure(bg=t["bg_sub"], fg=t["fg_text"], activebackground=t["accent_mp4"], activeforeground="#ffffff")
        self.btn_detectar.configure(bg=t["accent_mp4"], fg="#ffffff", activebackground=t["accent_mp3"], activeforeground="#000000")
        self.btn_limpiar.configure(bg=t["bg_sub"], fg=t["fg_muted"], activebackground="#ff1e42", activeforeground="#ffffff")

        self.card_preview.configure(bg=t["bg_card"])
        self.frame_thumb_box.configure(bg=t["bg_sub"])
        self.lbl_miniatura.configure(bg=t["bg_sub"], fg=t["fg_muted"])
        self.frame_info_box.configure(bg=t["bg_card"])
        self.lbl_badge_plat.configure(bg=t["bg_card"], fg=t["bar_color"])
        self.lbl_titulo.configure(bg=t["bg_card"], fg=t["fg_text"])
        self.lbl_meta.configure(bg=t["bg_card"], fg=t["fg_muted"])

        self.frame_calidad.configure(bg=t["bg_card"])
        self.lbl_calidad_txt.configure(bg=t["bg_card"], fg=t["fg_muted"])

        self.frame_prog.configure(bg=t["bg_main"])
        self.sub_prog.configure(bg=t["bg_main"])
        self.lbl_estado.configure(bg=t["bg_main"], fg=t["fg_muted"])
        self.lbl_porcentaje.configure(bg=t["bg_main"], fg=t["bar_color"])
        self.canvas_progreso.configure(bg=t["bg_main"])
        self.dibujar_barra_progreso(self.porcentaje_actual)

        self.frame_dl_btns.configure(bg=t["bg_main"])
        fg_mp4 = "#080a0f" if t["accent_mp4"] in ("#00f0ff", "#00e676") else "#ffffff"
        fg_mp3 = "#080a0f" if t["accent_mp3"] in ("#00f0ff", "#00e676", "#ff9f1c") else "#ffffff"
        self.btn_mp4.configure(bg=t["accent_mp4"], fg=fg_mp4, activebackground=t["accent_mp4"])
        self.btn_mp3.configure(bg=t["accent_mp3"], fg=fg_mp3, activebackground=t["accent_mp3"])

        self.frame_folder_btns.configure(bg=t["bg_main"])
        self.btn_sel_carpeta.configure(bg=t["bg_sub"], fg=t["fg_text"], activebackground=t["bg_card"])
        self.btn_mostrar_carpeta.configure(bg=t["bg_card"], fg=t["fg_muted"], activebackground=t["bg_sub"])

        self.col_der.configure(bg=t["bg_card"])
        self.header_hist.configure(bg=t["bg_card"])
        self.lbl_hist_title.configure(bg=t["bg_card"], fg=t["fg_text"])
        self.lbl_contador_hist.configure(bg=t["bg_card"], fg=t["bar_color"])
        self.frame_tree.configure(bg=t["bg_card"])
        self.frame_detalle_hist.configure(bg=t["bg_sub"])
        self.lbl_hist_detalle.configure(bg=t["bg_sub"], fg=t["fg_text"])

        self.frame_acciones_hist.configure(bg=t["bg_card"])
        self.btn_reproducir.configure(bg=t["accent_mp4"], fg=fg_mp4)
        self.btn_abrir_ubicacion.configure(bg=t["bg_sub"], fg=t["fg_text"])
        self.btn_limpiar_hist.configure(bg=t["bg_sub"], fg=t["fg_muted"])

        self.frame_footer.configure(bg=t["bg_footer"])
        self.lbl_footer.configure(bg=t["bg_footer"], fg=t["fg_muted"])

        self.style.configure(
            "Historial.Treeview",
            background=t["bg_card"],
            foreground=t["fg_text"],
            fieldbackground=t["bg_card"],
        )
        self.style.configure(
            "Historial.Treeview.Heading",
            background=t["bg_sub"],
            foreground=t["fg_muted"],
        )
        self.style.map(
            "Historial.Treeview",
            background=[("selected", t["accent_mp4"])],
            foreground=[("selected", "#ffffff")],
        )
        self.style.map(
            "Historial.Treeview.Heading",
            background=[("active", t["bg_sub"])],
        )

        self.seleccionar_plataforma(self.plataforma_actual)
        self.seleccionar_calidad(self.calidad_video)

    def animar_banner_termux(self):
        self.canvas_ascii.delete("all")
        t = TEMAS[self.tema_actual]
        colores = t["ascii_colors"]

        for idx, linea in enumerate(ASCII_BANNER):
            color_linea = colores[(idx + (self.paso_ascii // 3)) % len(colores)]
            self.canvas_ascii.create_text(
                280, 9 + idx * 11,
                text=linea,
                fill=color_linea,
                font=("Consolas", 7, "bold"),
                anchor="center"
            )

        cursor = "█" if (self.paso_ascii % 6) < 3 else " "
        estado_ffmpeg = "FFMPEG: OK" if self.ruta_ffmpeg else "FFMPEG: DIRECT"
        texto_consola = f"[ VYNTIX TERMUX ENGINE v3.0 ] :: {estado_ffmpeg} :: READY {cursor}"
        self.canvas_ascii.create_text(
            280, 67,
            text=texto_consola,
            fill=t["bar_color"],
            font=("Consolas", 8, "bold"),
            anchor="center"
        )

        self.paso_ascii += 1
        self.root.after(120, self.animar_banner_termux)

    def seleccionar_plataforma(self, nombre):
        if nombre not in PLATAFORMAS:
            nombre = "YouTube"
        self.plataforma_actual = nombre
        t = TEMAS[self.tema_actual]
        for plat, btn in self.botones_plataforma.items():
            if plat == nombre:
                btn.config(bg=PLATAFORMAS[nombre]["color"], fg=PLATAFORMAS[nombre]["fg"])
            else:
                btn.config(bg=t["bg_card"], fg=t["fg_muted"])
        self.lbl_badge_plat.config(text=f"PLATAFORMA ACTIVA: {nombre.upper()}")

    def seleccionar_calidad(self, valor):
        self.calidad_video = valor
        t = TEMAS[self.tema_actual]
        for val, btn in self.botones_calidad.items():
            if val == valor:
                btn.config(bg=t["accent_mp4"], fg="#ffffff")
            else:
                btn.config(bg=t["bg_sub"], fg=t["fg_muted"])

    def pegar_portapapeles(self):
        try:
            texto = self.root.clipboard_get().strip()
            if texto:
                self.entry_url.delete(0, tk.END)
                self.entry_url.insert(0, texto)
                self.auto_detectar_plataforma_input()
                self.iniciar_deteccion()
        except Exception:
            pass

    def limpiar_campo_url(self):
        self.entry_url.delete(0, tk.END)
        self.lbl_estado.config(text="Campo limpiado. Listo para nuevo enlace.")

    def auto_detectar_plataforma_input(self, event=None):
        url = self.entry_url.get().strip()
        if url:
            plat = detectar_plataforma_por_url(url)
            self.seleccionar_plataforma(plat)

    def seleccionar_carpeta(self):
        carpeta = filedialog.askdirectory(initialdir=self.carpeta_destino)
        if carpeta:
            self.carpeta_destino = os.path.normpath(carpeta)
            texto_corto = self.carpeta_destino if len(self.carpeta_destino) < 42 else "..." + self.carpeta_destino[-39:]
            self.btn_mostrar_carpeta.config(text=f"📂 MOSTRAR CARPETA ({texto_corto})")

    def mostrar_carpeta(self):
        if os.path.exists(self.carpeta_destino):
            os.startfile(self.carpeta_destino)
        else:
            messagebox.showwarning("Aviso", "La carpeta seleccionada no existe.")

    def iniciar_deteccion(self):
        url_raw = self.entry_url.get().strip()
        if not url_raw:
            messagebox.showwarning("Aviso", "Pega un enlace primero.")
            return
        self.btn_detectar.config(state="disabled", text="⏳...")
        self.lbl_estado.config(text="Analizando enlace y extrayendo miniatura...")
        threading.Thread(target=self.obtener_metadatos, args=(url_raw,), daemon=True).start()

    def obtener_metadatos(self, url_raw):
        try:
            url = limpiar_y_normalizar_url(url_raw)
            plataforma = detectar_plataforma_por_url(url)
            self.root.after(0, self.seleccionar_plataforma, plataforma)

            if plataforma == "Spotify":
                sp_info = extraer_datos_spotify(url)
                datos = {
                    "url": url,
                    "plataforma": "Spotify",
                    "titulo": sp_info["titulo"],
                    "canal": sp_info["canal"],
                    "duracion": sp_info["duracion"],
                    "thumb_url": sp_info["thumb_url"],
                    "img_tk": None
                }
            else:
                try:
                    ydl_opts = {
                        "quiet": True,
                        "no_warnings": True,
                        "noplaylist": True,
                        "http_headers": HEADERS_NAVEGADOR,
                        "nocheckcertificate": True,
                    }
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        info = ydl.extract_info(url, download=False)
                        if "entries" in info and info["entries"]:
                            info = info["entries"][0]

                    datos = {
                        "url": url,
                        "plataforma": plataforma,
                        "titulo": info.get("title") or info.get("description") or f"Video de {plataforma}",
                        "canal": info.get("uploader") or info.get("creator") or plataforma,
                        "duracion": formatear_duracion(info.get("duration")),
                        "thumb_url": info.get("thumbnail"),
                        "img_tk": None
                    }
                except Exception:
                    og = extraer_opengraph_respaldo(url, plataforma)
                    datos = {
                        "url": url,
                        "plataforma": plataforma,
                        "titulo": og["titulo"],
                        "canal": og["canal"],
                        "duracion": og["duracion"],
                        "thumb_url": og["thumb_url"],
                        "img_tk": None
                    }

            if datos["thumb_url"]:
                try:
                    resp = requests.get(datos["thumb_url"], headers=HEADERS_NAVEGADOR, timeout=10)
                    img_pil = Image.open(BytesIO(resp.content))
                    img_pil.thumbnail((220, 125), Image.Resampling.LANCZOS)
                    datos["img_tk"] = ImageTk.PhotoImage(img_pil)
                except Exception:
                    pass

            self.info_actual = datos
            self.root.after(0, self.mostrar_en_preview, datos)
            self.root.after(0, lambda: self.lbl_estado.config(text=f"Listo para descargar desde {plataforma}"))
        except Exception as e:
            self.root.after(0, lambda: messagebox.showerror("Error", f"No se pudo detectar el enlace:\n{e}"))
            self.root.after(0, lambda: self.lbl_estado.config(text="Error al detectar enlace"))
        finally:
            self.root.after(0, lambda: self.btn_detectar.config(state="normal", text="🔍 Detectar"))

    def mostrar_en_preview(self, datos):
        titulo = datos["titulo"].replace("\n", " ").strip()
        if len(titulo) > 85:
            titulo = titulo[:82] + "..."
        plat = datos.get("plataforma", self.plataforma_actual)
        self.lbl_badge_plat.config(text=f"PLATAFORMA: {plat.upper()}")
        self.lbl_titulo.config(text=titulo)
        self.lbl_meta.config(
            text=f"Autor: {datos['canal']}\nDuración: {datos['duracion']}   •   Calidad: {self.calidad_video}"
        )

        if datos.get("img_tk"):
            self.miniatura_actual_tk = datos["img_tk"]
            self.lbl_miniatura.config(image=self.miniatura_actual_tk, text="")
        else:
            self.lbl_miniatura.config(image="", text="VISTA PREVIA\nLISTA")

    def iniciar_descarga(self, formato):
        url_raw = self.entry_url.get().strip()
        if not url_raw:
            messagebox.showwarning("Aviso", "Ingresa o pega un enlace para descargar.")
            return

        self.btn_mp4.config(state="disabled")
        self.btn_mp3.config(state="disabled")
        self.actualizar_ui_progreso(1, f"Iniciando motor de descarga {formato.upper()}...")

        threading.Thread(target=self.proceso_descarga, args=(url_raw, formato), daemon=True).start()

    def hook_progreso(self, d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            descargado = d.get("downloaded_bytes", 0)
            vel = d.get("speed") or 0
            vel_str = f"{vel / (1024 * 1024):.2f} MB/s" if vel else "-- MB/s"

            if total > 0:
                porcentaje = int((descargado / total) * 100)
                porcentaje = max(1, min(99, porcentaje))
                mb_total = total / (1024 * 1024)
                texto = f"Descargando ({vel_str} - {mb_total:.1f} MB)..."
                self.root.after(0, self.actualizar_ui_progreso, porcentaje, texto)
        elif d["status"] == "finished":
            self.root.after(0, self.actualizar_ui_progreso, 100, "Empaquetando archivo final con FFmpeg...")

    def actualizar_ui_progreso(self, porcentaje, estado):
        self.dibujar_barra_progreso(porcentaje)
        self.lbl_porcentaje.config(text=f"{porcentaje}%")
        self.lbl_estado.config(text=estado)

    def construir_opciones_ydl(self, formato, plantilla_salida, modo_respaldo=False,
                               calidad_video=None, calidad_audio=None, hook=None):
        """Configuración blindada de yt-dlp para garantizar video MP4 compatible y audio MP3 sin errores."""
        calidad_video = calidad_video or self.calidad_video
        calidad_audio = calidad_audio or self.calidad_audio
        ydl_opts = {
            "noplaylist": True,
            "progress_hooks": [hook or self.hook_progreso],
            "quiet": True,
            "no_warnings": True,
            "http_headers": HEADERS_NAVEGADOR,
            "outtmpl": plantilla_salida,
            "windowsfilenames": True,
            "trim_file_name": 80,
            "retries": 6,
            "fragment_retries": 6,
            "nocheckcertificate": True,
            "geo_bypass": True,
        }

        if self.ruta_ffmpeg:
            ydl_opts["ffmpeg_location"] = self.ruta_ffmpeg

        if formato == "mp4":
            # Prioriza códec H.264 (avc1) + AAC (m4a) para que Windows reproduzca video y sonido en TikTok, IG, YT, etc.
            ydl_opts["format_sort"] = ["vcodec:h264", "res", "ext:mp4:m4a"]
            limite_res = f"[height<={calidad_video}]" if calidad_video != "MAX" else ""

            if modo_respaldo or not self.ruta_ffmpeg:
                ydl_opts["format"] = f"best{limite_res}[ext=mp4]/best{limite_res}/best"
            else:
                ydl_opts["format"] = (
                    f"bestvideo{limite_res}[ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo{limite_res}+bestaudio/"
                    f"best{limite_res}[ext=mp4]/best"
                )
                ydl_opts["merge_output_format"] = "mp4"
        else:
            if self.ruta_ffmpeg and not modo_respaldo:
                ydl_opts["format"] = "bestaudio/best"
                ydl_opts["postprocessors"] = [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": calidad_audio,
                }]
            else:
                base_sin_ext = os.path.splitext(plantilla_salida)[0]
                ydl_opts["outtmpl"] = base_sin_ext + ".mp3"
                ydl_opts["format"] = "bestaudio[ext=m4a]/bestaudio/best"

        return ydl_opts

    def ejecutar_extraccion_con_reintentos(self, objetivo, formato, plantilla_salida, url_original, plataforma, **opciones):
        """Intenta la descarga óptima; si una red social bloquea un formato, aplica respaldo automático."""
        # Intento 1: Descarga óptima con fusión FFmpeg
        try:
            opts1 = self.construir_opciones_ydl(formato, plantilla_salida, modo_respaldo=False, **opciones)
            with yt_dlp.YoutubeDL(opts1) as ydl:
                info = ydl.extract_info(objetivo, download=True)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                archivo_final = ydl.prepare_filename(info)
                return info, archivo_final
        except Exception:
            pass

        # Intento 2: Formato directo universal sin filtros estrictos
        try:
            opts2 = self.construir_opciones_ydl(formato, plantilla_salida, modo_respaldo=True, **opciones)
            with yt_dlp.YoutubeDL(opts2) as ydl:
                info = ydl.extract_info(objetivo, download=True)
                if "entries" in info and info["entries"]:
                    info = info["entries"][0]
                archivo_final = ydl.prepare_filename(info)
                return info, archivo_final
        except Exception:
            pass

        # Intento 3: Extracción OpenGraph directa o búsqueda equivalente
        og = extraer_opengraph_respaldo(url_original, plataforma)
        nombre_seguro = limpiar_nombre_archivo(og["titulo"])
        plantilla_og = os.path.join(self.carpeta_destino, f"{nombre_seguro}.%(ext)s")
        opts3 = self.construir_opciones_ydl(formato, plantilla_og, modo_respaldo=True, **opciones)
        objetivo_og = og.get("video_directo") or f"ytsearch1:{og['titulo']}"

        with yt_dlp.YoutubeDL(opts3) as ydl:
            info = ydl.extract_info(objetivo_og, download=True)
            if "entries" in info and info["entries"]:
                info = info["entries"][0]
            archivo_final = ydl.prepare_filename(info)
            return info, archivo_final

    def proceso_descarga(self, url_raw, formato):
        try:
            with self.candado_descarga:
                item_historial = self.realizar_descarga(url_raw, formato, self.calidad_video, self.calidad_audio)
            self.root.after(0, self.agregar_al_historial, item_historial)
            self.root.after(0, self.actualizar_ui_progreso, 100,
                            f"¡{formato.upper()} de {item_historial['plataforma']} descargado al 100%!")
        except Exception as e:
            self.root.after(0, self.actualizar_ui_progreso, 0, "Error durante la descarga")
            self.root.after(0, lambda: messagebox.showerror("Error", f"No se pudo completar la descarga:\n{e}"))
        finally:
            self.root.after(0, lambda: self.btn_mp4.config(state="normal"))
            self.root.after(0, lambda: self.btn_mp3.config(state="normal"))

    def realizar_descarga(self, url_raw, formato, calidad_video, calidad_audio, hook=None):
        """Descarga real con yt-dlp. La usan el botón del programa y la página web."""
        url = limpiar_y_normalizar_url(url_raw)
        plataforma = detectar_plataforma_por_url(url)
        self.root.after(0, self.seleccionar_plataforma, plataforma)

        meta_extra = None
        if plataforma == "Spotify":
            meta_extra = extraer_datos_spotify(url)
            objetivo_descarga = meta_extra["query_video"] if formato == "mp4" else meta_extra["query_audio"]
            nombre_limpio = limpiar_nombre_archivo(meta_extra["titulo"])
            plantilla_salida = os.path.join(self.carpeta_destino, f"{nombre_limpio}.%(ext)s")
        else:
            objetivo_descarga = url
            plantilla_salida = os.path.join(self.carpeta_destino, "%(title).80s.%(ext)s")
            if plataforma == "SoundCloud" and formato == "mp4":
                try:
                    with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True}) as ydl_sc:
                        sc_info = ydl_sc.extract_info(url, download=False)
                        sc_q = f"{sc_info.get('uploader', '')} {sc_info.get('title', '')}".strip()
                        objetivo_descarga = f"ytsearch1:{sc_q} official video"
                except Exception:
                    pass

        info, archivo_preparado = self.ejecutar_extraccion_con_reintentos(
            objetivo_descarga, formato, plantilla_salida, url, plataforma,
            calidad_video=calidad_video, calidad_audio=calidad_audio, hook=hook
        )

        # Determinar ruta exacta del archivo final(.mp4 o .mp3)
        base_archivo = os.path.splitext(archivo_preparado)[0]
        ruta_esperada = f"{base_archivo}.{formato}"
        ruta_final = ruta_esperada if os.path.exists(ruta_esperada) else archivo_preparado

        titulo_final = meta_extra["titulo"] if meta_extra else (info.get("title") or info.get("description") or f"Descarga {plataforma}")
        canal_final = meta_extra["canal"] if meta_extra else (info.get("uploader") or info.get("creator") or plataforma)
        duracion_final = formatear_duracion(info.get("duration"))
        thumb_final = (meta_extra["thumb_url"] if meta_extra else None) or info.get("thumbnail")

        img_tk_hist = self.info_actual.get("img_tk")
        if not img_tk_hist and thumb_final:
            try:
                resp = requests.get(thumb_final, headers=HEADERS_NAVEGADOR, timeout=8)
                img_pil = Image.open(BytesIO(resp.content))
                img_pil.thumbnail((220, 125), Image.Resampling.LANCZOS)
                img_tk_hist = ImageTk.PhotoImage(img_pil)
            except Exception:
                pass

        hora_actual = datetime.now().strftime("%H:%M:%S")
        item_historial = {
            "hora": hora_actual,
            "plataforma": plataforma,
            "formato": formato.upper(),
            "calidad": calidad_video if formato == "mp4" else f"{calidad_audio}k",
            "titulo": titulo_final.replace("\n", " ").strip()[:100],
            "canal": canal_final,
            "duracion": duracion_final,
            "carpeta": self.carpeta_destino,
            "archivo": ruta_final,
            "url": url,
            "thumb_url": thumb_final,
            "img_tk": img_tk_hist
        }
        return item_historial

    def agregar_al_historial(self, item, guardar=True):
        self.historial.insert(0, item)
        self.mostrar_en_preview(item)
        item_id = self.tree_historial.insert(
            "", 0, values=(item["hora"], item["plataforma"], item["formato"], item["titulo"])
        )
        self.tree_historial.selection_set(item_id)
        self.lbl_contador_hist.config(text=f"Total: {len(self.historial)} archivos")
        if guardar:
            self.guardar_historial_disco()

    def guardar_historial_disco(self):
        try:
            datos_serializables = []
            for it in self.historial[:60]:
                copia = {k: v for k, v in it.items() if k != "img_tk"}
                datos_serializables.append(copia)
            with open(self.archivo_historial, "w", encoding="utf-8") as f:
                json.dump(datos_serializables, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def cargar_historial_disco(self):
        if not os.path.exists(self.archivo_historial):
            return
        try:
            with open(self.archivo_historial, "r", encoding="utf-8") as f:
                lista = json.load(f)
            for item in reversed(lista):
                item["img_tk"] = None
                self.historial.insert(0, item)
                self.tree_historial.insert(
                    "", 0, values=(item.get("hora", "--"), item.get("plataforma", "Red"), item.get("formato", "MP4"), item.get("titulo", "Archivo"))
                )
            self.lbl_contador_hist.config(text=f"Total: {len(self.historial)} archivos")
        except Exception:
            pass

    def al_seleccionar_historial(self, event):
        seleccion = self.tree_historial.selection()
        if not seleccion:
            return
        idx = self.tree_historial.index(seleccion[0])
        if 0 <= idx < len(self.historial):
            item = self.historial[idx]
            self.seleccionar_plataforma(item["plataforma"])
            self.mostrar_en_preview(item)

            # Si la miniatura no estaba en RAM (historial cargado de disco), la descarga en segundo plano
            if not item.get("img_tk") and item.get("thumb_url"):
                threading.Thread(target=self.cargar_thumb_historial, args=(item,), daemon=True).start()

            detalle_txt = (
                f"🎵 {item['titulo'][:75]}\n"
                f"🌐 Red: {item['plataforma']}   |   👤 Autor: {item['canal']}   |   ⏱ Duración: {item['duracion']}\n"
                f"🕒 Hora: {item['hora']}   |   💿 Tipo: {item['formato']} ({item.get('calidad', 'MAX')})\n"
                f"📂 Archivo: {item.get('archivo', item['carpeta'])}"
            )
            self.lbl_hist_detalle.config(text=detalle_txt)

    def cargar_thumb_historial(self, item):
        try:
            resp = requests.get(item["thumb_url"], headers=HEADERS_NAVEGADOR, timeout=6)
            img_pil = Image.open(BytesIO(resp.content))
            img_pil.thumbnail((220, 125), Image.Resampling.LANCZOS)
            item["img_tk"] = ImageTk.PhotoImage(img_pil)
            self.root.after(0, self.mostrar_en_preview, item)
        except Exception:
            pass

    def reproducir_seleccionado(self):
        seleccion = self.tree_historial.selection()
        if not seleccion:
            messagebox.showinfo("Aviso", "Selecciona un archivo del historial primero.")
            return
        idx = self.tree_historial.index(seleccion[0])
        if 0 <= idx < len(self.historial):
            item = self.historial[idx]
            ruta = item.get("archivo")
            if ruta and os.path.exists(ruta):
                os.startfile(ruta)
            elif os.path.exists(item.get("carpeta", "")):
                os.startfile(item["carpeta"])
            else:
                messagebox.showwarning("Aviso", "El archivo ya no se encuentra en esa ubicación.")

    def abrir_carpeta_seleccionado(self):
        seleccion = self.tree_historial.selection()
        if not seleccion:
            self.mostrar_carpeta()
            return
        idx = self.tree_historial.index(seleccion[0])
        if 0 <= idx < len(self.historial):
            carpeta = self.historial[idx].get("carpeta", self.carpeta_destino)
            if os.path.exists(carpeta):
                os.startfile(carpeta)

    def limpiar_historial(self):
        if not self.historial:
            return
        if messagebox.askyesno("Confirmar", "¿Deseas limpiar todo el historial de descargas?"):
            self.historial.clear()
            for row in self.tree_historial.get_children():
                self.tree_historial.delete(row)
            self.lbl_contador_hist.config(text="Total: 0 archivos")
            self.lbl_hist_detalle.config(text="Historial limpio.")
            self.guardar_historial_disco()


if __name__ == "__main__":
    # Si ya está abierto (por ejemplo, la página lo llamó con descargafacil://), solo lo trae al frente.
    if otra_instancia_abierta():
        try:
            from urllib.request import Request
            urlopen(Request(f"http://127.0.0.1:{PUERTO_WEB}/mostrar", data=b"{}",
                            headers={"Content-Type": "application/json"}), timeout=1)
        except Exception:
            pass
        sys.exit(0)

    registrar_protocolo_windows()
    root = tk.Tk()
    app = DescargaFacilApp(root)
    root.mainloop()

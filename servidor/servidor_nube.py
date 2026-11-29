"""
DescargaFácil - Servidor en la nube
===================================
Permite descargar música (MP3) y video (MP4) desde la página web en
cualquier dispositivo (celular o PC) sin instalar nada.

- Solo usa la librería estándar de Python + yt-dlp (+ FFmpeg en el sistema).
- Los archivos se borran solos a los 20 minutos.
- Límite de descargas por persona, duración máxima y tamaño máximo.
"""
import os
import re
import json
import time
import uuid
import shutil
import threading
import unicodedata
from urllib.parse import urlparse, parse_qs, quote
from urllib.request import Request, urlopen
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import yt_dlp

# ================= CONFIGURACIÓN =================
PUERTO = int(os.environ.get("PORT", "8080"))
CARPETA_TRABAJOS = os.environ.get("CARPETA_TRABAJOS", "/tmp/descargafacil")
ORIGENES_PERMITIDOS = [o.strip() for o in os.environ.get(
    "ORIGENES",
    "https://mija450.github.io,http://localhost,http://127.0.0.1,null"
).split(",") if o.strip()]

MINUTOS_PARA_BORRAR = 20          # los archivos se eliminan después de esto
DURACION_MAXIMA_SEG = 30 * 60     # no se descargan videos de más de 30 minutos
TAMANO_MAXIMO_BYTES = 400 * 1024 * 1024
DESCARGAS_POR_HORA_POR_IP = 15
DESCARGAS_SIMULTANEAS = 2
CALIDAD_VIDEO_MAX_SERVIDOR = 1080  # para no saturar el servidor gratis

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

DOMINIOS_PERMITIDOS = {
    "YouTube": ["youtube.com", "youtu.be"],
    "Facebook": ["facebook.com", "fb.watch", "fb.com"],
    "Instagram": ["instagram.com", "instagr.am"],
    "TikTok": ["tiktok.com"],
    "X (Twitter)": ["twitter.com", "x.com", "t.co"],
    "Snapchat": ["snapchat.com"],
    "Spotify": ["spotify.com", "spotify.link"],
    "Pinterest": ["pinterest.com", "pin.it", "pinterest.es", "pinterest.cl", "pinterest.com.mx"],
    "SoundCloud": ["soundcloud.com"],
}

# Cookies opcionales (ver instrucciones): reducen mucho los bloqueos de YouTube.
COOKIES_ORIGEN = os.environ.get("COOKIES_FILE", "/etc/secrets/cookies.txt")
COOKIES_COPIA = "/tmp/cookies_youtube.txt"


def ruta_cookies():
    """Render guarda los 'Secret Files' como solo lectura; yt-dlp necesita poder escribir."""
    try:
        if os.path.exists(COOKIES_ORIGEN):
            if not os.path.exists(COOKIES_COPIA):
                shutil.copy(COOKIES_ORIGEN, COOKIES_COPIA)
            return COOKIES_COPIA
    except Exception as e:
        print(f"[COOKIES] no se pudieron usar: {e}", flush=True)
    return None


# Formas de pedirle el video a YouTube: si una está bloqueada se prueba la siguiente.
CLIENTES_YOUTUBE = [None, ["tv", "web_safari"], ["android_vr", "mweb"]]

class LoggerRender:
    """Muestra en los Logs de Render los avisos de yt-dlp (sirven para diagnosticar)."""
    def debug(self, msg):
        pass

    def info(self, msg):
        pass

    def warning(self, msg):
        print(f"[AVISO yt-dlp] {msg}", flush=True)

    def error(self, msg):
        print(f"[ERROR yt-dlp] {msg}", flush=True)


trabajos = {}
trabajos_lock = threading.Lock()
semaforo = threading.Semaphore(DESCARGAS_SIMULTANEAS)
uso_por_ip = {}


# ================= UTILIDADES =================
def plataforma_de(url):
    try:
        host = urlparse(url).hostname or ""
    except Exception:
        return None
    host = host.lower()
    for nombre, dominios in DOMINIOS_PERMITIDOS.items():
        if any(host == d or host.endswith("." + d) for d in dominios):
            return nombre
    return None


def normalizar_url(url):
    url = url.strip()
    if "youtube.com/watch" in url:
        qs = parse_qs(urlparse(url).query)
        if "v" in qs:
            return f"https://www.youtube.com/watch?v={qs['v'][0]}"
    return url


def nombre_seguro(texto, ext):
    texto = unicodedata.normalize("NFKC", str(texto or "descarga"))
    texto = re.sub(r'[\\/*?:"<>|\r\n\t]+', " ", texto)
    texto = re.sub(r"\s+", " ", texto).strip()[:80] or "descarga"
    return f"{texto}.{ext}"


def origen_permitido(origen):
    if not origen:
        return False
    return any(origen == o or origen.startswith(o + ":") for o in ORIGENES_PERMITIDOS)


def limite_ip_ok(ip):
    ahora = time.time()
    lista = [t for t in uso_por_ip.get(ip, []) if ahora - t < 3600]
    if len(lista) >= DESCARGAS_POR_HORA_POR_IP:
        uso_por_ip[ip] = lista
        return False
    lista.append(ahora)
    uso_por_ip[ip] = lista
    return True


def titulo_spotify(url):
    """Spotify no deja bajar su audio: se busca la misma canción en YouTube."""
    try:
        req = Request(f"https://open.spotify.com/oembed?url={quote(url, safe='')}",
                      headers={"User-Agent": USER_AGENT})
        with urlopen(req, timeout=8) as r:
            return json.loads(r.read().decode("utf-8")).get("title")
    except Exception:
        return None


def opciones_ydl(formato, carpeta, cal_v, cal_a, hook, respaldo=False, clientes=None):
    opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "logger": LoggerRender(),
        # YouTube exige resolver un desafío con JavaScript: se usa Deno (instalado en el Dockerfile)
        "js_runtimes": {"deno": {}},
        "remote_components": {"ejs:github"},
        "outtmpl": os.path.join(carpeta, "%(title).80s.%(ext)s"),
        "windowsfilenames": True,
        "restrictfilenames": False,
        "retries": 2,
        "fragment_retries": 3,
        "socket_timeout": 20,
        "max_filesize": TAMANO_MAXIMO_BYTES,
        "progress_hooks": [hook],
        "http_headers": {"User-Agent": USER_AGENT},
        "match_filter": yt_dlp.utils.match_filter_func(f"!is_live & duration <=? {DURACION_MAXIMA_SEG}"),
    }
    if clientes:
        opts["extractor_args"] = {"youtube": {"player_client": clientes}}
    cookies = ruta_cookies()
    if cookies:
        opts["cookiefile"] = cookies
    if formato == "mp4":
        alto = min(int(cal_v), CALIDAD_VIDEO_MAX_SERVIDOR) if cal_v != "MAX" else CALIDAD_VIDEO_MAX_SERVIDOR
        lim = f"[height<={alto}]"
        opts["format_sort"] = ["vcodec:h264", "res", "ext:mp4:m4a"]
        if respaldo:
            opts["format"] = f"best{lim}[ext=mp4]/best{lim}/best"
        else:
            opts["format"] = f"bestvideo{lim}[ext=mp4]+bestaudio[ext=m4a]/bestvideo{lim}+bestaudio/best{lim}/best"
            opts["merge_output_format"] = "mp4"
    else:
        opts["format"] = "bestaudio/best"
        opts["postprocessors"] = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": cal_a,
        }]
    return opts


def traducir_error(e):
    """Convierte los errores técnicos de yt-dlp en mensajes claros."""
    msg = str(e)
    m = msg.lower()
    if ("sign in to confirm" in m or "not a bot" in m or "player response" in m
            or "po token" in m or "http error 403" in m):
        return ("YouTube está bloqueando al servidor web en este momento. Prueba de nuevo en unos minutos, "
                "usa otra plataforma (TikTok, SoundCloud, Instagram…) o la app de PC, que nunca se bloquea.")
    if "requested format is not available" in m or "only images are available" in m:
        return ("YouTube no entregó el audio/video al servidor (protección anti-descargas). "
                "Intenta de nuevo en unos minutos o usa la app de PC, que siempre funciona.")
    if "private video" in m or "video unavailable" in m or "has been removed" in m:
        return "El video es privado, fue eliminado o no está disponible en la región del servidor."
    if "age" in m and ("restricted" in m or "confirm your age" in m or "inappropriate" in m):
        return "El video tiene restricción de edad y no se puede descargar sin iniciar sesión."
    if "429" in m or "too many requests" in m:
        return "La plataforma está limitando al servidor por exceso de descargas. Intenta más tarde."
    if "live" in m and "event" in m:
        return "Es una transmisión en vivo: espera a que termine para descargarla."
    if "file is larger than max-filesize" in m or "max_filesize" in m:
        return "El archivo es demasiado grande para el servidor gratis. Prueba MP3 o una calidad menor."
    if "unsupported url" in m:
        return "Ese enlace no es compatible."
    return "No se pudo descargar: " + msg.replace("ERROR: ", "")[:160]


def buscar_archivo_final(carpeta, formato):
    candidatos = [os.path.join(carpeta, f) for f in os.listdir(carpeta)
                  if not f.endswith((".part", ".ytdl", ".temp"))]
    preferidos = [c for c in candidatos if c.lower().endswith("." + formato)]
    lista = preferidos or candidatos
    return max(lista, key=os.path.getsize) if lista else None


# ================= TRABAJO DE DESCARGA =================
def ejecutar_descarga(tid, url, formato, cal_v, cal_a):
    t = trabajos[tid]
    carpeta = os.path.join(CARPETA_TRABAJOS, tid)
    os.makedirs(carpeta, exist_ok=True)

    def hook(d):
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            hecho = d.get("downloaded_bytes", 0)
            vel = d.get("speed") or 0
            if total:
                t["porcentaje"] = max(1, min(95, int(hecho / total * 95)))
                t["texto"] = f"Descargando en el servidor ({vel / 1048576:.1f} MB/s - {total / 1048576:.1f} MB)..."
        elif d.get("status") == "finished":
            t["porcentaje"] = 96
            t["texto"] = "Convirtiendo con FFmpeg..."

    with semaforo:
        t["estado"] = "descargando"
        t["texto"] = "Preparando descarga..."
        try:
            plataforma = plataforma_de(url)
            objetivo = url
            if plataforma == "Spotify":
                titulo = titulo_spotify(url)
                if not titulo:
                    raise RuntimeError("No se pudo leer la canción de Spotify")
                objetivo = f"ytsearch1:{titulo} official audio" if formato == "mp3" else f"ytsearch1:{titulo} official video"
            elif plataforma == "SoundCloud" and formato == "mp4":
                formato = "mp3"  # SoundCloud solo tiene audio

            # Se extrae la información UNA sola vez (en el servidor gratis es lo más lento)
            t["texto"] = "Analizando el enlace (puede tardar unos segundos)..."
            info = None
            ultimo_error = None
            es_youtube = plataforma in ("YouTube", "Spotify")
            intentos = ([(False, c) for c in CLIENTES_YOUTUBE] if es_youtube else [(False, None), (True, None)])
            for numero, (respaldo, clientes) in enumerate(intentos, 1):
                if numero > 1:
                    t["texto"] = f"Probando otra forma de conexión ({numero}/{len(intentos)})..."
                try:
                    with yt_dlp.YoutubeDL(opciones_ydl(formato, carpeta, cal_v, cal_a, hook, respaldo, clientes)) as ydl:
                        inicio = time.time()
                        info = ydl.extract_info(objetivo, download=False)
                        if info and info.get("entries"):
                            info = info["entries"][0]
                        print(f"[INFO {tid}] analizado en {time.time() - inicio:.1f}s: {info.get('title')!r}", flush=True)
                        duracion = info.get("duration") or 0
                        if info.get("is_live"):
                            raise RuntimeError("Es una transmisión en vivo: espera a que termine para descargarla.")
                        if duracion > DURACION_MAXIMA_SEG:
                            raise RuntimeError(
                                f"El video dura {int(duracion // 60)} min y en la versión web el máximo es "
                                f"{DURACION_MAXIMA_SEG // 60} min. Para videos largos usa la app de PC (sin límite).")
                        t["titulo"] = info.get("title") or ""
                        t["texto"] = "Descargando en el servidor..."
                        ydl.process_ie_result(info, download=True)
                    if buscar_archivo_final(carpeta, formato):
                        break
                except RuntimeError:
                    raise
                except Exception as e:
                    ultimo_error = e
                    print(f"[ERROR {tid}] intento={numero} clientes={clientes} {objetivo}: {e}", flush=True)
            archivo = buscar_archivo_final(carpeta, formato)
            if not archivo:
                raise RuntimeError(traducir_error(ultimo_error or "La plataforma no permitió la descarga"))

            ext = os.path.splitext(archivo)[1].lstrip(".") or formato
            titulo = (info or {}).get("title") or os.path.splitext(os.path.basename(archivo))[0]
            t.update({
                "estado": "listo", "porcentaje": 100, "texto": "¡Listo! Descargando a tu dispositivo...",
                "titulo": titulo, "nombre": nombre_seguro(titulo, ext), "archivo_local": archivo,
                "tamano": os.path.getsize(archivo), "formato": ext.upper(),
            })
        except Exception as e:
            print(f"[FALLO {tid}] {url} -> {e}", flush=True)
            t.update({"estado": "error", "texto": "Error en la descarga", "error": str(e)[:300]})
            shutil.rmtree(carpeta, ignore_errors=True)


def limpiador():
    """Borra archivos y trabajos viejos para no llenar el disco del servidor."""
    while True:
        time.sleep(60)
        limite = time.time() - MINUTOS_PARA_BORRAR * 60
        with trabajos_lock:
            viejos = [tid for tid, t in trabajos.items() if t["creado"] < limite]
            for tid in viejos:
                trabajos.pop(tid, None)
                shutil.rmtree(os.path.join(CARPETA_TRABAJOS, tid), ignore_errors=True)


# ================= SERVIDOR HTTP =================
class Manejador(BaseHTTPRequestHandler):
    server_version = "DescargaFacilNube/1.0"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.client_ip(), fmt % args), flush=True)

    def client_ip(self):
        xff = self.headers.get("X-Forwarded-For", "")
        return xff.split(",")[0].strip() if xff else self.client_address[0]

    def cors(self):
        origen = self.headers.get("Origin")
        if origen_permitido(origen):
            self.send_header("Access-Control-Allow-Origin", origen)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")

    def responder_json(self, codigo, datos):
        cuerpo = json.dumps(datos, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        ruta = urlparse(self.path)
        params = parse_qs(ruta.query)
        if ruta.path in ("/", "/ping"):
            return self.responder_json(200, {"app": "DescargaFacilNube", "ok": True})

        tid = (params.get("id") or [""])[0]
        t = trabajos.get(tid)

        if ruta.path == "/estado":
            if not t:
                return self.responder_json(404, {"error": "Descarga no encontrada o expirada"})
            publico = {k: v for k, v in t.items() if k not in ("archivo_local", "creado", "ip")}
            return self.responder_json(200, publico)

        if ruta.path == "/archivo":
            if not t or t.get("estado") != "listo" or not os.path.exists(t.get("archivo_local", "")):
                return self.responder_json(404, {"error": "El archivo ya no está disponible. Vuelve a descargarlo."})
            ruta_archivo = t["archivo_local"]
            nombre = t["nombre"]
            ascii_nombre = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode() or "descarga"
            ascii_nombre = ascii_nombre.replace('"', "")
            tipo = "audio/mpeg" if nombre.lower().endswith(".mp3") else "video/mp4"
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(os.path.getsize(ruta_archivo)))
            self.send_header("Content-Disposition",
                             f'attachment; filename="{ascii_nombre}"; filename*=UTF-8\'\'{quote(nombre)}')
            self.end_headers()
            with open(ruta_archivo, "rb") as f:
                shutil.copyfileobj(f, self.wfile, 1024 * 256)
            return

        return self.responder_json(404, {"error": "Ruta desconocida"})

    def do_POST(self):
        if urlparse(self.path).path != "/descargar":
            return self.responder_json(404, {"error": "Ruta desconocida"})
        origen = self.headers.get("Origin")
        if origen and not origen_permitido(origen):
            return self.responder_json(403, {"error": "Origen no permitido"})

        largo = int(self.headers.get("Content-Length") or 0)
        if not 0 < largo <= 10000:
            return self.responder_json(400, {"error": "Petición inválida"})
        try:
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
        except Exception:
            return self.responder_json(400, {"error": "JSON inválido"})

        url = normalizar_url(str(datos.get("url", "")))
        if not re.match(r"^https?://", url) or not plataforma_de(url):
            return self.responder_json(400, {"error": "Enlace no válido o plataforma no soportada"})

        ip = self.client_ip()
        if not limite_ip_ok(ip):
            return self.responder_json(429, {"error": f"Llegaste al límite de {DESCARGAS_POR_HORA_POR_IP} descargas por hora. Intenta más tarde."})

        formato = "mp3" if datos.get("formato") == "mp3" else "mp4"
        cal_v = str(datos.get("calidad_video", "MAX")).upper().replace("P", "")
        cal_v = cal_v if cal_v in ("MAX", "1080", "720", "480") else "720"
        cal_a = str(datos.get("calidad_audio", "320"))
        cal_a = cal_a if cal_a in ("320", "256", "192", "128") else "320"

        tid = uuid.uuid4().hex
        with trabajos_lock:
            trabajos[tid] = {
                "id": tid, "estado": "en_cola", "porcentaje": 0, "texto": "En cola...",
                "formato": formato.upper(), "titulo": "", "error": "",
                "creado": time.time(), "ip": ip,
            }
        threading.Thread(target=ejecutar_descarga, args=(tid, url, formato, cal_v, cal_a), daemon=True).start()
        return self.responder_json(200, {"id": tid})


def main():
    os.makedirs(CARPETA_TRABAJOS, exist_ok=True)
    threading.Thread(target=limpiador, daemon=True).start()
    servidor = ThreadingHTTPServer(("0.0.0.0", PUERTO), Manejador)
    servidor.daemon_threads = True
    print(f"DescargaFácil Nube escuchando en el puerto {PUERTO}", flush=True)
    try:
        version = yt_dlp.version.__version__
    except Exception:
        version = "?"
    print(f"[INICIO] yt-dlp {version} | deno: {shutil.which('deno') or 'NO ENCONTRADO'} | "
          f"ffmpeg: {shutil.which('ffmpeg') or 'NO ENCONTRADO'} | cookies: {'sí' if ruta_cookies() else 'no'}", flush=True)
    servidor.serve_forever()


if __name__ == "__main__":
    main()

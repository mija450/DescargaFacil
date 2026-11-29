package com.vyntix.descargafacil

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Environment
import android.provider.MediaStore
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Una plataforma compatible, con sus dominios y si solo tiene audio. */
data class Plataforma(
    val nombre: String,
    val color: Long,
    val icono: String,
    val dominios: List<String>,
    val soloAudio: Boolean = false,
)

val PLATAFORMAS = listOf(
    Plataforma("YouTube", 0xFFFF0033, "▶", listOf("youtube.com", "youtu.be")),
    Plataforma("TikTok", 0xFF111111, "♪", listOf("tiktok.com")),
    Plataforma("Instagram", 0xFFE1306C, "◎", listOf("instagram.com", "instagr.am")),
    Plataforma("Facebook", 0xFF1877F2, "f", listOf("facebook.com", "fb.watch", "fb.com")),
    Plataforma("X (Twitter)", 0xFF000000, "𝕏", listOf("x.com", "twitter.com", "t.co")),
    Plataforma("Spotify", 0xFF1DB954, "●", listOf("spotify.com", "spotify.link"), soloAudio = true),
    Plataforma("SoundCloud", 0xFFFF5500, "☁", listOf("soundcloud.com"), soloAudio = true),
    Plataforma("Pinterest", 0xFFE60023, "P", listOf("pinterest.com", "pin.it", "pinterest.es", "pinterest.cl", "pinterest.com.mx")),
    Plataforma("Snapchat", 0xFFFFFC00, "👻", listOf("snapchat.com")),
)

data class Info(val titulo: String, val autor: String, val miniatura: String?)

data class Resultado(val uri: Uri, val nombre: String, val bytes: Long, val mime: String)

object Downloader {

    private val regexUrl = Regex("""https?://\S+""")
    private val regexYoutubeId = Regex("""(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})""")

    /** Saca el primer enlace de un texto (por ejemplo, lo que llega al "Compartir"). */
    fun extraerUrl(texto: String): String? = regexUrl.find(texto)?.value?.trimEnd('.', ',', ')')

    fun plataformaDe(url: String): Plataforma? {
        val host = try {
            Uri.parse(if (url.startsWith("http")) url else "https://$url").host?.lowercase() ?: return null
        } catch (e: Exception) {
            return null
        }
        return PLATAFORMAS.firstOrNull { p -> p.dominios.any { d -> host == d || host.endsWith(".$d") } }
    }

    fun youtubeId(url: String): String? = regexYoutubeId.find(url)?.groupValues?.get(1)

    /** Deja los enlaces de YouTube limpios (sin listas de reproducción). */
    fun limpiar(url: String): String {
        val id = youtubeId(url)
        return if (id != null) "https://www.youtube.com/watch?v=$id" else url
    }

    private fun leerJson(direccion: String): JSONObject? = try {
        val con = URL(direccion).openConnection() as HttpURLConnection
        con.connectTimeout = 8000
        con.readTimeout = 8000
        con.setRequestProperty("User-Agent", "Mozilla/5.0 (Android) DescargaFacil")
        con.inputStream.bufferedReader().use { JSONObject(it.readText()) }
    } catch (e: Exception) {
        null
    }

    /** Título, autor y miniatura (para la vista previa). */
    fun obtenerInfo(url: String): Info? {
        val enc = URLEncoder.encode(url, "UTF-8")
        val json = if (plataformaDe(url)?.nombre == "Spotify")
            leerJson("https://open.spotify.com/oembed?url=$enc")
        else
            leerJson("https://noembed.com/embed?url=$enc")
        val titulo = json?.optString("title").orEmpty()
        if (json == null || titulo.isBlank() || json.has("error")) return null
        val id = youtubeId(url)
        val miniatura = if (id != null) "https://i.ytimg.com/vi/$id/hqdefault.jpg"
        else json.optString("thumbnail_url").takeIf { it.isNotBlank() }
        return Info(titulo, json.optString("author_name"), miniatura)
    }

    /**
     * Descarga con yt-dlp dentro del celular y guarda el archivo en Descargas/DescargaFacil.
     * [alProgreso] recibe porcentaje (0-100) y una línea de texto.
     */
    fun descargar(
        ctx: Context,
        urlOriginal: String,
        mp3: Boolean,
        calidad: String,
        idProceso: String,
        alProgreso: (Float, String) -> Unit,
    ): Resultado {
        val carpeta = File(ctx.cacheDir, "descargas/$idProceso").apply { deleteRecursively(); mkdirs() }
        try {
            var objetivo = limpiar(urlOriginal)
            val plataforma = plataformaDe(urlOriginal)
            val soloAudio = mp3 || plataforma?.soloAudio == true

            // Spotify no deja bajar su audio: se busca la misma canción en YouTube
            if (plataforma?.nombre == "Spotify") {
                val titulo = obtenerInfo(urlOriginal)?.titulo
                    ?: throw Exception("No se pudo leer la canción de Spotify.")
                objetivo = "ytsearch1:$titulo official audio"
            }

            val req = YoutubeDLRequest(objetivo)
            req.addOption("--no-playlist")
            req.addOption("--no-mtime")
            req.addOption("--trim-filenames", "80")
            req.addOption("-o", carpeta.absolutePath + "/%(title).80s.%(ext)s")
            if (soloAudio) {
                req.addOption("-x")
                req.addOption("--audio-format", "mp3")
                req.addOption("--audio-quality", "${calidad}K")
            } else {
                val limite = if (calidad == "MAX") "" else "[height<=$calidad]"
                req.addOption("-f", "bv*$limite[ext=mp4]+ba[ext=m4a]/b$limite[ext=mp4]/bv*$limite+ba/b")
                req.addOption("--merge-output-format", "mp4")
            }

            YoutubeDL.getInstance().execute(req, idProceso) { progreso, _, linea ->
                alProgreso(progreso.coerceIn(0f, 100f), linea)
            }

            val archivo = carpeta.listFiles()
                ?.filter { it.isFile && !it.name.endsWith(".part") && !it.name.endsWith(".ytdl") }
                ?.maxByOrNull { it.length() }
                ?: throw Exception("La plataforma no entregó el archivo.")

            return guardarEnDescargas(ctx, archivo)
        } finally {
            carpeta.deleteRecursively()
        }
    }

    private fun guardarEnDescargas(ctx: Context, archivo: File): Resultado {
        val mime = when (archivo.extension.lowercase()) {
            "mp3" -> "audio/mpeg"
            "m4a" -> "audio/mp4"
            "webm" -> "video/webm"
            else -> "video/mp4"
        }
        val valores = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, archivo.name)
            put(MediaStore.Downloads.MIME_TYPE, mime)
            put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/DescargaFacil")
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val resolver = ctx.contentResolver
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, valores)
            ?: throw Exception("No se pudo guardar en Descargas.")
        resolver.openOutputStream(uri)?.use { salida ->
            archivo.inputStream().use { entrada -> entrada.copyTo(salida) }
        } ?: throw Exception("No se pudo escribir el archivo.")
        valores.clear()
        valores.put(MediaStore.Downloads.IS_PENDING, 0)
        resolver.update(uri, valores, null, null)
        return Resultado(uri, archivo.name, archivo.length(), mime)
    }

    fun cancelar(idProceso: String) {
        try {
            YoutubeDL.getInstance().destroyProcessById(idProceso)
        } catch (_: Exception) {
        }
    }

    /** Mantiene yt-dlp al día (las plataformas cambian seguido). */
    fun actualizarMotor(ctx: Context) {
        try {
            YoutubeDL.getInstance().updateYoutubeDL(ctx, YoutubeDL.UpdateChannel._STABLE)
        } catch (_: Exception) {
        }
    }

    /** Convierte errores técnicos en mensajes claros. */
    fun mensajeError(e: Throwable): String {
        val m = (e.message ?: "").lowercase()
        return when {
            "private" in m || "unavailable" in m -> "El video es privado, fue eliminado o no está disponible."
            "sign in" in m || "age" in m && "confirm" in m -> "Este contenido pide iniciar sesión o tiene restricción de edad."
            "unsupported url" in m -> "Ese enlace no es compatible."
            "network" in m || "unable to download" in m || "timed out" in m -> "Revisa tu conexión a internet e inténtalo de nuevo."
            "requested format" in m -> "Ese formato no está disponible para este video. Prueba otra calidad."
            m.isBlank() -> "No se pudo descargar."
            else -> "No se pudo descargar: " + (e.message ?: "").take(140)
        }
    }
}

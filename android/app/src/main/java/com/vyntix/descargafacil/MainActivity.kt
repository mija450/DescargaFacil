package com.vyntix.descargafacil

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.lifecycleScope
import coil.compose.AsyncImage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

// ================= COLORES (iguales a la página) =================
private val Verde = Color(0xFF16A34A)
private val VerdeOscuro = Color(0xFF15803D)
private val VerdeClaro = Color(0xFF22C55E)
private val Fondo = Color(0xFFFFFFFF)
private val Suave = Color(0xFFF3F7F4)
private val Suave2 = Color(0xFFE7F0EA)
private val Texto = Color(0xFF0F1A14)
private val Gris = Color(0xFF5F6B64)
private val Rojo = Color(0xFFEF4444)
private val Degradado = Brush.horizontalGradient(listOf(VerdeOscuro, Verde, VerdeClaro))

data class ItemHistorial(val titulo: String, val tipo: String, val hora: String, val uri: String, val mime: String)

class MainActivity : ComponentActivity() {

    // ----- Estado de la pantalla -----
    private val url = mutableStateOf("")
    private val plataforma = mutableStateOf<Plataforma?>(null)
    private val info = mutableStateOf<Info?>(null)
    private val buscando = mutableStateOf(false)
    private val esMp3 = mutableStateOf(true)
    private val calidadAudio = mutableStateOf("320")
    private val calidadVideo = mutableStateOf("MAX")
    private val descargando = mutableStateOf(false)
    private val progreso = mutableStateOf(0f)
    private val estado = mutableStateOf("")
    private val error = mutableStateOf<String?>(null)
    private val historial = mutableStateListOf<ItemHistorial>()
    private var idProceso: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        cargarHistorial()
        recibirCompartido(intent)
        // Actualiza yt-dlp en segundo plano (una vez al día)
        lifecycleScope.launch(Dispatchers.IO) {
            val prefs = getSharedPreferences("df", Context.MODE_PRIVATE)
            val ultima = prefs.getLong("ultima_actualizacion", 0)
            if (App.ready && System.currentTimeMillis() - ultima > 24 * 3600 * 1000L) {
                Downloader.actualizarMotor(applicationContext)
                prefs.edit().putLong("ultima_actualizacion", System.currentTimeMillis()).apply()
            }
        }
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(primary = Verde, background = Fondo, surface = Fondo)) {
                Pantalla()
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        recibirCompartido(intent)
    }

    /** Cuando el usuario toca "Compartir -> DescargaFácil" en YouTube, TikTok, etc. */
    private fun recibirCompartido(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND) {
            val texto = intent.getStringExtra(Intent.EXTRA_TEXT) ?: return
            val enlace = Downloader.extraerUrl(texto) ?: return
            url.value = enlace
            detectar()
        }
    }

    // ================= LÓGICA =================
    private fun aviso(msg: String) = Toast.makeText(this, msg, Toast.LENGTH_SHORT).show()

    private fun pegar() {
        val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val texto = cm.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString().orEmpty()
        val enlace = Downloader.extraerUrl(texto)
        if (enlace == null) {
            aviso("No hay un enlace copiado. Copia el enlace primero.")
            return
        }
        url.value = enlace
        detectar()
    }

    private fun detectar(): Boolean {
        error.value = null
        val texto = url.value.trim()
        if (texto.isEmpty()) { aviso("Primero pega un enlace."); return false }
        val p = Downloader.plataformaDe(texto)
        if (p == null) { aviso("Ese enlace no es compatible. Usa YouTube, TikTok, Instagram…"); return false }
        plataforma.value = p
        if (p.soloAudio) esMp3.value = true
        info.value = null
        buscando.value = true
        lifecycleScope.launch {
            val datos = withContext(Dispatchers.IO) { Downloader.obtenerInfo(texto) }
            if (url.value.trim() == texto) {
                info.value = datos ?: Info(if (p.soloAudio) "Audio de ${p.nombre}" else "Video de ${p.nombre}", "", null)
                buscando.value = false
            }
        }
        return true
    }

    private fun descargar() {
        if (descargando.value) return
        if (!App.ready) {
            error.value = App.initError ?: "El motor de descargas aún no está listo. Cierra y abre la app."
            return
        }
        if (plataforma.value == null && !detectar()) return
        val enlace = url.value.trim()
        val mp3 = esMp3.value || plataforma.value?.soloAudio == true
        val calidad = if (mp3) calidadAudio.value else calidadVideo.value.removeSuffix("p")
        val id = UUID.randomUUID().toString()
        idProceso = id
        descargando.value = true
        progreso.value = 0f
        error.value = null
        estado.value = "Preparando descarga…"
        lifecycleScope.launch {
            try {
                val r = withContext(Dispatchers.IO) {
                    Downloader.descargar(applicationContext, enlace, mp3, calidad, id) { pct, _ ->
                        runOnUiThread {
                            progreso.value = pct / 100f
                            estado.value = if (pct >= 99.9f) "Convirtiendo con FFmpeg…" else "Descargando… ${pct.toInt()}%"
                        }
                    }
                }
                progreso.value = 1f
                estado.value = "¡Listo! Guardado en Descargas/DescargaFacil"
                val item = ItemHistorial(
                    titulo = info.value?.titulo ?: r.nombre,
                    tipo = if (mp3) "MP3" else "MP4",
                    hora = SimpleDateFormat("dd/MM HH:mm", Locale.getDefault()).format(Date()),
                    uri = r.uri.toString(),
                    mime = r.mime,
                )
                historial.add(0, item)
                guardarHistorial()
                aviso("Descargado: ${item.titulo}")
            } catch (e: Exception) {
                progreso.value = 0f
                estado.value = "No se pudo descargar"
                error.value = if (idProceso == null) "Descarga cancelada." else Downloader.mensajeError(e)
            } finally {
                descargando.value = false
                idProceso = null
            }
        }
    }

    private fun cancelar() {
        idProceso?.let { Downloader.cancelar(it) }
        idProceso = null
    }

    private fun abrir(item: ItemHistorial) {
        try {
            startActivity(Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(Uri.parse(item.uri), item.mime)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            })
        } catch (e: Exception) {
            aviso("No encontré el archivo. ¿Lo moviste o borraste?")
        }
    }

    private fun cargarHistorial() {
        val prefs = getSharedPreferences("df", Context.MODE_PRIVATE)
        val arr = try { JSONArray(prefs.getString("historial", "[]")) } catch (e: Exception) { JSONArray() }
        historial.clear()
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            historial.add(ItemHistorial(o.optString("t"), o.optString("f"), o.optString("h"), o.optString("u"), o.optString("m")))
        }
    }

    private fun guardarHistorial() {
        val arr = JSONArray()
        historial.take(100).forEach {
            arr.put(JSONObject().put("t", it.titulo).put("f", it.tipo).put("h", it.hora).put("u", it.uri).put("m", it.mime))
        }
        getSharedPreferences("df", Context.MODE_PRIVATE).edit().putString("historial", arr.toString()).apply()
    }

    // ================= INTERFAZ =================
    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    private fun Pantalla() {
        Column(
            Modifier
                .fillMaxSize()
                .background(Fondo)
                .systemBarsPadding()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 18.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // ----- Portada -----
            Image(painterResource(R.drawable.logo), contentDescription = null, modifier = Modifier.size(110.dp))
            Text("DescargaFácil", fontSize = 38.sp, fontWeight = FontWeight.Black, color = Texto, modifier = Modifier.padding(top = 6.dp))
            Text(
                "Descarga música y videos en 2 toques",
                fontSize = 18.sp, fontWeight = FontWeight.ExtraBold, color = Verde,
                textAlign = TextAlign.Center, modifier = Modifier.padding(top = 4.dp, bottom = 14.dp),
            )

            // ----- Plataformas -----
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                PLATAFORMAS.forEach { p -> ChipPlataforma(p, plataforma.value == p) }
            }
            Spacer(Modifier.height(16.dp))

            // ----- Tarjeta principal -----
            Column(
                Modifier
                    .fillMaxWidth()
                    .shadow(10.dp, RoundedCornerShape(18.dp), ambientColor = Color(0x14000000), spotColor = Color(0x14000000))
                    .background(Fondo, RoundedCornerShape(18.dp))
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                TextField(
                    value = url.value,
                    onValueChange = { url.value = it; plataforma.value = null; info.value = null },
                    placeholder = { Text("Pega aquí el enlace", color = Gris) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { detectar() }),
                    shape = RoundedCornerShape(12.dp),
                    colors = TextFieldDefaults.colors(
                        focusedContainerColor = Suave2, unfocusedContainerColor = Suave,
                        focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
                        cursorColor = Verde, focusedTextColor = Texto, unfocusedTextColor = Texto,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    BotonSuave("Pegar", Modifier.weight(1f)) { pegar() }
                    BotonVerde("Buscar", Modifier.weight(1f)) { detectar() }
                }

                // Vista previa
                val p = plataforma.value
                if (p != null) {
                    Row(
                        Modifier.fillMaxWidth().background(Suave, RoundedCornerShape(14.dp)).padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            Modifier.width(112.dp).aspectRatio(16f / 9f).clip(RoundedCornerShape(10.dp)).background(Suave2),
                            contentAlignment = Alignment.Center,
                        ) {
                            val mini = info.value?.miniatura
                            if (mini != null) AsyncImage(model = mini, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize())
                            else Text(if (p.soloAudio) "♫" else "▶", color = Gris, fontSize = 22.sp)
                        }
                        Column(Modifier.padding(start = 12.dp)) {
                            Text(p.nombre.uppercase(), color = Verde, fontSize = 11.sp, fontWeight = FontWeight.ExtraBold)
                            Text(
                                if (buscando.value) "Buscando información…" else info.value?.titulo ?: "",
                                color = Texto, fontWeight = FontWeight.ExtraBold, fontSize = 15.sp, maxLines = 2, overflow = TextOverflow.Ellipsis,
                            )
                            val autor = info.value?.autor.orEmpty()
                            if (autor.isNotBlank()) Text(autor, color = Gris, fontSize = 13.sp, maxLines = 1)
                        }
                    }
                }

                // Formato y calidad
                Row(Modifier.fillMaxWidth().background(Suave, RoundedCornerShape(12.dp)).padding(4.dp)) {
                    Segmento("Música · MP3", esMp3.value, Modifier.weight(1f)) { esMp3.value = true }
                    Segmento("Video · MP4", !esMp3.value, Modifier.weight(1f), habilitado = p?.soloAudio != true) { esMp3.value = false }
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    val opciones = if (esMp3.value) listOf("320", "256", "128") else listOf("MAX", "1080p", "720p", "480p")
                    opciones.forEach { op ->
                        val activa = if (esMp3.value) calidadAudio.value == op else calidadVideo.value == op
                        val texto = when { op == "MAX" -> "Máxima"; esMp3.value -> "$op kbps"; else -> op }
                        Calidad(texto, activa, Modifier.weight(1f)) {
                            if (esMp3.value) calidadAudio.value = op else calidadVideo.value = op
                        }
                    }
                }

                // Botón de descarga / cancelar
                if (descargando.value) {
                    BotonSuave("Cancelar descarga", Modifier.fillMaxWidth(), alto = 56) { cancelar() }
                } else {
                    BotonVerde(if (esMp3.value) "Descargar MP3" else "Descargar MP4", Modifier.fillMaxWidth(), alto = 56) { descargar() }
                }

                // Estado y progreso
                if (estado.value.isNotEmpty()) {
                    Text(estado.value, color = Gris, fontSize = 13.sp)
                    LinearProgressIndicator(
                        progress = { progreso.value },
                        modifier = Modifier.fillMaxWidth().height(7.dp).clip(RoundedCornerShape(99.dp)),
                        color = Verde, trackColor = Suave,
                    )
                }
                error.value?.let {
                    Text(
                        "⚠ $it", color = Texto, fontSize = 13.5.sp,
                        modifier = Modifier.fillMaxWidth().background(Rojo.copy(alpha = 0.09f), RoundedCornerShape(12.dp)).padding(12.dp),
                    )
                }
            }

            // ----- Historial -----
            Spacer(Modifier.height(18.dp))
            Column(
                Modifier.fillMaxWidth().background(Suave, RoundedCornerShape(18.dp)).padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Text("Tus descargas", fontWeight = FontWeight.ExtraBold, fontSize = 17.sp, color = Texto, modifier = Modifier.weight(1f))
                    Text("${historial.size}", color = Gris, fontSize = 13.sp)
                }
                if (historial.isEmpty()) {
                    Text("Aún no descargaste nada.", color = Gris, fontSize = 14.sp, modifier = Modifier.padding(vertical = 14.dp))
                }
                historial.take(30).forEach { item ->
                    Row(
                        Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(Fondo).clickable { abrir(item) }.padding(12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(Modifier.weight(1f)) {
                            Text(item.titulo, color = Texto, fontWeight = FontWeight.Bold, fontSize = 14.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Text("${item.hora} · toca para abrir", color = Gris, fontSize = 12.sp)
                        }
                        Text(
                            item.tipo, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier.background(Degradado, RoundedCornerShape(6.dp)).padding(horizontal = 8.dp, vertical = 3.dp),
                        )
                    }
                }
            }

            Text(
                "Los archivos se guardan en Descargas/DescargaFacil.\nDescarga solo contenido propio o con permiso del autor.",
                color = Gris, fontSize = 12.sp, textAlign = TextAlign.Center, modifier = Modifier.padding(top = 18.dp, bottom = 8.dp),
            )
            Text("© 2026 DescargaFácil · Vyntix Technology", color = Gris, fontSize = 12.sp)
        }
    }

    // ================= COMPONENTES =================
    @Composable
    private fun ChipPlataforma(p: Plataforma, activa: Boolean) {
        val colorPlat = Color(p.color)
        val textoIcono = if (p.nombre == "Spotify" || p.nombre == "Snapchat") Color.Black else Color.White
        Row(
            Modifier
                .clip(RoundedCornerShape(99.dp))
                .background(if (activa) colorPlat else Suave)
                .padding(start = 5.dp, end = 10.dp, top = 5.dp, bottom = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(Modifier.size(22.dp).clip(CircleShape).background(colorPlat), contentAlignment = Alignment.Center) {
                Text(p.icono, color = textoIcono, fontSize = 11.sp, fontWeight = FontWeight.ExtraBold)
            }
            Text(
                p.nombre, fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold,
                color = if (activa) textoIcono else Gris, modifier = Modifier.padding(start = 6.dp),
            )
        }
    }

    @Composable
    private fun BotonVerde(texto: String, modifier: Modifier = Modifier, alto: Int = 50, onClick: () -> Unit) {
        Box(
            modifier.height(alto.dp).clip(RoundedCornerShape(12.dp)).background(Degradado).clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) { Text(texto, color = Color.White, fontWeight = FontWeight.ExtraBold, fontSize = if (alto > 50) 16.5.sp else 14.sp) }
    }

    @Composable
    private fun BotonSuave(texto: String, modifier: Modifier = Modifier, alto: Int = 50, onClick: () -> Unit) {
        Box(
            modifier.height(alto.dp).clip(RoundedCornerShape(12.dp)).background(Suave).clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) { Text(texto, color = Texto, fontWeight = FontWeight.Bold, fontSize = 14.sp) }
    }

    @Composable
    private fun Segmento(texto: String, activo: Boolean, modifier: Modifier, habilitado: Boolean = true, onClick: () -> Unit) {
        val fondo = if (activo) Modifier.background(Degradado, RoundedCornerShape(9.dp)) else Modifier
        Box(
            modifier.height(44.dp).clip(RoundedCornerShape(9.dp)).then(fondo)
                .clickable(enabled = habilitado, onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                texto, fontWeight = FontWeight.Bold, fontSize = 14.sp,
                color = when { activo -> Color.White; habilitado -> Gris; else -> Gris.copy(alpha = 0.4f) },
            )
        }
    }

    @Composable
    private fun Calidad(texto: String, activa: Boolean, modifier: Modifier, onClick: () -> Unit) {
        Box(
            modifier.height(42.dp).clip(RoundedCornerShape(10.dp))
                .background(if (activa) Suave2 else Suave)
                .clickable(onClick = onClick),
            contentAlignment = Alignment.Center,
        ) {
            Text(texto, fontSize = 13.sp, fontWeight = FontWeight.Bold, color = if (activa) Texto else Gris)
            if (activa) Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(3.dp).background(Verde))
        }
    }
}

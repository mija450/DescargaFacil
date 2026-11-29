package com.vyntix.descargafacil

import android.app.Application
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        try {
            YoutubeDL.getInstance().init(this)
            FFmpeg.getInstance().init(this)
            ready = true
        } catch (e: Exception) {
            initError = e.message ?: "No se pudo iniciar el motor de descargas"
        }
    }

    companion object {
        @Volatile var ready = false
        @Volatile var initError: String? = null
    }
}

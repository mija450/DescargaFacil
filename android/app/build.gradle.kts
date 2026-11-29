plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.vyntix.descargafacil"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.vyntix.descargafacil"
        minSdk = 29            // Android 10 o superior
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
        ndk {
            // Celulares modernos (64 bits) y antiguos (32 bits)
            abiFilters += listOf("arm64-v8a", "armeabi-v7a")
        }
    }

    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures { compose = true }
    composeOptions { kotlinCompilerExtensionVersion = "1.5.14" }
    packaging {
        // yt-dlp y FFmpeg necesitan sus librerías nativas descomprimidas
        jniLibs { useLegacyPackaging = true }
    }
}

dependencies {
    // Motor de descargas: yt-dlp + FFmpeg dentro de la app (el mismo de la versión de Windows)
    val ytdl = "0.17.+"
    implementation("io.github.junkfood02.youtubedl-android:library:$ytdl")
    implementation("io.github.junkfood02.youtubedl-android:ffmpeg:$ytdl")

    implementation(platform("androidx.compose:compose-bom:2024.06.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.activity:activity-compose:1.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.8.1")
    implementation("io.coil-kt:coil-compose:2.6.0")
}

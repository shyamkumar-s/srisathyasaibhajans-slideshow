plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "org.srisathyasaibhajans.exporter"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.srisathyasaibhajans.exporter"
        minSdk = 23
        targetSdk = 35
        versionCode = 1
        versionName = "1.0"
    }
}

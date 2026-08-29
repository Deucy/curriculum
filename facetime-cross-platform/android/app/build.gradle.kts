plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.facetime.cross"
    compileSdk = 34

    defaultConfig {
        applicationId = "com.facetime.cross"
        minSdk = 24
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.13.1")
    implementation("androidx.appcompat:appcompat:1.7.0")
    implementation("androidx.activity:activity-ktx:1.9.1")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")

    // Prebuilt WebRTC library (audio/video capture, codecs, ICE/DTLS/SRTP stack).
    // The original org.webrtc:google-webrtc artifact was only ever published to
    // JCenter, which shut down in 2022, so it's no longer resolvable. This is a
    // maintained drop-in replacement that keeps the same org.webrtc.* package.
    implementation("io.getstream:stream-webrtc-android:1.3.10")
}

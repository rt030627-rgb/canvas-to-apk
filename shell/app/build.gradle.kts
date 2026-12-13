plugins {
    alias(libs.plugins.android.application)
}

android {
    namespace = "app.c2a.k3f9x2m8q1"
    compileSdk = 36

    defaultConfig {
        applicationId = "app.c2a.k3f9x2m8q1"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "1.0"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = false
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
        }
        debug { }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17)
    }
}

dependencies {
    implementation(libs.core.ktx)
    implementation(libs.activity.ktx)
    implementation(libs.webkit)
    implementation(libs.core.splash)
    implementation(libs.browser)
    implementation(libs.material)
    testImplementation(libs.junit)
}

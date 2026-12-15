import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("com.google.gms.google-services")
}

// the release key (user 2026-12-04, as the feeder's: the app shared from our own server, Google's free
// limited-distribution account): .secrets/android-release.{jks,pass,properties}, made once with keytool, never in git;
// its password only from the file. Lost key = no update can be installed over the app: keep a copy of .secrets.
// The public name (<name>.duckdns.org, server/public.go) from .secrets/leakcam_domain: the release build needs it.
val releaseProps = Properties().apply {
    rootProject.file("../.secrets/android-release.properties").takeIf { it.exists() }?.inputStream()?.use { load(it) }
}
val publicName = rootProject.file("../.secrets/leakcam_domain").takeIf { it.exists() }?.readText()?.trim().orEmpty()

android {
    namespace = "com.leakcam.setup"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.leakcam.setup"
        minSdk = 26
        targetSdk = 35
        // raised for every published build (android/publish.sh refuses a version the server already has); the app
        // offers an update when the server's is higher (Update.kt)
        versionCode = 1
        versionName = "1.0"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"   // BleOp: tests/test040, test106
    }
    signingConfigs {
        create("release") {
            if (releaseProps.isNotEmpty()) {
                storeFile = file(releaseProps.getProperty("storeFile"))
                storePassword = file(releaseProps.getProperty("passwordFile")).readText().trim()
                keyAlias = releaseProps.getProperty("keyAlias")
                keyPassword = storePassword
            }
        }
    }
    buildTypes {
        debug {
            // the bench server (the wired PC since 2026-11-12, plain HTTP on the LAN); -PleakcamServer=http://127.0.0.1:8090
            // for a test build against a local server through adb reverse (tools/test-runner/mock_board_video.py,
            // tests/test146)
            buildConfigField("String", "SERVER", "\"${findProperty("leakcamServer") ?: "http://192.168.1.131:8090"}\"")
            // the boards' own address of the server, "host:port" (mTLS, server/mtls.go): written to a board at its
            // setup (firmware/bl616_common/api.h, DESIGN.md 5.3.34); -PleakcamBoardServer=host:port for another server
            buildConfigField("String", "BOARD_SERVER", "\"${findProperty("leakcamBoardServer") ?: "192.168.1.131:8443"}\"")
        }
        release {
            // the public name, boards and app on one TLS port (server/public.go); no plain HTTP at all
            // (src/release/res/xml/network_security_config.xml)
            buildConfigField("String", "SERVER", "\"https://$publicName:8443\"")
            // the boards keep the server's LAN address, as the firmware's built-in default (a dotted address: no DNS
            // query per check-in); -PleakcamBoardServer=<name>:8443 for boards outside the LAN
            buildConfigField("String", "BOARD_SERVER", "\"${findProperty("leakcamBoardServer") ?: "192.168.1.131:8443"}\"")
            signingConfig = signingConfigs.getByName("release").takeIf { releaseProps.isNotEmpty() }
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    buildFeatures {
        buildConfig = true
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
    // the server's push for the leak alert (DESIGN.md 5.3.13): Firebase Cloud Messaging, the app's only library
    implementation(platform("com.google.firebase:firebase-bom:33.7.0"))
    implementation("com.google.firebase:firebase-messaging")
    // host unit tests (src/test: FocusGuideTest)
    testImplementation("junit:junit:4.13.2")
    // the BLE test driver (src/androidTest/.../BleOp.kt) only
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test.uiautomator:uiautomator:2.3.0")
}

// a release without the public name would talk to "https://:8443": refused at once
tasks.matching { it.name == "preReleaseBuild" }.configureEach {
    doFirst {
        require(publicName.isNotEmpty()) { "no ../.secrets/leakcam_domain (<name>.duckdns.org): the release build needs it" }
    }
}

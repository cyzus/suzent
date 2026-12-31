import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val mobileVersion = Properties().apply {
    rootProject.file("version.properties").inputStream().use { load(it) }
}

// Firebase options for Suzent app alerts. Without them the build still succeeds and alerts stay unavailable.
fun firebaseOption(name: String): String {
    val value = (providers.gradleProperty(name).orNull ?: System.getenv(name)).orEmpty().trim()
    check(value.all { it.isLetterOrDigit() || it in ":-_." }) { "$name has unexpected characters" }
    return "\"$value\""
}

val dictationOutput = layout.buildDirectory.dir("generated/nativeDictation")
val dictationNdk = "28.2.13676358"
val prepareDictation by tasks.registering(Exec::class) {
    val source = rootProject.file("../../packages/dictation")
    inputs.files(fileTree(source) { exclude("native/vendor/**", "native/target/**", "**/__pycache__/**") })
    inputs.property("ndkVersion", dictationNdk)
    outputs.dirs(dictationOutput.map { it.dir("assets") }, dictationOutput.map { it.dir("jni") })
    val ndk = androidComponents.sdkComponents.sdkDirectory.get().dir("ndk/$dictationNdk")
    commandLine("python3", source.resolve("native_build.py"), "android", dictationOutput.get().asFile, ndk.asFile)
}

android {
    ndkVersion = dictationNdk
    androidResources { noCompress += listOf("tzf", "onnx") }
    sourceSets["main"].assets.srcDir(dictationOutput.map { it.dir("assets") })
    sourceSets["main"].jniLibs.srcDir(dictationOutput.map { it.dir("jni") })
    namespace = "com.suzent.mobile"
    compileSdk = 36
    defaultConfig {
        applicationId = "com.suzent.mobile"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        minSdk = 26
        targetSdk = 36
        versionCode = mobileVersion.getProperty("versionCode").toInt()
        versionName = mobileVersion.getProperty("versionName")
        buildConfigField("String", "FIREBASE_PROJECT_ID", firebaseOption("SUZENT_FIREBASE_PROJECT_ID"))
        buildConfigField("String", "FIREBASE_API_KEY", firebaseOption("SUZENT_FIREBASE_API_KEY"))
        buildConfigField("String", "FIREBASE_SENDER_ID", firebaseOption("SUZENT_FIREBASE_SENDER_ID"))
    }
    signingConfigs {
        create("release") {
            storeFile = System.getenv("ANDROID_KEYSTORE_PATH")?.let { file(it) }
            storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
            keyAlias = System.getenv("ANDROID_KEY_ALIAS")
            keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
        }
    }
    buildTypes {
        // Debug builds are signed with the local debug key, so they cannot replace the Play Store app;
        // their own ID lets them install beside it.
        getByName("debug") {
            applicationIdSuffix = ".dev"
            versionNameSuffix = "-dev"
            buildConfigField("String", "FIREBASE_APP_ID", firebaseOption("SUZENT_FIREBASE_APP_ID_DEBUG"))
        }
        getByName("release") {
            signingConfig = signingConfigs.getByName("release")
            buildConfigField("String", "FIREBASE_APP_ID", firebaseOption("SUZENT_FIREBASE_APP_ID"))
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro",
            )
        }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    sourceSets["test"].resources.srcDir("../../../packages/mobile-contract")
    sourceSets["main"].assets.srcDir("../../../packages/SuzentCore/Sources/SuzentCore/Resources")
    sourceSets["test"].resources.srcDir("../../../packages/SuzentCore/Sources/SuzentCore/Resources")
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

tasks.named("preBuild") { dependsOn(prepareDictation) }

dependencies {
    implementation("androidx.browser:browser:1.8.0")
    implementation(platform("androidx.compose:compose-bom:2025.12.00"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.12.2")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.10.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.10.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.10.2")
    implementation(platform("com.google.firebase:firebase-bom:35.2.0"))
    implementation("com.google.firebase:firebase-messaging")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("androidx.media3:media3-exoplayer:1.11.2")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("io.noties.markwon:core:4.6.2")
    implementation("io.noties.markwon:ext-tables:4.6.2")
    implementation("io.noties.markwon:ext-strikethrough:4.6.2")
    implementation("org.mozilla:rhino:1.8.0")
    // Ed25519 for the phone's identity key; the platform only has it from Android 13.
    implementation("org.bouncycastle:bcprov-jdk18on:1.80")
    androidTestImplementation("androidx.test:runner:1.6.2")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20251224")
    testImplementation("com.squareup.okhttp3:mockwebserver:4.12.0")
}

val validateReleaseSigning by tasks.registering {
    doLast {
        val required = listOf("ANDROID_KEYSTORE_PATH", "ANDROID_KEYSTORE_PASSWORD", "ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD")
        val missing = required.filter { System.getenv(it).isNullOrBlank() }
        check(missing.isEmpty()) { "Release signing requires: ${missing.joinToString()}" }
        check(file(System.getenv("ANDROID_KEYSTORE_PATH")).isFile) { "Release keystore does not exist" }
    }
}
tasks.configureEach {
    if (name == "packageRelease" || name == "signReleaseBundle") {
        dependsOn(validateReleaseSigning)
    }
}

"""Build the same streaming decoder for Apple, Android and host tests."""

import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from build import HERE, REV, build

NATIVE = HERE / "native"
ANDROID = {
    "arm64-v8a": "aarch64-linux-android",
    "armeabi-v7a": "thumbv7neon-linux-androideabi",
    "x86_64": "x86_64-linux-android",
    "x86": "i686-linux-android",
}


def prepare():
    # The published 0.1.0 crate predates the Apache-licensed v10 API.
    # Fetch just the sources, skipping the upstream repository's 1+ GiB of models.
    vendor = NATIVE / "vendor"
    dest = vendor / "tinyasr"
    if (dest / REV).exists():
        return
    vendor.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=vendor) as tmp:

        def git(*args):
            subprocess.run(["git", "-C", tmp, *args], check=True)

        git("init", "-q")
        git("remote", "add", "origin", "https://github.com/dkaraush/tinyasr.git")
        git("fetch", "--depth=1", "--filter=blob:none", "origin", REV)
        git("checkout", REV, "--", "Cargo.toml", "src", "LICENSE")
        shutil.rmtree(Path(tmp) / ".git")
        (Path(tmp) / REV).touch()
        if dest.exists():
            shutil.rmtree(dest)
        Path(tmp).rename(dest)


def compile_lib(target, kind, directory, flags=()):
    subprocess.run(
        [
            "cargo",
            "rustc",
            "--locked",
            "--release",
            "--lib",
            "--target",
            target,
            "--target-dir",
            str(directory),
            "--crate-type",
            kind,
            "--",
            *flags,
        ],
        cwd=NATIVE,
        check=True,
    )
    return directory / target / "release"


def android(out, ndk):
    host = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}[
        platform.system()
    ]
    tools = ndk / "toolchains/llvm/prebuilt" / (host + "-x86_64") / "bin"
    for abi, target in ANDROID.items():
        clang = target.replace("thumbv7neon-", "armv7a-") + "26-clang"
        linker = tools / (clang + ".cmd" if host == "windows" else clang)
        flags = ["-C", f"linker={linker}", "-C", "link-arg=-Wl,-z,max-page-size=16384"]
        lib = compile_lib(target, "cdylib", out / "cargo", flags)
        dest = out / "jni" / abi
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(lib / "libsuzent_dictation.so", dest / "libsuzent_dictation.so")


def ios():
    simulator = os.environ["PLATFORM_NAME"] == "iphonesimulator"
    directory = Path(os.environ["DERIVED_FILE_DIR"])
    archives = []
    for arch in os.environ["ARCHS"].split():
        target = "x86_64-apple-ios" if arch == "x86_64" else "aarch64-apple-ios"
        if simulator and arch == "arm64":
            target += "-sim"
        lib = compile_lib(target, "staticlib", directory / "cargo")
        archives.append(lib / "libsuzent_dictation.a")
    subprocess.run(
        ["lipo", "-create", *archives, "-output", directory / "libsuzent_dictation.a"],
        check=True,
    )


if __name__ == "__main__":
    mode, output, *args = sys.argv[1:]
    prepare()
    out = Path(output).resolve()
    build(out / "assets/TinyASR" if mode == "android" else out)
    if mode == "android":
        android(out, Path(args[0]))
    elif mode == "ios":
        ios()
    elif mode == "desktop":
        subprocess.run(
            [
                "cargo",
                "build",
                "--locked",
                "--release",
                "--bin",
                "suzent-dictation",
                "--target-dir",
                NATIVE / "target",
            ],
            cwd=NATIVE,
            check=True,
        )
        binary = "suzent-dictation.exe" if os.name == "nt" else "suzent-dictation"
        shutil.copy2(NATIVE / "target/release" / binary, out / binary)
    elif mode != "host":
        raise ValueError(mode)

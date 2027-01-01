"""Build the same streaming decoder for Apple, Android and host tests."""

import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

from build import HERE, REV

NATIVE = HERE / "native"
ANDROID = {
    "arm64-v8a": "aarch64-linux-android",
    "armeabi-v7a": "thumbv7neon-linux-androideabi",
    "x86_64": "x86_64-linux-android",
    "x86": "i686-linux-android",
}


def prepare() -> None:
    # The published 0.1.0 crate predates the Apache-licensed v10 API.
    # Fetch small blobs up front for Git for Windows, skipping the upstream repository's 1+ GiB of models.
    vendor = NATIVE / "vendor"
    dest = vendor / "tinyasr"
    if (dest / REV).exists():
        return
    vendor.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=vendor) as tmp:

        def git(*args: str) -> None:
            subprocess.run(["git", "-C", tmp, *args], check=True)

        git("init", "-q")
        git("remote", "add", "origin", "https://github.com/dkaraush/tinyasr.git")
        git("fetch", "--depth=1", "--filter=blob:limit=2m", "origin", REV)
        git("checkout", REV, "--", "Cargo.toml", "src", "LICENSE")

        (Path(tmp) / REV).touch()
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(tmp, dest, ignore=shutil.ignore_patterns(".git"))


def compile_lib(
    target: str, kind: str, directory: Path, flags: tuple[str, ...] | list[str] = ()
) -> Path:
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


def android(out: Path, ndk: Path) -> None:
    host = {"Linux": "linux", "Darwin": "darwin", "Windows": "windows"}[
        platform.system()
    ]
    tools = ndk / "toolchains/llvm/prebuilt" / (host + "-x86_64") / "bin"
    for abi, target in ANDROID.items():
        clang = target.replace("thumbv7neon-", "armv7a-") + "26-clang"
        linker = tools / (clang + ".cmd" if host == "windows" else clang)
        flags = ["-C", f"linker={linker}", "-C", "link-arg=-Wl,-z,max-page-size=16384"]
        lib = compile_lib(target, "cdylib", NATIVE / "target", flags)
        dest = out / "jni" / abi
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(lib / "libsuzent_dictation.so", dest / "libsuzent_dictation.so")


def ios(out: Path) -> None:
    def archive(target: str) -> Path:
        return (
            compile_lib(target, "staticlib", NATIVE / "target")
            / "libsuzent_dictation.a"
        )

    simulator = NATIVE / "target/sim/libsuzent_dictation.a"
    simulator.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "lipo",
            "-create",
            archive("aarch64-apple-ios-sim"),
            archive("x86_64-apple-ios"),
            "-output",
            simulator,
        ],
        check=True,
    )
    subprocess.run(
        [
            "xcodebuild",
            "-create-xcframework",
            "-library",
            archive("aarch64-apple-ios"),
            "-library",
            simulator,
            "-output",
            out / "TinyASR.xcframework",
        ],
        check=True,
    )


if __name__ == "__main__":
    name = sys.argv[1]
    prepare()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp)
        if name == "android":
            android(out, Path(os.environ["ANDROID_NDK_HOME"]))
        elif name == "ios":
            ios(out)
        else:
            subprocess.run(
                ["cargo", "test", "--locked", "--release"], cwd=NATIVE, check=True
            )
            subprocess.run(
                [
                    "cargo",
                    "build",
                    "--locked",
                    "--release",
                    "--bin",
                    "suzent-dictation",
                ],
                cwd=NATIVE,
                check=True,
            )
            binary = "suzent-dictation.exe" if os.name == "nt" else "suzent-dictation"
            shutil.copy2(NATIVE / "target/release" / binary, out / binary)
        shutil.make_archive(name, "zip", out)

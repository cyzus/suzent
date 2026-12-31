//! Private JNI entry points for the Android recorder. The direct buffers are
//! read only during open. Every subsequent call is serialized by the recorder.
use super::*;
use jni::JNIEnv;
use jni::objects::{JByteArray, JByteBuffer, JObject, JString};
use jni::sys::{jlong, jstring};

#[unsafe(no_mangle)]
extern "system" fn Java_com_suzent_mobile_NativeDictation_open(
    mut env: JNIEnv,
    _: JObject,
    model: JByteBuffer,
    vad: JByteBuffer,
    language: JString,
) -> jlong {
    let mut open = || -> jni::errors::Result<jlong> {
        let language = env.get_string(&language)?;
        // SAFETY: JVM keeps both direct buffers reachable through this JNI call.
        Ok(unsafe {
            suzent_asr_open(
                env.get_direct_buffer_address(&model)?,
                env.get_direct_buffer_capacity(&model)?,
                env.get_direct_buffer_address(&vad)?,
                env.get_direct_buffer_capacity(&vad)?,
                language.as_ptr(),
            ) as jlong
        })
    };
    open().unwrap_or(0)
}

#[unsafe(no_mangle)]
extern "system" fn Java_com_suzent_mobile_NativeDictation_step(
    env: JNIEnv,
    _: JObject,
    handle: jlong,
    audio: JByteArray,
) -> jstring {
    let pcm = if audio.is_null() {
        None
    } else {
        let Ok(bytes) = env.convert_byte_array(audio) else {
            return ptr::null_mut();
        };
        Some(bytes)
    };
    let (bytes, n) = pcm
        .as_ref()
        .map_or((ptr::null(), 0), |v| (v.as_ptr(), v.len()));
    // SAFETY: the private Kotlin owner serializes operations until close.
    let output = unsafe { suzent_asr_step(handle as *mut Recognizer, bytes, n) };
    if output.is_null() {
        return ptr::null_mut();
    }
    // SAFETY: the transcript remains valid until the next step or close.
    let text = unsafe { CStr::from_ptr(output) }.to_string_lossy();
    env.new_string(text)
        .map(|s| s.into_raw())
        .unwrap_or(ptr::null_mut())
}

#[unsafe(no_mangle)]
extern "system" fn Java_com_suzent_mobile_NativeDictation_close(
    _: JNIEnv,
    _: JObject,
    handle: jlong,
) {
    // SAFETY: called once from the Kotlin finally block.
    unsafe { suzent_asr_close(handle as *mut Recognizer) };
}

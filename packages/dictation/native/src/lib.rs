//! One decoder per recording. Callers serialize open, push, finish and drop off the UI thread.
use std::ffi::{CStr, CString, c_char};
use std::ptr;
use tinyasr::{Event, Files, Models, Options, Session, Word};

#[cfg(target_os = "android")]
mod android;

// Session borrows the loaded weights. Keep them pinned together until the recording ends.
self_cell::self_cell! {
    struct Decoder {
        owner: Models,
        #[not_covariant]
        dependent: Session,
    }
}

#[derive(Default)]
struct Transcript {
    text: String,
    committed: usize,
}

impl Transcript {
    fn append(&mut self, words: Vec<Word>) {
        for word in words {
            if !self.text.is_empty() && !word.join {
                self.text.push(' ');
            }
            self.text.push_str(&word.text);
        }
    }

    fn apply(&mut self, events: Vec<Event>) {
        for event in events {
            let replace = matches!(event, Event::Replace(_));
            match event {
                Event::Partial { open, tail } => {
                    self.text.truncate(self.committed);
                    self.append(open);
                    self.append(tail);
                }
                Event::Commit(words) | Event::Replace(words) => {
                    self.text.truncate(if replace { 0 } else { self.committed });
                    self.append(words);
                    self.committed = self.text.len();
                }
                _ => {}
            }
        }
    }
}

pub struct Recognizer {
    decoder: Decoder,
    transcript: Transcript,
    output: CString,
    finished: bool,
}

impl Recognizer {
    pub fn open(asr: &[u8], vad: &[u8], language: &str) -> Option<Box<Self>> {
        let mut models = Models::load(Files { asr, vad }).ok()?;
        if !models.langs().contains(&language) {
            return None;
        }
        models.set_threads(2);
        let decoder = Decoder::try_new(models, |m| {
            Session::new(
                m,
                language,
                Options {
                    beam: 1,
                    low_cpu: true,
                    ..Options::default()
                },
            )
        })
        .ok()?;
        Some(Box::new(Self {
            decoder,
            transcript: Transcript::default(),
            output: CString::default(),
            finished: false,
        }))
    }

    pub fn advance(&mut self, pcm: Option<&[u8]>) -> Option<&CStr> {
        if self.finished {
            return None;
        }
        let events = if let Some(data) = pcm {
            if data.len() % 2 != 0 {
                return None;
            }
            let audio: Vec<_> = data
                .chunks_exact(2)
                .map(|b| f32::from(i16::from_le_bytes([b[0], b[1]])) / 32768.0)
                .collect();
            self.decoder.with_dependent_mut(|_, s| s.push(&audio))
        } else {
            self.finished = true;
            self.decoder.with_dependent_mut(|_, s| s.finish())
        };
        if !events.is_empty() {
            self.transcript.apply(events);
            self.output = CString::new(self.transcript.text.trim()).ok()?;
        }
        Some(&self.output)
    }
}

// C ABI used by Swift. Buffers are borrowed only for the call.
// Never unwind into a platform runtime, including on malformed model input.
#[unsafe(no_mangle)]
unsafe extern "C" fn suzent_asr_open(
    model: *const u8,
    size: usize,
    vad: *const u8,
    vad_size: usize,
    language: *const c_char,
) -> *mut Recognizer {
    if model.is_null() || vad.is_null() || language.is_null() {
        return ptr::null_mut();
    }
    std::panic::catch_unwind(|| {
        // SAFETY: callers supply readable model bytes and a NUL-terminated language.
        unsafe {
            Recognizer::open(
                std::slice::from_raw_parts(model, size),
                std::slice::from_raw_parts(vad, vad_size),
                CStr::from_ptr(language).to_str().ok()?,
            )
        }
        .map(Box::into_raw)
    })
    .ok()
    .flatten()
    .unwrap_or(ptr::null_mut())
}

#[unsafe(no_mangle)]
unsafe extern "C" fn suzent_asr_step(
    handle: *mut Recognizer,
    bytes: *const u8,
    size: usize,
) -> *const c_char {
    if handle.is_null() || (bytes.is_null() && size != 0) {
        return ptr::null();
    }
    std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        // SAFETY: single caller owns this live handle. NULL with zero length flushes it.
        let pcm = (!bytes.is_null()).then(|| unsafe { std::slice::from_raw_parts(bytes, size) });
        unsafe { &mut *handle }.advance(pcm).map(CStr::as_ptr)
    }))
    .ok()
    .flatten()
    .unwrap_or(ptr::null())
}

#[unsafe(no_mangle)]
unsafe extern "C" fn suzent_asr_close(handle: *mut Recognizer) {
    if !handle.is_null() {
        // SAFETY: the platform owner releases the pointer from open exactly once.
        drop(unsafe { Box::from_raw(handle) });
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn word(text: &str, join: bool) -> Word {
        Word {
            text: text.into(),
            join,
            start: 0.,
            end: 1.,
        }
    }

    #[test]
    fn revisions_only_replace_the_open_suffix() {
        let mut t = Transcript::default();
        t.apply(vec![
            Event::Commit(vec![word("One", false)]),
            Event::Partial {
                open: vec![word("too", false)],
                tail: vec![word("?", true)],
            },
        ]);
        assert_eq!(t.text, "One too?");
        t.apply(vec![Event::Partial {
            open: vec![],
            tail: vec![word("two", false)],
        }]);
        assert_eq!(t.text, "One two");
        t.apply(vec![Event::Commit(vec![word("two.", false)])]);
        assert_eq!(t.text, "One two.");
        t.apply(vec![Event::Replace(vec![
            word("你", false),
            word("好", true),
        ])]);
        assert_eq!(t.text, "你好");
    }

    #[test]
    fn null_handles_fail_closed() {
        unsafe {
            assert!(suzent_asr_step(ptr::null_mut(), ptr::null(), 0).is_null());
            suzent_asr_close(ptr::null_mut());
        }
    }
}

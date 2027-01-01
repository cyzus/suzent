//! Desktop helper. PCM comes only from stdin. EOF flushes, process termination cancels.
use std::{
    env, fs,
    io::{self, Read, Write},
};
use suzent_dictation::Recognizer;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = env::args().skip(1);
    let language = args.next().ok_or("missing language")?;
    let root = env::current_dir()?;
    let pack = args.next().ok_or("missing model pack")?;
    if !valid_pack(&pack) {
        return Err("invalid model pack".into());
    }
    let model = format!("{pack}.tzf");
    let mut session = Recognizer::open(
        &fs::read(root.join(model))?,
        &fs::read(root.join("silero_vad.onnx"))?,
        &language,
    )
    .ok_or("unable to load dictation model")?;
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    writeln!(output, "ready")?;
    output.flush()?;
    let mut chunk = [0u8; 3200];
    let mut used = 0;
    let mut previous = String::new();
    loop {
        let n = input.read(&mut chunk[used..])?;
        used += n;
        if used == chunk.len() || (n == 0 && used != 0) {
            let text = session
                .advance(Some(&chunk[..used]))
                .ok_or("invalid PCM")?
                .to_str()?;
            if text != previous {
                writeln!(output, "text {}", text.replace(['\n', '\r'], " "))?;
                output.flush()?;
                previous.clear();
                previous.push_str(text);
            }
            used = 0;
        }
        if n == 0 {
            break;
        }
    }
    let result = session
        .advance(None)
        .ok_or("finalization failed")?
        .to_str()?;
    writeln!(output, "done {}", result.replace(['\n', '\r'], " "))?;
    output.flush()?;
    Ok(())
}

fn valid_pack(pack: &str) -> bool {
    pack.split('-')
        .all(|code| !code.is_empty() && code.bytes().all(|byte| byte.is_ascii_lowercase()))
}

#[test]
fn accepts_only_model_identifiers() {
    for pack in ["zh", "en-es-it-pt", "nl-sv-no-da-is-af"] {
        assert!(valid_pack(pack));
    }
    for pack in ["", "../other", "a/b", "zh.tzf", "a--b", "-a", "c:foo"] {
        assert!(!valid_pack(pack));
    }
}

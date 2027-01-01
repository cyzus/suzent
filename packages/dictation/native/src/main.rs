//! Desktop helper. PCM comes only from stdin. EOF flushes, process termination cancels.
use std::{
    env, fs,
    io::{self, Read, Write},
};
use suzent_dictation::Recognizer;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let language = env::args().nth(1).ok_or("missing language")?;
    let root = env::current_exe()?
        .parent()
        .ok_or("missing model directory")?
        .to_owned();
    let model = if language.starts_with("zh") {
        "zh.tzf"
    } else {
        "en-es-it-pt.tzf"
    };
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

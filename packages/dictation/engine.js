// One isolated WebView per recording. Only PCM crosses into the recognizer.
let api, session, asset, offset;
let state = 'loading';
let committed = [], provisional = [];
function bytes(value) {
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(value);
    const raw = atob(value);
    const data = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) data[i] = raw.charCodeAt(i);
    return data;
}
const heap = () => new Uint8Array(api.memory.buffer);
function beginAsset(size) {
    asset = [api.tinyasr_alloc(size), size];
    offset = asset[0];
}
function writeAsset(chunk) {
    const data = bytes(chunk);
    heap().set(data, offset);
    offset += data.length;
}
function load(name) {
    if (typeof document === 'undefined') {
        importScripts(name + '.js');
        if (!asset || offset !== asset[0] + asset[1]) throw new Error('Incomplete ASR asset');
        const result = asset;
        asset = null;
        return result;
    }
    return new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.onload = () => {
            script.remove();
            if (asset && offset === asset[0] + asset[1]) resolve(asset);
            else reject(new Error('Incomplete ASR asset'));
            asset = null;
        };
        script.onerror = reject;
        script.src = name + '.js';
        document.head.appendChild(script);
    });
}
function stringAt(p) {
    if (!p) throw new Error('Recognition failed');
    const memory = heap();
    return new TextDecoder().decode(memory.subarray(p, memory.indexOf(0, p)));
}
async function start(language) {
    const {instance} = await WebAssembly.instantiate(bytes(wasm), {env:{now: () => performance.now() / 1000}});
    api = instance.exports;
    const vad = await load('silero_vad.onnx');
    const model = await load(language.startsWith('zh') ? 'zh.tzf' : 'en-es-it-pt.tzf');
    const err = api.tinyasr_alloc(512);
    const handle = api.tinyasr_load(...model, ...vad, err, 512);
    api.tinyasr_dealloc(...model);
    api.tinyasr_dealloc(...vad);
    if (!handle) throw new Error(stringAt(err));
    const lang = new TextEncoder().encode(language + '\0');
    const p = api.tinyasr_alloc(lang.length);
    heap().set(lang, p);
    session = api.tinyasr_session_new(handle, p, api.tinyasr_clock(), 1, 0, err, 512);
    if (!session) throw new Error(stringAt(err));
    api.tinyasr_dealloc(p, lang.length);
    api.tinyasr_dealloc(err, 512);
    state = 'ready';
}
function transcript(events) {
    for (const e of events) {
        if (e.type === 'partial') provisional = [...e.open, ...e.tail];
        else if (e.type === 'commit' || e.type === 'replace') {
            committed = e.type === 'commit' ? committed.concat(e.words) : e.words;
            provisional = [];
        }
    }
    return committed.concat(provisional).map((w,i) => (i && !w.join ? ' ' : '') + w.text).join('').trim();
}
function push(base64) {
    const samples = typeof base64 === "string" ? new Int16Array(bytes(base64).buffer) : base64;
    const size = samples.length * 4;
    const p = api.tinyasr_alloc(size);
    try {
        const pcm = new Float32Array(api.memory.buffer, p, samples.length);
        for (let i=0; i<samples.length; ++i) pcm[i] = samples[i] / 32768;
        return transcript(JSON.parse(stringAt(api.tinyasr_session_push(session, p, samples.length))));
    } finally { api.tinyasr_dealloc(p, size); }
}
function finish() {
    const text = transcript(JSON.parse(stringAt(api.tinyasr_session_finish(session))));
    api.tinyasr_session_free(session);
    return text;
}
if (typeof document !== 'undefined') start(location.hash.slice(1)).catch(() => { state = 'error'; });

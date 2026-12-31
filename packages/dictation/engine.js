// One isolated mobile WebView or desktop worker per recording.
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
// Native hosts stream bundled files in bounded chunks into the WASM heap.
// The desktop worker can read the same files directly.
let resumeLoad;
function beginAsset(size) {
    if (asset || !resumeLoad || size <= 0) throw new Error('Unexpected ASR asset');
    asset = api ? [api.tinyasr_alloc(size), size] : new Uint8Array(size);
    offset = 0;
    return 'ok';
}
function writeAsset(chunk) {
    const data = typeof chunk === 'string' ? bytes(chunk) : chunk;
    if (api) heap().subarray(asset[0], asset[0] + asset[1]).set(data, offset);
    else asset.set(data, offset);
    offset += data.length;
    return 'ok';
}
function finishAsset() {
    if (offset !== (api ? asset[1] : asset.length)) throw new Error('Incomplete ASR asset');
    state = 'loading';
    resumeLoad(asset);
    resumeLoad = asset = null;
    return 'ok';
}
async function load(name) {
    const result = new Promise(resolve => { resumeLoad = resolve; });
    if (typeof importScripts === 'function') {
        const response = await fetch(name);
        if (!response.ok) throw new Error('Missing ASR asset');
        const data = new Uint8Array(await response.arrayBuffer());
        beginAsset(data.length);
        writeAsset(data);
        finishAsset();
    } else {
        state = name;
    }
    return result;
}
function startMobile(language) {
    start(language).catch(() => { state = 'error'; });
    return 'ok';
}
function stringAt(p) {
    if (!p) throw new Error('Recognition failed');
    const memory = heap();
    return new TextDecoder().decode(memory.subarray(p, memory.indexOf(0, p)));
}
async function start(language) {
    const {instance} = await WebAssembly.instantiate(await load('tinyasr.wasm'), {env:{now: () => performance.now() / 1000}});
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

// Exercise the packaged scripts without a network, microphone or native SDK.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {test} from 'node:test';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';

const [, , directory, language = 'zh-Hans', recording, expected] = process.argv;

async function engine(lang) {
    const context = vm.createContext({atob, performance, TextDecoder, TextEncoder});
    vm.runInContext(readFileSync(join(directory, 'engine.js'), 'utf8'), context);
    context.startMobile(lang);
    for (const file of ['tinyasr.wasm', 'silero_vad.onnx', lang.startsWith('zh') ? 'zh.tzf' : 'en-es-it-pt.tzf']) {
        while (vm.runInContext('state', context) === 'loading') await wait(10);
        assert.equal(vm.runInContext('state', context), file);
        const data = readFileSync(join(directory, file));
        context.beginAsset(data.length);
        for (let i = 0; i < data.length; i += 262144) {
            context.writeAsset(data.subarray(i, i + 262144).toString('base64'));
        }
        context.finishAsset();
    }
    return context;
}

test('previews revise open words without duplicating committed text', () => {
    const source = readFileSync(new URL('engine.js', import.meta.url), 'utf8');
    const context = vm.createContext({});
    vm.runInContext(source, context);
    const {transcript} = context;
    assert.equal(transcript([{type:'partial', open:[], tail:[{text:'one'}]}]), 'one');
    assert.equal(transcript([{type:'commit', words:[{text:'One'}]},
        {type:'partial', open:[{text:'two'}], tail:[{text:'? ', join:true}]}]), 'One two?');
    assert.equal(transcript([{type:'partial', open:[], tail:[{text:'more'}]}]), 'One more');
    assert.equal(transcript([{type:'replace', words:[{text:'你'}, {text:'好', join:true}]}]), '你好');
});

test('offline streaming and finalization', {skip: !directory, timeout: 120000}, async () => {
    const context = await engine(language);
    while (vm.runInContext('state', context) === 'loading') await wait(50);
    assert.equal(vm.runInContext('state', context), 'ready');
    const pcm = recording ? readFileSync(recording) : Buffer.alloc(32000);
    let partial = false;
    for (let i = 0; i < pcm.length; i += 3200) {
        const result = context.push(pcm.subarray(i, i + 3200).toString('base64'));
        if (result.length) partial = true;
    }
    const final = context.finish();
    assert.equal(partial, Boolean(recording));
    if (!recording) assert.equal(final, '');
    else assert.ok(final && final.includes(expected || ''), final);
});

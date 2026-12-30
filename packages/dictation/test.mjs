// Exercise the packaged scripts without a network, microphone or native SDK.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {test} from 'node:test';
import {setTimeout as wait} from 'node:timers/promises';
import vm from 'node:vm';

const [, , directory, language = 'zh-Hans', recording, expected] = process.argv;

function engine(lang) {
    const context = vm.createContext({
        location: {hash: '#' + lang},
        document: {
            createElement: () => ({remove() {}}),
            head: {appendChild(script) {
                load(script.src);
                script.onload();
            }},
        },
        atob, performance, TextDecoder, TextEncoder,
    });
    function load(file) {
        vm.runInContext(readFileSync(join(directory, file), 'utf8'), context, {filename: file});
    }
    load('runtime.js');
    load('engine.js');
    return context;
}

test('previews revise open words without duplicating committed text', () => {
    const source = readFileSync(new URL('engine.js', import.meta.url), 'utf8');
    const context = vm.createContext({location: {hash: '#en'}, wasm: '', atob});
    vm.runInContext(source, context);
    const {transcript} = context;
    assert.equal(transcript([{type:'partial', open:[], tail:[{text:'one'}]}]), 'one');
    assert.equal(transcript([{type:'commit', words:[{text:'One'}]},
        {type:'partial', open:[{text:'two'}], tail:[{text:'? ', join:true}]}]), 'One two?');
    assert.equal(transcript([{type:'partial', open:[], tail:[{text:'more'}]}]), 'One more');
    assert.equal(transcript([{type:'replace', words:[{text:'你'}, {text:'好', join:true}]}]), '你好');
});

test('offline streaming and finalization', {skip: !directory, timeout: 120000}, async () => {
    const context = engine(language);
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

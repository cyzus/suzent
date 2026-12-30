// One dedicated worker per utterance. Incoming PCM stays ordered while loading.
importScripts('runtime.js', 'engine.js');
let loading;
let last = '';
self.onmessage = async ({data}) => {
    try {
        if (data.language) {
            loading = start(data.language);
            await loading;
            self.postMessage({type: 'ready'});
            return;
        }
        await loading;
        if (data === 'stop') {
            self.postMessage({type: 'done', text: finish()});
            self.close();
        } else {
            const text = push(data);
            if (text !== last) self.postMessage({type: 'text', text});
            last = text;
        }
    } catch {
        self.postMessage({type: 'error'});
        self.close();
    }
};

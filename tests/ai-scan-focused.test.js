'use strict';
// Run the real page and its helpers with in-memory screenshots. No network, Firebase or saved key.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const read = name => fs.readFileSync(path.join(__dirname, '..', name), 'utf8');
const html = read('index.html');

function scanner(files, respond) {
    const nodes = new Map(), requests = [], events = [], reads = {}, alerts = [];
    function element(id) {
        if (!nodes.has(id)) nodes.set(id, {
            value: '', classList: { add() {}, remove() {}, toggle() {} },
            addEventListener() {}, insertAdjacentElement() {}
        });
        return nodes.get(id);
    }
    element('openaiApiKey').value = 'mock-key';
    element('imageInput').files = files.map(id => ({ id, type: 'image/png' }));
    const ctx = {
        document: {
            getElementById: element,
            createElement() {
                let source;
                return {
                    getContext: () => ({ drawImage: img => { source = img.src; } }),
                    toDataURL: type => (type === 'image/jpeg' ? 'preview:' : 'crop:') + source.split(':').pop()
                };
            }
        },
        FileReader: class {
            readAsDataURL(file) {
                reads[file.id] = (reads[file.id] || 0) + 1;
                events.push('read:' + file.id);
                queueMicrotask(() => file.id === 'broken' ? this.onerror() :
                    this.onload({ target: { result: 'original:' + file.id } }));
            }
        },
        Image: class {
            set src(value) {
                this.source = value;
                this.width = 1200; this.height = 2400;
                queueMicrotask(() => this.onload());
            }
            get src() { return this.source; }
        },
        async fetch(url, { body }) {
            assert.equal(url, 'https://api.openai.com/v1/chat/completions');
            const payload = JSON.parse(body);
            const [text, image] = payload.messages[0].content;
            const spec = payload.response_format.json_schema;
            const { url: source, detail } = image.image_url;
            const id = source.split(':').pop();
            const request = { id, source, detail, name: spec.name, prompt: text.text, schema: spec.schema };
            requests.push(request);
            events.push('start:' + spec.name + ':' + id);
            const result = await respond(request, events);
            events.push('end:' + spec.name + ':' + id);
            return { ok: true, json: async () => ({
                choices: [{ message: { content: JSON.stringify(result) }, finish_reason: 'stop' }]
            }) };
        },
        console: { log() {}, warn() {}, error() {} }, alert: value => alerts.push(value),
        setTimeout: callback => queueMicrotask(callback),
        addEventListener() {}, initializeApp() {}, getDatabase() {}, ref() {}, onValue() {}
    };
    ctx.window = ctx;
    vm.createContext(ctx);
    for (const [, name] of html.matchAll(/<script src="([\w-]+\.js)"><\/script>/g)) {
        vm.runInContext(read(name), ctx, { filename: name });
    }
    vm.runInContext(html.match(/<script type="module">([\s\S]*?)<\/script>/)[1]
        .replace(/^\s*import\s+[^;]+;\s*$/gm, ''), ctx, { filename: 'index.html' });
    return { ctx, requests, alerts, events, reads, element };
}

const classify = 'pokemon_go_image_classifier';
const ordinary = 'pokemon_go_forced_field_extractor';
const storage = 'pokemon_go_storage_header_verifier';
const cases = {
    bag: ['ITEM_GREENPASS_SCREEN', ''], coin: ['SHOP_COIN_SCREEN', ''],
    shiny: ['SHINY_LEGENDARY_SCREEN', '傳說的寶可夢,幻,究極異獸&異色'],
    armor: ['ARMORED_MEWTWO_SCREEN', '特殊&傳說的寶可夢,幻,究極異獸'],
    costume: ['COSTUME_CATEGORY_SCREEN', ''], unknown: ['OTHER', '']
};
function classification(id) {
    const [image_type, search_query] = cases[id];
    return { image_type, search_query };
}

async function focusedScan() {
    let releaseStorage, bagPass = 0;
    const holdStorage = new Promise(resolve => { releaseStorage = resolve; });
    const app = scanner(Object.keys(cases), async ({ id, name }) => {
        if (name === classify) return classification(id);
        if (name === storage) {
            await holdStorage;
            return { header_type: 'item', relevant_header_label: '道具', storage_text: '391/875', outcome: 'verified' };
        }
        if (id === 'bag') return ++bagPass === 1
            ? { header_type: 'item', item_bag: '391/875', masterball: '×1', rarecandy: 'ｘ１，７９６', greenpass: '' }
            : { greenpass: '２８５張', masterball: '999', item_bag: '300/400', header_type: 'item' };
        if (id === 'coin') return { coin: '２，９４０' };
        if (id === 'costume') return { costume: '（１２）' };
        if (id === 'armor') return { rare_list: '稀有裝甲超夢2隻' };
        if (id === 'shiny') return { visible_query: cases.shiny[1], active_tab: 'pokemon',
            source_region: 'pokemon_tab_summary', raw_summary_text: '寶可夢 (12)', target_summary_readable: true };
        throw new Error('unexpected extraction');
    });
    const scan = app.ctx.autoScan();
    await new Promise(resolve => setImmediate(resolve));
    const duringStorage = bagPass;
    releaseStorage();
    await scan;
    const diag = app.ctx.exportAiScanDiagnostics();
    assert(!diag.failure, JSON.stringify(diag.failure));
    const get = id => app.requests.filter(r => r.name !== classify && r.name !== storage && r.id === id);
    assert.equal(duringStorage, 2, 'recovery should be in flight before independent storage verification finishes');
    assert.equal(app.requests.filter(r => r.name === classify).length, 6);
    assert.equal(get('unknown').length, 0);
    assert.equal(get('bag').length, 2);
    assert.equal(get('bag')[0].schema.required.length, 5);
    assert.deepEqual(get('bag')[1].schema.required, ['greenpass']);
    assert.match(get('bag')[1].prompt, /補掃目標[^【]*greenpass/);
    assert.deepEqual(get('coin')[0].schema.required, ['coin']);
    assert.doesNotMatch(get('coin')[0].prompt, /"pokemon_list"\s*:/);
    assert.equal(get('shiny')[0].schema.required.length, 5);
    assert.doesNotMatch(get('shiny')[0].prompt, /"shiny_leg"\s*:/);
    assert.equal(get('armor')[0].source, 'original:armor');
    for (const req of app.requests) {
        assert.equal(req.schema.additionalProperties, false);
        assert.deepEqual(Object.keys(req.schema.properties).sort(), [...req.schema.required].sort());
    }
    for (const [key, value] of Object.entries({
        st_item_bag: '875', st_poke_bag: '', st_masterball: '1', st_rarecandy: '1796',
        st_greenpass: '285', st_coin: '2940', st_shiny_leg: '12', st_costume: '12'
    })) assert.equal(app.element(key).value, value, key);
    assert.match(app.element('g_rare_list').value, /裝甲超夢2隻/);
    assert.equal(app.reads.bag, 2, 'one preview and one original shared with storage and recovery');
    assert.equal(diag.request_counts.ordinary_recovery, 1);
    assert.equal(diag.request_counts.total, 13);
    assert.equal(diag.images[0].ordinary.recovery_fields.join(), 'greenpass');
    assert.doesNotMatch(JSON.stringify(diag), /mock-key|original:bag|preview:bag/);
}

async function retryWithBetterEvidence() {
    let pass = 0;
    const app = scanner(['costume', 'broken', 'coin'], async ({ name, id }) => {
        if (name === classify) return classification(id);
        if (id === 'coin') return { coin: '294' };
        return { costume: ++pass === 1 ? 'CP 134' : '（０）' };
    });
    await app.ctx.autoScan();
    const diag = app.ctx.exportAiScanDiagnostics();
    assert(!diag.failure, JSON.stringify(diag.failure));
    assert.equal(diag.images[1].failures[0].stage, 'preparation');
    assert.equal(app.element('st_coin').value, '294');
    assert.equal(app.element('st_costume').value, '0');
    const retry = app.requests.filter(r => r.name === ordinary && r.id === 'costume');
    assert.deepEqual(retry.map(r => r.source), ['preview:costume', 'original:costume']);
    assert.equal(retry[1].detail, 'high');
    assert.deepEqual(retry[1].schema.required, ['costume']);
    assert.equal(diag.images[2].ordinary.primary_result.coin, '294');
}

async function mixedPriority() {
    const app = scanner(['hundo', 'bag', 'coin', 'unknown'], async ({ id, name }) => {
        if (name === classify) return id === 'hundo'
            ? { image_type: 'HUNDO_LEGENDARY_SCREEN', search_query: '傳說的寶可夢,幻,究極異獸&4*' }
            : classification(id);
        if (name === 'pokemon_go_hundo_count_extractor') return {
            hundo_leg: '0', raw_count_text: '(0)', active_tab: 'pokemon',
            count_source: 'pokemon_search_result_summary', relative_position: 'associated_with_active_pokemon_tab',
            has_parentheses: true, has_slash: false, confidence: 0.99
        };
        if (name === 'pokemon_go_hundo_smart_extractor_v2') return {
            detected_card_count: 0, scan_complete: true, bottom_edge_checked: true,
            enumeration_confidence: 0.99, cards: []
        };
        if (name === storage) return {
            header_type: 'item', relevant_header_label: '道具', storage_text: '391/875', outcome: 'verified'
        };
        if (id === 'bag') return {
            header_type: 'item', item_bag: '391/800', masterball: '1', rarecandy: '88', greenpass: '285'
        };
        return { coin: '294' };
    });
    await app.ctx.autoScan();
    const diag = app.ctx.exportAiScanDiagnostics();
    assert(!diag.failure, JSON.stringify(diag.failure));
    assert.equal(diag.smart_hundo_priority_processed_count, 1);
    assert.equal(diag.smart_hundo_files, 1);
    assert.equal(diag.request_counts.hundo_count, 1);
    assert.equal(diag.request_counts.hundo_card, 1);
    assert.equal(diag.request_counts.ordinary_recovery, 0);
    assert.equal(diag.storage_reconciliation.item_bag.status, 'conflicting');
    assert.equal(app.element('st_item_bag').value, '');
    assert.equal(app.element('st_coin').value, '294');
    assert.equal(app.element('st_greenpass').value, '285');
    assert(!app.requests.some(r => r.name === ordinary && r.id === 'hundo'));
    const card = app.requests.find(r => r.name === 'pokemon_go_hundo_smart_extractor_v2');
    assert.equal(card.source, 'original:hundo');
    assert.equal(card.detail, 'high');
    const cardDone = app.events.indexOf('end:' + card.name + ':hundo');
    assert(cardDone >= 0 && cardDone < app.events.indexOf('start:' + classify + ':coin'));
    assert(app.events.indexOf('end:' + classify + ':coin') < app.events.indexOf('start:' + ordinary + ':bag'));
}

async function independentHeader() {
    let pass = 0;
    const app = scanner(['bag'], ({ name }) => {
        if (name === classify) return classification('bag');
        if (name === storage) return {
            header_type: 'item', relevant_header_label: '道具', storage_text: '400/1150', outcome: 'verified'
        };
        if (++pass <= 3) throw new Error('request failed');
        return { greenpass: 'x285', rarecandy: 'XL 76', masterball: '1' };
    });
    await app.ctx.autoScan();
    const diag = app.ctx.exportAiScanDiagnostics();
    assert.equal(diag.storage_reconciliation.item_bag.status, 'verified');
    assert.equal(app.element('st_item_bag').value, '1150');
    assert.equal(app.element('st_greenpass').value, '285');
    assert.equal(app.element('st_rarecandy').value, '');
    assert.equal(diag.request_counts.ordinary_recovery, 1);
    const retry = app.requests.filter(r => r.name === ordinary).at(-1);
    assert.deepEqual(retry.schema.required.sort(), ['greenpass', 'masterball', 'rarecandy']);
}

async function staleAndUnreadable() {
    let release;
    const blocked = new Promise(resolve => { release = resolve; });
    const app = scanner(['coin', 'bag', 'armor'], async ({ name, id }) => {
        if (name === classify) {
            if (id !== 'costume') await blocked;
            return classification(id);
        }
        return { costume: '18' };
    });
    const stale = app.ctx.autoScan();
    await new Promise(resolve => setImmediate(resolve));
    app.element('imageInput').files = [{ id: 'costume', type: 'image/png' }];
    await app.ctx.autoScan();
    release();
    await stale;
    assert.equal(app.ctx.exportAiScanDiagnostics().total_files, 1);
    assert.equal(app.element('st_costume').value, '18');
    assert.equal(app.requests.filter(r => r.name === ordinary).length, 1);
    assert(!app.requests.some(r => r.id === 'armor'));
    const bad = scanner(['broken'], () => { throw new Error('no requests expected'); });
    await bad.ctx.autoScan();
    assert.equal(bad.requests.length, 0);
    assert.equal(bad.ctx.exportAiScanDiagnostics().images[0].failures[0].stage, 'preparation');
    assert.equal(bad.element('aiAutoBtn').disabled, false);
    assert.match(bad.element('aiAutoStatus').innerHTML, /圖片讀取失敗/);
}

async function categorySource() {
    const app = scanner(['overview'], ({ name }) => {
        if (name === classify) return { image_type: 'CATEGORY_OVERVIEW_SCREEN', search_query: '' };
        if (name === storage) return {
            header_type: 'pokemon', relevant_header_label: '寶可夢', storage_text: '３７３／１，１５０', outcome: 'verified'
        };
        if (name === 'pokemon_go_max_category_count_evidence') return {
            dyna_label: '極巨化', dyna_count: '42', dyna_position: 'directly_below_label',
            giga_label: '超極巨化', giga_count: '9', giga_position: 'directly_below_label'
        };
        return {
            header_type: 'pokemon', poke_bag: '373/1150', shiny: '36', costume: '9',
            bg_comm: '6', bg_special: '1', dyna: '42', giga: '42', perfect: '0'
        };
    });
    await app.ctx.autoScan();
    assert.equal(app.reads.overview, 2, 'primary, capacity and max category all reuse one original');
    assert.equal(app.requests.length, 4);
    for (const req of app.requests.filter(r => r.name !== classify)) {
        assert.equal(req.detail, 'high');
        assert.equal(req.source, req.name === storage ? 'crop:overview' : 'original:overview');
    }
    assert.equal(app.element('st_dyna').value, '42');
    assert.equal(app.element('st_giga').value, '9');
    assert.equal(app.element('st_poke_bag').value, '1150');
    assert.equal(app.element('st_item_bag').value, '');
    assert.equal(app.element('st_perfect').value, '0');
}

function numbers() {
    const { ctx } = scanner([], () => {});
    const parse = vm.runInContext('extractSingleNumber', ctx);
    for (const value of ['CP 55', '99%', '８０％', '10 22', '12,34', '22/800', '4+2', '1.00', 'x3']) {
        assert.equal(parse(value), '', value);
    }
    for (const [value, expected] of [['（１２）', '12'], ['１，７９６', '1796'], ['0', '0'], ['４０等', '40']]) {
        assert.equal(parse(value), expected, value);
    }
}

(async () => {
    numbers();
    await categorySource();
    await mixedPriority();
    await independentHeader();
    await staleAndUnreadable();
    await focusedScan();
    await retryWithBetterEvidence();
    console.log('Focused scan integration passed with mock screenshots and no live requests.');
})().catch(error => { console.error(error); process.exitCode = 1; });

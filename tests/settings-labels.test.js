const fs = require('fs');
const path = require('path');
const assert = require('assert');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');

const escapeRegExp = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const settings = [
    {
        id: 'googleSheetId',
        label: 'Google 試算表 ID',
        help: '帳號資料同步到哪一份試算表'
    },
    {
        id: 'gasUrl',
        label: 'Apps Script 同步網址',
        help: '負責新增、售出、刪除與同步'
    },
    {
        id: 'openaiApiKey',
        label: 'OpenAI API Key',
        help: '提供網站內 AI 圖片辨識'
    }
];

for (const { id, label, help } of settings) {
    const inputPattern = new RegExp(`<input[^>]*\\bid=["']${escapeRegExp(id)}["'][^>]*>`);
    assert.match(html, inputPattern, `${id} input must remain present`);

    const labelPattern = new RegExp(
        `<label[^>]*\\bfor=["']${escapeRegExp(id)}["'][^>]*>[\\s\\S]*?${escapeRegExp(label)}[\\s\\S]*?<\\/label>`
    );
    assert.match(
        html,
        labelPattern,
        `${id} must have a persistent visible label; placeholder text alone is not enough`
    );

    assert.ok(
        html.includes(help),
        `${id} must include a short explanation of what the setting controls`
    );
}

assert.match(
    html,
    /aria-label=["']系統連線設定["']/,
    'settings controls must be grouped as 系統連線設定'
);
assert.match(
    html,
    /<details(?![^>]*\bopen\b)[^>]*aria-label=["']系統連線設定["'][^>]*>[\s\S]*?<summary[^>]*>[\s\S]*?⚙️ 系統設定[\s\S]*?<\/summary>/,
    'global settings must be collapsed by default behind the system settings control'
);
assert.match(
    html,
    /id=["']saveBtn["'][^>]*>[\s\S]*?儲存以上設定[\s\S]*?<\/button>/,
    'save button must make it clear that it saves the settings above'
);

console.log('settings label regression tests passed');

// The installed version stays visible even when Firebase or the network is unavailable.
const header = html.match(/<header\b[^>]*>([\s\S]*?)<\/header>/)[1];
const heading = header.match(/<h1\b[^>]*>([\s\S]*?)<\/h1>/)[1];
const version = heading.match(/id="appVersion"[^>]*>(V\d+(?:\.\d+)*)<\/span>/)[1];
assert.equal((html.match(/id="appVersion"/g) || []).length, 1);
assert(html.includes('<title>寶可夢進銷存 ' + version + ' 極致旗艦版</title>'));
const stamp = header.match(/<p id="versionUpdated"[^>]*>([\s\S]*?)<\/p>/)[1];
assert(header.indexOf('</h1>') < header.indexOf(stamp) && header.indexOf(stamp) < header.indexOf('<details'));
assert(stamp.includes('更新時間') && stamp.includes('台灣時間'));
const [, iso, shown] = stamp.match(/<time\b[^>]*datetime="([^"]+)">([^<]+)<\/time>/);
assert.match(iso, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}\+08:00$/);
const taipei = new Date(Date.parse(iso) + 8 * 60 * 60 * 1000);
assert.equal(shown, taipei.toISOString().slice(0, 16).replace(/-/g, '/').replace('T', ' '));
console.log('Version and Taiwan update time regression tests passed');

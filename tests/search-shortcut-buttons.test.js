'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const searchSection = source.split('<span class="text-[10px] font-bold text-gray-400 mr-1">搜尋</span>')[1]?.split('</div>')[0];
assert.ok(searchSection, 'search shortcut section must exist');

const shortcuts = [
  ['無極汰那', '無極汰那'],
  ['神獸', '傳說的寶可夢,幻,究極異獸'],
  ['百神', '傳說的寶可夢,幻,究極異獸&4*'],
  ['百超極巨', '4*&極巨化,超極巨化'],
  ['色神', '傳說的寶可夢,幻,究極異獸&異色'],
  ['裝甲超夢', '特殊&傳說的寶可夢,幻,究極異獸'],
  ['背卡', '極巨化,超極巨化&背卡'],
  ['水墨背卡', '384,888,889&特別背卡'],
  ['銀冠體質', '4攻擊,4防禦&4攻擊,4hp&4防禦,4hp&!4*&!暗影'],
  ['16–20', '年16-20'],
  ['16–20神', '年16-20&傳說的寶可夢,幻,究極異獸'],
  ['調查雙鳥', '調查&洛奇亞,鳳王']
];

const buttons = [...searchSection.matchAll(/<button\b[^>]*>[^<]*<\/button>/g)].map(match => match[0]);
assert.equal(buttons.length, shortcuts.length, 'search buttons must match the configured shortcuts');
assert.deepEqual(
  buttons.map(button => button.match(/>([^<]+)<\/button>$/)?.[1]),
  shortcuts.map(([label]) => label),
  'search shortcut buttons should appear in the requested order'
);
for (let i = 0; i < shortcuts.length; i++) {
  const [label, query] = shortcuts[i];
  assert.ok(buttons[i].includes(`window.copySimpleText('${query}', this)`), `${label} should preserve its search query`);
}
assert.match(buttons[0], /id="eternatusSearchButton"[^>]*aria-label="複製無極汰那搜尋指令"/);
assert.match(buttons[3], /id="hundoDynamaxSearchButton"[^>]*aria-label="複製百超極巨搜尋指令"/);
assert.match(buttons[7], /id="inkBackgroundSearchButton"[^>]*aria-label="複製水墨背卡搜尋指令"/);
assert.match(buttons[8], /id="silverCapIvSearchButton"[^>]*aria-label="複製銀冠體質搜尋指令"/);
assert.match(buttons[11], /id="researchBirdsSearchButton"[^>]*aria-label="複製調查雙鳥搜尋指令"/);
console.log('PASS search shortcut order, button labels, and unchanged queries');

const vm = require('node:vm');
for (const button of buttons) {
  assert.match(button, /class="search-shortcut"/, 'all search shortcuts share the same style');
}
const styles = [...source.matchAll(/\.search-shortcut\b[^{]*\{([^}]+)\}/g)].map(match => match[1]);
assert.match(styles[0], /background(?:-color)?:\s*#fff;/);
assert.match(styles[0], /color:\s*#1d4ed8;/);
assert.match(styles[0], /flex:\s*none;/);
assert.doesNotMatch(styles.join('\n'), /\b(?:transform|scale|zoom)\s*:/);
assert.doesNotMatch(styles.slice(1).join('\n'), /\b(?:background(?:-color)?|padding|border-width|font-size|width|height)\s*:/);
assert.match(source, /id="searchCopyStatus"[^>]*role="status"/);
const copyScript = source.match(/<script id="searchShortcutCopy">([\s\S]*?)<\/script>/)[1];

async function checkFeedback() {
  const status = { textContent: '' };
  const timers = new Set();
  const writes = [];
  const navigator = { clipboard: { writeText: async text => writes.push(text) } };
  const window = {};
  let area, fallbackSuccess = true, focusRestored = false;
  const document = {
    getElementById(id) { assert.equal(id, 'searchCopyStatus'); return status; },
    activeElement: { focus(options) { focusRestored = options.preventScroll; } },
    createElement(tag) {
      assert.equal(tag, 'textarea');
      area = {
        style: {}, focus() {}, select() { this.selected = true; }, setSelectionRange() {},
        remove() { this.removed = true; }
      };
      return area;
    },
    body: { appendChild() {} },
    execCommand(cmd) {
      assert.equal(cmd, 'copy');
      assert.ok(area.selected && area.readOnly);
      if (fallbackSuccess) writes.push(area.value);
      return fallbackSuccess;
    }
  };
  vm.runInNewContext(copyScript, {
    window, navigator, document,
    setTimeout(fn) { timers.add(fn); return fn; },
    clearTimeout(fn) { timers.delete(fn); }
  });
  const click = async i => {
    const [label, text] = shortcuts[i];
    const button = { textContent: label, innerHTML: label };
    await window.copySimpleText(text, button);
    assert.deepEqual(button, { textContent: label, innerHTML: label }, 'copy cannot resize or relabel a button');
  };
  for (let i = 0; i < shortcuts.length; i++) await click(i);
  assert.deepEqual(writes, shortcuts.map(([, text]) => text));
  assert.equal(timers.size, 1);
  assert.match(status.textContent, /已複製.*調查雙鳥/);

  let rejectFirst;
  navigator.clipboard.writeText = () => new Promise((_, reject) => { rejectFirst = reject; });
  const slow = click(0);
  navigator.clipboard.writeText = async () => { throw new Error('denied'); };
  await click(7);
  rejectFirst(new Error('late failure'));
  await slow;
  assert.equal(writes.length, shortcuts.length + 1, 'a stale failure must not overwrite the latest query');
  assert.equal(writes.at(-1), shortcuts[7][1]);
  assert.ok(area.removed && focusRestored);
  assert.match(status.textContent, /已複製.*水墨背卡/);

  navigator.clipboard = undefined;
  fallbackSuccess = false;
  await click(7);
  assert.match(status.textContent, /複製失敗/);
  assert.equal(timers.size, 1);
  for (const clearStatus of timers) clearStatus();
  assert.equal(status.textContent, '');
  console.log('PASS stable white shortcuts, rapid taps, clipboard fallback and feedback');
}
checkFeedback().catch(error => { console.error(error); process.exitCode = 1; });

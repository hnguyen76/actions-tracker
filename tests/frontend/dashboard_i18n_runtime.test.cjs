const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.resolve(__dirname, '../../src/actions_tracker/templates/index.html'), 'utf8');

test('runtime table sorting follows the selected locale', () => {
  assert.match(source, /localeCompare\(String\(y\), localeTag\(\), \{ numeric: true \}\)/);
  assert.doesNotMatch(source, /localeCompare\(String\(y\), ["']vi["']/);
});

test('consensus verdict localizes the full template and its generated action', () => {
  assert.match(source, /tr\("Dễ dùng nhất: \{pct\}% expert cùng phía → \{action\}"/);
  assert.match(source, /action: tr\(best\.a\.action\)/);
  assert.doesNotMatch(source, /best\.a\.action\.toLowerCase\(\)/);
});

test('pregame signals render structured kinds and retain legacy text fallback', () => {
  assert.match(source, /const SIGNAL_TEMPLATES = Object\.freeze\(/);
  assert.match(source, /function signalText\(signal\)/);
  assert.match(source, /if \(!kind \|\| !args\) return fallback/);
  assert.match(source, /text: signalText\(x\)/);
  assert.equal((source.match(/\$\{signalText\(x\) \|\| "–"\}/g) || []).length, 3,
    'all three archived pregame-signal renderers must use structured localization');
});

test('locale refresh preserves viewport and never starts a second live refresh', () => {
  const body = source.match(/function refreshLocaleUI\(\) \{([\s\S]*?)\n  \}/)?.[1] || '';
  assert.match(body, /window\.scrollX/);
  assert.match(body, /window\.scrollY/);
  assert.match(body, /render\(\{ refreshLive: false \}\)/);
  assert.match(body, /window\.scrollTo/);
  assert.doesNotMatch(body, /location\.reload|refreshLiveScores\s*\(/);
});

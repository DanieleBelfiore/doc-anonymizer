// The contact form of the public page (netlify/functions/contact.mjs).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createHandler } from '../netlify/functions/contact.mjs';

const ENV = { RESEND_API_KEY: 're_test', CONTACT_TO: 'owner@example.com', CONTACT_FROM: 'Doc Anonymizer <doc@example.com>' };

function setup({ env = ENV, sendOk = true, store = memoryStore(), clock = { t: 0 } } = {}) {
  const sent = [];
  const handle = createHandler({
    env,
    send: async email => { sent.push(email); return sendOk; },
    store,
    now: () => clock.t,
  });
  return { handle, sent, clock };
}

/** Stands in for the Netlify Blobs store. */
function memoryStore() {
  const data = new Map();
  return { get: async key => data.get(key) ?? null, set: async (key, value) => { data.set(key, value); } };
}

function post(fields, { json = true, ip = '1.2.3.4', headers = {} } = {}) {
  const body = new URLSearchParams({ name: 'Ada Lovelace', email: 'ada@example.com', message: 'Funziona anche con i PDF scansionati?', ...fields });
  const req = new Request('https://doc-anonymizer.example/api/contact', {
    method: 'POST',
    headers: { 'content-type': 'application/x-www-form-urlencoded', ...(json ? { accept: 'application/json' } : {}), ...headers },
    body,
  });
  return [req, { ip }];
}

test('a valid message mails the owner, with reply-to the sender', async () => {
  const { handle, sent } = setup();
  const res = await handle(...post({}));
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { ok: true });
  assert.equal(sent.length, 1);
  assert.deepEqual(sent[0].to, ['owner@example.com']);
  assert.equal(sent[0].from, 'Doc Anonymizer <doc@example.com>');
  assert.equal(sent[0].reply_to, 'ada@example.com');
  assert.match(sent[0].subject, /Ada Lovelace/);
  assert.match(sent[0].text, /PDF scansionati/);
});

test('the mail has an HTML version with the message, the sender and why the owner gets it', async () => {
  const { handle, sent } = setup();
  await handle(...post({ message: 'Prima riga\r\nSeconda riga' }));
  const { html, text } = sent[0];
  assert.match(html, /Ada Lovelace/);
  assert.match(html, /ada@example\.com/);
  assert.match(html, /Prima riga/);
  assert.match(html, /Seconda riga/);
  for (const body of [html, text]) assert.match(body, /modulo contatti di Doc Anonymizer/);
  assert.match(text, /Doc Anonymizer: https:\/\/doc-anonymizer\.danielebelfiore\.dev/);
  // In the HTML no address is shown as text: links are words.
  assert.doesNotMatch(html.replace(/<[^>]*>/g, ''), /https?:|danielebelfiore\.dev/);
  // The logo the HTML links to is published with the site.
  readFileSync(new URL('../site/email-logo.png', import.meta.url));
});

test('what the sender writes cannot inject HTML into the mail', async () => {
  const { handle, sent } = setup();
  await handle(...post({ name: '<b>Ada</b>', message: '<script>alert(1)</script> & "ok"' }));
  assert.doesNotMatch(sent[0].html, /<script>|<b>Ada/);
  assert.match(sent[0].html, /&lt;script&gt;alert\(1\)&lt;\/script&gt; &amp; &quot;ok&quot;/);
});

test('the honeypot field fakes success and sends nothing', async () => {
  const { handle, sent } = setup();
  const res = await handle(...post({ website: 'http://spam.example' }));
  assert.equal(res.status, 200);
  assert.equal(sent.length, 0);
});

test('a bad email, a missing name or message, or a huge message is refused', async () => {
  const { handle, sent } = setup();
  const cases = [{ email: 'not-an-email' }, { name: '  ' }, { message: ' ' }, { message: 'x'.repeat(3001) }, { name: 'x'.repeat(101) }];
  for (const [i, fields] of cases.entries()) {
    // One address each, so the rate limit stays out of the way.
    const res = await handle(...post(fields, { ip: `10.0.0.${i}` }));
    assert.equal(res.status, 400);
    assert.deepEqual(await res.json(), { error: 'invalid' });
  }
  assert.equal(sent.length, 0);
});

test('a name cannot break the subject line', async () => {
  const { handle, sent } = setup();
  await handle(...post({ name: 'Ada\r\nBcc: x@example.com' }));
  assert.doesNotMatch(sent[0].subject, /[\r\n]/);
});

test('the fourth message from one address within ten minutes is limited', async () => {
  const { handle, sent } = setup();
  for (let i = 0; i < 3; i++) assert.equal((await handle(...post({}))).status, 200);
  const res = await handle(...post({}));
  assert.equal(res.status, 429);
  assert.equal(sent.length, 3);
  assert.equal((await handle(...post({}, { ip: '5.6.7.8' }))).status, 200);
});

test('missing configuration or a Resend failure reports an error', async () => {
  const unset = setup({ env: {} });
  assert.equal((await unset.handle(...post({}))).status, 500);
  assert.equal(unset.sent.length, 0);
  const failing = setup({ sendOk: false });
  const res = await failing.handle(...post({}));
  assert.equal(res.status, 502);
  assert.deepEqual(await res.json(), { error: 'failed' });
});

test('a form posted without JavaScript gets a page with a way back', async () => {
  const { handle } = setup();
  const res = await handle(...post({}, { json: false }));
  assert.equal(res.status, 200);
  assert.match(res.headers.get('content-type'), /text\/html/);
  assert.match(await res.text(), /href="\/"/);
});

test('only POST is accepted', async () => {
  const { handle } = setup();
  const res = await handle(new Request('https://doc-anonymizer.example/api/contact'), { ip: '1.2.3.4' });
  assert.equal(res.status, 405);
});

test('past the daily cap nobody gets through, until the next day', async () => {
  const { handle, sent, clock } = setup();
  for (let i = 0; i < 30; i++) assert.equal((await handle(...post({}, { ip: `10.1.0.${i}` }))).status, 200);
  const res = await handle(...post({}, { ip: '10.2.0.1' }));
  assert.equal(res.status, 429);
  assert.deepEqual(await res.json(), { error: 'limited' });
  assert.equal(sent.length, 30);
  clock.t = 24 * 60 * 60_000;
  assert.equal((await handle(...post({}, { ip: '10.2.0.1' }))).status, 200);
});

test('invalid messages do not use up the daily cap', async () => {
  const { handle, sent } = setup();
  for (let i = 0; i < 40; i++) await handle(...post({ email: 'bad' }, { ip: `10.3.0.${i}` }));
  assert.equal((await handle(...post({}, { ip: '10.4.0.1' }))).status, 200);
  assert.equal(sent.length, 1);
});

test('when the store fails, nothing is sent', async () => {
  const broken = { get: async () => { throw new Error('down'); }, set: async () => {} };
  const { handle, sent } = setup({ store: broken });
  const res = await handle(...post({}));
  assert.equal(res.status, 500);
  assert.equal(sent.length, 0);
});

test('the synthetic test header with the right token sends only to the Resend test sink', async () => {
  const { handle, sent } = setup({ env: { ...ENV, SYNTHETIC_TEST_TOKEN: 's3cret' } });
  const res = await handle(...post({}, { headers: { 'x-synthetic-test': 's3cret' } }));
  assert.equal(res.status, 200);
  assert.deepEqual(await res.json(), { ok: true });
  assert.equal(res.headers.get('x-synthetic-test'), 'on');
  assert.deepEqual(sent[0].to, ['delivered@resend.dev']);
  assert.equal(sent[0].reply_to, 'ada@example.com');
  const page = await handle(...post({}, { json: false, headers: { 'x-synthetic-test': 's3cret' } }));
  assert.equal(page.headers.get('x-synthetic-test'), 'on');
});

test('a wrong synthetic token, or no token configured, mails the owner as usual', async () => {
  const wrong = setup({ env: { ...ENV, SYNTHETIC_TEST_TOKEN: 's3cret' } });
  const res = await wrong.handle(...post({}, { headers: { 'x-synthetic-test': 'guess' } }));
  assert.equal(res.headers.get('x-synthetic-test'), null);
  assert.deepEqual(wrong.sent[0].to, ['owner@example.com']);
  for (const token of [undefined, '']) {
    const unset = setup({ env: { ...ENV, SYNTHETIC_TEST_TOKEN: token } });
    await unset.handle(...post({}, { headers: { 'x-synthetic-test': '' } }));
    assert.deepEqual(unset.sent[0].to, ['owner@example.com']);
  }
});

test('a synthetic test still counts against the rate limit and the daily cap', async () => {
  const { handle, sent } = setup({ env: { ...ENV, SYNTHETIC_TEST_TOKEN: 's3cret' } });
  const synthetic = { headers: { 'x-synthetic-test': 's3cret' } };
  for (let i = 0; i < 3; i++) assert.equal((await handle(...post({}, synthetic))).status, 200);
  assert.equal((await handle(...post({}, synthetic))).status, 429);
  assert.equal(sent.length, 3);
});

test('attempts made while blocked do not extend the wait', async () => {
  const { handle, clock } = setup();
  for (let i = 0; i < 3; i++) await handle(...post({}));
  for (clock.t = 60_000; clock.t < 10 * 60_000; clock.t += 60_000) assert.equal((await handle(...post({}))).status, 429);
  clock.t = 10 * 60_000;
  assert.equal((await handle(...post({}))).status, 200);
});

test('without JavaScript the answer is in the language of the page', async () => {
  const { handle } = setup();
  const answer = async (fields) => (await handle(...post(fields, { json: false, ip: JSON.stringify(fields) }))).text();
  const it = await answer({ lang: 'it' });
  assert.match(it, /lang="it"[\s\S]*Messaggio inviato[\s\S]*href="\/"/);
  const en = await answer({ lang: 'en' });
  assert.match(en, /lang="en"[\s\S]*Message sent[\s\S]*href="\/en\/"/);
  assert.match(await answer({ lang: 'en', email: 'bad' }), /Check your name, email and message/);
  const index = readFileSync(new URL('../site/index.html', import.meta.url), 'utf8');
  assert.match(index, /<input type="hidden" name="lang" value="it" data-en-value="en">/);
});

test('the answers without JavaScript are the ones of the page', async () => {
  const main = readFileSync(new URL('../site/main.js', import.meta.url), 'utf8');
  const { handle } = setup();
  for (const lang of ['it', 'en']) {
    const sent = [{}, { email: 'bad' }, {}, {}]; // ok, invalid, ok, limited
    const answers = [];
    for (const fields of sent) answers.push(await (await handle(...post({ lang, ...fields }, { json: false, ip: lang }))).text());
    answers.push(await (await setup({ env: {} }).handle(...post({ lang }, { json: false }))).text());
    assert.equal(new Set(answers).size, 4);
    for (const html of answers) assert.ok(main.includes(html.match(/<p>([^<]*)<\/p>/)[1]), html);
  }
});

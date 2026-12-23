import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { PassThrough } from 'node:stream';
import { followRun } from '../electron/engine-run.js';

// What the engine writes, then how it ends.
function run(lines, { code = 0, cancelled = false, chunks } = {}) {
  const engine = Object.assign(new EventEmitter(), { stdout: new PassThrough() });
  const seen = [];
  const result = followRun(engine, {
    onProgress: (m) => seen.push(m), onWarning: (m) => seen.push(m), isCancelled: () => cancelled,
  });
  for (const chunk of chunks ?? lines.map((l) => (typeof l === 'string' ? l : JSON.stringify(l)) + '\n')) engine.stdout.write(chunk);
  engine.stdout.on('close', () => engine.emit('close', code));
  engine.stdout.end();
  return result.then((r) => ({ ...r, seen }));
}

const done = { status: 'progress', percentage: 100, file: 'a.txt' };
const skipped = { status: 'warning', file: 'b.pdf', error: 'encrypted' };
const toCheck = { status: 'warning', file: 'a.txt', error: 'look', written: true };
const end = { status: 'completed' };

test('every document done', async () => {
  const r = await run([done, done, end]);
  assert.deepEqual([r.done, r.skipped, r.title], [2, 0, 'Documents anonymized']);
});

test('a copy to check is a document done, not a skipped one', async () => {
  const r = await run([done, toCheck, end]);
  assert.deepEqual([r.done, r.skipped, r.title], [1, 0, 'Documents anonymized']);
  assert.equal(r.seen.length, 2);
});

test('some files skipped', async () => {
  assert.equal((await run([done, skipped, skipped, end])).title, '1 of 3 documents anonymized');
});

test('every file skipped is not a success', async () => {
  const r = await run([skipped, end]);
  assert.deepEqual([r.done, r.title], [0, 'No documents anonymized']);
});

test('an error of the engine is an error even when it exits normally', async () => {
  await assert.rejects(run([{ status: 'error', message: 'No supported files found' }]), /No supported files found/);
});

test('cancel, crash and an engine that does not start', async () => {
  await assert.rejects(run([done], { code: null, cancelled: true }), /cancelled/);
  await assert.rejects(run([done], { code: 3 }), /code 3/);
  const engine = Object.assign(new EventEmitter(), { stdout: new PassThrough() });
  const result = followRun(engine, { onProgress() {}, onWarning() {}, isCancelled: () => false });
  engine.emit('error', new Error('ENOENT'));
  await assert.rejects(result, /ENOENT/);
});

test('messages cut in pieces, and lines that are not messages', async () => {
  const text = Buffer.from(`noise\n${JSON.stringify({ ...skipped, file: 'è.pdf' })}\n${JSON.stringify(done)}\n${JSON.stringify(end)}`);
  const cut = text.indexOf(0xc3) + 1; // in the middle of the accented letter
  const r = await run([], { chunks: [text.subarray(0, cut), text.subarray(cut)] });
  assert.deepEqual([r.done, r.skipped, r.seen[0].file], [1, 1, 'è.pdf']);
});

test('a file that starts is shown but not counted', async () => {
  const r = await run([{ status: 'started', percentage: 0, file: 'a.txt' }, done, { status: 'started', percentage: 50, file: 'b.pdf' }, skipped, end]);
  assert.deepEqual([r.done, r.skipped], [1, 1]);
  assert.deepEqual(r.seen.map((m) => m.file), ['a.txt', 'a.txt', 'b.pdf', 'b.pdf']);
});

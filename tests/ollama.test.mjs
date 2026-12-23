// The life of the local Ollama (electron/ollama.js), with a fake process and a fake server.
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
let started; // the processes started, in order
let server; // who answers on the port: a process, 'user' for one already there, or null
let behaviour; // what a new process does

require('node:child_process').spawn = (binary, args, options) => {
  assert.equal(options.stdio, 'ignore'); // a pipe nobody reads fills up and stops Ollama
  const proc = new EventEmitter();
  proc.kill = () => setTimeout(() => {
    if (server === proc) server = null;
    proc.emit('exit', null, 'SIGTERM');
  }, 50);
  started.push(proc);
  behaviour(proc);
  return proc;
};
globalThis.fetch = async (url) => {
  if (!server) throw new Error('refused');
  if (url.endsWith('/api/pull')) return pull instanceof Response ? pull : new Response(pull);
  return Response.json({ models: [{ name: 'gemma4:e2b' }] });
};
let pull = '';
console.error = () => {};
const ollama = require('../electron/ollama.js');

const answers = (proc) => { server = proc; };
beforeEach(() => {
  ollama.stop();
  started = [];
  server = null;
  behaviour = answers;
});

test('an Ollama already running is reused and never stopped', async () => {
  server = 'user';
  assert.deepEqual(await ollama.ensureRunning(), { started: false });
  ollama.stop();
  assert.equal(started.length, 0);
  assert.equal(await ollama.isHealthy(), true);
  assert.equal(await ollama.hasModel(), true);
  assert.equal(await ollama.hasModel('other'), false);
});

test('after a failed start a new try starts it again', async () => {
  behaviour = (proc) => setImmediate(() => proc.emit('error', new Error('ENOENT')));
  await assert.rejects(ollama.ensureRunning(), /stopped before/);
  assert.equal(await ollama.hasModel(), false);
  behaviour = answers;
  assert.equal((await ollama.ensureRunning()).started, true);
  assert.equal(started.length, 2);
});

test('a start that never answers fails and is cleaned up', async () => {
  behaviour = () => {};
  await assert.rejects(ollama.ensureRunning({ timeoutMs: 20 }), /healthy within timeout/);
});

test('a new try asked during a start that never answers starts one of its own', async () => {
  behaviour = () => {};
  const first = ollama.ensureRunning({ timeoutMs: 20 });
  const second = ollama.ensureRunning();
  await assert.rejects(first, /healthy within timeout/);
  behaviour = answers;
  assert.equal((await second).started, true);
});

test('two starts at once make one process', async () => {
  const results = await Promise.all([ollama.ensureRunning(), ollama.ensureRunning()]);
  assert.deepEqual(results.map((r) => r.started), [true, false]);
  assert.equal(started.length, 1);
});

test('closing and reopening waits for the old one to end, then starts a new one', async () => {
  await ollama.ensureRunning();
  ollama.stop();
  assert.equal((await ollama.ensureRunning()).started, true);
  assert.equal(started.length, 2);
  await new Promise((r) => setTimeout(r, 80));
  assert.equal(await ollama.isHealthy(), true);
});

test('closing while it starts, then reopening', async () => {
  behaviour = () => {};
  const first = ollama.ensureRunning();
  const failed = assert.rejects(first, /stopped before/);
  while (started.length === 0) await new Promise((r) => setTimeout(r, 5));
  ollama.stop();
  behaviour = answers;
  const second = ollama.ensureRunning();
  await failed;
  assert.equal((await second).started, true);
});

test('one that ignores the request to close is killed, and a new one starts', async () => {
  behaviour = (proc) => {
    answers(proc);
    const end = proc.kill;
    proc.kill = (signal) => { if (signal === 'SIGKILL') end(); };
  };
  await ollama.ensureRunning();
  ollama.stop();
  behaviour = answers;
  assert.equal((await ollama.ensureRunning()).started, true);
});

test('closing one that never started does not block the next', async () => {
  behaviour = (proc) => {
    proc.kill = () => {};
    setTimeout(() => proc.emit('error', new Error('ENOENT')), 30);
  };
  const failed = assert.rejects(ollama.ensureRunning(), /stopped before/);
  while (started.length === 0) await new Promise((r) => setTimeout(r, 5));
  ollama.stop();
  behaviour = answers;
  assert.equal((await ollama.ensureRunning()).started, true);
  await failed;
});

test('closing the window cancels the starts still waiting', async () => {
  const first = assert.rejects(ollama.ensureRunning(), /stopped before/); // still looking for a running one
  const second = assert.rejects(ollama.ensureRunning(), /stopped before/); // waiting for the first
  ollama.stop();
  await Promise.all([first, second]);
  assert.equal(started.length, 0);
});

test('one that is closing is not reported as running', async () => {
  await ollama.ensureRunning();
  ollama.stop();
  assert.equal(await ollama.isHealthy(), false);
});

test('the model download reports its steps and says when it did not finish', async () => {
  server = 'user';
  const steps = [];
  pull = '{"status":"pulling"}\nnoise\n{"status":"success"}\n';
  await ollama.pullModel('gemma4:e2b', (m) => steps.push(m.status));
  assert.deepEqual(steps, ['pulling', 'success']);
  pull = '{"status":"pulling"}\n';
  await assert.rejects(ollama.pullModel(), /without success: pulling/);
});

test('a failed model download gives the reason of Ollama', async () => {
  server = 'user';
  const steps = [];
  // Halfway: the answer is already a 200, the reason is in a line of the stream.
  pull = '{"status":"pulling"}\n{"error":"no space left on device"}\n';
  await assert.rejects(ollama.pullModel('gemma4:e2b', (m) => steps.push(m.status)), { message: 'no space left on device' });
  assert.deepEqual(steps, ['pulling']);
  // At once: an error answer.
  pull = Response.json({ error: 'a newer version is required' }, { status: 412 });
  await assert.rejects(ollama.pullModel(), { message: 'a newer version is required' });
  pull = new Response('<html>', { status: 502 });
  await assert.rejects(ollama.pullModel(), { message: 'HTTP 502' });
  // Ollama ends during the download.
  pull = new Response(new ReadableStream({ pull: (c) => c.error(new TypeError('terminated')) }));
  await assert.rejects(ollama.pullModel(), { message: 'the local AI engine stopped' });
});

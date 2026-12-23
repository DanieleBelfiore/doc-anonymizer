const readline = require('readline');

// Follows one run of the engine through its JSON lines on stdout.
// Resolves with how many files were done and skipped, and the title that says it: the final
// screen and the system window both show it. Rejects on an error, a crash or a cancel.
function followRun(engine, { onProgress, onWarning, isCancelled }) {
  return new Promise((resolve, reject) => {
    let done = 0;
    let skipped = 0;
    // The first settle wins: 'completed' and the exit code both end a good run.
    const finish = () => resolve({ done, skipped, title: runTitle(done, skipped) });

    // By line, not by chunk: a message can arrive in two pieces.
    readline.createInterface({ input: engine.stdout }).on('line', (line) => {
      let message;
      try {
        message = JSON.parse(line);
      } catch {
        return; // not a message
      }
      if (message.status === 'started') {
        onProgress(message);
      } else if (message.status === 'progress') {
        done += 1;
        onProgress(message);
      } else if (message.status === 'warning') {
        if (!message.written) skipped += 1;
        onWarning(message);
      } else if (message.status === 'completed') {
        finish();
      } else if (message.status === 'error') {
        reject(new Error(message.message));
      }
    });

    engine.on('error', reject);
    engine.on('close', (code) => {
      // Renderer-initiated cancel: distinguishable from a real failure so
      // the UI can reset silently instead of showing an error banner.
      if (isCancelled()) reject(new Error('cancelled'));
      else if (code === 0) finish();
      else reject(new Error(`Python process exited with code ${code}`));
    });
  });
}

function runTitle(done, skipped) {
  if (done === 0) return 'No documents anonymized';
  if (skipped === 0) return 'Documents anonymized';
  return `${done} of ${done + skipped} documents anonymized`;
}

module.exports = { followRun };

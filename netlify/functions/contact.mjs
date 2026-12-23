// POST /api/contact: the contact form of site/index.html. Checks the fields,
// stops bots and floods, and mails the owner through Resend. Only a count of
// today's messages is stored (Netlify Blobs), no personal data, and nothing is
// logged. Env: RESEND_API_KEY, CONTACT_TO, CONTACT_FROM, and optionally
// SYNTHETIC_TEST_TOKEN: a request whose x-synthetic-test header equals it is a
// weekly end-to-end check, mailed to Resend's test sink instead of the owner.
import { createHash, timingSafeEqual } from 'node:crypto';
import { getStore } from '@netlify/blobs';

const LIMIT = 3;
const WINDOW_MS = 10 * 60_000;
// The Resend account serves other sites too: a flood must not use up its quota.
const DAILY_LIMIT = 30;
const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const digest = text => createHash('sha256').update(text).digest();
const SITE = 'https://doc-anonymizer.danielebelfiore.dev';
const REASON = 'Ricevi questa email perché qualcuno ha scritto dal modulo contatti di Doc Anonymizer.';

/** `send(email)` resolves to whether Resend accepted it; `store` keeps the daily count. Tests pass fakes. */
export function createHandler({ env, send, store, now = Date.now }) {
  // shortcut: per-instance memory, so the limit resets on cold starts; move to Netlify Blobs if spam gets through.
  const recent = new Map();
  const limited = ip => {
    const times = (recent.get(ip) ?? []).filter(t => now() - t < WINDOW_MS);
    // A refused attempt is not counted, so it does not extend the wait.
    if (times.length >= LIMIT) return true;
    recent.set(ip, [...times, now()]);
    return false;
  };
  // shortcut: read then write, so simultaneous requests can pass the cap by a few; fine for a contact form.
  const overDailyCap = async () => {
    const today = new Date(now()).toISOString().slice(0, 10);
    const saved = await store.get('daily');
    const count = saved?.day === today ? saved.count : 0;
    if (count >= DAILY_LIMIT) return true;
    await store.set('daily', { day: today, count: count + 1 });
    return false;
  };

  return async (req, context) => {
    if (req.method !== 'POST') return new Response(null, { status: 405, headers: { allow: 'POST' } });
    const json = req.headers.get('accept')?.includes('application/json');
    let form;
    const reply = (status, error) =>
      json ? Response.json(error ? { error } : { ok: true }, { status }) : page(status, error, form?.get('lang') === 'en');

    try {
      form = await req.formData();
    } catch {
      return reply(400, 'invalid');
    }
    // Only bots fill the hidden field: they get a fake success.
    if (form.get('website')) return reply(200);
    if (limited(context?.ip ?? 'unknown')) return reply(429, 'limited');

    const name = String(form.get('name') ?? '').replace(/\s+/g, ' ').trim();
    const email = String(form.get('email') ?? '').trim();
    const message = String(form.get('message') ?? '').trim();
    if (!name || name.length > 100 || email.length > 254 || !EMAIL.test(email) || !message || message.length > 3000) {
      return reply(400, 'invalid');
    }
    if (!env.RESEND_API_KEY || !env.CONTACT_TO || !env.CONTACT_FROM) return reply(500, 'failed');
    try {
      if (await overDailyCap()) return reply(429, 'limited');
    } catch {
      // Without the count the cap cannot hold: send nothing.
      return reply(500, 'failed');
    }

    const token = env.SYNTHETIC_TEST_TOKEN;
    const synthetic = !!token && timingSafeEqual(digest(token), digest(req.headers.get('x-synthetic-test') ?? ''));
    const sent = await send({
      from: env.CONTACT_FROM,
      // Resend accepts mail to this address but delivers it nowhere.
      to: synthetic ? ['delivered@resend.dev'] : [env.CONTACT_TO],
      reply_to: email,
      subject: `Doc Anonymizer: messaggio da ${name}`,
      html: renderEmail(name, email, message),
      text: `Nome: ${name}\nEmail: ${email}\n\n${message}\n\n${REASON}\nDoc Anonymizer: ${SITE}`,
    });
    if (!sent) return reply(502, 'failed');
    const res = reply(200);
    // Tells the weekly check that its token matched and the mail went to the sink.
    if (synthetic) res.headers.set('x-synthetic-test', 'on');
    return res;
  };
}

const escapeHtml = text =>
  text.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

/** The branded HTML of the mail to the owner (layout copied from the buy-the-way repo): tables and inline styles, so Gmail and Outlook show it. */
function renderEmail(name, email, message) {
  const row = (label, value) =>
    `<p style="margin:0 0 6px;font-size:14px;line-height:1.5;color:#45576a;word-break:break-word;">${label}: <strong style="color:#0b1f33;">${escapeHtml(value)}</strong></p>`;
  return `<!doctype html>
<html lang="it">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>Doc Anonymizer: messaggio da ${escapeHtml(name)}</title>
  </head>
  <body style="margin:0;padding:0;background:#f3f6f9;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0b1f33;">
    <div style="display:none;max-height:0;overflow:hidden;mso-hide:all;">${escapeHtml(Array.from(message).slice(0, 120).join(''))}</div>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:#f3f6f9;">
      <tr>
        <td align="center" style="padding:24px 12px;">
          <table role="presentation" width="560" cellpadding="0" cellspacing="0" border="0" style="max-width:560px;width:100%;background:#ffffff;border:1px solid #d6e0ea;border-radius:12px;">
            <tr>
              <td align="center" style="padding:36px 32px 12px;">
                <img src="${SITE}/email-logo.png" alt="Doc Anonymizer" width="64" height="64" style="display:block;width:64px;height:64px;border:0;outline:none;text-decoration:none;" />
              </td>
            </tr>
            <tr>
              <td style="padding:8px 32px 32px;">
                <h1 style="margin:0 0 20px;font-size:24px;line-height:1.3;font-weight:700;color:#0b1f33;text-align:center;">Messaggio da ${escapeHtml(name)}</h1>
                <p style="margin:0 0 20px;font-size:16px;line-height:1.6;color:#0b1f33;word-break:break-word;">${escapeHtml(message).replace(/\r?\n/g, '<br>')}</p>
                <hr style="border:0;border-top:1px solid #e4ebf2;margin:0 0 16px;" />
                ${row('Nome', name)}
                ${row('Email', email)}
              </td>
            </tr>
          </table>
          <p style="margin:16px 32px 0;font-size:12px;line-height:1.5;color:#45576a;">${REASON}</p>
          <p style="margin:6px 0 0;font-size:12px;color:#45576a;"><a href="${SITE}" style="color:#0a72c2;text-decoration:underline;">Doc Anonymizer</a></p>
        </td>
      </tr>
    </table>
  </body>
</html>`;
}

// The same texts as CONTACT_TEXT in site/main.js, Italian then English.
const ANSWERS = {
  ok: ['Messaggio inviato. Ti rispondo appena posso.', 'Message sent. I’ll get back to you as soon as I can.'],
  invalid: ['Controlla nome, email e messaggio, poi riprova.', 'Check your name, email and message, then try again.'],
  limited: ['Troppi messaggi: riprova più tardi.', 'Too many messages: try again later.'],
  failed: ['Invio non riuscito: riprova più tardi.', 'Sending failed: try again later.'],
};

/** The answer for a form posted without JavaScript. */
function page(status, error = 'ok', english = false) {
  const text = ANSWERS[error][english ? 1 : 0];
  const [lang, home, back] = english ? ['en', '/en/', 'Back to the site'] : ['it', '/', 'Torna al sito'];
  const html = `<!doctype html><html lang="${lang}"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Doc Anonymizer</title><body style="font:18px/1.55 -apple-system,sans-serif;max-width:32em;margin:15vh auto;padding:0 24px;color:#0b1f33;background:#f3f6f9"><p>${text}</p><p><a href="${home}">${back}</a></p></body></html>`;
  return new Response(html, { status, headers: { 'content-type': 'text/html; charset=utf-8' } });
}

async function resend(email) {
  const res = await fetch('https://api.resend.com/emails', {
    method: 'POST',
    headers: { authorization: `Bearer ${process.env.RESEND_API_KEY}`, 'content-type': 'application/json' },
    body: JSON.stringify(email),
  });
  return res.ok;
}

// Opened per call: the Blobs context exists only while a request runs.
const blobs = () => getStore({ name: 'contact-messages', consistency: 'strong' });
const store = { get: key => blobs().get(key, { type: 'json' }), set: (key, value) => blobs().setJSON(key, value) };

export default createHandler({ env: process.env, send: resend, store });

export const config = { path: '/api/contact' };

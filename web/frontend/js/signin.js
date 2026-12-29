import { getPublic } from './api.js';
import { codeText, problemInAddress } from './problems.js';
import { applySeason, el } from './ui.js';

applySeason(getPublic());

const messages = [...document.querySelectorAll('[data-message]')];
const wanted = new URLSearchParams(location.search).get('error');
const chosen = messages.find((message) => message.dataset.message === wanted) ?? messages[0];
for (const message of messages) message.hidden = message !== chosen;

const failed = chosen === messages[0] ? null : problemInAddress();
if (failed) {
  const text = chosen.querySelector('p');
  if (wanted === 'failed') text.textContent = failed.message;
  text.after(el('p', { class: 'note code' }, codeText(failed)));
}

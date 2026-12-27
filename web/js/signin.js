import { getPublic } from './api.js';
import { applySeason } from './ui.js';

applySeason(getPublic());

const messages = [...document.querySelectorAll('[data-message]')];
const wanted = new URLSearchParams(location.search).get('error');
const chosen = messages.find((message) => message.dataset.message === wanted) ?? messages[0];
for (const message of messages) message.hidden = message !== chosen;

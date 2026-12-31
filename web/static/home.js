// The home page: every bot this install runs, and adding another.

const REFRESH_MS = 4000;
const $ = id => document.getElementById(id);

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
}

async function api(method, url, body) {
    let res;
    try {
        res = await fetch(url, {
            method,
            headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
            body: body === undefined ? undefined : JSON.stringify(body),
        });
    } catch (e) {
        throw new Error('Could not reach the dashboard server.');
    }
    if (res.status === 401) {
        window.location.href = '/auth/login';
        throw new Error('Your session has ended.');
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : `The server answered with HTTP ${res.status}.`);
    }
    return data;
}

function showError(message) {
    $('homeError').textContent = message || '';
    $('homeError').classList.toggle('hidden', !message);
}

// ---------------------------------------------------------------------
// BOT CARDS

const STATUS = {
    online: ['bg-green-500', 'Online'],
    offline: ['bg-red-500', 'Offline'],
    stopped: ['bg-gray-500', 'Stopped'],
};

const SMALL_BUTTON = 'text-xs font-semibold text-gray-400 hover:text-white hover:bg-[#35373c] rounded px-2 py-1.5 transition';

let bots = [];
let lastRendered = '';

function detailLine(bot) {
    if (bot.status === 'stopped') return 'Not running';
    if (bot.status === 'offline') return 'Starting, or not able to connect. Its log says why.';
    if (!bot.server) return 'Not in a server yet';
    const plugins = `${bot.plugins_running} ${bot.plugins_running === 1 ? 'plugin' : 'plugins'} running`;
    return `${bot.server} · ${plugins}`;
}

function renderCard(bot) {
    const [dot, label] = STATUS[bot.status];
    const name = escapeHtml(bot.name);
    const avatar = bot.avatar_url
        ? `<img src="${escapeHtml(bot.avatar_url)}" alt="" class="w-12 h-12 rounded-full shrink-0">`
        : `<div aria-hidden="true" class="w-12 h-12 rounded-full bg-indigo-600 shrink-0 flex items-center justify-center font-bold text-white text-lg">${escapeHtml((bot.name || '?')[0].toUpperCase())}</div>`;

    // Logging in depends on the main bot, so it can be neither stopped nor removed.
    const controls = bot.is_main
        ? '<span class="text-xs text-gray-400" title="Dashboard logins are checked against this bot\'s server">Main bot</span>'
        : `<div class="flex gap-1">
               ${bot.status === 'stopped'
                   ? `<button type="button" data-action="start" data-id="${bot.id}" aria-label="Start ${name}" class="${SMALL_BUTTON}">Start</button>`
                   : `<button type="button" data-action="restart" data-id="${bot.id}" aria-label="Restart ${name}" class="${SMALL_BUTTON}">Restart</button>
                      <button type="button" data-action="stop" data-id="${bot.id}" aria-label="Stop ${name}" class="${SMALL_BUTTON}">Stop</button>`}
               <button type="button" data-action="remove" data-id="${bot.id}" aria-label="Remove ${name}" class="${SMALL_BUTTON} hover:!text-red-400">Remove</button>
           </div>`;

    const invite = bot.invite_url
        ? `<a href="${escapeHtml(bot.invite_url)}" target="_blank" rel="noopener noreferrer"
               class="text-xs font-semibold text-indigo-400 hover:text-indigo-300 hover:underline">Invite to a server ↗</a>`
        : '';

    return `
    <article class="bg-[#2b2d31] rounded-lg border border-[#3f4147] shadow-lg p-5 flex flex-col gap-4">
        <div class="flex items-start gap-3">
            ${avatar}
            <div class="min-w-0 flex-1">
                <h2 class="font-bold text-white truncate">${name}</h2>
                <p class="flex items-center gap-1.5 text-xs text-gray-300 mt-1">
                    <span aria-hidden="true" class="w-2 h-2 rounded-full ${dot}"></span>${label}
                </p>
            </div>
        </div>
        <div class="flex-1 space-y-2">
            <p class="text-xs text-gray-400 break-words">${escapeHtml(detailLine(bot))}</p>
            ${invite}
        </div>
        <div class="flex items-center justify-between gap-2 border-t border-[#3f4147] pt-4">
            ${controls}
            <a href="/bots/${bot.id}" aria-label="Open ${name}"
                class="bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-4 py-1.5 rounded transition text-xs">Open</a>
        </div>
    </article>`;
}

async function refresh() {
    try {
        bots = (await api('GET', '/api/bots')).bots;
        showError('');
    } catch (e) {
        showError(e.message);
        return;
    }

    // Redrawing only on a change keeps the keyboard focus where it was.
    const html = bots.map(renderCard).join('');
    if (html !== lastRendered) {
        $('botGrid').innerHTML = html;
        lastRendered = html;
    }
}

$('botGrid').addEventListener('click', async event => {
    const button = event.target.closest('button[data-action]');
    if (!button) return;

    const { action, id } = button.dataset;
    const bot = bots.find(b => b.id === id);
    if (action === 'remove' && !confirm(
        `Remove ${bot ? bot.name : 'this bot'}?\n\nIt goes offline and its token is deleted. ` +
        'Its settings are kept, and come back if you add the same bot again.'
    )) return;

    button.disabled = true;
    try {
        if (action === 'remove') await api('DELETE', `/api/bots/${id}`);
        else if (action === 'restart') await api('POST', `/api/bots/${id}/restart`);
        else await api('POST', `/api/bots/${id}/enabled`, { enabled: action === 'start' });
        await refresh();
    } catch (e) {
        showError(e.message);
    }
    button.disabled = false;
});

// ---------------------------------------------------------------------
// ADDING A BOT

function setAddError(message) {
    $('addError').textContent = message || '';
    $('addError').classList.toggle('hidden', !message);
}

$('openAdd').addEventListener('click', () => {
    $('addForm').reset();
    setAddError('');
    $('addForm').classList.remove('hidden');
    $('addDone').classList.add('hidden');
    $('addDialog').showModal();
    $('addToken').focus();
});

document.querySelectorAll('[data-close]').forEach(button =>
    button.addEventListener('click', () => $('addDialog').close()));

$('addForm').addEventListener('submit', async event => {
    event.preventDefault();
    const submit = $('addSubmit');
    const label = submit.textContent;
    submit.disabled = true;
    submit.textContent = 'Checking with Discord...';
    setAddError('');

    try {
        const bot = await api('POST', '/api/bots', { token: $('addToken').value });
        $('addForm').reset();
        $('addForm').classList.add('hidden');

        $('addDoneTitle').textContent = `${bot.name} was added`;
        const missing = bot.missing_intents || [];
        $('addIntents').classList.toggle('hidden', !missing.length);
        $('addIntents').textContent = missing.length
            ? `It cannot connect yet: turn on ${missing.join(' and ')} on its Bot page in the Developer Portal. It retries on its own.`
            : '';
        $('addInvite').href = bot.invite_url;
        $('addDone').classList.remove('hidden');
        $('addDoneTitle').focus();
        refresh();
    } catch (e) {
        setAddError(e.message);
    }
    submit.disabled = false;
    submit.textContent = label;
});

// ---------------------------------------------------------------------

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);

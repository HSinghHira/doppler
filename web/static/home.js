// The home page: every bot this install runs, and adding another.

const REFRESH_MS = 4000;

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
    starting: ['bg-amber-400 dot-pulse', 'Starting'],
};

const SMALL_BUTTON = 'dui-icon text-gray-400 hover:text-white hover:bg-[#35373c] rounded transition';

const IS_OWNER = document.body.dataset.role === 'owner';

let bots = [];
let lastRendered = '';

function detailLine(bot) {
    if (bot.status === 'stopped') return 'Not running';
    if (bot.status === 'starting') return 'This takes a few seconds.';
    if (bot.status === 'offline') return 'Starting, or not able to connect. Its log says why.';
    if (!bot.server) return 'Not in a server yet';
    const plugins = `${bot.plugins_running} ${bot.plugins_running === 1 ? 'plugin' : 'plugins'} running`;
    return `${bot.server} · ${plugins}`;
}

// What someone should look at, as links to those plugins.
function attention(bot) {
    const link = (names, show, label, colours) => !names.length ? '' : `
        <a href="/bots/${bot.id}?show=${show}#plugins" title="${escapeHtml(names.join(', '))}"
            class="btn inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold transition ${colours}">${names.length} ${label}</a>`;
    const links = link(bot.failed, 'failed', bot.failed.length === 1 ? 'plugin failed' : 'plugins failed',
            'border-red-500/30 bg-red-500/10 text-red-300 hover:bg-red-500/20')
        + link(bot.updates, 'updates', bot.updates.length === 1 ? 'update' : 'updates',
            'border-indigo-500/30 bg-indigo-500/10 text-indigo-200 hover:bg-indigo-500/20');
    return links && `<p class="flex flex-wrap gap-2">${links}</p>`;
}

function renderCard(bot) {
    const [dot, label] = STATUS[bot.status];
    const name = escapeHtml(bot.name);
    const avatar = bot.avatar_url
        ? `<img src="${escapeHtml(bot.avatar_url)}" alt="" class="w-12 h-12 rounded-full shrink-0">`
        : `<div aria-hidden="true" class="w-12 h-12 rounded-full bg-indigo-600 shrink-0 flex items-center justify-center font-bold text-white text-lg">${escapeHtml((bot.name || '?')[0].toUpperCase())}</div>`;

    // Who may log in depends on the main bot's server, so it cannot be removed.
    const controls = !IS_OWNER ? '<span></span>' : `<div class="flex gap-1">
               ${bot.status === 'stopped'
                   ? `<button type="button" data-act="start" data-id="${bot.id}" data-run="bot:${bot.id}" title="Start" aria-label="Start ${name}" class="${SMALL_BUTTON}"><span class="icon icon-start" aria-hidden="true"></span></button>`
                   : `<button type="button" data-act="restart" data-id="${bot.id}" data-run="bot:${bot.id}" title="Restart" aria-label="Restart ${name}" class="${SMALL_BUTTON}"><span class="icon icon-restart" aria-hidden="true"></span></button>
                      <button type="button" data-act="stop" data-id="${bot.id}" data-run="bot:${bot.id}" title="Stop" aria-label="Stop ${name}" class="${SMALL_BUTTON}"><span class="icon icon-stop" aria-hidden="true"></span></button>`}
               ${bot.is_main ? '' : `<button type="button" data-act="remove" data-id="${bot.id}" data-run="bot:${bot.id}" title="Remove" aria-label="Remove ${name}" class="${SMALL_BUTTON} hover:!text-red-400"><span class="icon icon-remove" aria-hidden="true"></span></button>`}
           </div>`;

    const invite = bot.invite_url
        ? `<a href="${escapeHtml(bot.invite_url)}" target="_blank" rel="noopener noreferrer"
               class="inline-block py-3 sm:py-0 text-xs font-semibold text-indigo-400 hover:text-indigo-300 hover:underline">Invite to a server ↗</a>`
        : '';

    return `
    <article data-bot="${bot.id}" class="bg-[#2b2d31] rounded-lg border border-[#3f4147] shadow-lg p-5 flex flex-col gap-4">
        <div class="flex items-start gap-3">
            ${avatar}
            <div class="min-w-0 flex-1">
                <h2 class="font-bold text-white truncate">${name}</h2>
                <p class="flex items-center gap-1.5 text-xs text-gray-300 mt-1">
                    <span aria-hidden="true" class="w-2 h-2 rounded-full ${dot}"></span>${label}
                    ${bot.is_main ? '<span class="text-gray-400" title="Dashboard logins are checked against this bot\'s server">· Main bot</span>' : ''}
                </p>
            </div>
        </div>
        <div class="flex-1 space-y-2">
            <p class="text-xs text-gray-400 break-words">${escapeHtml(detailLine(bot))}</p>
            ${attention(bot)}
            ${invite}
        </div>
        <div class="flex flex-wrap items-center justify-between gap-2 border-t border-[#3f4147] pt-4">
            ${controls}
            <a href="/bots/${bot.id}" aria-label="Open ${name}"
                class="bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-4 py-2 rounded transition text-xs btn inline-flex items-center">Open</a>
        </div>
    </article>`;
}

// How many people have signed up and wait for an answer, on the link to them.
function showWaiting(count) {
    if (!IS_OWNER) return;
    $('staffWaiting').textContent = count ? `${count} waiting` : '';
    $('staffWaiting').hidden = !count;
}

async function refresh() {
    try {
        const answer = await api('GET', '/api/bots');
        bots = answer.bots.map(bot => bot.status !== 'stopped' && isStarting(bot.id, bot.status === 'online')
            ? { ...bot, status: 'starting' } : bot);
        showWaiting(answer.waiting);
        showError('');
    } catch (e) {
        // While an update restarts everything, its own notice says so.
        showError(window.dopplerUpdating ? '' : e.message);
        return;
    }

    // Redrawing only on a change keeps the keyboard focus where it was.
    const html = bots.map(renderCard).join('')
        || '<p class="text-sm text-gray-400">None of the bots you had access to is here any more. Ask the owner.</p>';
    if (html !== lastRendered) {
        $('botGrid').innerHTML = html;
        lastRendered = html;
        DopplerUI.restore();
    }
}

const DONE = { start: 'is starting', restart: 'is restarting', stop: 'is stopped', remove: 'was removed' };
const BUSY = { start: 'Starting...', restart: 'Restarting...', stop: 'Stopping...', remove: 'Removing...' };

$('botGrid').addEventListener('click', async event => {
    const button = event.target.closest('button[data-act]');
    if (!button) return;

    const { act, id } = button.dataset;
    const bot = bots.find(b => b.id === id);
    const name = bot ? bot.name : 'The bot';
    if (act === 'remove' && !await DopplerUI.confirm({
        title: `Remove ${name}?`,
        text: 'It goes offline and its token is deleted. Its settings are kept, and come back if you add the same bot again.',
        action: 'Remove bot',
        danger: true,
    })) return;
    if (act === 'stop' && !await confirmStop(name)) return;

    DopplerUI.run(button, async () => {
        if (act === 'remove') {
            await api('DELETE', `/api/bots/${id}`);
            await fadeOut($('botGrid').querySelector(`[data-bot="${id}"]`));
        } else if (act === 'restart') await api('POST', `/api/bots/${id}/restart`);
        else await api('POST', `/api/bots/${id}/enabled`, { enabled: act === 'start' });
        if (act === 'start' || act === 'restart') startingBots.set(id, Date.now());
        else startingBots.delete(id);
        await refresh();
    }, { busy: BUSY[act], done: `${name} ${DONE[act]}.` });
});

// ---------------------------------------------------------------------
// ADDING A BOT

function setAddError(message) {
    $('addError').textContent = message || '';
    $('addError').classList.toggle('hidden', !message);
}

if (IS_OWNER) $('openAdd').addEventListener('click', () => {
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
    submit.classList.add('dui-busy');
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
    submit.classList.remove('dui-busy');
    submit.textContent = label;
});

// ---------------------------------------------------------------------

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);

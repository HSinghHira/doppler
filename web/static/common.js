// Shared by the home page and the bot dashboard.

const $ = id => document.getElementById(id);

function escapeHtml(value) {
    return String(value ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    }[c]));
}

// A value as an argument in an inline handler: onclick="remove(${jsArg(name)})".
// Quoting it by hand breaks the button when the value has an apostrophe.
function jsArg(value) {
    return escapeHtml(JSON.stringify(String(value ?? '')));
}

// One request to the dashboard's API. Throws an Error with something worth
// showing, whether the server refused, answered nonsense or was not there.
async function api(method, url, body) {
    const form = body instanceof FormData;
    let res;
    try {
        res = await fetch(url, {
            method,
            headers: body === undefined || form ? {} : { 'Content-Type': 'application/json' },
            body: body === undefined || form ? body : JSON.stringify(body),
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

// Folds an element away and removes it. Resolves once it is gone.
async function fadeOut(element) {
    if (!element || !element.isConnected) return;
    if (!document.hidden && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
        element.style.overflow = 'hidden';
        element.style.pointerEvents = 'none';
        const { marginTop, marginBottom } = getComputedStyle(element);
        element.animate([
            { height: `${element.offsetHeight}px`, marginTop, marginBottom, opacity: 1 },
            { opacity: 0, offset: .5 },
            { height: 0, marginTop: 0, marginBottom: 0, opacity: 0 },
        ], { duration: 260, easing: 'ease-in-out', fill: 'forwards' });
        await new Promise(resolve => setTimeout(resolve, 260));
    }
    element.remove();
}

// Bots that were told to start or restart from this page, and when. Until they
// are online again, or a minute has passed, they count as starting.
const startingBots = new Map();

function isStarting(botId, online) {
    const since = startingBots.get(botId);
    if (!since) return false;
    const age = Date.now() - since;
    // A restarting bot is still online for a moment.
    if (age < (online ? 6000 : 60000)) return true;
    startingBots.delete(botId);
    return false;
}

function confirmStop(name) {
    return DopplerUI.confirm({
        title: `Stop ${name}?`,
        text: 'It goes offline, and stays off until someone starts it again.',
        action: 'Stop bot',
        danger: true,
    });
}

// Secrets are shown by a button rather than by hovering, which a phone cannot do.
document.addEventListener('click', event => {
    const button = event.target.closest('button[data-reveal]');
    if (!button) return;
    const input = $(button.dataset.reveal);
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    button.title = show ? 'Hide' : 'Show';
    button.firstElementChild.className = `icon icon-${show ? 'hide' : 'show'}`;
});

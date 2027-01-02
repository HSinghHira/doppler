// The bot's name in the sidebar: a click lists the other bots.

const BOT_DOTS = { online: 'bg-green-500', offline: 'bg-red-500', stopped: 'bg-gray-500' };

function setSwitcherOpen(open) {
    $('botSwitcher').setAttribute('aria-expanded', String(open));
    $('botList').hidden = !open;
}

// The same kind of page on the other bot. Its plugin pages may be others.
function addressOn(botId) {
    const tab = location.hash.slice(1);
    return `/bots/${botId}${['plugins', 'settings'].includes(tab) ? `#${tab}` : ''}`;
}

async function loadBotList() {
    let bots;
    try {
        bots = (await api('GET', '/api/bots')).bots;
    } catch (e) {
        return;  // the link to all bots is right above
    }
    const others = bots.filter(bot => bot.id !== BOT_ID);
    $('botSwitcher').disabled = !others.length;
    $('botSwitcherIcon').hidden = !others.length;
    $('botList').replaceChildren(...others.map(bot => {
        const row = $('botListRow').content.firstElementChild.cloneNode(true);
        row.href = addressOn(bot.id);
        row.dataset.bot = bot.id;
        row.querySelector('[data-dot]').classList.add(BOT_DOTS[bot.status]);
        row.querySelector('[data-name]').textContent = bot.name;
        row.querySelector('[data-state]').textContent = ` (${bot.status})`;
        return row;
    }));
}

function initSwitcher() {
    loadBotList();
    $('botSwitcher').addEventListener('click', () => {
        const open = $('botList').hidden;
        setSwitcherOpen(open);
        if (open) loadBotList();
    });
    // The open tab may have changed since the list was made.
    $('botList').addEventListener('click', event => {
        const link = event.target.closest('a[data-bot]');
        if (link) link.href = addressOn(link.dataset.bot);
    });
}

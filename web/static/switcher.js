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
    $('botList').innerHTML = others.map(bot => `
        <a href="${addressOn(bot.id)}" data-bot="${bot.id}" class="nav-link">
            <span aria-hidden="true" class="shrink-0 w-2.5 h-2.5 rounded-full ${BOT_DOTS[bot.status]}"></span>
            <span>${escapeHtml(bot.name)}<span class="sr-only"> (${bot.status})</span></span>
        </a>`).join('');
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

// What Doppler does while nobody looks: alerts on Discord, and nightly backups.
// Both are for all bots, whichever one's settings are open.

async function loadAlerts() {
    try {
        $('alertsSwitch').checked = (await api('GET', '/api/alerts')).on;
        $('alertsSwitch').disabled = false;
    } catch (e) {
        // Stays as it is: unknown, and not to be changed.
    }
}

async function toggleAlerts(control) {
    const enabled = control.checked;
    await DopplerUI.run(control, () => api('POST', '/api/alerts', { enabled }),
        { done: enabled ? 'Alerts are on. The bot has sent you a message.' : 'Alerts are off.' });
    loadAlerts();
}

const fileSize = bytes => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB`
    : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

let nightlyTimer;

async function loadNightly() {
    clearTimeout(nightlyTimer);
    let data;
    try {
        data = await api('GET', BOT_BASE + '/api/backup/nightly');
    } catch (e) {
        $('nightlyError').textContent = e.message;
        return;
    }
    $('nightlyForm').hidden = data.on;
    $('nightlyOn').hidden = !data.on;
    $('nightlyError').textContent = data.on && data.error ? `The last one failed: ${data.error} It is tried again every hour.` : '';
    $('nightlyList').replaceChildren(...data.files.map(file => {
        const row = $('nightlyRow').content.firstElementChild.cloneNode(true);
        row.querySelector('[data-made]').textContent = formatDate(file.created_at);
        row.querySelector('[data-size]').textContent = `· ${fileSize(file.size)}`;
        row.querySelector('a').href = `${BOT_BASE}/api/backup/nightly/${encodeURIComponent(file.name)}`;
        const button = row.querySelector('button');
        button.dataset.act = file.name;
        button.addEventListener('click', () => restoreNightly(file.name, button));
        return row;
    }));
    DopplerUI.restore();
    // The first one is made as soon as they are turned on.
    if (data.on && !data.error && !data.files.length && !$('form-settings-Backup').classList.contains('hidden')) {
        $('nightlyList').replaceChildren($('nightlyBusy').content.cloneNode(true));
        nightlyTimer = setTimeout(loadNightly, 2000);
    }
}

function turnOnNightly(event) {
    event.preventDefault();
    const form = event.target;
    DopplerUI.run(form.querySelector('[type="submit"]'), async () => {
        await api('POST', BOT_BASE + '/api/backup/nightly', {
            password: $('nightlyPassword').value,
            timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
        });
        form.reset();
        await loadNightly();
    }, { busy: 'Turning on...', done: 'Nightly backups are on. Keep the password somewhere safe.' });
}

async function turnOffNightly(button) {
    if (!await DopplerUI.confirm({
        title: 'Turn off nightly backups?',
        text: 'For all bots. The ones made so far are kept, but Doppler forgets their password: to restore one, download it and enter the password yourself.',
        action: 'Turn off',
        danger: true,
    })) return;
    DopplerUI.run(button, async () => {
        await api('DELETE', BOT_BASE + '/api/backup/nightly');
        await loadNightly();
    }, { busy: 'Turning off...', done: 'Nightly backups are off.' });
}

function restoreNightly(name, button) {
    DopplerUI.run(button, async () => {
        await confirmRestore(await api('POST', `${BOT_BASE}/api/backup/nightly/${encodeURIComponent(name)}/check`));
    }, { busy: 'Checking...' });
}

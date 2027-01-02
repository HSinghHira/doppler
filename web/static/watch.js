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
    $('nightlyList').innerHTML = data.files.map(file => `
        <li class="flex flex-wrap items-center justify-between gap-3 bg-[#1e1f22] p-3 rounded-lg border border-[#3f4147]">
            <span class="text-sm text-gray-200">${formatDate(file.created_at)} <span class="text-xs text-gray-400">· ${fileSize(file.size)}</span></span>
            <span class="flex items-center gap-2">
                <a href="${BOT_BASE}/api/backup/nightly/${file.name}" download
                    class="btn inline-flex items-center text-xs font-semibold text-indigo-400 hover:text-indigo-300 hover:underline px-2">Download</a>
                <button type="button" data-run="restore" data-act="${file.name}" onclick="restoreNightly('${file.name}', this)"
                    class="bg-[#2b2d31] hover:bg-[#35373c] border border-[#3f4147] text-gray-300 font-semibold px-3 py-1.5 rounded transition text-xs">Restore</button>
            </span>
        </li>`).join('');
    DopplerUI.restore();
    // The first one is made as soon as they are turned on.
    if (data.on && !data.error && !data.files.length && !$('form-settings-Backup').classList.contains('hidden')) {
        $('nightlyList').innerHTML = '<li class="text-xs text-gray-400"><span class="dui-busy"></span>Making the first one...</li>';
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
        await confirmRestore(await api('POST', `${BOT_BASE}/api/backup/nightly/${name}/check`));
    }, { busy: 'Checking...' });
}

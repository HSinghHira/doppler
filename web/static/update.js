// The home page, for owners: a new version of Doppler, and installing it. The
// dashboard itself goes away while that happens, so this asks until it is back.

const UPDATE_LOOK_MS = 60 * 60 * 1000;
const UPDATE_BUSY_MS = 2000;
const UPDATE_JUST_DONE = 'doppler-updated';
// What the page last drew, so that reading the list is not interrupted.
let updateDrawn = '';
let updateTimer;

const updateIsBusy = data => data.last && ['downloading', 'installing'].includes(data.last.phase);

function updateProgress(data, connected) {
    const { last } = data;
    const step = !connected ? 'Restarting. This page comes back by itself.'
        : last.phase === 'downloading'
            ? `Downloading${last.downloaded_mb ? `, ${last.downloaded_mb} MB so far` : ''}. Your bots keep running.`
            : 'Saving a copy of your data, then starting the new version and checking that it works.';
    return `
        <h2 class="flex items-center gap-2 font-bold text-white">
            <span aria-hidden="true" class="w-2 h-2 rounded-full bg-amber-400 dot-pulse"></span>Updating Doppler to ${escapeHtml(last.to)}</h2>
        <p class="text-xs text-gray-400 mt-1">${step}</p>`;
}

function updateOffer({ kind, current, available, last }) {
    const failed = last && last.phase === 'failed' && last.from === current ? `
        <p class="text-xs text-red-400 bg-red-500/10 border border-red-500/30 rounded p-3">The update to ${escapeHtml(last.to)} did not work. ${escapeHtml(last.message)}</p>` : '';
    const stale = last && last.phase === 'done' && last.to === current && last.compose_kept_old ? `
        <p class="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded p-3 leading-relaxed">Doppler is now ${escapeHtml(current)}, but the compose file it was installed from still says ${escapeHtml(last.from)}. Change the version there too, or the next change you make to the app brings the old one back.</p>` : '';
    if (!available) return failed || stale;

    const changes = available.changes.map(change => `<li class="break-words">${escapeHtml(change)}</li>`).join('');
    return `<div class="space-y-4">
        ${failed}${stale}
        <div class="flex flex-wrap items-center justify-between gap-4">
            <div>
                <h2 class="font-bold text-white">${kind === 'image' ? `Doppler ${escapeHtml(available.version)} is available` : 'A newer Doppler is available'}</h2>
                <p class="text-xs text-gray-400 mt-1">You have ${escapeHtml(current)}.${kind === 'image' ? '' : ' To update, run <code class="text-gray-200">make update</code> in the Doppler folder on your server.'}</p>
            </div>
            ${kind === 'image' ? `<button type="button" data-act="update" data-run="update" data-version="${escapeHtml(available.version)}"
                class="bg-indigo-600 hover:bg-indigo-500 text-white font-bold px-4 py-2 rounded transition text-sm">${failed && last.to === available.version ? 'Try again' : 'Update'}</button>` : ''}
        </div>
        ${changes ? `<details class="text-sm text-gray-300"><summary class="text-xs font-semibold text-indigo-400">What's new</summary>
            <ul class="list-disc list-outside pl-5 space-y-2 mt-1">${changes}</ul></details>` : ''}
    </div>`;
}

function drawUpdate(html) {
    if (html === updateDrawn) return;
    updateDrawn = html;
    $('update').innerHTML = html;
    $('update').hidden = !html;
}

let updateData = null;

async function lookForUpdate() {
    clearTimeout(updateTimer);
    const before = updateData;
    let connected = true;
    try {
        updateData = await api('GET', '/api/update');
    } catch (e) {
        connected = false;
    }
    const wasBusy = Boolean(before && updateIsBusy(before));
    const busy = Boolean(updateData && updateIsBusy(updateData));
    window.dopplerUpdating = busy;

    if (wasBusy && !busy && updateData.last && updateData.last.phase === 'done') {
        // The new version brings its own pages.
        sessionStorage.setItem(UPDATE_JUST_DONE, updateData.last.to);
        location.reload();
        return;
    }
    if (updateData) {
        if (updateData.kind === 'image') $('version').textContent = updateData.current;
        drawUpdate(busy ? updateProgress(updateData, connected) : updateOffer(updateData));
    }
    updateTimer = setTimeout(lookForUpdate, busy ? UPDATE_BUSY_MS : connected ? UPDATE_LOOK_MS : 60 * 1000);
}

$('update').addEventListener('click', async event => {
    const button = event.target.closest('button[data-act="update"]');
    if (!button) return;
    const { version } = button.dataset;
    if (!await DopplerUI.confirm({
        title: `Update Doppler to ${version}?`,
        text: 'Your bots are offline for a minute or two while it restarts. Your data is copied first, and if the new version does not work, Doppler goes back to this one by itself.',
        action: 'Update',
    })) return;
    await DopplerUI.run(button, async () => {
        await api('POST', '/api/update', { version });
        await lookForUpdate();
    }, { busy: 'Starting...' });
});

const justUpdated = sessionStorage.getItem(UPDATE_JUST_DONE);
if (justUpdated) {
    sessionStorage.removeItem(UPDATE_JUST_DONE);
    DopplerUI.toast(`Doppler was updated to ${justUpdated}.`, 'success');
}
lookForUpdate();

# Changelog

Doppler's own version. The plugin API is versioned separately — a plugin
declares the API it targets in its `plugin.json`, and that contract changes
much less often than the bot around it.

## Unreleased

### Added

- The home page tells owners when there is a newer version of Doppler, and what is new.
  Where Doppler runs from a published image, such as on ZimaOS, an **Update** button
  installs it: it copies the data, starts the new version, and goes back to the old one
  if that does not work. Other installs are still updated with `make update`. Alerts on
  Discord mention a new version too.
- Alerts on Discord, under Settings → Main Settings. The main bot sends you a direct
  message when a bot is offline for three minutes, a plugin does not work, a plugin
  can be updated or a nightly backup fails. Off by default, for each owner separately.
- Nightly backups of every bot, under Settings → Backup, of which the last 7 are kept.
  They are in the new folder `dashboard-data/`, which the bot and its plugins cannot
  see. Off until an owner chooses a password.
- The home page says on each bot's card how many plugins failed or can be updated.
- A click on the bot's name in the sidebar lists the other bots.
- Search and filters above both plugin lists, and an **Update all** button once two or
  more plugins can be updated. It goes through them one by one.
- Graphs of the host's CPU and memory over the last hour on the Stats page. They are
  measured while the dashboard runs, and start over when it restarts.
- The live log can be searched and limited to errors, with the traceback under each.
  It now starts with the last 1,000 lines instead of 200.
- Python packages for plugins. A plugin that needs some shows a **Review packages**
  button; an owner sees every package and version first, and nothing is installed
  before they approve. Needs `make update`, since both images change.
- Plugin API 2.6: `drawing.draw_text()` writes in most languages and with emoji.
  Pillow and the Noto fonts are included, which adds about 150 MB to the bot's
  image. Plugins that target an older version keep working unchanged.
- Update notices. When a plugin's source has a newer version, owners see a count next
  to Plugins and, on the plugin's card, what changed and an Update button. Sources
  describe their changes in `index.json`; see Publishing in the plugin reference.
- Updating or reloading a plugin also refreshes its page, without reloading the
  dashboard. Anyone else who has the page open is offered a Refresh button.
- Public pages, such as a leaderboard, that anyone with the link can open without
  logging in. They are read-only, limited in how often they can be loaded, and off
  until an owner turns one on under the plugin on the Plugins page. Plugins offer one
  with plugin API 2.6: `public_page` and `ctx.add_public_endpoint()`. All others keep
  working unchanged. Update the bot and the dashboard together, as `make update` does.
- An Activity page, linked from the home page and each bot's sidebar, says who changed
  what in the dashboard and when. It can be filtered by person and bot, and is for
  owners only. Tokens, keys and texts are never in it, only that they changed. Plugins
  need no update: using an action on a plugin's page is recorded by its address.
- Staff accounts. Anyone can sign in with Discord and ask for access; an owner
  approves them on the new Staff page and makes them a moderator, who only opens
  chosen plugin pages, or a manager, who also changes plugin settings. Neither can
  see tokens or the log, or install plugins. The main server's owner and
  administrators keep full access and have nothing to set up. Update the bot and
  the dashboard together, as `make update` does.
- A bot's name, picture, banner and description can be changed under **Settings →
  Profile**, with a preview. Discord limits how often a name can change; that is
  shown next to the name, and the other changes are still saved.
- A bot can be in several servers, each with its own plugin switches and settings.
  It is off by default, under Settings → Servers, and then nothing changes: the bot
  leaves every server but its main one. Plugins start turned off in a new server.
- Plugin API 2.6: a plugin's settings can hold several channels, categories or
  roles, a colour, and an uploaded image, and can be grouped in sections. Plugins
  have to be updated to use them; all others keep working unchanged.
- Images up to 10 MB can be uploaded to a plugin; before, the limit was 1 MB for
  the whole request. `doppler.call` in a plugin page can send a file as it is.
- A switch under Settings → Main Settings lets a bot and its plugins see members'
  online status and activity. It is off by default and also needs the Presence Intent
  in Discord's Developer Portal. That is checked first, so it cannot keep the bot
  offline.
- Plugin API 2.6: `ctx.can_see_presence` tells a plugin whether that switch is on. All
  others keep working unchanged.
- Plugin API 2.5: `ctx.request_user()` tells a plugin's endpoint who is signed in,
  and `doppler.user()` tells its page, so an action can show a name instead of
  "Dashboard". Plugins have to be updated to use it; all others keep working
  unchanged.
- Plugin API 2.4: settings per server, for plugins that declare `per_server`. All
  others keep working unchanged, in the main server only.
- The main bot can be started, stopped and restarted, on the home page and on its
  Stats page. Owners can still log in while it is stopped.
- A home page listing every bot, where bots are added, started, stopped,
  restarted and removed. One install can now run several, each with its own
  server, plugin settings, sidecar containers and log. A bot's dashboard is at
  `/bots/<id>`; an existing install keeps its data and becomes the main bot.
  Upgrading needs `make update`, since the bot and broker images both change.
- Plugin API 2.3: `ctx.has_plugin()` tells a plugin whether its own bot uses
  another plugin. The installed files are shared by every bot, so looking in
  `bot.plugins.manifests` also finds what was installed for a different one.
  Plugins targeting 2.0 and 2.1 keep loading unchanged. 2.2 is skipped, because
  upstream uses it for an API this bot does not have.
- Plugin API 2.3: a plugin page can ask for the dashboard's own buttons, tables,
  forms and click feedback with `"ui": true`. Existing pages are unchanged.
- The dashboard works on phones: the menu slides out, plugin pages use the full
  screen, and forms, lists and dialogs fit and are easy to tap.
- Backup and restore, under Settings → Backup: one encrypted file with a bot's
  settings and everything its plugins store. A restore shows what is in the file
  before anything changes, and can be undone. Tokens and keys that belong to the
  install are never in the file. Needs `make update`, for a new dependency.

### Changed

- A bot's status and its Start, Restart and Stop buttons are in the sidebar, so they
  are there on every page. Staff, Activity and Add a bot moved to the home page's top
  bar. Stopping a bot asks first.
- Installing a plugin turns its button into a spinner, then a green ✓, then
  **Uninstall**, in the same place. Updating, reloading and uninstalling show the ✓
  too, and a button whose action failed shakes, also on plugin pages that use
  `doppler.ui.run`. Lists no longer jump when one plugin changes.
- Plugin settings open smoothly, removed cards fold away, and a bot that is starting
  says so with a pulsing dot. Devices set to reduce motion skip the animations.
- A plugin's page uses the plugin's own emoji in the menu, unless it names another.
- The dashboard's styling is part of Doppler instead of loaded from a website, so it
  also looks right without internet access. Developers run `make styles` after using a
  Tailwind class that is new to the dashboard.
- Common buttons in the dashboard are icons now: log out, start, restart, stop,
  reload, refresh, remove, and showing a password. Pointing at one shows its name,
  and screen readers still read it.
- A plugin whose `plugin.json` is invalid or needs a newer plugin API is no longer
  installed. Before, it replaced a working version and then failed to load.
- Someone who stops being an administrator of the main server loses access within a
  minute. Before, they kept it until they logged out.
- Navigation moved from the top bar to a sidebar on the left. Plugin pages are in
  collapsible groups named after their author, such as "Hira's Plugins". Each tab
  has its own address, so a reload stays on it and the back button works.
- Buttons show that they are working, ignore a second click, and report success
  or the error in a message on the page instead of a browser pop-up.
- Secret fields are revealed by a Show button rather than by hovering.
- The bot container runs a supervisor that keeps one process per bot, and starts
  the first one as soon as setup has saved a token.
- `YOUTUBE_OAUTH_REFRESH_TOKEN` from `.env` only reaches the main bot. It was
  copied into every bot's music settings, and came back after being cleared.

### Fixed

- When two backups of the same bot were chosen for restoring at once, for example in two
  tabs, confirming the first restored the second. Only the one you saw is restored now.
- A backup and a restore of the same bot wait for each other.
- Settings typed for one plugin but not saved were lost when another plugin was
  updated, reloaded or switched. They are kept now, marked as unsaved, and can be
  discarded; leaving the page asks first.
- The live log showed its lines twice after losing and regaining its connection.
- A bot could stay offline after the online status switch restarted it. If a plugin
  was still busy, the old process never ended, so no new one was started. A bot that
  has stopped now ends within seconds, whatever a plugin is doing.
- Official plugins could not be installed or updated, because they moved to
  omka-1337/doppler-plugins, into folders that the catalogue names in `path`. New
  installs now look there, and `path` works for any source. An existing install keeps
  its own list: if it still names `omka-1337/Doppler-DiscordBot`, add the new address
  under Plugins → Sources and trust it.
- A plugin could trust its own source, install other plugins or approve packages by
  asking the broker, which did not check who was asking. Only the dashboard can now.
- The Trusted switch and the Remove and Install buttons did nothing for a plugin
  source with an apostrophe in its name.
- A plugin could open the dashboard to everyone by clearing the main server in the
  bot's database. Once logging in is set up, it stays required. `.env` remembers this
  as `DASHBOARD_LOGIN_REQUIRED`.
- Plugins could read the AI keys, because the bot container was given the whole
  project folder, `secrets/` included. They could also change the dashboard's code and
  other files that run outside the bot. The bot now only gets its own code and the
  plugins, read-only, and `savedata/` and `logs/`. `make update` applies this; keys and
  settings stay as they are. If you have run a plugin you do not trust, replace your AI
  keys and the Discord client secret. A plugin that kept files outside `ctx.data_dir`
  and `ctx.savedata_dir` loses them when the container is recreated.
- A failed request for Gemini's list of models put the key in the error message and
  in the broker's log.
- A bot invited to its first server while already running only settled there, and
  registered its commands, after a restart.
- A plugin that crashed while starting left its commands, listeners, buttons,
  endpoints, background tasks and containers behind, which could also make the
  next attempt fail. All of it is removed now. Its settings and data are kept.
- Turning a plugin on twice in quick succession started it twice at once, and the
  second start failed on the first one's commands.
- Installing a plugin that another bot had already installed left it switched off
  on the bot it was being installed for.

## 0.5.0 — 2026-09-11

### Changed

- The AI provider settings show the key field for the selected provider only,
  with a short guide under it on where that key comes from. Three fields when
  two can never apply was three chances to fill in the wrong one.

### Added

- Channel, category and role settings are dropdowns of what the guild actually
  has, instead of boxes for an id copied out of Discord with developer mode on.
  A value that no longer exists stays selected and is labelled as missing.
- Plugin API 2.1: a `category` setting type, for plugins that need a category
  rather than a channel. Plugins targeting 2.0 keep loading unchanged.
- A model picker in the AI provider settings, filled from the provider itself
  rather than a list written into the dashboard, which would go stale. The model
  was hardcoded per provider until now. Leaving it on "Default" keeps the
  previous behaviour.

### Changed

- DeepSeek's default model is now `deepseek-flash`, which is what DeepSeek
  documents and currently resolves to V4.1-Flash. The old default,
  `deepseek-chat`, is absent from their own model listing, so there was no way
  to tell what it resolved to.

### Fixed

- The bot's and the operator's avatar could vanish from the dashboard until a
  restart. Every page render asked Discord for both identities, so a burst of
  renders could be rate limited, and a failed lookup was answered with a blank
  name and no avatar. They are cached now, and a failed refresh keeps the last
  good answer instead of discarding it.
- Disabling a plugin with a sidecar left its client reconnecting forever. The
  container was stopped before the plugin's teardown ran, so the library saw an
  unexpected drop and retried a host that no longer resolved. Sidecars now stop
  after the plugin has unwound.
- Channel, category and role ids reached the dashboard as JSON numbers, which a
  browser rounds: an id ending 763230 arrived as 763200. The panel showed the
  wrong id, and saving the form wrote the rounded value back. They are sent as
  strings now; plugins still read them as ints.
- Importing the bot module no longer starts a log file of its own. Any tool that
  imported it to reach a helper opened a run log and could prune a real one out
  of the way; logging is set up when the bot actually runs.

### Changed

- Music moved out of the dashboard and into the plugin's own page, the way the
  embed builder did. The worker table, the YouTube token and the Lavalink
  settings were the plugin's all along; the core no longer carries routes for
  one plugin.
- Music worker cards now show each account's Discord avatar and name, plus
  whether it is online. A column of identical token fields told the operator
  nothing about which account was which.

## 0.4.0 — 2026-09-11

### Added

- One log file per run, under `logs/`, named for when the run started. The
  newest 25 are kept and the oldest is dropped beyond that, so a restart no
  longer overwrites the log that explains why it restarted.
- Screenshots and a table of contents in the README, which is now split into
  what the bot does and what the plugins do.
- A diagnostics report on the stats tab: versions, bot state, every plugin with
  its settings, the AI provider's configuration, running sidecars, and the
  current log, in one file. Secret settings are replaced with their length,
  never their value, and each section degrades on its own — the report still
  builds when the bot is down, which is when it is wanted.

### Fixed

- The dashboard's live log stream. `websockets` reached the image only as a
  dependency of the AI SDK; when that moved to the broker, uvicorn silently lost
  WebSocket support. It is declared explicitly now.
- Enabling or disabling a plugin no longer reports "Bot is not reachable".
  Discord rate limits guild command syncs and discord.py waits the limit out, so
  the request could outlast the dashboard's timeout even though the change had
  already applied. The sync now runs in the background.
- The plugin API sidebar lists the reference's sections again, instead of the
  document title alone.
- Delete on an embed template did nothing. A plugin page's frame lacked
  `allow-modals`, which makes `confirm()` return false without asking and
  `alert()` do nothing, so the page's confirmation could never be answered and
  its errors were invisible.

## 0.3.0 — 2026-09-11

Plugin API 2.0. **Every plugin must declare `"api_version": "2.0"`** — a plugin
built for 1.x is refused, with the reason in the log. Update the bot first, then
reinstall your plugins.

### Changed

- `documentation.md` is now the single source for the plugin API reference. The
  dashboard renders that file at **/docs/plugins** instead of holding a second
  copy of the same text.

### Removed

- `ctx.translate`, the bot's `translate` module and the broker's `/translate`
  endpoint. Translation needs no credential, so nothing about it belonged in a
  general plugin API or behind the secret boundary.
- `deep-translator` from the broker. It follows the logic into the translator
  plugin, which now declares it as a requirement and calls it directly; AI
  translation goes through `ctx.ai` like any other plugin's model call.

## 0.2.0 — 2026-09-11

Plugin API 1.1.

### Added

- `/bot-info` — a slash command listing the bot version, plugin API version and
  every running plugin with its own version.
- Plugins may ship an HTML page of their own, rendered in a sandboxed frame with
  a tab in the dashboard. Trusted sources only.
- `doppler.bot()` in the page bridge, returning the bot's name and avatar so a
  page can preview a message without declaring an endpoint for it.
- The plugin API reference gained a **Pages** section documenting the bridge.
- `documentation.md` — the plugin API reference as a GitHub page.

### Changed

- The embed builder moved out of the dashboard and into the embed plugin's own
  page; the dashboard no longer carries an Embeds tab.
- A plugin's tab now appears and disappears as it is enabled, reloaded,
  installed or uninstalled, without reloading the dashboard.

### Fixed

- A failed `doppler.bot()` lookup now rejects instead of resolving with the
  error body, which had left pages silently showing a placeholder.
- The dashboard's stats endpoint no longer fails while the bot is reconnecting
  to the gateway; the latency guard only covered one of discord.py's two
  sentinel values.

### Removed

- `deepl`, `google-cloud-translate`, `google-genai` and `deep-translator` from
  the bot image's requirements. Nothing there imports them — the provider SDKs
  belong to the broker, which lists them itself.
- `ctx.translate` is gone from the documentation. It is a translation-shaped
  hole in a general API, kept for one plugin; the call still works in 0.2.0 but
  is no longer part of the documented surface.
- The undocumented `tab` field in a manifest's `page` block. It never had a
  working dashboard implementation and its handler had been deleted.

## 0.1.0 — 2026-09-09

First versioned build. The bot was rebuilt around plugins: it now ships with no
features of its own and assembles them from a plugin source.

### Plugin system

- Plugins are self-contained folders with a `plugin.json` manifest, installed
  from GitHub sources through the dashboard's **Plugins → Browse** tab.
- A plugin declares its settings in code; the dashboard generates the form.
  Settings are namespaced per plugin, and reading an undeclared key is an error
  rather than a silent miss.
- `ctx.db` gives each plugin its own SQLite database.
- `ctx.ai` and `ctx.translate` perform provider calls without handing the
  plugin an API key.
- `ctx.services` lets a plugin declare a sidecar container in its manifest.
- Plugins can be enabled, configured and reloaded from the dashboard while the
  bot stays connected.

### First-run setup

- A setup page is shown until a bot token and an OAuth2 client secret are both
  configured; nothing else in the dashboard is reachable until then, so login is
  in place before the panel ever is.
- Both values are verified against Discord — the token by identifying the
  application, the secret by performing a client-credentials grant — and saving
  re-checks them server-side rather than trusting the browser.

### Removed

- The `cogs/` package is gone. `cogmanager` managed the old module system and
  no longer worked against anything that exists; the `/web` command handed out
  the dashboard's address, which you must already have visited to configure the
  bot at all. With both gone the bot loads nothing but plugins.
- `DASHBOARD_URL` and `WEB_PORT` went with the `/web` command — nothing else
  read them.
- Prefix commands are gone entirely: the bot is slash-only, so the command
  prefix setting and discord.py's default `!help` went with them.

### Broker

- A separate `broker` container is the only component with access to the Docker
  socket; the bot, which runs plugin code, has none.
- It starts the sidecar containers plugins declare — unprivileged, memory
  capped, no published ports, no host mounts beyond the plugin's own files.
- It installs plugins, owns the trust configuration, and holds the AI and
  translation API keys, making those calls itself.

### Translation

- DeepL and Google Cloud are gone. Translation is keyless by default, and can be
  switched to the AI provider already configured for the bot — one credential
  instead of a second one to obtain and store for a job the model already does.

### Trust

- `config/` and `plugins/` are mounted read-only into the bot, so plugin code
  cannot mark its own source trusted or overwrite another plugin's files.
- A plugin from an untrusted source is refused sidecar containers.
- `.env` is no longer visible in the bot container.

### Migrated from the previous version

Existing settings move to their new homes on first start: per-plugin
namespaces, per-plugin databases, and the broker's credential store. Nothing
needs to be re-entered.

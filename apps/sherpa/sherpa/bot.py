"""The Discord side: slash commands, pick-a-result menus, the Request button, and the
"it's ready" posts."""
from __future__ import annotations

import logging
from typing import Any

import discord
from discord import app_commands
from discord.ext import tasks

from .config import Settings
from .models import Kind, Release, RequestError, Requester, Result
from .service import Sherpa, Target, human_size

log = logging.getLogger(__name__)
COLOURS = {Kind.MOVIE: 0xE5A00D, Kind.SERIES: 0x3B82F6, Kind.ANIME: 0xEC4899, Kind.MUSIC: 0x22C55E,
           Kind.BOOK: 0x8B5CF6, Kind.COMIC: 0xEF4444, Kind.MANGA: 0xF97316}
CHOOSABLE = (Kind.MOVIE, Kind.SERIES, Kind.ANIME)        # kinds with a "Choose size" button
STATUS_ICON = {"requested": "🕓", "downloading": "⬇️", "available": "✅", "failed": "⚠️", "deleted": "🗑️"}


def verb(kind: str, fmt: str | None = None) -> str:
    if kind in ("movie", "series", "anime"):
        return "watch"
    if kind == "music" or fmt == "audiobook":
        return "listen to"
    return "read"


def clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


class SherpaBot(discord.Client):
    def __init__(self, settings: Settings, sherpa: Sherpa):
        super().__init__(intents=discord.Intents.default())   # no message-content access needed
        self.s, self.sherpa = settings, sherpa
        self.tree = app_commands.CommandTree(self)
        self.tree.on_error = self.on_app_command_error
        register_commands(self)

    async def setup_hook(self) -> None:
        guild = discord.Object(id=self.s.guild_id)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self.sync_loop.change_interval(minutes=max(1, self.s.sync_minutes))
        self.sync_loop.start()

    async def close(self) -> None:
        self.sync_loop.cancel()
        await super().close()

    # ------------------------------------------------------------------ who may do what
    def is_admin(self, user: discord.abc.User) -> bool:
        if user.id == self.s.owner_discord_id:
            return True
        return isinstance(user, discord.Member) and any(r.id == self.s.admin_role_id for r in user.roles)

    def is_household(self, user: discord.abc.User) -> bool:
        if self.is_admin(user):
            return True
        return isinstance(user, discord.Member) and any(r.id == self.s.household_role_id for r in user.roles)

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        original = getattr(error, "original", error)
        if isinstance(original, discord.NotFound) and original.code == 10062:
            # Discord drops an interaction that isn't answered within 3 seconds. Sherpa answers
            # first thing, so this means the round trip to discord.com itself took too long
            # (slow DNS or network on the box). Nothing can be sent back on a dead interaction.
            log.warning("Discord gave up on /%s before Sherpa could answer (over 3 s). "
                        "Check DNS and network speed to discord.com from the box.",
                        getattr(interaction.command, "name", "?"))
            return
        if isinstance(original, RequestError):
            msg = str(original)
        elif isinstance(error, app_commands.CheckFailure):
            msg = "That command isn't for you, sorry. Ask Arnav for the Household role."
        else:
            log.exception("command failed", exc_info=original)
            msg = "Something went wrong. It's been logged."
        await reply(interaction, msg)

    # ------------------------------------------------------------------ "it's ready" posts
    @tasks.loop(minutes=15)
    async def sync_loop(self) -> None:
        try:
            newly = await self.sherpa.sync()
        except Exception:
            log.exception("sync failed")
            return
        channel = self.get_channel(self.s.announce_channel_id) if self.s.announce_channel_id else None
        for row in newly:
            if channel is not None:
                await channel.send(embed=ready_embed(row), content=f"<@{row['requested_by']}>"
                                   if row.get("requested_by") else None,
                                   allowed_mentions=discord.AllowedMentions(users=True))
            await self.sherpa.mark_announced(row["id"])

    @sync_loop.before_loop
    async def _wait(self) -> None:
        await self.wait_until_ready()


async def reply(interaction: discord.Interaction, content: str | None = None, **kw: Any) -> None:
    kw.setdefault("ephemeral", True)
    if interaction.response.is_done():
        await interaction.followup.send(content, **kw)
    else:
        await interaction.response.send_message(content, **kw)


def result_embed(r: Result, fmt: str | None = None) -> discord.Embed:
    title = r.display + (" · audiobook" if fmt == "audiobook" else "")
    e = discord.Embed(title=clip(title, 256), description=clip(r.overview or "No description.", 1000),
                      colour=COLOURS[r.kind])
    if r.subtitle:
        e.set_author(name=clip(r.subtitle, 256))
    if r.image:
        e.set_thumbnail(url=r.image)
    e.set_footer(text=f"{r.kind.label}" + (" · already here or requested" if r.in_library else ""))
    return e


def ready_embed(row: dict[str, Any]) -> discord.Embed:
    details = row.get("details") or {}
    kind = Kind(row["kind"])
    title = f"{row['title']} ({row['year']})" if row.get("year") else row["title"]
    e = discord.Embed(title=clip(title, 256), colour=COLOURS[kind],
                      description=f"Ready to {verb(row['kind'], details.get('format'))}. "
                                  f"Requested by {row['requested_by_name']}.")
    if details.get("image"):
        e.set_thumbnail(url=details["image"])
    e.set_footer(text=(details.get("label") or kind.label)
                 + (f" · {human_size(row['size_bytes'])}" if row.get("size_bytes") else ""))
    return e


def kind_label(row: dict[str, Any]) -> str:
    return (row.get("details") or {}).get("label") or Kind(row["kind"]).label


class ResultsView(discord.ui.View):
    """Pick one result from a menu, then press Request. Only the person who searched can use it."""

    def __init__(self, bot: SherpaBot, kind: Kind, results: list[Result], owner_id: int, fmt: str = "ebook"):
        super().__init__(timeout=300)
        self.bot, self.kind, self.results, self.owner_id, self.fmt = bot, kind, results, owner_id, fmt
        self.chosen: Result | None = None
        self.select = discord.ui.Select(placeholder=f"Pick a {kind.label.lower()}…", options=[
            discord.SelectOption(label=clip(r.display, 100), value=str(i),
                                 description=clip(" · ".join(x for x in (
                                     r.subtitle, "already here" if r.in_library else "") if x), 100) or None)
            for i, r in enumerate(results)])
        self.select.callback = self.on_select
        self.add_item(self.select)
        self.request_button = discord.ui.Button(label="Request", style=discord.ButtonStyle.success, disabled=True)
        self.request_button.callback = self.on_request
        self.add_item(self.request_button)
        self.versions_button: discord.ui.Button | None = None
        if kind in CHOOSABLE:
            self.versions_button = discord.ui.Button(label="Choose size…", style=discord.ButtonStyle.secondary,
                                                     disabled=True)
            self.versions_button.callback = self.on_versions
            self.add_item(self.versions_button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await reply(interaction, "Run the command yourself to request something.")
            return False
        return True

    def choose(self, index: int) -> Result:
        """Make result `index` the current pick: shown as selected in the menu, its card shown,
        and the button set to match."""
        self.chosen = self.results[index]
        for i, option in enumerate(self.select.options):
            option.default = i == index          # Discord shows the default option in the closed menu
        self.request_button.disabled = self.chosen.in_library
        self.request_button.label = "Already here or requested" if self.chosen.in_library else "Request"
        if self.versions_button:
            self.versions_button.disabled = self.chosen.in_library
        return self.chosen

    async def on_select(self, interaction: discord.Interaction) -> None:
        self.choose(int(self.select.values[0]))
        await interaction.response.edit_message(embed=result_embed(self.chosen, self.fmt if self.kind is Kind.BOOK
                                                                   else None), view=self)

    async def on_versions(self, interaction: discord.Interaction) -> None:
        if not self.chosen:
            return
        await interaction.response.defer()
        try:
            target = await self.bot.sherpa.prepare_versions(self.kind, self.chosen)
        except RequestError as e:
            await interaction.followup.send(str(e), ephemeral=True)
            return
        self.stop()
        view = VersionView(self.bot, self.kind, self.chosen, target, self.owner_id)
        await view.load(interaction, target.seasons[0] if target.seasons else None)

    async def on_request(self, interaction: discord.Interaction) -> None:
        if not self.chosen:
            return
        await interaction.response.defer()
        who = Requester(discord_id=interaction.user.id, name=interaction.user.display_name)
        try:
            row = await self.bot.sherpa.request(self.kind, self.chosen, who, self.fmt)
        except RequestError as e:
            await interaction.followup.send(str(e), ephemeral=True)
            return
        self.stop()
        for item in self.children:
            item.disabled = True
        self.request_button.label = "Requested"
        await interaction.edit_original_response(view=self)
        what = self.chosen.display + (" (audiobook)" if self.kind is Kind.BOOK and self.fmt == "audiobook" else "")
        note = " It was already on the list." if row.get("already_tracked") else ""
        await interaction.followup.send(
            f"**{interaction.user.display_name}** requested **{what}** ({self.kind.label.lower()}). "
            f"I'll post in the ready channel when it's there.{note}",
            ephemeral=False, allowed_mentions=discord.AllowedMentions.none())


def pick_versions(releases: list[Release], limit: int = 25) -> list[Release]:
    """At most `limit` versions for the menu (Discord's maximum is 25), smallest first. With
    more than that, the app's own pick is kept and the rest are spread evenly from the
    smallest to the largest, so every size range stays on offer."""
    by_size = sorted(releases, key=lambda r: r.size)
    if len(by_size) <= limit:
        return by_size
    best = [r for r in by_size if r.best][:1]
    rest = [r for r in by_size if not r.best]
    n = limit - len(best)
    step = (len(rest) - 1) / (n - 1) if n > 1 else 0
    sample = [rest[round(i * step)] for i in range(n)]
    return sorted(best + sample, key=lambda r: r.size)


def version_label(r: Release) -> str:
    return clip(" · ".join(x for x in (human_size(r.size), r.quality, r.codec) if x), 100)


def version_description(r: Release, app: str) -> str:
    parts = [r.indexer, f"{r.seeders} seeders" if r.seeders is not None else "", r.group,
             ", ".join(r.languages[:2]), f"{app}'s pick" if r.best else ""]
    return clip(" · ".join(x for x in parts if x), 100)


class VersionView(discord.ui.View):
    """Pick exactly which version to download: every release the quality profile accepts,
    with its size. Series pick a season first (whole-season packs)."""

    def __init__(self, bot: "SherpaBot", kind: Kind, result: Result, target: Target, owner_id: int):
        super().__init__(timeout=900)
        self.bot, self.kind, self.result, self.target, self.owner_id = bot, kind, result, target, owner_id
        self.app = "Radarr" if target.app == "radarr" else "Sonarr"
        self.season: int | None = None
        self.releases: list[Release] = []
        self.chosen: Release | None = None
        self.season_select: discord.ui.Select | None = None
        if target.seasons:
            self.season_select = discord.ui.Select(placeholder="Season…", row=0, options=[
                discord.SelectOption(label=f"Season {n}", value=str(n)) for n in target.seasons[-25:]])
            self.season_select.callback = self.on_season
        self.version_select = discord.ui.Select(placeholder="Pick a version…", row=1,
                                                options=[discord.SelectOption(label="…", value="-")])
        self.version_select.callback = self.on_version
        self.download_button = discord.ui.Button(label="Download this one", style=discord.ButtonStyle.success,
                                                 disabled=True, row=2)
        self.download_button.callback = self.on_download
        self.best_button = discord.ui.Button(label=f"Best match (let {self.app} pick)",
                                             style=discord.ButtonStyle.secondary, row=2)
        self.best_button.callback = self.on_best

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id:
            await reply(interaction, "Run the command yourself to request something.")
            return False
        return True

    def _rebuild(self) -> None:
        self.clear_items()
        if self.season_select:
            for o in self.season_select.options:
                o.default = o.value == str(self.season)
            self.add_item(self.season_select)
        if self.releases:
            shown = pick_versions(self.releases)
            self.version_select.options = [
                discord.SelectOption(label=version_label(r), value=str(i), emoji="⭐" if r.best else None,
                                     description=version_description(r, self.app) or None,
                                     default=r is self.chosen)
                for i, r in enumerate(shown)]
            self._shown = shown
            self.add_item(self.version_select)
            self.add_item(self.download_button)
        self.download_button.disabled = self.chosen is None
        self.add_item(self.best_button)

    def embed(self) -> discord.Embed:
        what = f"season {self.season}" if self.season is not None else "this film"
        if self.releases:
            sizes = [r.size for r in self.releases]
            desc = (f"**{len(self.releases)} version(s)** of {what} pass your **{self.target.profile}** profile, "
                    f"from {human_size(min(sizes))} to {human_size(max(sizes))}.")
            if len(self.releases) > 25:
                desc += " The menu shows 25 of them, spread across that range."
        else:
            desc = (f"No version of {what} passes your **{self.target.profile}** profile right now: too big, "
                    f"not out yet, or not on your indexers. **Best match** lets {self.app} keep looking.")
        e = discord.Embed(title=clip(self.result.display, 256), description=desc, colour=COLOURS[self.kind])
        if self.chosen:
            r = self.chosen
            e.add_field(name="Picked", value=clip(
                f"`{r.title}`\n{human_size(r.size)} · {r.quality}" + (f" · {r.codec}" if r.codec else "")
                + (f" · {r.seeders} seeders" if r.seeders is not None else "")
                + (f" · {', '.join(r.languages)}" if r.languages else "")
                + (f"\nFrom {r.indexer}" if r.indexer else "") + (f" · {self.app}'s own pick" if r.best else ""),
                1024), inline=False)
        if self.result.image:
            e.set_thumbnail(url=self.result.image)
        e.set_footer(text=f"⭐ = what {self.app} would pick by itself. "
                          + ("Other seasons: Sonarr picks those." if self.target.seasons else ""))
        return e

    async def load(self, interaction: discord.Interaction, season: int | None) -> None:
        """Ask Radarr/Sonarr for every version. Its indexer search can take up to a minute."""
        self.season, self.chosen, self.releases = season, None, []
        what = f"season {season} of " if season is not None else ""
        await interaction.edit_original_response(
            content=f"Asking your indexers for every version of {what}**{self.result.display}**… "
                    f"this can take up to a minute.", embed=None, view=None)
        try:
            self.releases = await self.bot.sherpa.versions(self.target, season)
        except RequestError as e:
            await interaction.edit_original_response(content=str(e), embed=None, view=None)
            return
        best = next((r for r in self.releases if r.best), None)
        self.chosen = best
        self._rebuild()
        await interaction.edit_original_response(content=None, embed=self.embed(), view=self)

    async def on_season(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await self.load(interaction, int(self.season_select.values[0]))

    async def on_version(self, interaction: discord.Interaction) -> None:
        if self.version_select.values[0] == "-":
            await interaction.response.defer()
            return
        self.chosen = self._shown[int(self.version_select.values[0])]
        self._rebuild()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    async def on_download(self, interaction: discord.Interaction) -> None:
        if self.chosen:
            await self._finish(interaction, self.chosen)

    async def on_best(self, interaction: discord.Interaction) -> None:
        await self._finish(interaction, None)

    async def _finish(self, interaction: discord.Interaction, release: Release | None) -> None:
        await interaction.response.defer()
        who = Requester(discord_id=interaction.user.id, name=interaction.user.display_name)
        try:
            row = await self.bot.sherpa.request_version(self.kind, self.result, who, self.target, release,
                                                        self.season)
        except RequestError as e:
            await interaction.followup.send(str(e), ephemeral=True)
            return
        self.stop()
        for item in self.children:
            item.disabled = True
        await interaction.edit_original_response(view=self)
        if release:
            how = f"the {human_size(release.size)} {release.quality}" + (f" {release.codec}" if release.codec else "") \
                  + " version" + (f" of season {self.season} (Sonarr picks the other seasons)"
                                  if self.season is not None else "")
        else:
            how = f"whichever version {self.app} picks"
        note = " It was already on the list." if row.get("already_tracked") else ""
        await interaction.followup.send(
            f"**{interaction.user.display_name}** requested **{self.result.display}** "
            f"({self.kind.label.lower()}), {how}. I'll post in the ready channel when it's there.{note}",
            ephemeral=False, allowed_mentions=discord.AllowedMentions.none())


def register_commands(bot: SherpaBot) -> None:
    tree = bot.tree

    def household():
        return app_commands.check(lambda i: bot.is_household(i.user))

    def admin():
        return app_commands.check(lambda i: bot.is_admin(i.user))

    async def search_and_show(interaction: discord.Interaction, kind: Kind, query: str, fmt: str = "ebook"):
        await interaction.response.defer(ephemeral=True, thinking=True)
        results = await bot.sherpa.search(kind, query)
        if not results:
            await reply(interaction, f"Nothing found for “{clip(query, 80)}”. Try a different spelling?")
            return
        view = ResultsView(bot, kind, results, interaction.user.id, fmt)
        view.choose(0)
        how = ("press **Request** to get the best version, or **Choose size…** to pick the file yourself"
               if kind in CHOOSABLE else "then press Request")
        await reply(interaction, f"{len(results)} result(s). The first is selected; pick another from the menu if it isn't the one, {how}.",
                    embed=result_embed(results[0], fmt if kind is Kind.BOOK else None), view=view)

    def media_command(kind: Kind, name: str, description: str):
        @tree.command(name=name, description=description)
        @app_commands.describe(query="What to search for")
        @household()
        async def _cmd(interaction: discord.Interaction, query: str):
            await search_and_show(interaction, kind, query)
        return _cmd

    media_command(Kind.MOVIE, "movie", "Search for a film and request it")
    media_command(Kind.SERIES, "series", "Search for a TV series and request it")
    media_command(Kind.ANIME, "anime", "Search for an anime series or film and request it")
    media_command(Kind.MUSIC, "music", "Search for an album or single and request it")
    media_command(Kind.COMIC, "comic", "Search for a comic series and request it")
    media_command(Kind.MANGA, "manga", "Search for a manga and request it")

    @tree.command(name="book", description="Search for a book and request it")
    @app_commands.describe(query="Title or author", format="Ebook or audiobook")
    @app_commands.choices(format=[app_commands.Choice(name="Ebook", value="ebook"),
                                  app_commands.Choice(name="Audiobook", value="audiobook")])
    @household()
    async def book(interaction: discord.Interaction, query: str, format: app_commands.Choice[str] | None = None):
        await search_and_show(interaction, Kind.BOOK, query, format.value if format else "ebook")

    @tree.command(name="youtube", description="Download a song, album or playlist from YouTube or YouTube Music")
    @app_commands.describe(link="A YouTube or YouTube Music link. Playlists stay synced: songs added later come too.")
    @household()
    async def youtube(interaction: discord.Interaction, link: str):
        await interaction.response.defer(ephemeral=True, thinking=True)
        who = Requester(discord_id=interaction.user.id, name=interaction.user.display_name)
        try:
            row = await bot.sherpa.youtube(link, who)
        except RequestError as e:
            await reply(interaction, str(e))
            return
        synced = (row.get("details") or {}).get("synced")
        what = f"the playlist **{row['title']}**" if synced else "a YouTube download"
        later = (" It's synced: songs added to the playlist later are downloaded too." if synced else "")
        await reply(interaction, "Started.", ephemeral=True)
        await interaction.followup.send(
            f"**{interaction.user.display_name}** requested {what} from YouTube Music. "
            f"I'll post in the ready channel when it's there.{later}",
            ephemeral=False, allowed_mentions=discord.AllowedMentions.none())

    @tree.command(name="downloads", description="What's downloading right now")
    @household()
    async def downloads(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        items = await bot.sherpa.downloads()
        if not items:
            await reply(interaction, "Nothing downloading right now.")
            return
        lines = [f"`{q['progress']:>3}%` **{clip(q['title'], 70)}** · {q['app']}"
                 + (f" · {q['eta']} left" if q.get("eta") else "") for q in items[:20]]
        more = f"\n…and {len(items) - 20} more" if len(items) > 20 else ""
        await reply(interaction, "\n".join(lines) + more)

    @tree.command(name="mine", description="What you've requested")
    @household()
    async def mine(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        rows = await bot.sherpa.mine(interaction.user.id)
        if not rows:
            await reply(interaction, "You haven't requested anything yet.")
            return
        lines = [f"{STATUS_ICON.get(r['status'], '•')} **{clip(r['title'], 60)}** · {kind_label(r)}"
                 + (f" · {human_size(r['size_bytes'])}" if r["size_bytes"] else "") for r in rows]
        total = sum(r["size_bytes"] for r in rows)
        await reply(interaction, "\n".join(lines) + f"\n\nTotal on disk: **{human_size(total)}**")

    @tree.command(name="space", description="Disk space, who's using it, and what could go first")
    @admin()
    async def space(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        sp = await bot.sherpa.space()
        pct = round(100 * sp.used / sp.total) if sp.total else 0
        e = discord.Embed(title="Media disk", colour=0xEF4444 if pct >= 90 else 0x22C55E,
                          description=f"**{human_size(sp.free)}** free of {human_size(sp.total)} ({pct}% used)")
        people = "\n".join(f"**{p['requested_by_name']}**: {human_size(p['bytes'])} in {p['items']} item(s)"
                           for p in sp.people[:10]) or "Nothing tracked yet."
        e.add_field(name="By person", value=clip(people, 1024), inline=False)
        cands = "\n".join(f"{human_size(c['size_bytes'])} · **{clip(c['title'], 50)}** "
                          f"({Kind(c['kind']).label}, {c['requested_by_name']}"
                          f"{', yours' if c['is_owner'] else ''})" for c in sp.candidates[:12]) or "None."
        e.add_field(name="Delete first (other people's, oldest first)", value=clip(cands, 1024), inline=False)
        e.set_footer(text="Sherpa never deletes anything. Remove items in Radarr, Sonarr, Lidarr, Chaptarr, "
                          "Mylar3 or Suwayomi and Sherpa will notice on its next check.")
        await reply(interaction, embed=e)

    async def seerr_user_autocomplete(interaction: discord.Interaction, current: str):
        try:
            users = await bot.sherpa.seerr.users()
        except RequestError:
            return []
        out = []
        for u in users:
            name = u.get("displayName") or u.get("username") or u.get("email") or str(u["id"])
            if current.lower() in name.lower():
                out.append(app_commands.Choice(name=clip(f"{name} (#{u['id']})", 100), value=int(u["id"])))
        return out[:25]

    @tree.command(name="link", description="Tie a Discord member to their Seerr account (admin)")
    @app_commands.describe(member="The Discord member", seerr_user="Their Seerr account")
    @app_commands.autocomplete(seerr_user=seerr_user_autocomplete)
    @admin()
    async def link(interaction: discord.Interaction, member: discord.Member, seerr_user: int):
        await bot.sherpa.db.link_seerr(member.id, member.display_name, seerr_user)
        await reply(interaction, f"Linked **{member.display_name}** to Seerr user #{seerr_user}. Their film and "
                                 f"series requests will show under their own name in Seerr too.")
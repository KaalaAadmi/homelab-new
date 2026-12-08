from types import SimpleNamespace

import discord

from sherpa.bot import SherpaBot, ready_embed, verb
from sherpa.config import Settings


def test_commands_and_roles():
    s = Settings(owner_discord_id=1, admin_role_id=10, household_role_id=20)
    bot = SherpaBot(s, sherpa=None)
    names = {c.name for c in bot.tree.get_commands()}
    assert names == {"movie", "series", "anime", "music", "book", "comic", "manga", "downloads", "mine", "space",
                     "link", "youtube"}
    assert not bot.intents.message_content      # Sherpa doesn't read messages

    class FakeMember(discord.Member):
        def __init__(self, uid, *roles):
            self._uid, self._roles_ = uid, [SimpleNamespace(id=r) for r in roles]
        id = property(lambda self: self._uid)
        roles = property(lambda self: self._roles_)

    assert bot.is_admin(FakeMember(5, 10)) and bot.is_household(FakeMember(5, 10))
    assert not bot.is_admin(FakeMember(6, 20)) and bot.is_household(FakeMember(6, 20))
    assert not bot.is_household(FakeMember(7, 99))
    owner = SimpleNamespace(id=1, roles=[])
    assert bot.is_admin(owner) and bot.is_household(owner)


def test_ready_embed_and_verbs():
    e = ready_embed({"kind": "book", "title": "Dune", "year": 1965, "requested_by_name": "Sam", "size_bytes": 2048,
                     "details": {"format": "audiobook"}})
    assert "listen to" in e.description and "Sam" in e.description and e.footer.text == "Book · 2 KB"
    assert verb("anime") == "watch" and verb("manga") == "read" and verb("music") == "listen to"
    e = ready_embed({"kind": "music", "title": "Gym", "year": None, "requested_by_name": "Sam", "size_bytes": 0,
                     "details": {"label": "YouTube playlist"}})
    assert e.footer.text == "YouTube playlist" and "listen to" in e.description


def test_pick_versions_keeps_best_and_spreads_sizes():
    from sherpa.bot import pick_versions, version_description, version_label
    from sherpa.models import Release
    rels = [Release(guid=str(i), indexer_id=1, title=f"r{i}", size=(i + 1) * 100_000_000, quality="Bluray-1080p")
            for i in range(60)]
    rels[37].best = True
    shown = pick_versions(rels)
    assert len(shown) == 25 and rels[37] in shown
    assert shown[0] is rels[0] and shown[-1] is rels[-1]            # smallest and largest both offered
    assert [r.size for r in shown] == sorted(r.size for r in shown)
    r = Release(guid="g", indexer_id=1, title="Film.1080p.x265", size=2 * 1024**3, quality="WEBDL-1080p",
                indexer="YTS", seeders=50, best=True)
    assert version_label(r) == "2.0 GB · WEBDL-1080p · x265"
    assert version_description(r, "Radarr") == "YTS · 50 seeders · Radarr's pick"


async def test_choose_size_button_only_for_films_and_series():
    from sherpa.bot import ResultsView
    from sherpa.models import Kind, Result
    s = Settings(owner_discord_id=1)
    bot = SherpaBot(s, sherpa=None)
    film = ResultsView(bot, Kind.MOVIE, [Result(kind=Kind.MOVIE, ref="movie:1", title="A")], 1)
    album = ResultsView(bot, Kind.MUSIC, [Result(kind=Kind.MUSIC, ref="x", title="B")], 1)
    film.choose(0)
    assert film.versions_button is not None and not film.versions_button.disabled
    assert album.versions_button is None


class FakeResponse:
    def __init__(self, log):
        self.log, self._done = log, False

    def is_done(self):
        return self._done

    async def defer(self, **kw):
        self._done = True
        self.log.append(("defer", kw))

    async def edit_message(self, **kw):
        self._done = True
        self.log.append(("edit_message", kw))

    async def send_message(self, *a, **kw):
        self._done = True
        self.log.append(("send", a, kw))


class FakeInteraction:
    def __init__(self, log, user_id=1):
        from types import SimpleNamespace
        self.log = log
        self.user = SimpleNamespace(id=user_id, display_name="Sam")
        self.response = FakeResponse(log)
        self.followup = SimpleNamespace(send=self._followup)

    async def _followup(self, *a, **kw):
        self.log.append(("followup", a, kw))

    async def edit_original_response(self, **kw):
        self.log.append(("edit", kw))


async def test_version_view_end_to_end():
    from types import SimpleNamespace
    from sherpa.bot import VersionView
    from sherpa.models import Kind, Release, Result
    from sherpa.service import Target

    calls = []
    rels = {1: [Release(guid="a", indexer_id=1, title="S01.1080p.x265", size=3 * 1024**3, quality="WEBDL-1080p",
                        seeders=10, best=True),
                Release(guid="b", indexer_id=1, title="S01.720p", size=1 * 1024**3, quality="WEBDL-720p")],
            2: []}

    class FakeSherpa:
        async def versions(self, target, season=None):
            calls.append(("versions", season))
            return rels[season]

        async def request_version(self, kind, result, who, target, release, season=None):
            calls.append(("request", release.guid if release else None, season, who.name))
            return {"already_tracked": False}

    bot = SimpleNamespace(sherpa=FakeSherpa())
    result = Result(kind=Kind.SERIES, ref="tv:1", title="Show", year=2020, image="https://img/p.jpg")
    target = Target(Kind.SERIES, "sonarr", 5, "Show", "WEB-1080p", [1, 2], 99)
    log = []
    view = VersionView(bot, Kind.SERIES, result, target, owner_id=1)

    await view.load(FakeInteraction(log), 1)
    final = log[-1][1]
    assert final["view"] is view and "2 version(s)" in final["embed"].description
    assert view.chosen.guid == "a"                                   # Sonarr's pick preselected
    labels = [o.label for o in view.version_select.options]
    assert labels == ["1.0 GB · WEBDL-720p", "3.0 GB · WEBDL-1080p · x265"]   # smallest first
    assert view.season_select.options[0].default

    # pick the small one, then download it
    view.version_select._values = ["0"]
    await view.on_version(FakeInteraction(log))
    assert view.chosen.guid == "b" and "720p" in log[-1][1]["embed"].fields[0].value
    await view.on_download(FakeInteraction(log))
    assert calls[-1] == ("request", "b", 1, "Sam")
    assert all(item.disabled for item in view.children)
    assert "1.0 GB WEBDL-720p version of season 1" in log[-1][1][0]

    # a season with nothing acceptable: only Best match is offered
    view2 = VersionView(bot, Kind.SERIES, result, target, owner_id=1)
    await view2.load(FakeInteraction(log), 2)
    assert "No version of season 2" in log[-1][1]["embed"].description
    assert view2.version_select not in view2.children and view2.best_button in view2.children
    await view2.on_best(FakeInteraction(log))
    assert calls[-1] == ("request", None, 2, "Sam")

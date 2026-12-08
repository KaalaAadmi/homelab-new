import httpx
import pytest
import respx

from conftest import OWNER
from sherpa.models import Kind, RequestError, Requester, Result


def movie(ref="movie:603", title="The Matrix"):
    return Result(kind=Kind.MOVIE, ref=ref, title=title, year=1999)


@respx.mock
async def test_first_requester_owns_item_and_second_is_told(sherpa):
    respx.post("http://seerr/api/v1/request").respond(201, json={"id": 1, "status": 2})
    row = await sherpa.request(Kind.MOVIE, movie(), Requester(222, "Sam"))
    assert (row["requested_by"], row["requested_by_name"], row["app"], row["status"]) == (222, "Sam", "seerr",
                                                                                         "requested")
    with pytest.raises(RequestError, match="already requested by Sam"):
        await sherpa.request(Kind.MOVIE, movie(), Requester(OWNER, "Arnav"))


@respx.mock
async def test_sync_tracks_size_available_then_deleted(sherpa, settings):
    respx.post("http://seerr/api/v1/request").respond(201, json={"id": 1, "status": 2})
    respx.get("http://seerr/api/v1/request").respond(json={"results": []})
    await sherpa.request(Kind.MOVIE, movie(), Requester(222, "Sam"))

    media = respx.get("http://seerr/api/v1/movie/603")
    radarr = respx.get("http://radarr/api/v3/movie")
    media.respond(json={"mediaInfo": {"status": 3}})
    radarr.respond(json=[{"sizeOnDisk": 0}])
    assert await sherpa.sync() == []

    media.respond(json={"mediaInfo": {"status": 5}})
    radarr.respond(json=[{"sizeOnDisk": 8_000_000_000}])
    [ready] = await sherpa.sync()
    assert ready["status"] == "available" and ready["size_bytes"] == 8_000_000_000
    await sherpa.mark_announced(ready["id"])
    assert await sherpa.sync() == []          # announced once only

    radarr.respond(json=[])                   # removed from Radarr
    await sherpa.sync()
    row = await sherpa.db.get("seerr", "movie:603")
    assert row["status"] == "deleted" and row["deleted_at"] is not None

    # once deleted, someone else can ask for it again and they own the new copy
    row = await sherpa.request(Kind.MOVIE, movie(), Requester(OWNER, "Arnav"))
    assert row["requested_by"] == OWNER and row["status"] == "requested" and row["size_bytes"] == 0


@respx.mock
async def test_space_lists_other_peoples_items_first(sherpa):
    respx.post("http://seerr/api/v1/request").respond(201, json={"id": 1, "status": 2})
    for ref, who in (("movie:1", Requester(OWNER, "Arnav")), ("movie:2", Requester(222, "Sam")),
                     ("movie:3", Requester(333, "Priya"))):
        row = await sherpa.request(Kind.MOVIE, movie(ref, ref), who)
        await sherpa.db.update(row["id"], status="available", size_bytes={"movie:1": 50, "movie:2": 10,
                                                                          "movie:3": 20}[ref])
    sp = await sherpa.space()
    assert [c["app_ref"] for c in sp.candidates] == ["movie:2", "movie:3", "movie:1"]
    assert [c["is_owner"] for c in sp.candidates] == [False, False, True]
    assert {p["requested_by_name"]: p["bytes"] for p in sp.people} == {"Arnav": 50, "Sam": 10, "Priya": 20}


@respx.mock
async def test_seerr_web_requests_are_imported_with_linked_member(sherpa):
    await sherpa.db.link_seerr(333, "Priya", 9)
    respx.get("http://seerr/api/v1/request").respond(json={"results": [
        {"id": 5, "type": "tv", "createdAt": "2026-11-01T10:00:00.000Z",
         "media": {"mediaType": "tv", "tmdbId": 1429, "tvdbId": 267440}, "requestedBy": {"id": 9}},
        {"id": 6, "type": "movie", "media": {"mediaType": "movie", "tmdbId": 10}, "requestedBy": {"id": 2,
                                                                                               "displayName": "Guest"}},
    ]})
    respx.get("http://seerr/api/v1/tv/1429").respond(json={"name": "Attack on Titan", "firstAirDate": "2013-04-07",
                                                           "genres": [{"id": 16}], "originalLanguage": "ja"})
    respx.get("http://seerr/api/v1/movie/10").respond(json={"title": "Some Film", "releaseDate": "2020-01-01"})
    respx.get("http://sonarr/api/v3/series").respond(json=[])
    respx.get("http://radarr/api/v3/movie").respond(json=[])
    await sherpa.sync()
    aot = await sherpa.db.get("seerr", "tv:1429")
    assert (aot["kind"], aot["requested_by"], aot["requested_by_name"], aot["source"]) == ("anime", 333, "Priya",
                                                                                           "seerr")
    assert aot["requested_at"].year == 2026 and aot["details"]["tvdbId"] == 267440
    film = await sherpa.db.get("seerr", "movie:10")
    assert (film["kind"], film["requested_by"], film["requested_by_name"]) == ("movie", None, "Guest")


@respx.mock
async def test_manga_size_from_folder_and_deleted_when_removed(sherpa, settings, tmp_path):
    folder = tmp_path / "manga" / "mangas" / "MangaDex (EN)" / "Berserk" / "Chapter 1"
    folder.mkdir(parents=True)
    (folder / "001.jpg").write_bytes(b"x" * 1000)
    r = Result(kind=Kind.MANGA, ref="9", title="Berserk")
    sherpa.suwayomi._token = "T"
    gql = respx.post("http://suwayomi/api/graphql")
    gql.side_effect = [
        httpx.Response(200, json={"data": {"updateManga": {}}}),
        httpx.Response(200, json={"data": {"fetchChapters": {"chapters": []}}}),
        httpx.Response(200, json={"data": {"manga": {"id": 9, "title": "Berserk", "inLibrary": True}}}),
        httpx.Response(200, json={"data": {"manga": {"id": 9, "title": "Berserk", "inLibrary": False}}}),
    ]
    respx.get("http://seerr/api/v1/request").respond(json={"results": []})
    await sherpa.request(Kind.MANGA, r, Requester(222, "Sam"))
    [ready] = await sherpa.sync()
    assert ready["size_bytes"] == 1000
    await sherpa.sync()
    assert (await sherpa.db.get("suwayomi", "suwayomi:9"))["status"] == "deleted"


@respx.mock
async def test_search_marks_tracked_items(sherpa):
    respx.post("http://seerr/api/v1/request").respond(201, json={"id": 1, "status": 2})
    await sherpa.request(Kind.MOVIE, movie(), Requester(222, "Sam"))
    respx.get("http://seerr/api/v1/search").respond(json={"results": [
        {"mediaType": "movie", "id": 603, "title": "The Matrix"}, {"mediaType": "movie", "id": 604, "title": "Reloaded"}]})
    rs = await sherpa.search(Kind.MOVIE, "matrix")
    assert [r.in_library for r in rs] == [True, False]
    with pytest.raises(RequestError):
        await sherpa.search(Kind.MOVIE, " a ")


@respx.mock
async def test_choose_version_for_a_film(sherpa):
    import json as _json
    respx.get("http://seerr/api/v1/settings/radarr").respond(json=[
        {"is4k": False, "isDefault": True, "activeProfileId": 4, "activeDirectory": "/data/media/movies",
         "minimumAvailability": "released"}])
    respx.get("http://radarr/api/v3/movie").respond(json=[])
    respx.get("http://radarr/api/v3/movie/lookup/tmdb").respond(json={"title": "The Matrix", "tmdbId": 603})
    respx.post("http://radarr/api/v3/movie").respond(201, json={"id": 7, "title": "The Matrix", "qualityProfileId": 4})
    respx.get("http://radarr/api/v3/qualityprofile/4").respond(json={"id": 4, "name": "HD Bluray + WEB"})
    respx.get("http://radarr/api/v3/release").respond(json=[
        {"guid": "a", "indexerId": 1, "title": "Matrix.1080p", "size": 5, "quality": {"quality": {"name": "Bluray-1080p"}}},
        {"guid": "b", "indexerId": 1, "title": "Matrix.720p", "size": 2, "quality": {"quality": {"name": "Bluray-720p"}}}])
    monitor = respx.put("http://radarr/api/v3/movie/editor").respond(202, json={})
    grab = respx.post("http://radarr/api/v3/release").respond(200, json={})

    target = await sherpa.prepare_versions(Kind.MOVIE, movie())
    assert (target.app, target.item_id, target.profile, target.seasons) == ("radarr", 7, "HD Bluray + WEB", [])
    rels = await sherpa.versions(target)
    row = await sherpa.request_version(Kind.MOVIE, movie(), Requester(222, "Sam"), target, rels[1])
    assert _json.loads(monitor.calls[0].request.content) == {"movieIds": [7], "monitored": True}
    assert _json.loads(grab.calls[0].request.content) == {"guid": "b", "indexerId": 1}
    # tracked exactly like a Seerr request, so sync and "it's ready" keep working
    assert (row["app"], row["app_ref"], row["requested_by_name"]) == ("seerr", "movie:603", "Sam")
    assert row["details"]["release"]["size"] == 2
    with pytest.raises(RequestError, match="already requested by Sam"):
        await sherpa.prepare_versions(Kind.MOVIE, movie())


@respx.mock
async def test_choose_version_for_an_anime_season(sherpa):
    import json as _json
    respx.get("http://seerr/api/v1/settings/sonarr").respond(json=[
        {"is4k": False, "isDefault": True, "activeProfileId": 6, "activeDirectory": "/data/media/tv",
         "activeAnimeProfileId": 8, "activeAnimeDirectory": "/data/media/anime", "enableSeasonFolders": True}])
    respx.get("http://seerr/api/v1/tv/1429").respond(json={"externalIds": {"tvdbId": 267440}})
    respx.get("http://sonarr/api/v3/series").respond(json=[])
    respx.get("http://sonarr/api/v3/series/lookup").respond(json=[{"title": "Attack on Titan", "tvdbId": 267440}])
    add = respx.post("http://sonarr/api/v3/series").respond(201, json={
        "id": 5, "title": "Attack on Titan", "qualityProfileId": 8,
        "seasons": [{"seasonNumber": 0}, {"seasonNumber": 1}, {"seasonNumber": 2}, {"seasonNumber": 3}]})
    respx.get("http://sonarr/api/v3/qualityprofile/8").respond(json={"id": 8, "name": "[Anime] Remux-1080p"})
    respx.get("http://sonarr/api/v3/release").respond(json=[
        {"guid": "p2", "indexerId": 1, "title": "AoT.S02.1080p", "size": 9, "fullSeason": True,
         "quality": {"quality": {"name": "Bluray-1080p"}}}])
    respx.post("http://sonarr/api/v3/seasonpass").respond(202, json={})
    respx.post("http://sonarr/api/v3/release").respond(200, json={})
    cmd = respx.post("http://sonarr/api/v3/command").respond(201, json={})

    aot = Result(kind=Kind.ANIME, ref="tv:1429", title="Attack on Titan", year=2013)
    target = await sherpa.prepare_versions(Kind.ANIME, aot)
    body = _json.loads(add.calls[0].request.content)
    assert (body["qualityProfileId"], body["rootFolderPath"], body["seriesType"], body["monitored"]) == (
        8, "/data/media/anime", "anime", False)
    assert target.seasons == [1, 2, 3] and target.profile == "[Anime] Remux-1080p"
    [pack] = await sherpa.versions(target, 2)
    row = await sherpa.request_version(Kind.ANIME, aot, Requester(222, "Sam"), target, pack, season=2)
    searched = [_json.loads(c.request.content)["seasonNumber"] for c in cmd.calls]
    assert searched == [1, 3]                                   # the picked season isn't searched again
    assert row["details"]["tvdbId"] == 267440 and row["kind"] == "anime"


@respx.mock
async def test_sync_monitors_and_searches_an_album_lidarr_left_unmonitored(sherpa):
    respx.get("http://seerr/api/v1/request").respond(json={"results": []})
    await sherpa.db.upsert_member(222, "Sam")
    await sherpa.db.add_request(kind="music", title="Midnights", year=2022, app="lidarr",
                                app_ref="lidarr:9", requested_by=222, requested_by_name="Sam",
                                source="discord", yeti_user_id=None, details={})
    album = respx.get("http://lidarr/api/v1/album/9").respond(
        json={"id": 9, "monitored": False, "statistics": {"sizeOnDisk": 0}})
    mon = respx.put("http://lidarr/api/v1/album/monitor").respond(202, json=[])
    cmd = respx.post("http://lidarr/api/v1/command").respond(201, json={"id": 1})
    assert await sherpa.sync() == []
    assert mon.call_count == 1 and cmd.call_count == 1

    album.respond(json={"id": 9, "monitored": True, "statistics": {"sizeOnDisk": 0}})
    await sherpa.sync()                       # already monitored: left alone
    assert mon.call_count == 1 and cmd.call_count == 1


# ---------------------------------------------------------------------------- YouTube (yubal)
SUB = "0b5c8a1e-3f2d-4c1b-9a7e-1234567890ab"
PLAYLIST = "https://music.youtube.com/playlist?list=PLabc123"


@respx.mock
async def test_youtube_playlist_is_subscribed_synced_and_tracked(sherpa):
    respx.get("http://seerr/api/v1/request").respond(json={"results": []})
    respx.post("http://yubal:8000/api/subscriptions").respond(
        201, json={"id": SUB, "name": "Gym", "thumbnail_url": "https://i/1.jpg", "last_synced_at": None})
    sync = respx.post(f"http://yubal:8000/api/subscriptions/{SUB}/sync").respond(json={"job_ids": ["j1"]})
    row = await sherpa.youtube(PLAYLIST, Requester(222, "Sam"))
    assert (row["app"], row["app_ref"], row["title"]) == ("yubal", f"yubal:sub:{SUB}", "Gym")
    assert row["details"]["synced"] is True and sync.called

    subs = respx.get("http://yubal:8000/api/subscriptions")
    subs.respond(json={"items": [{"id": SUB, "name": "Gym", "last_synced_at": None}]})
    assert await sherpa.sync() == []                      # not synced yet
    subs.respond(json={"items": [{"id": SUB, "name": "Gym Mix", "last_synced_at": "2026-12-08T10:00:00Z"}]})
    [ready] = await sherpa.sync()
    assert ready["status"] == "available" and ready["title"] == "Gym Mix"   # renamed like in yubal
    subs.respond(json={"items": []})                      # unsubscribed in yubal
    await sherpa.sync()
    assert (await sherpa.db.get("yubal", f"yubal:sub:{SUB}"))["status"] == "deleted"


@respx.mock
async def test_youtube_playlist_already_subscribed_is_resynced_not_duplicated(sherpa):
    respx.post("http://yubal:8000/api/subscriptions").mock(side_effect=[
        httpx.Response(201, json={"id": SUB, "name": "Gym"}),
        httpx.Response(409, json={"error": "conflict", "message": f"Subscription with URL already exists: {SUB}"})])
    respx.get("http://yubal:8000/api/subscriptions").respond(json={"items": [{"id": SUB, "name": "Gym"}]})
    sync = respx.post(f"http://yubal:8000/api/subscriptions/{SUB}/sync").respond(json={"job_ids": ["j"]})
    await sherpa.youtube(PLAYLIST, Requester(222, "Sam"))
    with pytest.raises(RequestError, match="already synced.*Sam"):
        await sherpa.youtube(PLAYLIST, Requester(OWNER, "Arnav"))
    assert sync.call_count == 2                           # asked to look for new songs anyway


@respx.mock
async def test_youtube_song_is_a_one_off_job_named_when_known(sherpa):
    respx.get("http://seerr/api/v1/request").respond(json={"results": []})
    respx.post("http://yubal:8000/api/jobs").respond(201, json={"id": "job-1", "message": "Job created"})
    row = await sherpa.youtube("https://www.youtube.com/watch?v=dQw4w9WgXcQ", Requester(222, "Sam"))
    assert row["app_ref"] == "yubal:job:job-1" and row["title"] == "YouTube download"

    job = respx.get("http://yubal:8000/api/jobs/job-1")
    job.respond(json={"id": "job-1", "status": "downloading", "content_info": {"title": "Never Gonna Give You Up",
                                                                               "artist": "Rick Astley"}})
    assert await sherpa.sync() == []
    job.respond(json={"id": "job-1", "status": "completed", "content_info": {"title": "Never Gonna Give You Up",
                                                                             "artist": "Rick Astley"}})
    [ready] = await sherpa.sync()
    assert ready["title"] == "Rick Astley – Never Gonna Give You Up"
    job.respond(404)                                      # yubal restarted: a finished download stays available
    await sherpa.sync()
    assert (await sherpa.db.get("yubal", "yubal:job:job-1"))["status"] == "available"


@respx.mock
async def test_youtube_mix_that_cant_be_subscribed_is_downloaded_once(sherpa):
    respx.post("http://yubal:8000/api/subscriptions").respond(
        400, json={"error": "unsupported", "message": "Unsupported playlist"})
    jobs = respx.post("http://yubal:8000/api/jobs").respond(201, json={"id": "job-2"})
    row = await sherpa.youtube("https://www.youtube.com/watch?v=x&list=RDx", Requester(222, "Sam"))
    assert row["app_ref"] == "yubal:job:job-2" and jobs.called


async def test_youtube_rejects_other_links(sherpa):
    with pytest.raises(RequestError, match="isn't a YouTube"):
        await sherpa.youtube("https://open.spotify.com/playlist/abc", Requester(222, "Sam"))

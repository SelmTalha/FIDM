"""HLS / DASH: parsing, quality choice, DRM and live refusal, and real
downloads of streams made with FFmpeg (skipped when FFmpeg is missing)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from core.downloader.download_manager import DownloadManager
from core.downloader.http_engine import HttpEngine
from core.models import DownloadStatus
from core.streaming import dash, hls, manifest, quality
from core.streaming.ffmpeg import find_ffmpeg
from core.streaming.models import AUDIO_ONLY, LiveStreamError, ProtectedStreamError, StreamError
from tests.http_test_server import LocalServer, Resource

S = DownloadStatus
BASE = "https://cdn.example.com/v/master.m3u8"

MASTER = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="English",LANGUAGE="en",DEFAULT=YES,URI="audio/en.m3u8"
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Türkçe",LANGUAGE="tr",URI="audio/tr.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,CODECS="avc1.4d401e,mp4a.40.2",AUDIO="aud"
360/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2400000,RESOLUTION=1456x816,CODECS="avc1.640028,mp4a.40.2",AUDIO="aud"
816/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,CODECS="avc1.640028,mp4a.40.2",AUDIO="aud"
1080/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=4000000,RESOLUTION=1920x1080,CODECS="vp09.00.40.08,mp4a.40.2",AUDIO="aud"
1080vp9/index.m3u8
"""


def test_master_playlist_offers_exactly_the_source_heights():
    info = hls.parse_master(MASTER, BASE)
    choices = quality.qualities(info)
    assert [q.label for q in choices] == ["1080p", "816p", "360p", "Audio only"]
    assert choices[0].id == "1080p" and choices[0].codecs.startswith("avc1")  # most playable codec wins
    video, audio = quality.select(info, "816p")
    assert video.height == 816 and video.playlist_url == "https://cdn.example.com/v/816/index.m3u8"
    assert audio.language == "en"  # the group's first (default) rendition
    # A height the source no longer has: the best one below it.
    assert quality.select(info, "900p")[0].height == 816
    assert quality.select(info, "240p")[0].height == 360
    assert quality.select(info, None)[0].height == 1080
    assert quality.select(info, AUDIO_ONLY) == (None, audio)


def test_4k_and_2k_labels():
    assert quality.height_label(2160) == "2160p (4K)"
    assert quality.height_label(1440) == "1440p (2K)"
    assert quality.height_label(816) == "816p"
    assert quality.height_label(None) == "Original"


def test_media_playlist_keys_ranges_and_maps():
    text = """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXT-X-MEDIA-SEQUENCE:7
#EXT-X-MAP:URI="init.mp4",BYTERANGE="700@0"
#EXT-X-KEY:METHOD=AES-128,URI="https://keys.example.com/k1"
#EXTINF:4.0,
#EXT-X-BYTERANGE:1000@700
media.mp4
#EXTINF:4.0,
#EXT-X-BYTERANGE:500
media.mp4
#EXT-X-DISCONTINUITY
#EXT-X-KEY:METHOD=NONE
#EXTINF:2.5,
next.mp4
#EXT-X-ENDLIST
"""
    segments, live = hls.parse_media(text, "https://cdn.example.com/a/index.m3u8")
    assert not live and len(segments) == 3
    first, second, third = segments
    assert first.init.url == "https://cdn.example.com/a/init.mp4" and first.init.byte_range.length == 700
    assert (first.resource.byte_range.start, first.resource.byte_range.length) == (700, 1000)
    assert (second.resource.byte_range.start, second.resource.byte_range.length) == (1700, 500)
    assert first.key.uri == "https://keys.example.com/k1" and first.sequence == 7 and second.sequence == 8
    assert third.key is None and third.discontinuity


@pytest.mark.parametrize("key", [
    '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://abc",KEYFORMAT="com.apple.streamingkeydelivery"',
    '#EXT-X-KEY:METHOD=SAMPLE-AES-CTR,URI="data:x",KEYFORMAT="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"',
    '#EXT-X-KEY:METHOD=AES-128,URI="https://k/1",KEYFORMAT="com.microsoft.playready"',
])
def test_drm_is_refused(key):
    text = f"#EXTM3U\n#EXT-X-TARGETDURATION:4\n{key}\n#EXTINF:4,\na.ts\n#EXT-X-ENDLIST\n"
    with pytest.raises(ProtectedStreamError):
        hls.parse_media(text, BASE)
    with pytest.raises(ProtectedStreamError):
        hls.parse_master(f"#EXTM3U\n{key.replace('EXT-X-KEY', 'EXT-X-SESSION-KEY')}\n"
                         "#EXT-X-STREAM-INF:BANDWIDTH=1\nv.m3u8\n", BASE)


def test_live_playlists_are_refused():
    live = "#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXTINF:4,\na.ts\n"
    with pytest.raises(LiveStreamError):
        hls.parse_media(live, BASE)
    with pytest.raises(LiveStreamError):
        manifest.parse(live, BASE)
    with pytest.raises(LiveStreamError):
        dash.parse_mpd('<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="dynamic"><Period/></MPD>', BASE)


MPD = """<?xml version="1.0"?>
<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" mediaPresentationDuration="PT0H0M10.0S">
  <BaseURL>https://media.example.com/show/</BaseURL>
  <Period>
    <AdaptationSet mimeType="video/mp4" segmentAlignment="true">
      <SegmentTemplate timescale="1000" initialization="$RepresentationID$/init.mp4"
                       media="$RepresentationID$/seg-$Number%05d$.m4s" startNumber="1" duration="4000"/>
      <Representation id="v1080" bandwidth="4000000" width="1920" height="1080" codecs="avc1.640028"/>
      <Representation id="v2160" bandwidth="15000000" width="3840" height="2160" codecs="avc1.640033"/>
    </AdaptationSet>
    <AdaptationSet mimeType="video/mp4">
      <ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>
      <Representation id="drm" bandwidth="9000000" width="2560" height="1440"/>
    </AdaptationSet>
    <AdaptationSet mimeType="audio/mp4" lang="en">
      <SegmentTemplate timescale="48000" initialization="a/init.mp4" media="a/$Time$.m4s">
        <SegmentTimeline><S t="0" d="96000" r="4"/></SegmentTimeline>
      </SegmentTemplate>
      <Representation id="a128" bandwidth="128000" codecs="mp4a.40.2"/>
    </AdaptationSet>
  </Period>
</MPD>"""


def test_dash_templates_timeline_and_drm():
    info = manifest.parse(MPD, "https://media.example.com/show/manifest.mpd")
    assert info.kind == "dash" and info.duration == 10.0
    labels = [q.label for q in quality.qualities(info)]
    assert labels == ["2160p (4K)", "1080p", "Audio only"]  # the protected 1440p set is not offered
    video, audio = quality.select(info, "2160p")
    assert video.init.url == "https://media.example.com/show/v2160/init.mp4"
    assert [s.resource.url.rsplit("/", 1)[1] for s in video.segments] == [
        "seg-00001.m4s", "seg-00002.m4s", "seg-00003.m4s"]
    assert [s.resource.url.rsplit("/", 1)[1] for s in audio.segments] == [
        "0.m4s", "96000.m4s", "192000.m4s", "288000.m4s", "384000.m4s"]
    size = quality.qualities(info)[0].estimated_size
    assert size == int((15000000 + 128000) * 10 / 8)


def test_dash_only_protected_is_refused():
    text = MPD.replace('<AdaptationSet mimeType="video/mp4" segmentAlignment="true">',
                       '<AdaptationSet mimeType="video/mp4"><ContentProtection schemeIdUri="x"/>')
    with pytest.raises(ProtectedStreamError):
        dash.parse_mpd(text, BASE)


def test_not_a_stream():
    with pytest.raises(StreamError):
        manifest.parse("<html>hello</html>", BASE)
    assert manifest.looks_like_manifest("https://x/a/master.m3u8?token=1")
    assert manifest.looks_like_manifest("https://x/a/stream", "application/dash+xml")
    assert not manifest.looks_like_manifest("https://x/a/video.mp4", "video/mp4")


# -- real streams made with FFmpeg ---------------------------------------------

FFMPEG = find_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")


def _ffmpeg(*args: str, cwd: Path) -> None:
    subprocess.run([str(FFMPEG), "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, check=True)


def _probe(path: Path) -> dict:
    ffprobe = FFMPEG.with_name(FFMPEG.name.replace("ffmpeg", "ffprobe"))
    out = subprocess.run([str(ffprobe), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, check=True, text=True).stdout
    return json.loads(out)


SOURCE = ["-f", "lavfi", "-i", "testsrc=size={size}:rate=25", "-f", "lavfi", "-i", "sine=frequency=440",
          "-t", "4", "-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-c:a", "aac", "-b:a", "64k"]


def _source(size: str) -> list[str]:
    return [a.replace("{size}", size) for a in SOURCE]


def _serve_folder(server: LocalServer, folder: Path, prefix: str, delay: float = 0.0) -> None:
    for path in folder.rglob("*"):
        if path.is_file():
            rel = path.relative_to(folder).as_posix()
            server.add(f"{prefix}/{rel}", Resource(path.read_bytes(), delay=delay))


def wait_for(condition, timeout=60.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.05)
    raise AssertionError("timed out")


@pytest.fixture
def server():
    s = LocalServer()
    yield s
    s.close()


@pytest.fixture
def live(db, config):
    config.update(connections_per_download=4)
    engine = HttpEngine(config, retry_base_delay=0.05, progress_interval=0.05)
    manager = DownloadManager(db, config, engine)
    yield manager
    engine.close()


def _make_hls(folder: Path, server: LocalServer, encrypt: bool) -> str:
    folder.mkdir()
    variants = []
    for size, height in (("640x360", 360), ("426x240", 240)):
        out = folder / str(height)
        out.mkdir()
        extra = []
        if encrypt:
            (out / "k.key").write_bytes(bytes(range(16)))
            (out / "k.info").write_text(f"{server.url(f'/hls/{height}/k.key')}\n{out / 'k.key'}\n")
            extra = ["-hls_key_info_file", str(out / "k.info")]
        _ffmpeg(*_source(size), "-f", "hls", "-hls_time", "1", "-hls_playlist_type", "vod", *extra,
                str(out / "index.m3u8"), cwd=out)
        (out / "k.info").unlink(missing_ok=True)
        variants.append(f'#EXT-X-STREAM-INF:BANDWIDTH={height * 1000},RESOLUTION={size},'
                        f'CODECS="avc1.42c01e,mp4a.40.2"\n{height}/index.m3u8')
    (folder / "master.m3u8").write_text("#EXTM3U\n" + "\n".join(variants) + "\n")
    _serve_folder(server, folder, "/hls", delay=0.002)
    return server.url("/hls/master.m3u8")


@needs_ffmpeg
@pytest.mark.parametrize("encrypt", [False, True], ids=["plain", "aes128"])
def test_hls_download_end_to_end(live, server, tmp_path, encrypt):
    url = _make_hls(tmp_path / "src", server, encrypt)
    info = manifest.analyze(url)
    assert [q.label for q in quality.qualities(info)] == ["360p", "240p"]
    item = live.add_download(url, suggested_name="My video.m3u8", stream_kind="hls", stream_quality="360p")
    assert item.file_name == "My video.mp4"
    wait_for(lambda: live.get(item.id).status in (S.COMPLETED, S.FAILED))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.resolution == "360p" and item.media_format == "HLS"
    probe = _probe(item.target_path)
    kinds = {s["codec_type"]: s for s in probe["streams"]}
    assert kinds["video"]["height"] == 360 and "audio" in kinds
    assert 3.5 < float(probe["format"]["duration"]) < 4.6
    assert not (item.target_path.parent / "My video.mp4.fidm-stream").exists()
    assert item.downloaded == item.total_size == item.target_path.stat().st_size


@needs_ffmpeg
def test_dash_download_end_to_end(live, server, tmp_path):
    folder = tmp_path / "dash"
    folder.mkdir()
    _ffmpeg(*_source("640x360"), "-map", "0", "-map", "1", "-f", "dash", "-seg_duration", "1",
            "-use_template", "1", "-use_timeline", "1", "manifest.mpd", cwd=folder)
    _serve_folder(server, folder, "/dash")
    url = server.url("/dash/manifest.mpd")
    labels = [q.label for q in quality.qualities(manifest.analyze(url))]
    assert labels == ["360p", "Audio only"]
    item = live.add_download(url, suggested_name="Show", stream_kind="dash", stream_quality="360p")
    wait_for(lambda: live.get(item.id).status in (S.COMPLETED, S.FAILED))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    kinds = {s["codec_type"]: s for s in _probe(item.target_path)["streams"]}
    assert kinds["video"]["height"] == 360 and "audio" in kinds

    audio = live.add_download(url, suggested_name="Show", stream_kind="dash", stream_quality=AUDIO_ONLY)
    assert audio.file_name.endswith(".m4a")
    wait_for(lambda: live.get(audio.id).status in (S.COMPLETED, S.FAILED))
    audio = live.get(audio.id)
    assert audio.status is S.COMPLETED, audio.error
    assert [s["codec_type"] for s in _probe(audio.target_path)["streams"]] == ["audio"]


@needs_ffmpeg
def test_stream_pause_and_resume_fetches_each_segment_once(live, server, tmp_path):
    url = _make_hls(tmp_path / "src", server, encrypt=False)
    for res in server.resources.values():
        res.delay = 0.02
    item = live.add_download(url, stream_kind="hls", stream_quality="360p")
    folder = item.target_path.with_name(item.target_path.name + ".fidm-stream")
    wait_for(lambda: len(list(folder.glob("v-*.ts"))) >= 2)
    live.pause([item.id])
    wait_for(lambda: live.get(item.id).status is S.PAUSED)
    for res in server.resources.values():
        res.delay = 0.0
    live.resume([item.id])
    wait_for(lambda: live.get(item.id).status in (S.COMPLETED, S.FAILED))
    assert live.get(item.id).status is S.COMPLETED, live.get(item.id).error
    segment_requests = [p for p, _ in server.requests if p.startswith("/hls/360/") and p.endswith(".ts")]
    assert len(segment_requests) == len(set(segment_requests))  # each once (after the pause too)

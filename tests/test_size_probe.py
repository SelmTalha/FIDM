"""Quality sizes come from real segment sizes, not the manifest's claims."""

import httpx

from core.detection import stream_analyzer
from core.streaming import manifest, quality, size_probe

BASE = "https://cdn.example/"
SEGMENTS = 120  # 120 x 6 s = 12 minutes
SEG_BYTES = {"hi": 3_000_000, "lo": 750_000}  # real sizes: 4 Mbit/s and 1 Mbit/s

MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=500000000,RESOLUTION=2176x1632,CODECS="avc1.640028,mp4a.40.2"
hi.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=1500000,RESOLUTION=726x544,CODECS="avc1.4d401f,mp4a.40.2"
lo.m3u8
"""


def media(name: str) -> str:
    lines = ["#EXTM3U", "#EXT-X-TARGETDURATION:6", "#EXT-X-PLAYLIST-TYPE:VOD"]
    for i in range(SEGMENTS):
        lines += ["#EXTINF:6.0,", f"{name}/seg{i}.jpg"]  # some sites disguise segments
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path.lstrip("/")
    if path == "master.m3u8":
        return httpx.Response(200, text=MASTER)
    if path in ("hi.m3u8", "lo.m3u8"):
        return httpx.Response(200, text=media(path[:2]))
    name = path.split("/")[0]
    size = SEG_BYTES[name]
    if request.method == "HEAD" and name == "lo":
        return httpx.Response(200)  # no Content-Length: falls back to a range request
    if request.method == "HEAD":
        return httpx.Response(200, headers={"Content-Length": str(size)})
    if request.headers.get("Range") == "bytes=0-0":
        return httpx.Response(206, content=b"x", headers={"Content-Range": f"bytes 0-0/{size}"})
    return httpx.Response(200, content=b"x" * size)


def test_sizes_are_measured_not_taken_from_bandwidth(monkeypatch):
    real_client = httpx.Client

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
    reply = stream_analyzer.analyze_streams([BASE + "master.m3u8"], {})
    assert reply["ok"]
    sizes = {q["id"]: q["size"] for q in reply["qualities"]}
    assert sizes["1632p"] == 3_000_000 * SEGMENTS  # 360 MB, not the claimed ~45 GB
    assert sizes["544p"] == 750_000 * SEGMENTS


def test_implausible_bandwidth_shows_no_size_when_unmeasurable():
    info = manifest.parse(MASTER, BASE + "master.m3u8")
    info.duration = 7200
    sizes = {q.id: q.estimated_size for q in quality.qualities(info)}
    assert sizes["1632p"] is None  # 500 Mbit/s is not believable: no size rather than a wrong one
    assert sizes["544p"] == 1_500_000 * 7200 // 8


def test_plausible_bandwidth():
    assert size_probe.plausible_bandwidth(8_000_000, 1080)
    assert not size_probe.plausible_bandwidth(100_000_000, 816)
    assert size_probe.plausible_bandwidth(60_000_000, 2160)

"""MPEG-DASH manifest (MPD) parsing.

Supports static (on-demand) MPDs with SegmentTemplate (``$Number$`` or
``$Time$``, with or without SegmentTimeline), SegmentList and single-file
representations (BaseURL / SegmentBase). Representations with a
ContentProtection element are DRM-protected and never offered; dynamic
(live) MPDs are refused.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from core.streaming.models import (
    DASH,
    ByteRange,
    LiveStreamError,
    MediaSegment,
    ProtectedStreamError,
    Resource,
    StreamError,
    StreamInfo,
    Track,
)

PROTECTED = "This video is protected by DRM. FIDM does not download protected media."
MAX_SEGMENTS = 200_000
_DURATION = re.compile(
    r"P(?:(?P<d>\d+(?:\.\d+)?)D)?(?:T(?:(?P<h>\d+(?:\.\d+)?)H)?(?:(?P<m>\d+(?:\.\d+)?)M)?"
    r"(?:(?P<s>\d+(?:\.\d+)?)S)?)?$")
_TEMPLATE = re.compile(r"\$(RepresentationID|Number|Time|Bandwidth)(%0(\d+)d)?\$|\$\$")


def is_dash(text: str) -> bool:
    head = text.lstrip("﻿ \t\r\n")[:2000]
    return head.startswith("<") and "<MPD" in head


def parse_duration(value: str | None) -> float | None:
    if not value:
        return None
    match = _DURATION.match(value.strip())
    if not match:
        return None
    parts = {k: float(v) if v else 0.0 for k, v in match.groupdict().items()}
    return parts["d"] * 86400 + parts["h"] * 3600 + parts["m"] * 60 + parts["s"]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in element if _local(child.tag) == name]


def _child(element: ET.Element | None, name: str) -> ET.Element | None:
    if element is None:
        return None
    found = _children(element, name)
    return found[0] if found else None


def _base(element: ET.Element, base: str) -> str:
    node = _child(element, "BaseURL")
    return urljoin(base, node.text.strip()) if node is not None and node.text else base


def _range(value: str | None) -> ByteRange | None:
    if not value or "-" not in value:
        return None
    start, end = value.split("-", 1)
    return ByteRange(int(start), int(end) - int(start) + 1)


def fill_template(template: str, rep_id: str, number: int = 0, time: int = 0, bandwidth: int = 0) -> str:
    def replace(match: re.Match) -> str:
        if match.group(0) == "$$":
            return "$"
        name, width = match.group(1), match.group(3)
        value = {"RepresentationID": rep_id, "Number": number, "Time": time, "Bandwidth": bandwidth}[name]
        if width and name != "RepresentationID":
            return str(value).zfill(int(width))
        return str(value)
    return _TEMPLATE.sub(replace, template)


def _merged(nodes: list[ET.Element | None]) -> dict[str, str]:
    """Attributes of the same element at several levels; inner levels win."""
    attrs: dict[str, str] = {}
    for node in nodes:
        if node is not None:
            attrs.update(node.attrib)
    return attrs


def _timeline(nodes: list[ET.Element | None]) -> ET.Element | None:
    for node in reversed(nodes):
        timeline = _child(node, "SegmentTimeline")
        if timeline is not None:
            return timeline
    return None


def _template_segments(nodes, rep_id: str, bandwidth: int, base: str,
                       period_duration: float | None) -> tuple[Resource | None, list[MediaSegment]]:
    attrs = _merged(nodes)
    media = attrs.get("media")
    if not media:
        raise StreamError("A DASH representation has no segment address template.")
    timescale = int(attrs.get("timescale", 1)) or 1
    number = int(attrs.get("startNumber", 1))
    init = None
    if attrs.get("initialization"):
        init = Resource(urljoin(base, fill_template(attrs["initialization"], rep_id, bandwidth=bandwidth)))
    segments: list[MediaSegment] = []
    timeline = _timeline(nodes)
    if timeline is not None:
        time = 0
        for s in _children(timeline, "S"):
            if "t" in s.attrib:
                time = int(s.attrib["t"])
            length = int(s.attrib["d"])
            repeat = int(s.attrib.get("r", 0))
            if repeat < 0:  # repeat until the end of the period
                if not period_duration:
                    raise LiveStreamError("Live streams cannot be downloaded yet.")
                end = period_duration * timescale
                repeat = max(math.ceil((end - time) / length) - 1, 0)
            for _ in range(repeat + 1):
                url = urljoin(base, fill_template(media, rep_id, number, time, bandwidth))
                segments.append(MediaSegment(Resource(url), length / timescale, number))
                number += 1
                time += length
                if len(segments) > MAX_SEGMENTS:
                    raise StreamError("The stream has too many segments.")
    else:
        length = int(attrs.get("duration", 0))
        if not length:
            raise StreamError("A DASH representation has no segment duration.")
        if not period_duration:
            raise StreamError("The stream's length is not given, so its segments cannot be counted.")
        count = math.ceil(period_duration * timescale / length)
        if count > MAX_SEGMENTS:
            raise StreamError("The stream has too many segments.")
        for i in range(count):
            url = urljoin(base, fill_template(media, rep_id, number + i, (number + i - 1) * length, bandwidth))
            segments.append(MediaSegment(Resource(url), length / timescale, number + i))
    return init, segments


def _list_segments(node: ET.Element, base: str) -> tuple[Resource | None, list[MediaSegment]]:
    timescale = int(node.attrib.get("timescale", 1)) or 1
    length = int(node.attrib.get("duration", 0))
    init = None
    init_node = _child(node, "Initialization")
    if init_node is not None:
        init = Resource(urljoin(base, init_node.attrib.get("sourceURL", "")),
                        _range(init_node.attrib.get("range")))
    segments = []
    for number, seg in enumerate(_children(node, "SegmentURL"), start=1):
        url = urljoin(base, seg.attrib.get("media", ""))
        segments.append(MediaSegment(Resource(url, _range(seg.attrib.get("mediaRange"))),
                                     length / timescale if length else 0.0, number))
    return init, segments


def _protected(*nodes: ET.Element | None) -> bool:
    return any(node is not None and _children(node, "ContentProtection") for node in nodes)


def _kind(adaptation: ET.Element, rep: ET.Element) -> str | None:
    mime = rep.attrib.get("mimeType") or adaptation.attrib.get("mimeType", "")
    content = adaptation.attrib.get("contentType", "")
    if mime.startswith("video") or content == "video":
        return "video"
    if mime.startswith("audio") or content == "audio":
        return "audio"
    return None


def parse_mpd(text: str, base_url: str) -> StreamInfo:
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError as exc:
        raise StreamError(f"The DASH manifest could not be read: {exc}") from exc
    if _local(root.tag) != "MPD":
        raise StreamError("This is not a DASH manifest.")
    if root.attrib.get("type", "static") == "dynamic":
        raise LiveStreamError("Live streams cannot be downloaded yet.")
    total = parse_duration(root.attrib.get("mediaPresentationDuration"))
    base = _base(root, base_url)
    periods = _children(root, "Period")
    if not periods:
        raise StreamError("The DASH manifest has no content.")
    if len(periods) > 1:
        # Several periods (often adverts): FIDM takes the longest one.
        periods.sort(key=lambda p: parse_duration(p.attrib.get("duration")) or 0, reverse=True)
    period = periods[0]
    period_duration = parse_duration(period.attrib.get("duration")) or total
    period_base = _base(period, base)

    tracks: list[Track] = []
    any_protected = False
    for adaptation in _children(period, "AdaptationSet"):
        set_base = _base(adaptation, period_base)
        for rep in _children(adaptation, "Representation"):
            kind = _kind(adaptation, rep)
            if kind is None:
                continue  # subtitles, images, ...
            if _protected(adaptation, rep):
                any_protected = True
                continue
            rep_id = rep.attrib.get("id", "")
            bandwidth = int(rep.attrib.get("bandwidth", 0))
            rep_base = _base(rep, set_base)
            template_nodes = [_child(period, "SegmentTemplate"), _child(adaptation, "SegmentTemplate"),
                              _child(rep, "SegmentTemplate")]
            seg_list = _child(rep, "SegmentList")
            if seg_list is None:
                seg_list = _child(adaptation, "SegmentList")
            if any(n is not None for n in template_nodes):
                init, segments = _template_segments(template_nodes, rep_id, bandwidth, rep_base,
                                                    period_duration)
            elif seg_list is not None:
                init, segments = _list_segments(seg_list, rep_base)
            else:
                init, segments = None, [MediaSegment(Resource(rep_base), period_duration or 0.0, 1)]
            width = rep.attrib.get("width") or adaptation.attrib.get("width")
            height = rep.attrib.get("height") or adaptation.attrib.get("height")
            tracks.append(Track(
                kind=kind, bandwidth=bandwidth,
                width=int(width) if width else None, height=int(height) if height else None,
                codecs=rep.attrib.get("codecs") or adaptation.attrib.get("codecs", ""),
                language=adaptation.attrib.get("lang"), segments=segments, init=init,
                mime_type=rep.attrib.get("mimeType") or adaptation.attrib.get("mimeType", ""),
            ))
    if not any(t.kind == "video" for t in tracks):
        if any_protected:
            raise ProtectedStreamError(PROTECTED)
        if not tracks:
            raise StreamError("The DASH manifest lists no video or audio.")
    return StreamInfo(kind=DASH, manifest_url=base_url, tracks=tracks, duration=period_duration)

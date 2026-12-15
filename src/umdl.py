#!/usr/bin/env python3
"""UMDL helper.

Runs inside a-Shell on iOS/iPadOS. The UMDL shortcut hands it one base64
JSON payload; it downloads the media with yt-dlp or gallery-dl, makes the
result importable by Photos, and calls the shortcut back with the outcome.

Usage (the shortcut builds these commands, you never need to type them):
    python umdl.py run <payload>        download the link in the payload
    python umdl.py setup <payload>      install the download tools and report
    python umdl.py update <payload>     force-update the download tools
    python umdl.py status <payload>     report versions, sign-ins and storage
    python umdl.py signin <payload>     open a site's sign-in page and confirm the sign-in
    python umdl.py logout <payload>     sign out of every site
    python umdl.py reset <payload>      remove UMDL, the tools and the sign-ins from a-Shell

Project: https://github.com/TheKfcBandit/UMDL   Licence: MIT
"""

import base64
import copy
import hashlib
import html
import importlib
import importlib.util
import itertools
import json
import os
import re
import shlex
import shutil
import site
import struct
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse

HELPER_VERSION = "2.0.0"
# Bumped only when the payload/callback format changes incompatibly.
PROTOCOL = 13

REPO = "TheKfcBandit/UMDL"
# The branch this helper and its shortcut are fetched from. "main" once v2 is merged.
BRANCH = "v2"
RAW_BASE = "https://raw.githubusercontent.com/%s/%s" % (REPO, BRANCH)
RELEASES_URL = "https://github.com/%s/releases/latest" % REPO
CALLBACK_PREFIX = "UMDLCB:"

HOME = os.path.expanduser("~")
WORKSPACE = os.environ.get("UMDL_HOME") or os.path.join(HOME, "Documents", "UMDL")
JOBS_DIR = os.path.join(WORKSPACE, "Working")
SAVED_DIR = os.path.join(WORKSPACE, "Saved")
STATE_FILE = os.path.join(WORKSPACE, "state.json")
LAST_FILE = os.path.join(WORKSPACE, "last.b64")
LOG_FILE = os.path.join(WORKSPACE, "last.log")
SAFARI_COOKIES = os.path.join(HOME, "Library", "Cookies", "Cookies.binarycookies")

# pip package name -> module that proves it is installed.
REQUIRED_TOOLS = {"yt-dlp": "yt_dlp", "gallery-dl": "gallery_dl"}
# Needed by yt-dlp for YouTube on iOS. A failure here must not block other sites.
OPTIONAL_TOOLS = ["yt-dlp-ejs", "yt-dlp-apple-webkit-jsi"]

DAY = 86400

# a-Shell hands files to Shortcuts by loading them into memory (its "as a copy"
# mode, the only one that works on iOS 27.2). Around 2 GB that times out, so
# anything above this size is kept in Files instead of being sent to Photos.

# Sites UMDL can open a sign-in page for: name, domains, the cookies that mean
# "signed in", and the page to sign in on.
SITES = (
    ("Instagram", ("instagram.com",), ("sessionid",), "https://www.instagram.com/accounts/login/"),
    ("X (Twitter)", ("x.com", "twitter.com"), ("auth_token",), "https://x.com/i/flow/login"),
    ("Reddit", ("reddit.com",), ("reddit_session",), "https://www.reddit.com/login/"),
    ("TikTok", ("tiktok.com",), ("sessionid", "sid_tt", "sid_guard"), "https://www.tiktok.com/login"),
    ("Facebook", ("facebook.com",), ("c_user",), "https://m.facebook.com/login/"),
)
# For any other site: cookie names that usually mean a signed-in session.
SESSION_COOKIE = re.compile(r"sess|auth|token|login|logged|(^|[_-])sid($|[_-])|user", re.I)
SIGNIN_WAIT = int(os.environ.get("UMDL_SIGNIN_WAIT") or 600)

# A site turning the request away whoever is asking.
BLOCKED = re.compile(r"blocked by network security|unable to access the reddit api|403:? blocked", re.I)

IMAGE_EXTS = {"jpg", "jpeg", "png", "gif", "heic", "heif", "webp", "tif", "tiff", "bmp", "avif"}
VIDEO_EXTS = {"mp4", "m4v", "mov", "mkv", "webm", "flv", "ts", "avi", "3gp", "wmv", "mpg", "mpeg", "ogv"}
JUNK_EXTS = {"part", "ytdl", "tmp", "temp", "json", "description", "txt", "vtt", "srt", "ass", "lrc"}
PHOTOS_CONTAINERS = {"mp4", "m4v", "mov"}
PHOTOS_VCODECS = {"h264", "hevc"}
PHOTOS_ACODECS = {"aac", "alac", "ac3", "eac3"}

# Hosts where a post is often images (or images and video mixed), so
# gallery-dl goes first and yt-dlp is the fallback.
GALLERY_FIRST = (
    "twitter.com", "x.com", "instagram.com", "threads.net", "threads.com",
    "reddit.com", "redd.it", "tumblr.com", "bsky.app", "imgur.com",
    "pinterest.", "pin.it", "pixiv.net", "flickr.com", "flic.kr",
    "deviantart.com", "artstation.com", "danbooru.", "gelbooru.", "e621.net",
    "kemono.", "coomer.", "fanbox.cc", "patreon.com", "weibo.", "500px.com",
    "unsplash.com", "wallhaven.cc", "imgbb.com", "ibb.co", "postimg.",
    "catbox.moe", "civitai.com", "vsco.co", "mastodon.", "misskey.",
    "newgrounds.com", "furaffinity.net", "behance.net", "lofter.com",
)

RES_CHOICES = ("2160", "1440", "1080", "720", "480")
FPS_CHOICES = ("60", "30")


# What a setting may hold. The first value is the one used when nothing, or
# anything else, is stored.
SETTINGS = {
    "res": ("best",) + tuple(c for c in RES_CHOICES if c != "best"),
    "fps": ("best",) + tuple(c for c in FPS_CHOICES if c != "best"),
    "dest": ("photos", "files"),        # where downloads end
    "convert": ("ask", "yes", "no"),    # when the best version has to be converted for Photos
}


def settings_from(cfg, answer=""):
    """The settings a download runs under, whatever was stored. `answer` is
    the reply to "Higher quality available", which outranks the stored one."""
    cfg = cfg if isinstance(cfg, dict) else {}
    found = {}
    for name, allowed in SETTINGS.items():
        value = str(cfg.get(name) or "")
        found[name] = value if value in allowed else allowed[0]
    # "Native" at the question: the best version Photos plays, this once. The
    # setting Never is something else: the best there is, never converted.
    found["native"] = answer == "no"
    if answer in ("yes", "no"):
        found["convert"] = answer
    elif answer == "files":
        found["dest"] = "files"  # this once: the best version, kept as downloaded
    return found


# Video Photos takes as it is, as a yt-dlp filter and as a test on a codec name.
NATIVE_FILTER = "[vcodec~='^(avc|h264|hev|hvc|h265)']"
NATIVE_CODEC = re.compile(r"avc|h264|hev|hvc|h265")


def ytdlp_format(quality, native_first=False):
    """Which formats yt-dlp should take: the best there is. ytdlp_sort() says
    what "best" means. The string is built from alternatives, first match wins:

    1. With `native_first`, the best version Photos takes as it is.
    2. With a frame rate limit, the best version at or under it. A limit is a
       filter here, not a sort field: versions above it are passed over,
       whatever their size, unless the site has nothing else.
    3. The best version.
    """
    best = "bv*+ba/b/ba"
    rate = "" if quality["fps"] == "best" else "[fps<=?%s]" % quality["fps"]
    parts = []
    if native_first:
        parts.append("bv*%s%s+ba/b%s%s" % (NATIVE_FILTER, rate, NATIVE_FILTER, rate))
    if rate:
        parts.append("bv*%s+ba/b%s" % (rate, rate))
    return "/".join(parts + [best])


def hardware_decodes(fourcc):
    """Whether this device reads a codec ("av01") with its own chip."""
    forced = os.environ.get("UMDL_TEST_HARDWARE")
    if forced is not None:
        return fourcc in forced.split(",")
    if not IOS:
        return False
    try:
        import ctypes
        toolbox = ctypes.CDLL("/System/Library/Frameworks/VideoToolbox.framework/VideoToolbox")
        check = toolbox.VTIsHardwareDecodeSupported
        check.restype = ctypes.c_bool
        check.argtypes = [ctypes.c_uint32]
        return bool(check(int.from_bytes(fourcc.encode("ascii"), "big")))
    except Exception:
        return False


def av1_verdict():
    """(whether AV1 is taken over VP9, why) on this device.

    Photos takes neither, so either has to be converted. Reading AV1 is done
    by the chip where it has an AV1 decoder; reading VP9 never is, because iOS
    keeps its VP9 decoder for apps Apple has granted it to. On the device this
    was measured on, 4K60 AV1 converted in about the video's own length."""
    if not hardware_decodes("av01"):
        return False, "off, no hardware decoder"
    readers = {"libdav1d", "libaom-av1"} | ({"av1"} if decode_args() else set())
    if not readers & ffmpeg_has("-decoders"):
        return False, "off, ffmpeg cannot read it"
    return True, "preferred over VP9"


def size_name(fmt):
    """"2160p60" for one of yt-dlp's formats."""
    name = tier(fmt.get("width"), fmt.get("height")) or ("%sp" % fmt["height"] if fmt.get("height") else "")
    name += "%d" % round(fmt["fps"]) if name and (fmt.get("fps") or 0) > 40 else ""
    return name + (" HDR" if name and str(fmt.get("dynamic_range") or "SDR") != "SDR" else "")


def plan_versions(formats, quality, av1_fast):
    """What to download, from yt-dlp's list of formats (worst first).

    Returns {"take": ids of the best version, "converts": whether Photos will
    need it converted, "name": "2160p60"}, and, when the best version has to
    be converted but a smaller one does not, "native" and "native_name" for
    that one. Returns {} when the list says nothing.

    "Best" is yt-dlp's: size, then frame rate. Among versions equal in both,
    the one that costs least afterwards is taken: H.264 or HEVC, which Photos
    takes as they are; then AV1 where `av1_fast`; then VP9.
    """
    def rank(fmt):
        code = str(fmt.get("vcodec") or "").lower()
        if NATIVE_CODEC.match(code):
            return 3
        if re.match(r"av0?1", code):
            return 2 if av1_fast else 0
        return 1 if re.match(r"vp0?9", code) else 0

    def measure(fmt):
        side = min(fmt.get("width") or 0, fmt.get("height") or 0) or fmt.get("height") or 0
        return side, round(fmt.get("fps") or 0)

    formats = [f for f in formats or [] if isinstance(f, dict) and f.get("format_id") and not f.get("has_drm")]
    videos = [f for f in formats if str(f.get("vcodec") or "none") != "none"]
    if not videos:
        return {}
    if quality["fps"] != "best":
        videos = [f for f in videos if (f.get("fps") or 0) <= int(quality["fps"])] or videos
    sounds = [f for f in formats if str(f.get("vcodec") or "none") == "none"
              and str(f.get("acodec") or "none") != "none"]

    def ids(video):
        alone = str(video.get("acodec") or "none") != "none" or not sounds
        return video["format_id"] + ("" if alone else "+" + sounds[-1]["format_id"])

    equals = [(rank(f), index, f) for index, f in enumerate(videos) if measure(f) == measure(videos[-1])]
    best = max(equals, key=lambda entry: entry[:2])[2]
    plan = {"take": ids(best), "converts": rank(best) < 3, "name": size_name(best)}
    natives = [f for f in videos if rank(f) == 3]
    if plan["converts"] and natives:
        plan["native"], plan["native_name"] = ids(natives[-1]), size_name(natives[-1])
    return plan


def ytdlp_sort(quality):
    """What "best" means, as yt-dlp sort fields, most important first.

    The largest picture, up to the resolution limit if one is set ("res:1080"
    also means: the smallest above it when nothing fits; "res" is the short
    side, so a tall phone video counts by its width). Then the highest frame
    rate. Between versions equal in both, one Photos plays as it is:
    converting cannot add quality, only lose a little. The same goes for the
    sound.
    """
    return [
        "lang",
        "res" if quality["res"] == "best" else "res:" + quality["res"],
        "fps" if quality["fps"] == "best" else "fps:" + quality["fps"],
        "vcodec:h265",
        "acodec:aac",
    ]


# ---- describing and choosing formats (advanced mode)

CODEC_NAMES = (
    (r"avc|h264", "H.264"), (r"hev|hvc|h265|hevc", "HEVC"), (r"vp0?9", "VP9"), (r"av0?1", "AV1"),
    (r"vp0?8", "VP8"), (r"mp4a|aac", "AAC"), (r"opus", "Opus"), (r"vorbis", "Vorbis"),
    (r"ec-?3|eac3", "E-AC-3"), (r"ac-?3", "AC-3"), (r"alac", "ALAC"), (r"flac", "FLAC"),
    (r"mp3", "MP3"),
)


def codec_name(code):
    code = str(code or "").lower()
    for pattern, name in CODEC_NAMES:
        if re.match(pattern, code):
            return name
    return code.split(".")[0].upper() or "unknown"


def detect_ios():
    forced = os.environ.get("UMDL_PLATFORM")
    if forced:
        return forced == "ios"
    if sys.platform == "ios":
        return True
    # a-Shell's Python reports "darwin"; the app sandbox path gives it away.
    return "/Containers/Data/Application/" in HOME or HOME.startswith("/var/mobile")


IOS = detect_ios()
OUT = sys.stdout


# ---------------------------------------------------------------- terminal UI

class UI:
    """Small status display: steps with a spinner, and a progress bar."""

    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self):
        self.color = IOS or (hasattr(OUT, "isatty") and OUT.isatty())
        if os.environ.get("NO_COLOR"):
            self.color = False
        self.live = self.color
        self._spin = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._label = ""

    def c(self, code, text):
        return "\033[%sm%s\033[0m" % (code, text) if self.color else text

    def write(self, text):
        try:
            OUT.write(text)
            OUT.flush()
        except Exception:
            pass

    def header(self, subtitle):
        if self.live:
            self.write("\033[2J\033[H")
        self.write("\n  %s %s\n" % (self.c("1;94", "UMDL"), self.c("2", HELPER_VERSION)))
        self.write("  %s\n\n" % self.c("2", subtitle))

    def _clear_line(self):
        if self.live:
            self.write("\r\033[2K")

    def start(self, label):
        self.stop_spinner()
        self._label = label
        if not self.live:
            self.write("  - %s\n" % label)
            return
        self._stop.clear()

        def spin():
            for frame in itertools.cycle(self.FRAMES):
                if self._stop.is_set():
                    return
                with self._lock:
                    self.write("\r\033[2K  %s %s" % (self.c("93", frame), self._label))
                time.sleep(0.09)

        self._spin = threading.Thread(target=spin, daemon=True)
        self._spin.start()

    def stop_spinner(self):
        if self._spin is not None:
            self._stop.set()
            self._spin.join(timeout=1)
            self._spin = None
            self._clear_line()

    def done(self, detail=""):
        label = self._label
        self.stop_spinner()
        tail = ("  " + self.c("2", detail)) if detail else ""
        self.write("  %s %s%s\n" % (self.c("92", "✓"), label, tail))

    def fail(self, detail=""):
        label = self._label
        self.stop_spinner()
        tail = ("  " + self.c("2", detail)) if detail else ""
        self.write("  %s %s%s\n" % (self.c("91", "✗"), label, tail))

    def note(self, text):
        self.stop_spinner()
        self.write("    %s\n" % self.c("2", text))

    def progress(self, prefix, fraction, extra=""):
        """Redraw a one-line progress bar. fraction None means unknown size."""
        if not self.live:
            return
        self.stop_spinner()
        width = 18
        if fraction is None:
            bar = self.c("2", "░" * width)
            pct = "  …"
        else:
            fraction = max(0.0, min(1.0, fraction))
            filled = int(round(fraction * width))
            bar = self.c("94", "█" * filled) + self.c("2", "░" * (width - filled))
            pct = "%3d%%" % int(fraction * 100)
        with self._lock:
            self.write("\r\033[2K  %s %s %s %s" % (prefix, bar, pct, self.c("2", extra)))

    def end_progress(self, line):
        self._clear_line()
        self.write("  %s %s\n" % (self.c("92", "✓"), line))


ui = UI()


# ------------------------------------------------------------------- helpers

class EngineError(Exception):
    """One download tool could not handle the link; the next one may."""


# How far a link is counted before the count is given as "1000+".
COUNT_CAP = 1000
PHOTO_EXTS = ("jpg", "jpeg", "png", "webp", "avif", "heic", "bmp", "tiff")
VIDEO_EXTS = ("mp4", "webm", "mov", "mkv", "m4v", "ts")


def plural(count, word):
    return "%d %s%s" % (count, word, "" if count == 1 else "s")


def kinds_line(extensions):
    """"34 photos, 2 GIFs, 3 videos" for the files a link holds."""
    photos = len([e for e in extensions if e in PHOTO_EXTS])
    gifs = len([e for e in extensions if e == "gif"])
    videos = len([e for e in extensions if e in VIDEO_EXTS])
    other = len(extensions) - photos - gifs - videos
    parts = [plural(n, word) for n, word in ((photos, "photo"), (gifs, "GIF"), (videos, "video"),
                                              (other, "other file")) if n]
    return ", ".join(parts)


def ask_how_much(ctx, title, count, exact, *details):
    """Stop with the question a large download asks: what the link holds,
    for the shortcut to show above All, First and Custom."""
    lines = [safe_title(title, "")[:60], ""] if title else []
    lines.append("%d%s items" % (count, "" if exact else "+"))
    lines += [str(d)[:60] for d in details if d]
    raise Stop({"t": "confirm", "url": ctx["url"], "text": "\n".join(lines), "n": str(count)})


def parse_items(text):
    """A selection such as "1-3, 5" as the sorted item numbers it names.
    Anything that is not a number or a range is passed over."""
    picked = set()
    for part in re.split(r"[,;\s]+", str(text or "").replace("–", "-")):
        found = re.match(r"^(\d+)(?:-(\d+))?$", part)
        if not found:
            continue
        first = int(found.group(1))
        last = int(found.group(2) or first)
        if 0 < first <= last and last - first < 10000:
            picked.update(range(first, last + 1))
    return sorted(picked)


def items_spec(numbers):
    """[1, 2, 3, 5] as "1-3,5", the form yt-dlp and gallery-dl both take."""
    runs = []
    for number in numbers:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ",".join(str(a) if a == b else "%d-%d" % (a, b) for a, b in runs)


def in_order(files, names):
    """Files in the order their names first came up in `names`, the order the
    tool worked through the link. Their dates are no guide: both tools date a
    file by when it was uploaded."""
    place = {}
    for name in names:
        place.setdefault(name, len(place))
    return sorted(files, key=lambda path: (place.get(title_key(path), place.get(os.path.basename(path), len(place))),
                                           files.index(path)))


def log(text):
    try:
        if not os.path.isdir(WORKSPACE):
            return  # after a reset there is nowhere to write, and nothing should reappear
        with open(LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(text.rstrip("\n") + "\n")
    except Exception:
        pass


def strip_ansi(text):
    return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", text or "")


def run_cmd(args):
    """Run a command and return (exit code, stdout, stderr).

    a-Shell has no fork/exec: its patched subprocess takes a command line,
    so on iOS the arguments are joined into one string.
    """
    cmd = " ".join(shlex.quote(a) for a in args) if IOS else args
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True)
        return proc.returncode, proc.stdout or "", proc.stderr or ""
    except Exception as exc:
        return 127, "", str(exc)


def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return default


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, path)


def remove(path):
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def to_int(value, default):
    try:
        return int(str(value).strip())
    except Exception:
        return default


def truthy(value):
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def parse_version(text):
    parts = re.findall(r"\d+", str(text or ""))
    return tuple(int(p) for p in parts[:4]) or (0,)


def newer(candidate, current):
    return parse_version(candidate) > parse_version(current)


def decode_payload(blob):
    blob = (blob or "").strip()
    blob += "=" * (-len(blob) % 4)
    data = json.loads(base64.b64decode(blob).decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("payload is not an object")
    cfg = data.get("cfg")
    if not isinstance(cfg, dict):
        data["cfg"] = {}
    return data


def clean_url(text):
    """Pull the first http(s) URL out of whatever was shared."""
    match = re.search(r"https?://[^\s<>\"']+", text or "")
    if not match:
        return ""
    return match.group(0).rstrip(").,;]}>")


def hostname(url):
    try:
        return (urllib.parse.urlsplit(url).hostname or "").lower()
    except Exception:
        return ""


def prefers_gallery(host):
    for pattern in GALLERY_FIRST:
        if pattern.endswith("."):
            if host.startswith(pattern) or ("." + pattern) in ("." + host):
                return True
        elif host == pattern or host.endswith("." + pattern):
            return True
    return False


def job_id_for(url):
    return hashlib.md5(url.encode("utf-8")).hexdigest()[:16]


def ext_of(path):
    return os.path.splitext(path)[1].lstrip(".").lower()


def safe_title(text, fallback):
    text = re.sub(r"[\x00-\x1f/\\:*?\"<>|]+", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:80] or fallback


def classify_error(message):
    """Map a tool's error text to a kind the shortcut can act on."""
    low = (message or "").lower()
    rules = (
        ("drm", ("drm",)),
        ("auth", ("login", "log in", "sign in", "signed in", "cookies", "private",
                  "age-restricted", "confirm your age", "authenticat", "members-only",
                  "members only", "subscriber", "401", "403", "not authorized",
                  "unauthorized", "requires payment", "premium")),
        ("network", ("timed out", "timeout", "getaddrinfo", "name resolution",
                     "network is unreachable", "connection reset", "connection refused",
                     "connection aborted", "ssl", "temporary failure", "no route to host",
                     "offline", "remote end closed")),
        ("unsupported", ("unsupported url", "no suitable extractor", "no extractor",
                         "not supported")),
        ("gone", ("404", "not found", "unavailable", "removed", "deleted",
                  "does not exist", "no longer available", "geo", "not available in your",
                  "no video formats", "nothing to download", "no media")),
    )
    for kind, needles in rules:
        if any(n in low for n in needles):
            return kind
    return "unknown"


def tidy_error(message):
    text = strip_ansi(str(message or "")).strip()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    text = lines[-1] if lines else "Unknown error"
    text = re.sub(r"^(ERROR|error):\s*", "", text)
    text = re.sub(r"^\[[^\]]+\]\[error\]\s*", "", text)
    text = re.sub(r";? ?please report this issue.*$", "", text, flags=re.I | re.S)
    text = re.sub(r"\s*\(caused by .*\)\s*$", "", text, flags=re.S)
    return text[:280]


def have_cookies():
    try:
        return os.path.getsize(SAFARI_COOKIES) > 0
    except Exception:
        return False


# ------------------------------------------------------------------ callback

def read_cookie_store(path=None, values=False):
    """Read a-Shell's cookie store (Apple's binarycookies format).

    Returns a list of (domain, name, expires) with expires in Unix time, or
    None when there is no readable store. Values are left unread, except for
    the one caller that hands a Reddit sign-in to the shortcut (`reddit_key`),
    which asks for them and gets (domain, name, expires, value).
    """
    try:
        with open(path or SAFARI_COOKIES, "rb") as handle:
            data = handle.read()
    except Exception:
        return None
    if data[:4] != b"cook" or len(data) < 8:
        return None
    cookies = []
    try:
        pages = struct.unpack(">i", data[4:8])[0]
        sizes = struct.unpack(">%di" % pages, data[8:8 + 4 * pages])
        offset = 8 + 4 * pages
        for size in sizes:
            page = data[offset:offset + size]
            offset += size
            if len(page) < 8:
                continue
            count = struct.unpack("<i", page[4:8])[0]
            starts = struct.unpack("<%di" % count, page[8:8 + 4 * count])
            for start in starts:
                try:
                    length = struct.unpack("<i", page[start:start + 4])[0]
                    record = page[start:start + length]
                    domain_at, name_at, _, value_at = struct.unpack("<iiii", record[16:32])
                    expires = struct.unpack("<d", record[40:48])[0]

                    def text(at):
                        end = record.index(b"\x00", at)
                        return record[at:end].decode("utf-8", "replace")

                    # Apple counts seconds from 1 January 2001.
                    cookies.append((text(domain_at).lower(), text(name_at),
                                    expires + 978307200 if expires else 0)
                                   + ((text(value_at),) if values else ()))
                except Exception:
                    continue
    except Exception:
        return cookies or None
    return cookies


def site_for(host):
    """The SITES entry a host belongs to, or None."""
    for entry in SITES:
        if any(host == d or host.endswith("." + d) for d in entry[1]):
            return entry
    return None


def base_domain(host):
    parts = [p for p in host.split(".") if p]
    return ".".join(parts[-2:]) if len(parts) >= 2 else host


def signed_in(host, cookies, now=None):
    """Whether the cookie store holds a session for this host."""
    now = now or time.time()
    entry = site_for(host)
    domains = entry[1] if entry else (base_domain(host),)
    for domain, name, expires in [c[:3] for c in cookies or []]:
        domain = domain.lstrip(".")
        if not any(domain == d or domain.endswith("." + d) for d in domains):
            continue
        if expires and expires < now:
            continue
        if entry:
            if name in entry[2]:
                return True
        elif SESSION_COOKIE.search(name):
            return True
    return False


def sign_in_lines(cookies):
    """One line per known site, then a count of other sites holding cookies."""
    if cookies is None:
        return ["No sign-ins are stored."]
    lines = ["%s: %s" % (entry[0], "signed in" if signed_in(entry[1][0], cookies) else "not signed in")
             for entry in SITES]
    known = [d for entry in SITES for d in entry[1]]
    others = sorted({base_domain(domain.lstrip(".")) for domain, name, _ in cookies
                     if SESSION_COOKIE.search(name)} - set(known))
    others = [d for d in others if not any(d.endswith("." + k) for k in known)]
    if others:
        shown = ", ".join(others[:6]) + (" and %d more" % (len(others) - 6) if len(others) > 6 else "")
        lines.append("Other sites that may be signed in: " + shown)
    return lines


def callback(payload, data):
    """Hand the result to the shortcut by re-running it through its URL scheme."""
    ui.stop_spinner()
    data.setdefault("cfg", payload.get("cfg") or {})
    data["hv"] = HELPER_VERSION
    raw = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    blob = base64.b64encode(raw.encode("utf-8")).decode("ascii")
    name = str(payload.get("name") or "UMDL")
    url = "shortcuts://run-shortcut?name=%s&input=text&text=%s" % (
        urllib.parse.quote(name, safe=""),
        urllib.parse.quote(CALLBACK_PREFIX + blob, safe=""),
    )
    if data.get("t") in ("done", "error", "confirm", "choose"):
        remove(LAST_FILE)  # that download has had its answer; nothing is left to resume
    if data.get("t") != "status":  # the status report would only repeat itself in the log
        log("callback: " + raw[:2000])
        log("handing back to Shortcuts at " + time.strftime("%H:%M:%S"))
    if IOS:
        subprocess.run("open " + url)
    else:
        OUT.write("CALLBACK %s\n" % url)
        OUT.flush()
    return data


# ------------------------------------------------------------------- updates

class InstallError(Exception):
    """The download tools are missing and could not be installed."""


def pip_commands():
    override = os.environ.get("UMDL_PIP")  # tests point this at a stand-in
    if override:
        return [shlex.split(override)]
    return [["pip"], ["python", "-m", "pip"]]


def pip_install(packages):
    """Install or upgrade packages. Returns (ok, last lines of pip's output)."""
    tail = ""
    for command in pip_commands():
        code, out, err = run_cmd(command + ["install", "-q", "--disable-pip-version-check",
                                            "--upgrade"] + packages)
        tail = strip_ansi((err or out).strip())[-400:]
        log("%s install %s -> %s %s" % (" ".join(command), " ".join(packages), code, tail))
        if code == 0:
            return True, tail
    return False, tail


def refresh_import_paths():
    """Let this process see packages pip has just installed. A folder that did
    not exist when Python started is not on sys.path yet."""
    importlib.invalidate_caches()
    candidates = []
    try:
        candidates.append(site.getusersitepackages())
    except Exception:
        pass
    try:
        candidates.extend(site.getsitepackages())
    except Exception:
        pass
    for folder in candidates:
        if folder and os.path.isdir(folder) and folder not in sys.path:
            site.addsitedir(folder)


def use_site_dirs(folders):
    """Search extra folders for Python packages. Returns the ones added."""
    added = []
    for folder in folders or []:
        if isinstance(folder, str) and os.path.isdir(folder) and folder not in sys.path:
            site.addsitedir(folder)
            # Tools started as separate commands (gallery-dl) need it as well.
            current = os.environ.get("PYTHONPATH", "")
            os.environ["PYTHONPATH"] = folder + (os.pathsep + current if current else "")
            added.append(folder)
    if added:
        importlib.invalidate_caches()
    return added


def adopt_install_location(state, packages):
    """pip can install into a folder this Python is not searching. Ask pip
    where the packages went, search there too, and remember it for next time."""
    added = []
    for command in pip_commands():
        code, out, _ = run_cmd(command + ["show"] + list(packages))
        if code == 0:
            added = use_site_dirs(re.findall(r"(?m)^Location:\s*(.+?)\s*$", out))
            break
    if added:
        state["site_dirs"] = sorted(set(list(state.get("site_dirs") or []) + added))
        log("adopted install location: " + ", ".join(added))
    return added


def missing_tools():
    refresh_import_paths()
    missing = []
    for package, module in REQUIRED_TOOLS.items():
        loaded = sys.modules.get(module, False)
        if loaded is not False:
            found = loaded is not None
        else:
            try:
                found = importlib.util.find_spec(module) is not None
            except Exception:
                found = False
        if not found:
            missing.append(package)
    return missing


def ensure_tools(state, force=False):
    """Install the download tools if they are missing. They are upgraded only
    when asked (`force`): Update tools in the menu, or "Update tools, retry"
    after a failure. Nothing is upgraded on its own.

    The first run after setup fetches the optional parts once.

    Returns True when an upgrade ran. Raises InstallError when a required
    tool is missing and cannot be installed.
    """
    now = time.time()
    missing = missing_tools()
    if missing:
        ui.start("Installing tools")
        tail = ""
        # One package at a time: a failure in one must not hold back the rest.
        for package in list(REQUIRED_TOOLS) + OPTIONAL_TOOLS:
            ok, output = pip_install([package])
            if not ok and package in REQUIRED_TOOLS:
                tail = output
        missing = missing_tools()
        if missing and adopt_install_location(state, missing):
            missing = missing_tools()
        if missing:
            ui.fail()
            detail = tidy_error(tail) if tail else (
                "pip reported success, but Python cannot find the packages.")
            raise InstallError("Could not install %s. %s" % (" and ".join(missing), detail))
        state["tools_checked"] = now
        ui.done()
        return True
    if os.environ.get("UMDL_SKIP_UPDATES"):
        return False
    first = not state.get("tools_checked")  # setup: the optional parts have never been fetched
    if not force and not first:
        return False
    ui.start("Installing tools" if first and not force else "Updating tools")
    ok, _ = pip_install(list(REQUIRED_TOOLS) + OPTIONAL_TOOLS)
    if not ok:
        # One optional package failing should not stop the important ones.
        ok = all([pip_install([package])[0] for package in REQUIRED_TOOLS])
    if ok:
        state["tools_checked"] = now
        ui.done()
    else:
        ui.fail("not updated")  # offline, or PyPI trouble: carry on with what is installed
    return ok


def fetch_text(url):
    code, out, _ = run_cmd(["curl", "-fsL", "--max-time", "12", url])
    return out if code == 0 else ""


def check_project_updates(state, shortcut_version, force=False):
    """Once a day: note any newer shortcut release, to mention after a download.
    The helper itself is replaced only when asked (`force`, from Update tools)."""
    if os.environ.get("UMDL_SKIP_UPDATES"):
        return None
    now = time.time()
    if force or now - float(state.get("meta_checked", 0)) >= DAY:
        try:
            meta = json.loads(fetch_text(RAW_BASE + "/version.json") or "{}")
        except Exception:
            meta = {}
        if isinstance(meta, dict) and meta.get("shortcut"):
            state["meta_checked"] = now
            state["latest"] = {
                "v": str(meta.get("shortcut")),
                "url": str(meta.get("url") or RELEASES_URL),
                "notes": str(meta.get("notes") or "")[:300],
                "helper": str(meta.get("helper") or ""),
                "p": to_int(meta.get("protocol"), PROTOCOL),
            }
            if not force:  # a forced check follows an upgrade; there is nothing to offer
                state["latest_tools"] = published_tools()
            same_protocol = to_int(meta.get("protocol"), PROTOCOL) == PROTOCOL
            if force and same_protocol and newer(meta.get("helper"), HELPER_VERSION):
                self_update()
    latest = state.get("latest") or {}
    if latest.get("v") and newer(latest["v"], shortcut_version):
        return latest
    return None


def published_tools():
    """The newest version of each download tool, as PyPI gives it."""
    found = {}
    for package in REQUIRED_TOOLS:
        try:
            about = json.loads(fetch_text("https://pypi.org/pypi/%s/json" % package) or "{}")
            version = str((about.get("info") or {}).get("version") or "")
        except Exception:
            version = ""
        if version:
            found[package] = version
    return found


def suggested_updates(state):
    """What Update tools would bring, one line each: "Helper 2.0.1",
    "yt-dlp 2026.12.01". Each set is offered once; after "Later" it stays
    quiet until something newer still appears."""
    latest = state.get("latest") or {}
    lines = []
    if (latest.get("helper") and to_int(latest.get("p"), PROTOCOL) == PROTOCOL
            and newer(latest["helper"], HELPER_VERSION)):
        lines.append("Helper %s" % latest["helper"])
    published = state.get("latest_tools") or {}
    if published:
        have = tool_versions()
        for package in REQUIRED_TOOLS:
            installed = str(have.get(package) or "")
            if published.get(package) and installed[:1].isdigit() and newer(published[package], installed):
                lines.append("%s %s" % (package, published[package]))
    text = "\n".join(lines)
    if not text or state.get("offered") == text:
        return ""
    state["offered"] = text
    return text


def self_update():
    """Replace this script with the published one, if it at least compiles."""
    target = os.path.abspath(__file__)
    source = fetch_text(RAW_BASE + "/src/umdl.py")
    # The last line must be there too: a download cut short can still compile.
    if ("HELPER_VERSION" not in source or "def main" not in source
            or not source.rstrip().endswith("sys.exit(main(sys.argv))")):
        return False
    try:
        compile(source, "umdl.py", "exec")
        tmp = target + ".new"
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(source)
        os.replace(tmp, target)
        log("helper updated; takes effect on the next run")
        return True
    except Exception as exc:
        log("helper update failed: %s" % exc)
        return False


def tool_versions():
    versions = {}
    try:
        import yt_dlp
        versions["yt-dlp"] = yt_dlp.version.__version__
    except Exception as exc:
        versions["yt-dlp"] = "missing (%s)" % type(exc).__name__
    try:
        import gallery_dl
        versions["gallery-dl"] = gallery_dl.version.__version__
    except Exception as exc:
        versions["gallery-dl"] = "missing (%s)" % type(exc).__name__
    code, out, err = run_cmd(["ffmpeg", "-version"])
    match = re.search(r"ffmpeg version (\S+)", out + err)
    versions["ffmpeg"] = match.group(1) if match else "missing"
    versions["helper"] = HELPER_VERSION
    versions["python"] = "%d.%d.%d" % sys.version_info[:3]
    return versions


# ------------------------------------------------------------ engine: yt-dlp

class ToLog:
    """Stands in for the screen while yt-dlp runs. Some of its warnings are
    written straight to the terminal, past every option, and land in the
    middle of the progress line."""

    def write(self, text):
        if str(text).strip():
            log("yt-dlp: " + strip_ansi(str(text)).strip()[:300])
        return len(text)

    def flush(self):
        pass


def title_key(name):
    """What a download's parts and the finished file have in common:
    "abc" for abc.f701.mp4, abc.f258.m4a and abc.mp4."""
    return re.sub(r"\.f[\w-]+$", "", os.path.splitext(os.path.basename(name))[0])


class YtLogger:
    def __init__(self):
        self.errors = []

    def debug(self, msg):
        # Which JavaScript runtime solved YouTube's challenges is worth a line.
        if "[jsc" in str(msg):
            log("yt-dlp: " + strip_ansi(str(msg))[:200])

    def info(self, msg):
        pass

    def warning(self, msg):
        log("yt-dlp warning: " + strip_ansi(str(msg)))

    def error(self, msg):
        text = strip_ansi(str(msg))
        self.errors.append(text)
        log("yt-dlp error: " + text)


# yt-dlp solves YouTube's JavaScript challenges with a script that, to look
# like a page of the site, assigns "https://www.youtube.com/watch?v=yt-dlp-wins"
# to the page's location. In the stand-alone runtimes it was written for that
# only sets a variable. In a-Shell the script runs in a real web view, where
# the same line is a navigation, and iOS answers a navigation to a YouTube
# address by opening the YouTube app, on a video that does not exist. a-Shell
# is then no longer in front and cannot hand the result to Shortcuts.
SOLVER_NAVIGATION = re.compile(r"(globalThis(?:\.window)?)\.location(\s*=(?!=))")
_SOLVER = {"hooked": False, "noted": False}


def tame_solver():
    """Make that assignment set an ordinary variable when the runtime is a web
    view. The script works without it there: the page already has a location,
    and the challenges were being solved before the navigation took effect."""
    if _SOLVER["hooked"]:
        return True
    try:
        from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
        original = EJSBaseJCP._construct_stdin
    except Exception as exc:
        if not _SOLVER["noted"]:
            _SOLVER["noted"] = True
            log("solver: nothing to adjust in this yt-dlp (%s)" % type(exc).__name__)
        return False

    def construct(self, *args, **kwargs):
        script = original(self, *args, **kwargs)
        name = "%s %s" % (type(self).__name__, getattr(self, "JS_RUNTIME_NAME", ""))
        if "webkit" not in name.lower() or not isinstance(script, str):
            return script
        script, changed = SOLVER_NAVIGATION.subn(r"\1.umdlLocation\2", script)
        if not _SOLVER["noted"]:
            _SOLVER["noted"] = True
            log("solver: runs in a web view; %d page navigation%s removed"
                % (changed, "" if changed == 1 else "s"))
        return script

    EJSBaseJCP._construct_stdin = construct
    _SOLVER["hooked"] = True
    return True


def ytdlp_extractor_name(url):
    """Name of the dedicated yt-dlp extractor for this URL, or None."""
    try:
        from yt_dlp.extractor import gen_extractor_classes
    except Exception:
        return None
    for klass in gen_extractor_classes():
        try:
            if klass.IE_NAME != "generic" and klass.suitable(url):
                return klass.IE_NAME
        except Exception:
            continue
    return None


def human_rate(value):
    if not value:
        return ""
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if value < 1024 or unit == "GB/s":
            return "%.1f %s" % (value, unit)
        value /= 1024.0
    return ""


def human_eta(seconds):
    if seconds is None:
        return ""
    seconds = int(seconds)
    return "%d:%02d" % (seconds // 60, seconds % 60)


def human_length(seconds):
    """A video's length: "0:42", "12:34", "1:02:03"."""
    seconds = int(to_int(seconds, 0))
    if seconds <= 0:
        return ""
    if seconds < 3600:
        return "%d:%02d" % (seconds // 60, seconds % 60)
    return "%d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)


def about_line(info):
    """Who posted a video and how long it is, for the line under its title in
    a question: "Some Channel · 12:34"."""
    who = str(info.get("channel") or info.get("uploader") or "").strip()[:40]
    return " · ".join(x for x in (who, human_length(info.get("duration"))) if x)


def titled(title, about=""):
    """What a question shows under its heading: the title, then the about line."""
    title = safe_title(title, "")[:60]
    return title + ("\n" + about if title and about else "")


def count_entries(entries, cap):
    """Count playlist entries without walking an endless feed.
    Returns (count, exact)."""
    if entries is None:
        return 0, True
    try:
        return len(entries), True
    except Exception:
        pass
    try:
        count = sum(1 for _ in itertools.islice(entries, cap))
        return count, count < cap
    except Exception:
        pass
    try:
        count = len(entries.getslice(0, cap))  # yt-dlp PagedList
        return count, count < cap
    except Exception:
        return cap, False


def ytdlp_engine(ctx):
    import contextlib
    with contextlib.redirect_stderr(ToLog()):
        return ytdlp_download(ctx)


def ytdlp_download(ctx):
    try:
        import yt_dlp
    except Exception as exc:
        raise EngineError("yt-dlp is not installed (%s)" % exc)
    tame_solver()

    logger = YtLogger()
    titles = ctx["titles"]
    counter = {"n": 0}

    def on_progress(d):
        info = d.get("info_dict") or {}
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            index = info.get("playlist_index") or counter["n"] + 1
            count = info.get("n_entries") or info.get("playlist_count")
            prefix = "%s/%s" % (index, count) if count and count > 1 else "↓"
            extra = "  ".join(x for x in (human_rate(d.get("speed")), human_eta(d.get("eta"))) if x)
            ui.progress(prefix, (float(done) / total) if total else None, extra)
        elif d.get("status") == "finished":
            name = d.get("filename") or ""
            if info.get("title"):
                # Video and sound arrive as two files and are joined into a third.
                titles[title_key(name)] = info["title"]
                ctx["title"] = ctx.get("title") or info["title"]

    def on_post(d):
        if d.get("status") == "started" and d.get("postprocessor") in ("Merger", "FFmpegMerger"):
            ui.progress("⧉", None, "joining video and audio")

    skipped = []

    def skip_live(info, *args, **kwargs):
        if info.get("is_live"):
            skipped.append("This is a live stream. Try again once it has ended.")
            return "live stream"
        return None

    quality = ctx["quality"]
    to_photos = quality["dest"] == "photos"
    opts = {
        # "Never convert" is a rule for every item, so it is part of the format.
        "format": ytdlp_format(quality, native_first=to_photos and quality["native"]),
        "format_sort": ytdlp_sort(quality),
        "merge_output_format": "mp4",
        "outtmpl": os.path.join(ctx["dir"], "%(id).64s.%(ext)s"),
        "restrictfilenames": True,
        "noplaylist": True,
        "continuedl": True,
        "retries": 8,
        "fragment_retries": 8,
        "extractor_retries": 3,
        "socket_timeout": 30,
        "concurrent_fragment_downloads": 4,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "color": "never",
        "logger": logger,
        "progress_hooks": [on_progress],
        "postprocessor_hooks": [on_post],
        "updatetime": False,  # a file dated by its upload would sort out of playlist order
        "match_filter": skip_live,
    }
    if have_cookies():
        opts["cookiesfrombrowser"] = ("safari",)

    url = ctx["url"]

    def describe(exc):
        if logger.errors:
            return tidy_error(logger.errors[-1])
        return skipped[-1] if skipped else tidy_error(str(exc))

    # Look before downloading: how many items does this link hold?
    ui.start("Reading link")
    probe_opts = dict(opts, extract_flat="in_playlist")
    remembered = os.path.join(ctx["dir"], "info.json")
    raw = read_json(remembered, None)
    remove(remembered)
    if not (isinstance(raw, dict) and raw.get("umdl_url") == url and time.time() - raw.get("umdl_at", 0) < 1800):
        raw = None  # read before a question was asked; the answer is back, nothing is read twice
    try:
        with yt_dlp.YoutubeDL(probe_opts) as ydl:
            hops = 0
            if raw is None:
                raw = ydl.extract_info(url, download=False, process=False)
            else:
                log("reading: kept from before the question")
            while raw and raw.get("_type") in ("url", "url_transparent") and hops < 3:
                raw = ydl.extract_info(raw["url"], download=False, process=False,
                                       ie_key=raw.get("ie_key"))
                hops += 1
    except Exception as exc:
        ui.fail()
        raise EngineError(describe(exc))
    if not raw:
        ui.fail()
        raise EngineError(describe("nothing to download"))

    is_playlist = raw.get("_type") in ("playlist", "multi_video")
    title = raw.get("title") or ""
    count = 1
    exact = True
    if is_playlist:
        count = to_int(raw.get("playlist_count"), 0)
        if not count:
            count, exact = count_entries(raw.get("entries"), COUNT_CAP + 1)
            count = min(count, COUNT_CAP)
    ui.done(title[:40] if title else "")
    ctx["title"] = ctx.get("title") or title
    if not is_playlist:
        ctx["about"] = ctx.get("about") or about_line(raw)

    if is_playlist and ctx["mode"] == "auto" and count > ctx["threshold"]:
        ask_how_much(ctx, title, count, exact, raw.get("channel") or raw.get("uploader") or "",
                     hostname(url))

    # One video: look at its versions. A list of many is not looked through;
    # each item there follows the format string.
    if not is_playlist:
        plan, ask = {}, False
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                listed = ydl.process_ie_result(copy.deepcopy(raw), download=False)
                plan = plan_versions((listed or {}).get("formats"), quality, av1_verdict()[0])
                ask = bool(to_photos and quality["convert"] == "ask" and plan.get("native"))
                if ask:
                    # Kept for the run that brings the answer, so the link is read once.
                    write_json(remembered, dict(ydl.sanitize_info(raw), umdl_url=url, umdl_at=time.time()))
        except Exception as exc:
            log("versions: %s: %s" % (type(exc).__name__, exc))
        if ask:
            log("asking: %s converted, or %s as it is" % (plan["name"], plan["native_name"]))
            raise Stop({"t": "choose", "url": url, "title": titled(title, ctx.get("about", "")),
                        "best": plan["name"], "native": plan["native_name"]})
        chosen = plan.get("take")
        if to_photos and quality["native"]:
            chosen = plan.get("native") or chosen
        if chosen:
            log("version: %s (%s%s)" % (chosen, plan["name"] if chosen == plan["take"] else plan["native_name"],
                                        ", to convert" if plan["converts"] and chosen == plan["take"] and to_photos
                                        else ""))
            opts["format"] = chosen + "/" + opts["format"]

    ui.start("Downloading")
    try:
        if is_playlist:
            run_opts = dict(opts, ignoreerrors="only_download")
            if ctx["items"]:
                run_opts["playlist_items"] = ctx["items"]
            with yt_dlp.YoutubeDL(run_opts) as ydl:
                ydl.download([url])
        else:
            with yt_dlp.YoutubeDL(opts) as ydl:
                try:
                    # Reuse the probe result instead of extracting twice.
                    ydl.process_ie_result(raw, download=True)
                except yt_dlp.utils.DownloadError:
                    raise
                except Exception as exc:
                    log("reuse of probe failed (%s); downloading from scratch" % exc)
                    ydl.download([url])
    except Exception as exc:
        ui.stop_spinner()
        if not media_files(ctx["dir"], ytdlp=True):
            raise EngineError(describe(exc))
        log("yt-dlp stopped early: %s" % exc)
    ui.stop_spinner()
    ctx["failed"] += len(logger.errors)
    files = in_order(media_files(ctx["dir"], ytdlp=True), list(titles))
    if not files:
        raise EngineError(describe("nothing to download"))
    ui.end_progress("Downloaded %d item%s" % (len(files), "" if len(files) == 1 else "s"))
    return files


# -------------------------------------------------------- engine: gallery-dl

def gallery_extractor_name(url):
    """Category of the gallery-dl extractor for this URL, or None."""
    try:
        from gallery_dl import extractor
        found = extractor.find(url)
    except Exception:
        return None
    if found is None:
        return None
    return str(getattr(found, "category", "") or "unknown")


def gallery_run(args, on_line=None):
    """Run the gallery-dl CLI, streaming stdout lines. Returns (code, lines, stderr)."""
    # The gallery-dl command exists only where pip could place scripts on PATH.
    launcher = ["gallery-dl"] if shutil.which("gallery-dl") else ["python", "-m", "gallery_dl"]
    argv = launcher + args
    cmd = " ".join(shlex.quote(a) for a in argv) if IOS else argv
    lines = []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                bufsize=1, universal_newlines=True)
    except Exception as exc:
        return 127, lines, str(exc)
    for line in proc.stdout:
        line = line.rstrip("\n")
        if not line:
            continue
        lines.append(line)
        if on_line:
            on_line(line)
    err = ""
    try:
        err = proc.stderr.read() or ""
    except Exception:
        pass
    code = proc.wait()
    for pipe in (proc.stdout, proc.stderr):
        try:
            pipe.close()
        except Exception:
            pass
    return code, lines, strip_ansi(err)


def gallery_engine(ctx):
    return gallery_attempt(ctx, [])


# Where gallery-dl's description of a link keeps its name, site by site.
TITLE_KEYS = (("pool", "name"), ("album", "title"), ("album", "name"), ("gallery", "title"),
              ("title",), ("search_tags",), ("user", "name"), ("username",), ("author", "name"))


def gallery_listing(text):
    """What "gallery-dl --dump-json" says a link holds:
    ([each file's extension, in order], title, "e621 pool")."""
    messages, rest, read = [], text.strip(), json.JSONDecoder()
    while rest:  # one array for each address it was given
        try:
            more, end = read.raw_decode(rest)
        except ValueError:
            break
        messages += more if isinstance(more, list) else []
        rest = rest[end:].lstrip()
    found, title, where = [], "", ""
    for message in messages:
        if not isinstance(message, list) or len(message) < 2 or not isinstance(message[-1], dict):
            continue
        about = message[-1]
        if message[0] == 3:
            ext = str(about.get("extension") or ext_of(urllib.parse.urlsplit(str(message[1])).path)).lower()
            found.append(ext)
        for keys in TITLE_KEYS if not title else ():
            value = about
            for key in keys:
                value = value.get(key) if isinstance(value, dict) else None
            if isinstance(value, str) and value.strip():
                title = value.strip()
                break
        where = where or " ".join(str(about.get(k) or "") for k in ("category", "subcategory")).strip()
    return found, title, where


def gallery_attempt(ctx, extra, links=None):
    """One gallery-dl run. With `links`, those direct file links are fetched as
    they are: the caller has already counted and trimmed them."""
    listing = os.path.join(ctx["dir"], "urls.txt")
    with open(listing, "w", encoding="utf-8") as handle:
        handle.write("\n".join(links or [ctx["url"]]) + "\n")

    common = ["--input-file", listing, "--retries", "4", "--http-timeout", "30"] + list(extra)
    if have_cookies():
        common += ["--cookies-from-browser", "safari"]

    def last_error(err, fallback):
        errors = [ln for ln in err.splitlines() if "[error]" in ln or "Error" in ln]
        return tidy_error(errors[-1] if errors else (err or fallback))

    threshold = ctx["threshold"]
    if ctx["mode"] == "auto" and not links:
        ui.start("Reading link")
        code, lines, err = gallery_run(["--dump-json", "--range", "1-%d" % (COUNT_CAP + 1)] + common)
        found, title, where = gallery_listing("\n".join(lines))
        if not found:
            ui.fail()
            remove(listing)
            log("gallery-dl could not read the link (exit %s)\n%s" % (code, err[-3000:]))
            raise EngineError(last_error(err, "nothing to download"))
        ui.done(plural(min(len(found), COUNT_CAP), "item") + ("+" if len(found) > COUNT_CAP else ""))
        ctx["title"] = ctx.get("title") or title
        if len(found) > threshold:
            remove(listing)
            ask_how_much(ctx, title, min(len(found), COUNT_CAP), len(found) <= COUNT_CAP,
                         kinds_line(found[:COUNT_CAP]), where)

    # Files keep the time they arrive, not the time they were uploaded.
    args = ["--directory", ctx["dir"], "--no-mtime"] + common
    if ctx["items"] and not links:
        args += ["--range", ctx["items"]]
    seen = {"n": 0}

    def on_line(line):
        seen["n"] += 1
        ui.progress("↓", None, "%d file%s" % (seen["n"], "" if seen["n"] == 1 else "s"))

    ui.start("Downloading")
    code, lines, err = gallery_run(args, on_line)
    ui.stop_spinner()
    remove(listing)
    log("gallery-dl exit %s\n%s" % (code, err[-3000:]))
    # gallery-dl prints each file's path as it finishes: that is the link's order.
    files = in_order(media_files(ctx["dir"]), [os.path.basename(ln.lstrip("# ")) for ln in lines])
    if not files:
        raise EngineError(last_error(err, "nothing to download"))
    ctx["failed"] += len([ln for ln in err.splitlines() if "[error]" in ln])
    ui.end_progress("Downloaded %d item%s" % (len(files), "" if len(files) == 1 else "s"))
    return files


# ------------------------------------------------------------------ Reddit
#
# In October 2026 Reddit closed the data pages (".json") that yt-dlp and
# gallery-dl read, and it answers a-Shell with its block page whatever a-Shell
# asks and however: the tools, curl, and its browser alike. What it does
# answer on the same phone is Shortcuts' own "Get Contents of URL", asked for
#     https://old.reddit.com/api/info.json?id=t3_<post id>
# So for a Reddit link the shortcut fetches that, hands the answer over as the
# file page.b64, and the helper reads the post out of it. The media is then
# fetched by the download tools from Reddit's media hosts.

def is_reddit(url):
    host = hostname(url)
    return host in ("reddit.com", "redd.it") or host.endswith(".reddit.com")


PAGE_FILE = os.path.join(WORKSPACE, "page.b64")
# The Reddit sign-in, for the shortcut to send with its request. A hidden file.
KEY_FILE = os.path.join(WORKSPACE, ".reddit")
REDDIT_COOKIES = ("reddit_session", "token_v2")


def reddit_key(now=None):
    """The Reddit sign-in as a Cookie header, or "" when not signed in.

    This is the one place a cookie's value is read. Reddit answers Shortcuts
    and not a-Shell, so a signed-in request has to be made by the shortcut,
    and the sign-in lives in a-Shell. It goes to reddit.com and nowhere else,
    and is never written to the log."""
    now = now or time.time()
    found = {}
    for domain, name, expires, value in read_cookie_store(values=True) or []:
        domain = domain.lstrip(".")
        if (domain == "reddit.com" or domain.endswith(".reddit.com")) and name in REDDIT_COOKIES \
                and not (expires and expires < now) and re.fullmatch(r"[\x21-\x7e]+", value) \
                and ";" not in value:
            found[name] = value
    if "reddit_session" not in found:
        return ""
    return "; ".join("%s=%s" % (name, found[name]) for name in REDDIT_COOKIES if name in found)


def sync_reddit_key():
    """Keep the hidden file in step with the sign-in: there while signed in to
    Reddit, gone otherwise."""
    key = reddit_key()
    try:
        if not key:
            remove(KEY_FILE)
            return False
        with open(KEY_FILE, "w", encoding="ascii") as handle:
            handle.write(base64.b64encode(key.encode("ascii")).decode("ascii") + "\n")
        os.chmod(KEY_FILE, 0o600)
        return True
    except OSError:
        return False

IMAGE_TYPES = {"image/jpg": "jpg", "image/jpeg": "jpg", "image/png": "png", "image/gif": "gif",
               "image/webp": "webp"}


def reddit_listing(ctx):
    """What the shortcut fetched for this link, as text. It is kept with the
    job, so a job that is resumed does not need it fetched again."""
    kept = os.path.join(ctx["dir"], "reddit.json")
    wanted = str(ctx.get("page") or "")
    try:
        with open(PAGE_FILE, "rb") as handle:
            text = base64.b64decode(handle.read().strip() or b"", validate=False).decode("utf-8", "replace")
    except (OSError, ValueError):
        text = ""
    first = wanted.split(",")[0][3:]
    if text and first and ('"%s"' % first in text or '"children"' not in text):
        # This link's answer, or Reddit's refusal, which names no post.
        try:
            with open(kept, "w", encoding="utf-8") as handle:
                handle.write(text)
        except OSError:
            pass
        return text
    try:
        with open(kept, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def html_text(value):
    """Reddit writes "&amp;" for "&" in titles and links."""
    return html.unescape(str(value or "")).strip()


def reddit_media(thing):
    """The pictures listed in a post's or comment's `media_metadata`, as direct
    links to the originals, in the order the gallery shows them."""
    about = thing.get("media_metadata")
    if not isinstance(about, dict):
        return []
    order = [str(item.get("media_id") or "") for item in ((thing.get("gallery_data") or {}).get("items") or [])
             if isinstance(item, dict)]
    links = []
    for media_id in order or list(about):
        entry = about.get(media_id)
        if not isinstance(entry, dict) or entry.get("status", "valid") != "valid":
            continue
        ext = IMAGE_TYPES.get(str(entry.get("m") or "").lower())
        if entry.get("e") == "AnimatedImage":
            ext = "gif"
        if ext and re.fullmatch(r"[A-Za-z0-9_-]+", media_id):
            links.append("https://i.redd.it/%s.%s" % (media_id, ext))
    return links


def reddit_read(text):
    """What Reddit's answer says about a post's media:
        {"id", "title", "umdl": [kind, value]}
    with kind "video" (a manifest link), "files" (direct links), "link"
    (another site's address) or "none". A comment's own pictures win when the
    link was to a comment."""
    if BLOCKED.search(text[:2000]):
        raise EngineError("Reddit blocked the request.")
    try:
        children = json.loads(text)["data"]["children"]
        things = {str(child["data"].get("name") or ""): child["data"] for child in children
                  if isinstance(child.get("data"), dict)}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise EngineError("Reddit did not show the post.")
    post = next((thing for name, thing in things.items() if name.startswith("t3_")), None)
    comment = next((thing for name, thing in things.items() if name.startswith("t1_")), None)
    if post is None:
        # Removed, private or quarantined: Reddit answers with an empty list.
        raise EngineError("Reddit did not show the post.")
    seen = {"id": str(post.get("id") or ""), "title": html_text(post.get("title")), "umdl": ["none", ""]}
    if comment is not None and reddit_media(comment):
        seen["umdl"] = ["files", reddit_media(comment)]
        return seen
    # A crosspost keeps its media with the post it came from.
    origin = (post.get("crosspost_parent_list") or [None])[0]
    for thing in (post, origin if isinstance(origin, dict) else None):
        if thing is None:
            continue
        link = html_text(thing.get("url_overridden_by_dest") or thing.get("url"))
        clip = ((thing.get("secure_media") or thing.get("media") or {}).get("reddit_video") or {})
        video = re.search(r"https://v\.redd\.it/([A-Za-z0-9]+)",
                          " ".join(str(clip.get(key) or "") for key in ("dash_url", "fallback_url", "hls_url"))
                          + " " + link)
        picture = re.match(r"https://(?:i|preview)\.redd\.it/(?:[^/?]*-v\d+-)?([A-Za-z0-9_-]+\.(?:jpe?g|png|gif|webp))",
                           link)
        if video:
            seen["umdl"] = ["video", "https://v.redd.it/%s/DASHPlaylist.mpd" % video.group(1)]
        elif reddit_media(thing):
            seen["umdl"] = ["files", reddit_media(thing)]
        elif picture:
            seen["umdl"] = ["files", ["https://i.redd.it/" + picture.group(1)]]
        elif re.match(r"https?://", link) and not is_reddit(link):
            seen["umdl"] = ["link", link]
        else:
            continue
        break
    return seen


BROWSER_WAIT = float(os.environ.get("UMDL_BROWSER_WAIT") or 40)


def browser_script(expression, before=""):
    """JavaScript that runs `before`, then reports `expression` as text.

    The value is sent through the channel a-Shell gives page scripts for
    printing, and the script itself evaluates to nothing: on iOS 27.2 jsc
    refuses to hand back even a plain string ("a result of an unsupported
    type").
    """
    return before + '''
(function () {
  var out = "";
  try { out = String(%s); } catch (e) { out = ""; }
  try { window.webkit.messageHandlers.aShell.postMessage("print:" + out + "\\n"); } catch (e) {}
})();
void 0;
''' % expression


def browser_js(name, expression, before=""):
    """Run JavaScript in a-Shell's web view and return one value as text."""
    path = os.path.join(WORKSPACE, "web-%s.js" % name)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(browser_script(expression, before))
        code, out, err = run_cmd(["jsc", path])
    finally:
        remove(path)
    if err.strip():
        log("browser %s: %s" % (name, err.strip()[:200]))
    lines = [line for line in (out or "").splitlines() if line.strip()]
    return lines[-1].strip() if lines else ""


# What a-Shell's web view can decode and encode by itself. WebKit holds the
# permission for VP9 that a-Shell lacks, so this is the one place hardware VP9
# decoding could come from. Asked for Status only; nothing depends on it yet.
CODEC_PROBE = """
window.__umdlCodecs = "";
(async function () {
  if (typeof VideoDecoder === "undefined" || typeof VideoEncoder === "undefined") {
    window.__umdlCodecs = "no WebCodecs"; return;
  }
  var out = [];
  var ask = async function (label, kind, config, how) {
    try {
      var answer = await kind.isConfigSupported(Object.assign({hardwareAcceleration: how}, config));
      out.push(label + " " + (answer && answer.supported ? "yes" : "no"));
    } catch (e) { out.push(label + " error"); }
    window.__umdlCodecs = out.join(", ");
  };
  var vp9 = {codec: "vp09.00.51.08", codedWidth: 3840, codedHeight: 2160};
  var hevc = {codec: "hvc1.1.6.L153.B0", width: 3840, height: 2160, bitrate: 30000000, framerate: 60};
  await ask("VP9 decode in hardware", VideoDecoder, vp9, "prefer-hardware");
  await ask("in software", VideoDecoder, vp9, "prefer-software");
  await ask("HEVC encode in hardware", VideoEncoder, hevc, "prefer-hardware");
})();
"""


def browser_codecs():
    """One line for Status, or nothing when the web view does not answer."""
    try:
        if browser_js("codecs", '"asked"', CODEC_PROBE) != "asked":
            return ""
        time.sleep(min(1.0, BROWSER_WAIT / 40.0))
        return browser_js("codecs", 'window.__umdlCodecs || ""')[:120]
    except Exception:
        return ""


def reddit_post(ctx):
    """The post behind a Reddit link, from what the shortcut fetched."""
    text = reddit_listing(ctx)
    log("reddit: asked for %s, signed in %s, answer %d characters: %s"
        % (ctx.get("page") or "nothing", "yes" if os.path.exists(KEY_FILE) else "no", len(text),
           re.sub(r"\s+", " ", text[:160]) or "none"))
    if not text:
        raise EngineError("Reddit did not show the post.")
    return reddit_read(text)


def reddit_targets(post):
    """Where a Reddit post keeps its media: ("video", manifest link),
    ("files", [direct links]) or ("link", another site's address)."""
    seen = post.get("umdl")
    if isinstance(seen, list) and len(seen) == 2 and seen[0] in ("video", "files", "link") and seen[1]:
        return seen[0], seen[1]
    raise EngineError("No photo or video in this post.")


def reddit_engine(ctx):
    """Reddit: read the post from what the shortcut fetched, then let the
    download tools fetch the media it points to."""
    ui.start("Reading post")
    try:
        post = reddit_post(ctx)
        kind, target = reddit_targets(post)
    except EngineError:
        ui.fail()
        raise
    ui.done()
    title = str(post.get("title") or "")
    log("reddit post %s: %s" % (post.get("id"), kind))
    if kind == "files":
        if ctx["mode"] == "auto" and len(target) > ctx["threshold"]:
            ask_how_much(ctx, title, len(target), True,
                         kinds_line([ext_of(link) for link in target]), "Reddit")
        if ctx["items"]:
            target = [target[n - 1] for n in parse_items(ctx["items"]) if n <= len(target)]
            if not target:
                raise EngineError("Nothing at those numbers.")
        files = gallery_attempt(ctx, [], links=target)
    else:
        there = dict(ctx, url=target, titles={}, title="")
        files = []
        last = None
        for engine in (["ytdlp"] if kind == "video" else plan_engines(target)):
            try:
                files = ENGINES[engine](there)
                if files:
                    break
            except EngineError as exc:
                last = exc
        ctx["failed"] = there["failed"]
        if not files:
            raise last or EngineError("nothing to download")
        if kind == "link":
            ctx["titles"].update(there["titles"])
    if title and kind != "link":
        # Name the files after the post, not after the manifest they came from.
        for path in files:
            ctx["titles"][os.path.basename(path)] = title
    ctx["title"] = title or ctx.get("title") or ""
    return files


ENGINES = {"ytdlp": ytdlp_engine, "gallery": gallery_engine, "reddit": reddit_engine}


# Sites that are not read by the tools' own extractors: (test, what reads them).
SOURCES = ((is_reddit, ["reddit"]),)


def plan_engines(url):
    """Order in which to try the tools for this link."""
    for matches, engines in SOURCES:
        if matches(url):
            return list(engines)
    gallery = gallery_extractor_name(url)
    ytdlp = ytdlp_extractor_name(url)
    if gallery and (prefers_gallery(hostname(url)) or not ytdlp):
        return ["gallery", "ytdlp"]
    if ytdlp and gallery:
        return ["ytdlp", "gallery"]
    # No dedicated extractor anywhere: yt-dlp's generic one scans the page.
    return ["ytdlp"]


# ------------------------------------------------------- making Photos-ready

_INTERMEDIATE = re.compile(r"\.f[0-9A-Za-z_-]+\.[A-Za-z0-9]+$")


def media_files(folder, ytdlp=False):
    """Finished downloads in a job folder, oldest first (playlist order)."""
    found = []
    try:
        names = os.listdir(folder)
    except Exception:
        return found
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or name.startswith("."):
            continue
        if name in ("urls.txt", "job.json", "info.json"):
            continue
        if ext_of(name) in JUNK_EXTS or ".part" in name:
            continue
        # yt-dlp keeps "<id>.f137.mp4" style pieces until it has merged them.
        if ytdlp and _INTERMEDIATE.search(name):
            continue
        try:
            if os.path.getsize(path) == 0:
                continue
        except Exception:
            continue
        found.append(path)
    found.sort(key=lambda p: (os.path.getmtime(p), p))
    return found


# How an HDR picture's colours are to be read: the field as ffprobe reports
# it, its name in ffmpeg's "setparams" filter, and the values passed on.
# Carried across a conversion, or an HDR video comes out washed out. They are
# set on the frames, by a filter: newer ffmpeg takes the encoder's colour
# settings from the frames and ignores the same thing given as an option.
# Only these values: ffprobe and ffmpeg do not share a name for every other
# one ("gbr" is one such).
COLOUR_TAGS = (("color_primaries", "color_primaries", ("bt2020",)),
               ("color_transfer", "color_trc", ("smpte2084", "arib-std-b67")),
               ("color_space", "colorspace", ("bt2020nc", "bt2020c")))
HDR_TRANSFERS = COLOUR_TAGS[1][2]


def probe_media(path):
    """What a media file holds, via ffprobe: codecs, picture size, frame rate,
    bit depth and bitrates. "ok" is False when the file could not be read."""
    info = {"v": None, "a": None, "tag": "", "bitrate": 0, "vbitrate": 0, "width": 0, "height": 0,
            "fps": 0, "pix_fmt": "", "seconds": 0.0, "colour": [], "hdr": False, "ok": False}
    code, out, err = run_cmd(["ffprobe", "-v", "error", "-print_format", "json",
                              "-show_streams", "-show_format", path])
    data = None
    if code == 0 and out.strip().startswith("{"):
        try:
            data = json.loads(out)
        except Exception:
            data = None
    if data is not None:
        info["ok"] = True
        for stream in data.get("streams") or []:
            kind = stream.get("codec_type")
            # Cover art shows up as a video stream; it is not one.
            if kind == "video" and not (stream.get("disposition") or {}).get("attached_pic"):
                if info["v"] is None:
                    info["v"] = (stream.get("codec_name") or "").lower()
                    info["tag"] = (stream.get("codec_tag_string") or "").lower()
                    info["width"] = to_int(stream.get("width"), 0)
                    info["height"] = to_int(stream.get("height"), 0)
                    info["pix_fmt"] = str(stream.get("pix_fmt") or "")
                    info["vbitrate"] = to_int(stream.get("bit_rate"), 0)
                    tags = ["%s=%s" % (name, stream[field]) for field, name, passed_on in COLOUR_TAGS
                            if stream.get(field) in passed_on]
                    info["colour"] = ["-vf", "setparams=" + ":".join(tags)] if tags else []
                    info["hdr"] = str(stream.get("color_transfer")) in HDR_TRANSFERS
                    rate = str(stream.get("avg_frame_rate") or stream.get("r_frame_rate") or "")
                    top, _, bottom = rate.partition("/")
                    try:
                        info["fps"] = float(top) / float(bottom or 1)
                    except (ValueError, ZeroDivisionError):
                        info["fps"] = 0
            elif kind == "audio" and info["a"] is None:
                info["a"] = (stream.get("codec_name") or "").lower()
        info["bitrate"] = to_int((data.get("format") or {}).get("bit_rate"), 0)
        try:
            info["seconds"] = float((data.get("format") or {}).get("duration") or 0)
        except (TypeError, ValueError):
            info["seconds"] = 0.0
        return info
    # No ffprobe: read the stream summary ffmpeg prints for any input.
    code, out, err = run_cmd(["ffmpeg", "-hide_banner", "-i", path])
    text = out + err
    video = re.search(r"Stream #\S+ Video: (\w+)(?: \([^)]*\))? \((\w+) /", text)
    plain = re.search(r"Stream #\S+ Video: (\w+)", text)
    audio = re.search(r"Stream #\S+ Audio: (\w+)", text)
    if plain or audio:
        info["ok"] = True
        info["v"] = plain.group(1).lower() if plain else None
        info["tag"] = video.group(2).lower() if video else ""
        info["a"] = audio.group(1).lower() if audio else None
        rate = re.search(r"bitrate: (\d+) kb/s", text)
        info["bitrate"] = int(rate.group(1)) * 1000 if rate else 0
        size = re.search(r"Video: [^\n]*?(\d{2,5})x(\d{2,5})", text)
        if size:
            info["width"], info["height"] = int(size.group(1)), int(size.group(2))
        fps = re.search(r"([\d.]+) fps", text)
        info["fps"] = float(fps.group(1)) if fps else 0
    return info


def tier(width, height):
    """The resolution's usual name: 3840x1920 is "2160p", as is 3840x2160.
    A picture is named after the 16:9 frame it fills, not its shorter side."""
    short, long = sorted((width or 0, height or 0))
    if not short:
        return ""
    lines = max(short, int(round(long * 9 / 16.0)))
    for standard in (4320, 2160, 1440, 1080, 720, 480, 360, 240, 144):
        if abs(lines - standard) <= standard * 0.04:
            return "%dp" % standard
    return "%dp" % lines


def describe_size(info):
    """"2160p60 HDR" for a file that has been probed."""
    size = tier(info["width"], info["height"])
    if size and info["fps"] > 40:
        size += "%d" % round(info["fps"])
    return " ".join(x for x in (size, "HDR" if info.get("hdr") else "") if x)


def describe_media(info):
    """"2160p60 HDR VP9 + Opus" for a file that has been probed."""
    text = " ".join(x for x in (describe_size(info), codec_name(info["v"])) if x)
    return text + (" + " + codec_name(info["a"]) if info["a"] else "")


_FFMPEG_HAS = {}


def ffmpeg_has(listing):
    """What this ffmpeg was built with: the names under "-encoders",
    "-decoders" or "-hwaccels". Asked once."""
    if listing not in _FFMPEG_HAS:
        code, out, err = run_cmd(["ffmpeg", "-hide_banner", listing])
        _FFMPEG_HAS[listing] = (set(out.split()) if listing == "-hwaccels"
                                else set(re.findall(r"(?m)^\s*[VAS][A-Z.]{5}\s+(\S+)", out)))
    return _FFMPEG_HAS[listing]


def encoders():
    return ffmpeg_has("-encoders")


def decode_args():
    """Options that ask the device's hardware to read the picture, when this
    ffmpeg can ask at all. For a codec the hardware does not read (VP9 on an
    iPhone), ffmpeg carries on with its own decoder."""
    return ["-hwaccel", "videotoolbox"] if "videotoolbox" in ffmpeg_has("-hwaccels") else []


# Bits per second that keep a picture of this height clean at 30 frames a second
# in HEVC. Used only as a floor, and only when the encoder cannot be asked for
# a quality level directly.
BITRATE_FLOOR = ((2160, 24000000), (1440, 14000000), (1080, 8000000), (720, 5000000), (0, 2500000))


# A hardware encoder needs more bits than the encoder a site used to keep the
# same picture: how many more, by the codec being converted from.
HEADROOM = {"av1": 1.6, "vp9": 1.3}


def conversion_attempts(info, have):
    """Ways to re-encode a video for Photos, best first. Each is (codec name,
    ffmpeg arguments).

    The picture keeps its size and frame rate. HEVC from the device's own
    encoder comes first: it holds 4K, 60 frames a second and 10-bit colour, and
    Photos plays it everywhere. It is given a bitrate well above the source's,
    because on iOS that encoder cannot be asked for a quality level (ffmpeg
    refuses "-q:v" there; seen on a device). H.264 and the software encoder
    follow for an ffmpeg built without the first choice.
    """
    side = min(info["width"], info["height"]) or info["height"] or info["width"]
    floor = next(rate for height, rate in BITRATE_FLOOR if side >= height)
    if info["fps"] > 40:
        floor = int(floor * 1.5)
    source = info["vbitrate"] or info["bitrate"]
    rate = int(min(80000000, max(floor, source * HEADROOM.get(info["v"], 1.1))))
    deep = "10" in info["pix_fmt"]
    attempts = []
    if not have or "hevc_videotoolbox" in have:
        attempts.append(("HEVC", ["-c:v", "hevc_videotoolbox", "-tag:v", "hvc1"] + (
            ["-profile:v", "main10", "-pix_fmt", "p010le"] if deep else ["-pix_fmt", "yuv420p"])
            + ["-b:v", str(rate)]))
    if not have or "h264_videotoolbox" in have:
        attempts.append(("H.264", ["-c:v", "h264_videotoolbox", "-profile:v", "high",
                                   "-b:v", str(int(rate * 1.6)), "-pix_fmt", "yuv420p"]))
    if not have or "libx264" in have:
        attempts.append(("H.264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
                                   "-pix_fmt", "yuv420p"]))
    return attempts


def ffmpeg(args, target, seconds=0):
    """Run ffmpeg. With the length of the video in `seconds`, the step being
    shown counts up in per cent while it runs."""
    base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    remove(target)
    notes = target + ".progress"
    code, out, err = 1, "", ""
    if seconds > 0:
        # ffmpeg writes its position to a file, which is read from here. Nothing
        # depends on reading a running command's output, which a-Shell may not allow.
        label, stop, began = ui._label, threading.Event(), time.time()

        def watch():
            while not stop.wait(0.5):
                try:
                    with open(notes, "rb") as handle:
                        handle.seek(max(0, os.path.getsize(notes) - 600))
                        found = re.findall(r"out_time_(?:us|ms)=(\d+)", handle.read().decode("ascii", "replace"))
                except OSError:
                    continue
                if found:
                    part = min(0.99, int(found[-1]) / 1e6 / seconds)
                    spent = time.time() - began
                    # Time left, once there is enough behind it to go by.
                    left = human_eta(spent / part * (1 - part)) if part >= 0.03 and spent >= 5 else ""
                    ui._label = "%s  %d%%%s" % (label, int(part * 100), "  " + left if left else "")

        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        try:
            code, out, err = run_cmd(base + ["-progress", notes, "-nostats"] + args + [target])
        finally:
            stop.set()
            watcher.join(timeout=2)
            ui._label = label
            remove(notes)
    else:
        code, out, err = run_cmd(base + args + [target])
    good = code == 0 and os.path.exists(target) and os.path.getsize(target) > 0
    if not good:
        log("ffmpeg failed (%s): %s" % (code, (err or out)[-800:]))
        remove(target)
    return good


def inspect(path):
    """What a download is: ("image", None), ("video", what ffprobe found) or
    ("other", None) for sound, archives and anything else Photos has no place for."""
    ext = ext_of(path)
    if ext in IMAGE_EXTS:
        return "image", None
    if ext not in VIDEO_EXTS:
        return "other", None
    info = probe_media(path)
    if not info["ok"] or not info["v"]:
        return "other", None
    return "video", info


def replace_with(path, made):
    """Put the new file in the original's place: 001.webm becomes 001.mp4."""
    final = os.path.splitext(path)[0] + ".mp4"
    remove(path)
    try:
        os.replace(made, final)
    except OSError:
        return made
    return final


def repack(path, info):
    """The same picture in an MP4 wrapper, without re-encoding it. Sound Photos
    plays is copied too; other sound becomes AAC. Returns the new path or None."""
    target = os.path.splitext(path)[0] + "_photos.mp4"
    audio_ok = info["a"] is None or info["a"] in PHOTOS_ACODECS
    args = ["-i", path, "-c:v", "copy"] + (["-tag:v", "hvc1"] if info["v"] == "hevc" else [])
    args += (["-c:a", "copy"] if audio_ok else ["-c:a", "aac", "-b:a", "256k"])
    args += ["-map", "0:v:0", "-map", "0:a:0?", "-movflags", "+faststart"]
    ui.start("Repacking")
    if ffmpeg(args, target):
        ui.done()
        return replace_with(path, target)
    ui.fail()
    return None


FOURCC = {"av1": "av01", "vp9": "vp09", "vp8": "vp08", "h264": "avc1", "hevc": "hvc1"}


def hardware_converts(info):
    """Whether the chip both reads this picture and writes the new one. When
    it does not, the conversion runs at a fraction of the speed."""
    fourcc = FOURCC.get(info["v"], "")
    forced = os.environ.get("UMDL_TEST_HARDWARE")
    if forced is not None:
        return fourcc in forced.split(",")
    return bool(fourcc and decode_args() and hardware_decodes(fourcc)
                and {"hevc_videotoolbox", "h264_videotoolbox"} & set(encoders()))


def convert(path, info, notes, slow="go"):
    """Re-encode the picture for Photos, same size and frame rate. Each
    conversion is noted as "VP9 → HEVC". Returns the new path or None.

    `slow` is what to do when the hardware cannot do it, or has just failed:
    "go" converts in software, and "ask" stops the job with the question."""
    target = os.path.splitext(path)[0] + "_photos.mp4"
    audio_ok = info["a"] is None or info["a"] in PHOTOS_ACODECS
    tail = (["-c:a", "copy"] if audio_ok else ["-c:a", "aac", "-b:a", "256k"])
    tail += ["-map", "0:v:0", "-map", "0:a:0?", "-movflags", "+faststart"]
    source = describe_media(info)
    started, showing = time.time(), False
    # Hardware reads the picture where it can; the plain way is the second try.
    readers = [decode_args(), []] if decode_args() else [[]]
    hard = hardware_converts(info)
    for turn, reader in enumerate(readers):
        if (turn or not hard) and slow != "go":
            if showing:
                ui.fail("hardware failed")
            log("conversion: hardware %s for %s" % ("failed" if turn else "unavailable", source))
            if slow == "ask":
                raise Stop({"t": "slow", "what": describe_size(info)})
            return None
        if not showing:
            ui.start("Converting %s" % source)
            showing = True
        for codec, video_args in conversion_attempts(info, encoders()):
            video_args = video_args + info.get("colour", [])
            if ffmpeg(reader + ["-i", path] + video_args + tail, target, info.get("seconds") or 0):
                ui.done(codec)
                log("converted %s to %s in %d s with %s"
                    % (source, codec, time.time() - started, " ".join(reader + video_args)))
                notes.append("%s → %s" % (codec_name(info["v"]), codec))
                return replace_with(path, target)
    ui.fail("kept the original in Files")
    return None


# ------------------------------------------------- saving straight to Photos
#
# a-Shell is allowed to add to the Photos library, so the helper can save a
# file itself, from inside a-Shell, through the system's own interface
# (PhotoKit, reached with ctypes). Nothing then has to travel through
# Shortcuts: no size limit, the file keeps a proper name, and its date is the
# day it was downloaded. Photos is also the judge of what it can play: a file
# is offered as it is, and converted only if Photos says no.
#
# None of this can be run anywhere but on a device, so each step's name is
# written to a file before it is taken. If a-Shell stops in the middle, the
# next run finds the name, says so, and keeps files in Files until the helper
# changes or Update tools is run. That is the only other place a file can end.

GUARD_FILE = os.path.join(WORKSPACE, "photos.step")


class Refused(Exception):
    """Photos would not take the file."""


class Library:
    """What saving needs from Photos. `add_once` is the part that differs."""

    album = ""

    def where(self):
        return self.album

    def add(self, path, name):
        """Add one photo or video under `name`, dated now. Raises Refused."""
        guard("add " + name[:60])
        try:
            try:
                self.add_once(path, name)
            except Refused as no:
                if not self.where():
                    raise
                # Was it the file that was refused, or the album?
                album, self.album = self.album, ""
                try:
                    self.add_once(path, name)
                except Refused:
                    self.album = album  # the file: the album is still good for the next one
                    raise no
                log("photos: the album was refused (%s); saving to the library" % no)
        finally:
            guard(None)


class PhotosLibrary(Library):
    ADD_ONLY, READ_WRITE = 1, 2

    def __init__(self, album):
        import ctypes
        self.c = ctypes
        self.objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        ctypes.CDLL("/System/Library/Frameworks/Photos.framework/Photos")
        self.objc.objc_getClass.restype = ctypes.c_void_p
        self.objc.objc_getClass.argtypes = [ctypes.c_char_p]
        self.objc.sel_registerName.restype = ctypes.c_void_p
        self.objc.sel_registerName.argtypes = [ctypes.c_char_p]
        self.objc.objc_autoreleasePoolPush.restype = ctypes.c_void_p
        self.objc.objc_autoreleasePoolPop.argtypes = [ctypes.c_void_p]
        self.album = album if album and album != "Recents" else ""
        self.level = self.ADD_ONLY
        self.collection = None
        self.keep = []  # blocks and their callbacks must outlive the calls that use them

    # -- talking to Objective-C

    def cls(self, name):
        found = self.objc.objc_getClass(name.encode("ascii"))
        if not found:
            raise RuntimeError("no class " + name)
        return found

    def send(self, target, selector, *args, returns="object", types=()):
        c = self.c
        restype = c.c_void_p if returns == "object" else returns
        call = c.CFUNCTYPE(restype, c.c_void_p, c.c_void_p, *types)(("objc_msgSend", self.objc))
        return call(target, self.objc.sel_registerName(selector.encode("ascii")), *args)

    def text(self, value):
        return self.send(self.cls("NSString"), "stringWithUTF8String:", value.encode("utf-8"),
                         types=(self.c.c_char_p,))

    def python(self, ns_string):
        if not ns_string:
            return ""
        raw = self.send(ns_string, "UTF8String", returns=self.c.c_char_p)
        return raw.decode("utf-8", "replace") if raw else ""

    def block(self, function, *types):
        """An Objective-C block that calls a Python function."""
        c = self.c

        class Descriptor(c.Structure):
            _fields_ = [("reserved", c.c_ulong), ("size", c.c_ulong)]

        class Literal(c.Structure):
            _fields_ = [("isa", c.c_void_p), ("flags", c.c_int), ("reserved", c.c_int),
                        ("invoke", c.c_void_p), ("descriptor", c.c_void_p)]

        invoke = c.CFUNCTYPE(None, c.c_void_p, *types)(function)
        descriptor = Descriptor(0, c.sizeof(Literal))
        isa = c.addressof(c.c_void_p.in_dll(c.CDLL(None), "_NSConcreteGlobalBlock"))
        literal = Literal(isa, 1 << 28, 0, c.cast(invoke, c.c_void_p).value, c.addressof(descriptor))
        self.keep += [invoke, descriptor, literal]
        return c.addressof(literal)

    # -- permission and album

    def status(self):
        return self.send(self.cls("PHPhotoLibrary"), "authorizationStatusForAccessLevel:", self.level,
                         returns=self.c.c_long, types=(self.c.c_long,))

    def ask(self):
        answered = threading.Event()

        def done(_block, _status):
            answered.set()

        self.send(self.cls("PHPhotoLibrary"), "requestAuthorizationForAccessLevel:handler:",
                  self.level, self.block(done, self.c.c_long),
                  returns=None, types=(self.c.c_long, self.c.c_void_p))
        answered.wait(180)
        return self.status()

    def permitted(self):
        """True once the owner has allowed this. 3 is allowed, 4 allowed for chosen photos."""
        state = self.status()
        if state == 0:
            ui.start("Photos access")
            state = self.ask()
            ui.done() if state in (3, 4) else ui.fail("not allowed")
        return state in (3, 4)

    def find_album(self):
        if not self.album or self.level != self.READ_WRITE:
            return None
        c = self.c
        found = self.send(self.cls("PHAssetCollection"), "fetchAssetCollectionsWithType:subtype:options:",
                          1, 2, None, types=(c.c_long, c.c_long, c.c_void_p))
        count = self.send(found, "count", returns=c.c_ulong) if found else 0
        for index in range(count):
            album = self.send(found, "objectAtIndex:", index, types=(c.c_ulong,))
            if self.python(self.send(album, "localizedTitle")) == self.album:
                return self.send(album, "retain")
        return None

    def where(self):
        return self.album if self.level == self.READ_WRITE and self.album else ""

    # -- adding a file

    def add_once(self, path, name):
        c = self.c
        pool = self.objc.objc_autoreleasePoolPush()
        try:
            kind = 1 if ext_of(path) in IMAGE_EXTS else 2
            link = self.send(self.cls("NSURL"), "fileURLWithPath:", self.text(path), types=(c.c_void_p,))
            original = self.text(name)
            now = self.send(self.cls("NSDate"), "date")
            title = self.text(self.album) if self.where() else None
            trouble = []

            def changes(_block):
                try:
                    request = self.send(self.cls("PHAssetCreationRequest"), "creationRequestForAsset")
                    options = self.send(self.send(self.cls("PHAssetResourceCreationOptions"), "alloc"), "init")
                    self.send(options, "setOriginalFilename:", original, returns=None, types=(c.c_void_p,))
                    self.send(request, "addResourceWithType:fileURL:options:", kind, link, options,
                              returns=None, types=(c.c_long, c.c_void_p, c.c_void_p))
                    self.send(request, "setCreationDate:", now, returns=None, types=(c.c_void_p,))
                    if title:
                        if self.collection:
                            album = self.send(self.cls("PHAssetCollectionChangeRequest"),
                                              "changeRequestForAssetCollection:", self.collection,
                                              types=(c.c_void_p,))
                        else:
                            album = self.send(self.cls("PHAssetCollectionChangeRequest"),
                                              "creationRequestForAssetCollectionWithTitle:", title,
                                              types=(c.c_void_p,))
                        placeholder = self.send(request, "placeholderForCreatedAsset")
                        if album and placeholder:
                            self.send(album, "addAssets:",
                                      self.send(self.cls("NSArray"), "arrayWithObject:", placeholder,
                                                types=(c.c_void_p,)),
                                      returns=None, types=(c.c_void_p,))
                except Exception as exc:  # nothing may escape into the system's thread
                    trouble.append("%s: %s" % (type(exc).__name__, exc))

            error = c.c_void_p()
            library = self.send(self.cls("PHPhotoLibrary"), "sharedPhotoLibrary")
            done = self.send(library, "performChangesAndWait:error:", self.block(changes), c.byref(error),
                             returns=c.c_bool, types=(c.c_void_p, c.c_void_p))
            if trouble:
                raise Refused(trouble[0])
            if not done:
                reason = self.python(self.send(error, "localizedDescription")) if error.value else ""
                raise Refused(reason or "Photos gave no reason")
            if title and not self.collection:
                self.collection = self.find_album()  # just created: use it for the next file
        finally:
            self.objc.objc_autoreleasePoolPop(pool)


class TestLibrary(Library):
    """Stands in for Photos in the tests: a folder, and a list of what it "plays"."""

    def __init__(self, folder, album):
        self.folder = folder
        self.album = album if album and album != "Recents" else ""
        self.plays = set((os.environ.get("UMDL_TEST_PHOTOS_PLAYS") or "h264,hevc").split(","))

    def add_once(self, path, name):
        if ext_of(path) not in IMAGE_EXTS:
            info = probe_media(path)
            if ext_of(path) not in PHOTOS_CONTAINERS or info["v"] not in self.plays:
                raise Refused("unsupported format")
        target = os.path.join(self.folder, self.album or "Library")
        os.makedirs(target, exist_ok=True)
        shutil.copyfile(path, os.path.join(target, name))
        with open(os.path.join(self.folder, "added.txt"), "a", encoding="utf-8") as handle:
            handle.write("%s\t%s\t%s\t%d\n" % (self.album or "Library", name, time.strftime("%Y-%m-%d"),
                                                os.path.getsize(path)))


def guard(step):
    """Note the step about to be taken, or clear the note with None."""
    if step is None:
        remove(GUARD_FILE)
        return
    with open(GUARD_FILE, "w", encoding="utf-8") as handle:
        handle.write(step)


def open_library(album):
    """Photos, and if it cannot be used, the reason in a sentence."""
    folder = os.environ.get("UMDL_TEST_PHOTOS")
    if folder:
        if os.environ.get("UMDL_TEST_PHOTOS_REFUSED"):
            return None, "a-Shell has no Photos access. Allow it in Settings › a-Shell › Photos."
        return TestLibrary(folder, album), ""
    if not IOS:
        return None, "Photos can only be reached on an iPhone or iPad."
    state = read_json(STATE_FILE, {})
    if os.path.exists(GUARD_FILE):
        with open(GUARD_FILE, "r", encoding="utf-8") as handle:
            state["photos_off"] = {"step": handle.read().strip()[:80], "helper": HELPER_VERSION}
        write_json(STATE_FILE, state)
        guard(None)
    off = state.get("photos_off") or {}
    if off.get("helper") == HELPER_VERSION:
        return None, ("Saving to Photos stopped a-Shell last time (at \"%s\"). "
                      "Run Update tools to try again." % off.get("step"))
    try:
        guard("load")
        library = PhotosLibrary(album)
        pool = library.objc.objc_autoreleasePoolPush()
        try:
            guard("permission")
            bundle = library.send(library.cls("NSBundle"), "mainBundle")

            def declared(key):
                return bool(library.send(bundle, "objectForInfoDictionaryKey:", library.text(key),
                                         types=(library.c.c_void_p,)))

            if not declared("NSPhotoLibraryAddUsageDescription"):
                return None, "This version of a-Shell cannot add to Photos."
            if library.album and declared("NSPhotoLibraryUsageDescription"):
                library.level = library.READ_WRITE  # an album needs more than "add only"
            if not library.permitted():
                library.level = library.ADD_ONLY
                if not library.permitted():
                    return None, "a-Shell has no Photos access. Allow it in Settings › a-Shell › Photos."
            guard("album")
            library.collection = library.find_album()
        finally:
            library.objc.objc_autoreleasePoolPop(pool)
        log("photos: %s" % ("album " + library.where() if library.where() else "library, no album"))
        return library, ""
    except Exception as exc:
        log("photos: %s: %s" % (type(exc).__name__, exc))
        return None, "Photos unavailable (%s)." % type(exc).__name__
    finally:
        guard(None)


def unique_path(folder, name):
    stem, ext = os.path.splitext(name)
    candidate = os.path.join(folder, name)
    n = 2
    while os.path.exists(candidate):
        candidate = os.path.join(folder, "%s (%d)%s" % (stem, n, ext))
        n += 1
    return candidate


def stage(ctx, files):
    """Give each download a working name that is safe for any command, and the
    name it will carry in Photos: its title, or the name it was uploaded under."""
    out_dir = os.path.join(ctx["dir"], "out")
    remove(out_dir)
    os.makedirs(out_dir)
    items, used = [], set()
    for index, original in enumerate(files, 1):
        base = os.path.basename(original)
        title = safe_title(ctx["titles"].get(base) or ctx["titles"].get(title_key(base)) or "",
                           os.path.splitext(base)[0])
        stem, copy_number = title, 1
        while stem.lower() in used:
            copy_number += 1
            stem = "%s %d" % (title, copy_number)
        used.add(stem.lower())
        # Recognisable in the Files app, and nothing for ffmpeg to trip on.
        slug = re.sub(r"[^A-Za-z0-9]+", "-", stem).strip("-")[:40]
        staged = os.path.join(out_dir, "%03d%s.%s" % (index, "-" + slug if slug else "",
                                                     ext_of(original) or "bin"))
        os.replace(original, staged)
        items.append({"path": staged, "stem": stem, "state": "waiting"})
    return items


def place(ctx, item, library):
    """Get one file into Photos: as it is if Photos takes it, converted if it
    does not. Returns "saved", or "kept" when it has to stay in Files."""
    path = item["path"]
    kind, info = inspect(path)
    if kind == "other" or library is None:
        return "kept"

    def named(file_path):
        return "%s.%s" % (item["stem"], ext_of(file_path) or "bin")

    def now_at(new_path):
        item["path"] = new_path
        ctx["checkpoint"]()  # an interrupted run carries on from this file
        return new_path

    setting = (ctx.get("quality") or {}).get("convert", "yes")
    mislabelled = kind == "video" and info["v"] == "hevc" and info["tag"] != "hvc1"
    # Never keeps a file exactly as the site gave it unless a new wrapper is
    # all Photos needs.
    rewrap = setting != "no" or (kind == "video" and info["v"] in PHOTOS_VCODECS)
    if kind == "video" and rewrap and (ext_of(path) not in PHOTOS_CONTAINERS or mislabelled):
        path = now_at(repack(path, info) or path)  # the wrapper only; the picture is untouched
    try:
        library.add(path, named(path))
        return "saved"
    except Refused as no:
        log("Photos would not take %s as it is: %s" % (named(path), no))
    if kind == "video" and setting == "no":
        log("conversion: off, kept in Files")
    elif kind == "video":
        slow = ctx.get("slow", "go")
        if setting == "ask" and slow == "ask" and hardware_converts(info):
            # Ask means ask: nothing is converted before the owner has said so.
            # Without the hardware, convert() asks the same thing its own way.
            raise Stop({"t": "choose", "best": describe_size(info), "native": ""})
        converted = convert(path, info, ctx["converted"], slow)
        if converted:
            path = now_at(converted)
            try:
                library.add(path, named(path))
                return "saved"
            except Refused as no:
                log("Photos would not take %s converted either: %s" % (named(path), no))
    return "kept"


def summary(saved, album, converted, kept, failed, reason="", dest="photos"):
    """The notification: where it went, then anything out of the ordinary."""
    if dest == "files" and not saved:
        # Everything went to Files. With some already in Photos, the lines
        # below count each place.
        saved, kept, where = kept, 0, "Files"
    else:
        where = album or "Photos"
    lines = ["Not saved to Photos." if not saved
             else "Saved to %s." % where if saved == 1
             else "%d saved to %s." % (saved, where)]
    if converted:
        lines.append("Converted %s." % converted[0] if len(converted) == 1
                     else "%d converted." % len(converted))
    if kept:
        lines.append("%d kept in Files." % kept)
    if failed:
        lines.append("%d failed." % failed)
    if reason:
        lines.append(reason)
    return "\n".join(lines)


# ------------------------------------------------------------------ commands

# One download is one job, and a job is in one state at a time. A state does
# one thing, writes what it learned into the job, and names the state that
# follows. The job is saved after every step, in its folder under
# a-Shell > UMDL > Working, so a run that is interrupted, by iOS or by you,
# carries on from the last step and downloads nothing twice.

KEEP_JOBS_FOR = 3 * DAY


class Stop(Exception):
    """The job cannot go on by itself. `reply` is what the shortcut is told."""

    def __init__(self, reply):
        Exception.__init__(self, reply.get("t"))
        self.reply = reply


def clean_jobs(keep):
    """Drop what other downloads left behind long enough ago, and the working
    files of versions before 1.6, which nothing reads any more."""
    for name in ("jobs", "pending"):
        remove(os.path.join(WORKSPACE, name))
    try:
        names = os.listdir(JOBS_DIR)
    except Exception:
        return
    for name in names:
        path = os.path.join(JOBS_DIR, name)
        try:
            stale = time.time() - os.path.getmtime(path) > KEEP_JOBS_FOR
        except OSError:
            stale = True
        if name != keep and stale:
            remove(path)


def load_job(folder, url):
    """The job for this link: the one left unfinished, or a new one."""
    job = read_json(os.path.join(folder, "job.json"), {})
    waiting = [i for i in job.get("items") or [] if i.get("state") == "waiting"]
    if (job.get("url") == url and job.get("state") == "save" and waiting
            and all(os.path.exists(i.get("path") or "") for i in waiting)):
        return job
    return {"url": url, "state": "fetch", "title": "", "failed": 0, "items": [], "converted": []}


def state_fetch(job, ctx):
    """Download. Next: save."""
    remove(os.path.join(ctx["dir"], "out"))
    url = ctx["url"]
    files, errors = [], []
    for engine in plan_engines(url):
        try:
            files = ENGINES[engine](ctx)
            if files:
                break
        except Stop:
            raise  # a tool has a question; the answer comes back as a new run
        except EngineError as exc:
            errors.append(str(exc))
            log("%s could not do it: %s" % (engine, exc))
        except KeyboardInterrupt:
            raise
        except Exception as exc:
            errors.append(tidy_error(str(exc)))
            log("%s crashed:\n%s" % (engine, traceback.format_exc()))
    if not files:
        # The first tool's message is the relevant one; the fallback's is noise.
        message = errors[0] if errors else "Nothing to download at that link."
        kind = classify_error(" ".join(errors))
        if kind == "auth" and signed_in(hostname(url), read_cookie_store()):
            kind = "unknown"  # signing in is not what is missing; do not send the user to do it again
        raise Stop({"t": "error", "kind": kind, "msg": message, "url": url})
    job["items"] = stage(ctx, files)
    job["title"] = ctx.get("title") or ""
    job["about"] = ctx.get("about") or ""
    job["failed"] = ctx["failed"]
    return "save"


def state_save(job, ctx):
    """Put each file where it belongs: Photos, or Files. Next: done."""
    to_files = ctx["quality"]["dest"] == "files"
    library, reason = (None, "") if to_files else open_library(ctx["album"])
    if reason:
        log("photos: " + reason)
    else:
        ui.start("Saving to Files" if to_files else "Saving to Photos")
    for item in job["items"]:
        if item["state"] != "waiting":
            continue
        try:
            outcome = "kept" if to_files else place(ctx, item, library)
        except Stop as stop:
            # A question about this file. What is already saved stays saved.
            stop.reply.update(url=ctx["url"], title=titled(job["title"], job.get("about", "")))
            raise
        except Exception as exc:
            # Whatever went wrong in there, this file is not lost.
            log("photos: %s: %s" % (type(exc).__name__, exc))
            library, reason, outcome = None, "Photos unavailable (%s)." % type(exc).__name__, "kept"
        if outcome == "kept":
            os.makedirs(SAVED_DIR, exist_ok=True)
            target = unique_path(SAVED_DIR, "%s.%s" % (item["stem"], ext_of(item["path"]) or "bin"))
            shutil.move(item["path"], target)
        item["state"] = outcome
        ctx["checkpoint"]()
    saved = len([i for i in job["items"] if i["state"] == "saved"])
    if library or to_files:
        ui._label = "Saving to Files" if to_files else "Saving to Photos"
        count = len(job["items"]) if to_files else saved
        ui.done("%d item%s" % (count, "" if count == 1 else "s"))
    job["album"] = library.where() if library else ""
    job["reason"] = reason if len(job["items"]) > saved else ""
    return "done"


MACHINE = {"fetch": state_fetch, "save": state_save}


def cmd_run(payload, blob):
    url = clean_url(str(payload.get("url") or ""))
    if not url:
        return callback(payload, {"t": "error", "kind": "nolink", "msg": "No web link.", "url": ""})
    cfg = payload["cfg"]
    mode = str(payload.get("mode") or "auto")
    threshold = max(1, to_int(cfg.get("threshold"), 10))
    # "pick" names items by number: "1" for the first, or what was typed, like "1-3, 5".
    items = items_spec(parse_items(payload.get("items"))) if mode == "pick" else ""
    if mode == "pick" and not items:
        return callback(payload, {"t": "error", "kind": "unknown", "url": url,
                                  "msg": "No items in \"%s\". Use numbers and ranges: 1-3, 5"
                                         % str(payload.get("items") or "")[:30]})

    os.makedirs(JOBS_DIR, exist_ok=True)
    name = job_id_for(url)
    folder = os.path.join(JOBS_DIR, name)
    clean_jobs(name)
    os.makedirs(folder, exist_ok=True)
    job = load_job(folder, url)
    remove(LOG_FILE)
    log("UMDL %s  %s  mode=%s%s" % (HELPER_VERSION, url, mode, " items=" + items if items else ""))
    with open(LAST_FILE, "w", encoding="utf-8") as handle:
        handle.write(blob.strip())

    ui.header(hostname(url) or "download")
    state = read_json(STATE_FILE, {})
    latest = None
    if job["state"] == "fetch":
        try:
            ensure_tools(state, force=truthy(payload.get("force_update")))
        except InstallError as exc:
            return callback(payload, {"t": "error", "kind": "install", "msg": str(exc), "url": url})
        latest = check_project_updates(state, str(payload.get("v") or "0"))
        try:
            write_json(STATE_FILE, state)
        except Exception:
            pass
    else:
        log("carrying on: %d file%s already downloaded" % (len(job["items"]), "" if len(job["items"]) == 1 else "s"))
        ui.write("  Carrying on from the last run.\n")

    quality = settings_from(cfg, str(payload.get("convert") or ""))
    log("settings: " + ", ".join("%s %s" % pair for pair in sorted(quality.items())))
    # Converting without the hardware is slow. With Conversion on Ask that is a
    # question, answered in `soft`; with any other setting it just goes ahead.
    soft = str(payload.get("soft") or "")
    slow = "ask" if soft != "yes" and settings_from(cfg)["convert"] == "ask" else "go"
    ctx = {
        "slow": slow, "page": str(payload.get("page") or ""),
        "url": url, "dir": folder, "mode": mode, "items": items, "threshold": threshold,
        "quality": quality, "album": str(cfg.get("album") or "Recents"),
        "titles": {}, "title": job["title"], "about": job.get("about", ""), "failed": job["failed"], "converted": job["converted"],
        "checkpoint": lambda: write_json(os.path.join(folder, "job.json"), job),
    }
    while job["state"] in MACHINE:
        log("state: " + job["state"])
        try:
            job["state"] = MACHINE[job["state"]](job, ctx)
        except Stop as stop:
            if stop.reply.get("t") == "error":
                state = read_json(STATE_FILE, {})
                state["last_run"] = {"at": time.time(), "result": "failed (%s)" % stop.reply.get("kind")}
                write_json(STATE_FILE, state)
            return callback(payload, stop.reply)
        ctx["checkpoint"]()

    saved = len([i for i in job["items"] if i["state"] == "saved"])
    kept = len(job["items"]) - saved
    log("state: done. %d in Photos, %d in Files" % (saved, kept))
    shutil.rmtree(folder, ignore_errors=True)
    state = read_json(STATE_FILE, {})
    state["last_run"] = {"at": time.time(), "result": "saved %d, kept %d" % (saved, kept)}
    updates = suggested_updates(state) if not os.environ.get("UMDL_SKIP_UPDATES") else ""
    write_json(STATE_FILE, state)
    # What "When finished: open it" opens: Photos, or the folder in the Files app.
    shown = "photos-redirect://" if saved else "shareddocuments://" + urllib.parse.quote(SAVED_DIR)
    result = {"t": "done", "title": safe_title(job["title"], "")[:60], "open": shown,
              "msg": summary(saved, job.get("album") or "", job["converted"], kept, job["failed"],
                             job.get("reason") or "", quality["dest"])}
    if latest:
        result["upv"] = latest["v"]
        result["upurl"] = latest["url"]
    if updates:
        result["ups"] = updates
    ui.write("\n  %s\n" % ui.c("92", "Finished. Returning to Shortcuts."))
    return callback(payload, result)


def cmd_setup(payload):
    """First run with nothing to download: install the tools and report."""
    ui.header("setting up")
    state = read_json(STATE_FILE, {})
    try:
        ensure_tools(state)
    except InstallError as exc:
        return callback(payload, {"t": "error", "kind": "install", "msg": str(exc), "url": ""})
    write_json(STATE_FILE, state)
    return callback(payload, {"t": "setup", "url": "", "ver": tool_versions()})


def describe_versions(versions):
    order = ("helper", "yt-dlp", "gallery-dl", "ffmpeg", "python")
    return "\n".join("%s  %s" % (key, versions.get(key, "?")) for key in order)


def cmd_update(payload):
    ui.header("updating tools")
    state = read_json(STATE_FILE, {})
    try:
        ok = ensure_tools(state, force=True)
    except InstallError as exc:
        return callback(payload, {"t": "error", "kind": "install", "msg": str(exc), "url": ""})
    check_project_updates(state, str(payload.get("v") or "0"), force=True)
    state.pop("photos_off", None)  # an update is also the way to try saving from a-Shell again
    state.pop("av1_refused", None)  # written by 1.6 only
    write_json(STATE_FILE, state)
    versions = tool_versions()
    # This helper keeps running to the end of the update. What will run next
    # time is whatever is in the file now.
    try:
        with open(os.path.abspath(__file__), "r", encoding="utf-8") as handle:
            found = re.search(r'^HELPER_VERSION = "([^"]+)"', handle.read(), re.M)
        versions["helper"] = found.group(1) if found else HELPER_VERSION
    except OSError:
        pass
    title = "Tools updated" if ok else "Update failed"
    return callback(payload, {"t": "info", "title": title, "msg": describe_versions(versions)})


def folder_size(path):
    total = 0
    for root, _, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def human_size(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return ("%d %s" if unit == "bytes" or size >= 10 else "%.1f %s") % (size, unit)
        size /= 1000.0


def status_text(payload):
    """Everything worth knowing when something is not working, as plain text."""
    versions = tool_versions()
    state = read_json(STATE_FILE, {})
    lines = ["UMDL %s, helper %s" % (payload.get("v") or "?", HELPER_VERSION)]
    app = os.environ.get("APPNAME")
    if app:
        lines.append("%s %s (%s)" % (app, os.environ.get("APPVERSION", "?"),
                                     os.environ.get("APPBUILDNUMBER", "?")))
    lines.append("Python %s" % versions["python"])
    lines.append("yt-dlp %s" % versions["yt-dlp"])
    lines.append("gallery-dl %s" % versions["gallery-dl"])
    lines.append("ffmpeg %s" % versions["ffmpeg"])
    usable = [name for name in ("hevc_videotoolbox", "h264_videotoolbox", "libx264") if name in encoders()]
    lines.append("Converts with: %s" % (", ".join(usable) if usable else "no encoder found"))
    lines.append("AV1: " + av1_verdict()[1])
    in_browser = browser_codecs()
    if in_browser:
        lines.append("Web view: " + in_browser)
    checked = float(state.get("tools_checked", 0) or 0)
    lines.append("Tools updated: %s" % (time.strftime("%d %b %H:%M", time.localtime(checked))
                                             if checked > DAY else "never"))

    lines += ["", "Sign-ins"] + sign_in_lines(read_cookie_store())

    lines += ["", "Storage"]
    lines.append("Working files: %s" % human_size(folder_size(JOBS_DIR)))
    try:
        saved = len(os.listdir(SAVED_DIR))
    except OSError:
        saved = 0
    lines.append("In Files: %d" % saved)
    unfinished = len([n for n in (os.listdir(JOBS_DIR) if os.path.isdir(JOBS_DIR) else [])
                      if os.path.exists(os.path.join(JOBS_DIR, n, "job.json"))])
    lines.append("Unfinished: %s" % (unfinished or "none"))
    try:
        lines.append("Free space: %s" % human_size(shutil.disk_usage(WORKSPACE).free))
    except Exception:
        pass

    lines += ["", "Checks"]
    lines.append("Tools: %s" % ("ready" if not missing_tools() else "missing"))
    lines.append("GitHub: %s" % ("reachable" if fetch_text(RAW_BASE + "/version.json") else "not reachable"))
    last = state.get("last_run") or {}
    if last.get("at"):
        lines.append("Last download: %s, %s" % (
            time.strftime("%d %b %H:%M", time.localtime(float(last["at"]))), last.get("result", "")))
    else:
        lines.append("Last download: none yet")
    return "\n".join(lines)


def cmd_status(payload):
    ui.header("status")
    ui.start("Checking")
    text = status_text(payload)
    ui.done()
    return callback(payload, {"t": "status", "msg": text})


def cmd_signin(payload):
    """Open a site's sign-in page in a-Shell's browser, wait until the sign-in
    is stored, and tell the shortcut. The browser keeps its cookies where both
    download tools read them, so nothing else has to be copied."""
    url = clean_url(str(payload.get("url") or ""))
    host = hostname(url)
    if not host:
        return callback(payload, {"t": "info", "title": "Sign in",
                                  "msg": "Not a web address."})
    entry = site_for(host)
    label = entry[0] if entry else base_domain(host)
    page = entry[3] if entry else url
    ui.header("sign in to " + label)
    if signed_in(host, read_cookie_store()):
        return callback(payload, {
            "t": "info", "title": "Already signed in to " + label,
            "msg": "To switch accounts, sign out first (Settings › Reset)."})
    ui.write("  Sign in on the next page. UMDL returns by itself.\n\n")
    run_cmd(["internalbrowser", page])
    ui.start("Waiting for %s sign-in" % label)
    deadline = time.time() + SIGNIN_WAIT
    found = False
    while time.time() < deadline:
        if signed_in(host, read_cookie_store()):
            found = True
            break
        time.sleep(min(2.0, max(0.05, SIGNIN_WAIT / 20.0)))
    if found:
        ui.done()
        log("signed in to " + label)
        sync_reddit_key()
        return callback(payload, {
            "t": "info", "title": "Signed in to " + label,
            "msg": "Used for %s links from now on." % label})
    ui.fail("not confirmed")
    return callback(payload, {
        "t": "info", "title": "Sign-in not confirmed",
        "msg": "No %s sign-in within %d minutes. Status shows whether it was saved. "
               "Some sites block in-app browsers." % (label, max(1, SIGNIN_WAIT // 60))})


def forget_sign_ins():
    """Remove what the download tools use to act as the signed-in user: a-Shell's
    cookie store, and the tools' own caches, where gallery-dl keeps tokens."""
    remove(SAFARI_COOKIES)
    remove(KEY_FILE)
    for folder in (os.path.join(HOME, ".cache", "gallery-dl"), os.path.join(HOME, ".cache", "yt-dlp"),
                   os.path.join(HOME, "Library", "Caches", "yt-dlp")):
        shutil.rmtree(folder, ignore_errors=True)
    return not os.path.exists(SAFARI_COOKIES)


def cmd_logout(payload):
    """Sign out of every site."""
    ui.header("signing out")
    ui.start("Signing out")
    gone = forget_sign_ins()
    ui.done()
    return callback(payload, {
        "t": "info",
        "title": "Signed out" if gone else "Could not sign out",
        "msg": "All sign-ins removed." if gone else "Open a-Shell and retry."})


def cmd_reset(payload):
    """Remove everything UMDL put into a-Shell: its folder, the download tools
    and the sign-ins. Files the user keeps in a-Shell for other purposes are
    not touched."""
    ui.header("resetting")
    ui.start("Removing tools")
    for command in pip_commands():
        code, out, err = run_cmd(command + ["uninstall", "-y"] + list(REQUIRED_TOOLS) + OPTIONAL_TOOLS)
        if code == 0:
            break
    ui.done()
    ui.start("Removing files")
    forget_sign_ins()
    shutil.rmtree(WORKSPACE, ignore_errors=True)
    ui.done()
    return callback(payload, {
        "t": "info", "title": "Reset",
        "msg": "Files, tools and sign-ins removed from a-Shell. Run UMDL to set up again."})


def main(argv):
    if len(argv) < 3:
        OUT.write(__doc__ + "\n")
        return 2
    command, blob = argv[1], argv[2]
    try:
        payload = decode_payload(blob)
    except Exception as exc:
        OUT.write("UMDL: unreadable payload (%s)\n" % exc)
        return 2
    os.makedirs(WORKSPACE, exist_ok=True)
    if IOS:
        try:
            subprocess.run("hideKeyboard")
        except Exception:
            pass
    use_site_dirs(read_json(STATE_FILE, {}).get("site_dirs"))
    commands = ("run", "setup", "update", "status", "signin", "logout", "reset")
    if command not in commands or to_int(payload.get("p"), PROTOCOL) != PROTOCOL:
        # A shortcut from another version is talking to this helper. `newer`
        # says which of the two is behind, so the shortcut can offer the cure:
        # fetch the helper again, or get a newer shortcut.
        theirs = to_int(payload.get("p"), 0)
        callback(payload, {"t": "error", "kind": "outdated", "url": str(payload.get("url") or ""),
                           "newer": "helper" if theirs < PROTOCOL else "shortcut",
                           "msg": "The shortcut and its helper are different versions."})
        return 2
    sync_reddit_key()
    try:
        if command == "run":
            cmd_run(payload, blob)
        elif command == "setup":
            cmd_setup(payload)
        elif command == "update":
            cmd_update(payload)
        elif command == "status":
            cmd_status(payload)
        elif command == "reset":
            cmd_reset(payload)
        elif command == "signin":
            cmd_signin(payload)
        elif command == "logout":
            cmd_logout(payload)
    except KeyboardInterrupt:
        ui.stop_spinner()
        OUT.write("\n  Stopped. Resume from the UMDL menu.\n" if command == "run" else "\n  Cancelled.\n")
        return 130
    except Exception as exc:
        # Never strand the user in the terminal: always report back.
        ui.stop_spinner()
        log(traceback.format_exc())
        callback(payload, {"t": "error", "kind": "unknown",
                           "msg": tidy_error("%s: %s" % (type(exc).__name__, exc)),
                           "url": clean_url(str(payload.get("url") or ""))})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

from .metadata import normalize_artist
from .models import SearchResult, SongInput

INSTRUMENTAL_QUERIES = (
    "{artist} {title} instrumental",
    '"{artist}" "{title}" instrumental',
    "{artist} {title} karaoke",
    "{artist} {title} instrumental version",
    "{artist} {title} minus one",
    "{title} instrumental",
    "{title} karaoke",
    "{title} backing track",
    "{title} minus one",
    "{title} off vocal",
)

# Strongest single hint wins; these are deliberately conservative to keep
# covers, tutorials, and unrelated "instrumental" tracks out of the queue.
HINT_WEIGHTS = (
    ("instrumental", 35),
    ("karaoke", 32),
    ("backing track", 32),
    ("no vocals", 26),
    ("no vocal", 24),
    ("without vocals", 26),
    ("off vocal", 25),
    ("off-vocal", 25),
    ("minus one", 22),
    ("伴奏", 25),
    ("オフボーカル", 25),
)

# Single words match whole title tokens; phrases match the folded title.
# "remix"/"live"/"acoustic"/"mix" are handled as version qualifiers below so
# genuine remix instrumentals survive and added versions are rejected.
REJECT_TERMS = (
    "cover",
    "covers",
    "reaction",
    "tutorial",
    "lesson",
    "how to play",
    "piano version",
    "piano karaoke",
    "piano vers",
    "guitar version",
    "bass version",
    "drum version",
    "mashup",
    "medley",
    "slowed",
    "nightcore",
    "8d audio",
    "1 hour",
    "loop",
    "bass backing",
    "bass only",
    "guitar backing",
    "guitar only",
    "drum backing",
    "drum only",
    "drums backing",
    "drums only",
    "drumless",
    "lead guitar",
    "partial stem",
    "vocals backing",
    "vocal backing",
    "vocals only",
    "vocal only",
    "acapella",
    "a cappella",
    "isolated vocal",
    "tribute",
    "type beat",
)

# Qualifiers that name a different recording of the same song. A candidate
# carrying one the request does not name is rejected; when the request names
# them (e.g. "Flame (Roosevelt Remix)") their tokens are required and extra
# version keywords are rejected.
VERSION_KEYWORDS = frozenset(
    {
        "remix",
        "rmx",
        "mix",
        "edit",
        "bootleg",
        "mashup",
        "medley",
        "live",
        "acoustic",
        "unplugged",
        "vip",
        "dub",
        "extended",
        "radio",
        "slowed",
        "sped",
        "nightcore",
        "reverb",
        "8d",
    }
)
# "(Original Mix)" / "(Studio Mix)" / "(Instrumental Mix)" name the plain or
# instrumental release, not another edit.
_NEUTRAL_VERSION_TOKENS = frozenset(
    {
        "original",
        "album",
        "single",
        "studio",
        "official",
        "version",
        "mix",
        "instrumental",
        "karaoke",
        "backing",
        "track",
        "no",
        "vocals",
        "vocal",
        "off",
        "minus",
        "one",
    }
)
_NEUTRAL_VERSION_KEYWORDS = frozenset({"mix"})

_CREDIT_WORDS = frozenset({"feat", "ft", "featuring", "with"})

# A karaoke/soundalike release is not the artist's own recording even when it
# sits on a Topic/VEVO channel, so these title phrases cancel the channel
# conflict check.
_KARAOKE_TITLE_PHRASES = (
    "karaoke",
    "in the style of",
    "made popular by",
    "originally performed",
    "as made famous",
)
_KARAOKE_CHANNEL_WORDS = (
    "karaoke",
    "sing along",
    "singalong",
    "backing track",
    "minus",
    "off vocal",
    "acapella",
    "a cappella",
)
_INSTRUMENTAL_CHANNEL_WORDS = ("instrumental",)

# Tokens that make a title segment a descriptor/uploader slot rather than a
# foreign artist credit ("Karaoke", "Official Video", "Remix", ...).
_SLOT_STOP_WORDS = frozenset(
    {
        "instrumental",
        "instrumentals",
        "inst",
        "karaoke",
        "backing",
        "back",
        "track",
        "tracks",
        "vocals",
        "vocal",
        "voices",
        "minus",
        "off",
        "acapella",
        "cappella",
        "official",
        "video",
        "audio",
        "lyric",
        "lyrics",
        "visualizer",
        "visualiser",
        "hd",
        "hq",
        "4k",
        "1080p",
        "720p",
        "remaster",
        "remastered",
        "mv",
        "sub",
        "subtitles",
        "subtitle",
        "color",
        "coded",
        "version",
        "quality",
        "screen",
        "clean",
        "explicit",
        "stereo",
        "mono",
        "bgv",
        "full",
        "topic",
        "vevo",
        "channel",
        "records",
        "music",
        "entertainment",
        "studio",
        "studios",
        "productions",
        "label",
        "tv",
        "song",
        "songs",
        "original",
        "prod",
        "produced",
        "with",
        "by",
        "feat",
        "ft",
        "featuring",
        "remake",
        "ver",
        "ost",
        "soundtrack",
        "uncensored",
        "bonus",
        "album",
        "single",
        "deluxe",
        "edition",
        "english",
        "korean",
        "japanese",
        "spanish",
        "french",
        "german",
        "portuguese",
        "italian",
        "chinese",
        "mandarin",
        "cantonese",
        "hindi",
        "tagalog",
        "indonesia",
        "malay",
        "vietnamese",
        "thai",
        "russian",
        "arabic",
        "turkish",
        "dutch",
        "swedish",
        "polish",
        "filipino",
        "brazilian",
    }
) | VERSION_KEYWORDS

TITLE_MATCH_WEIGHT = 25.0
DURATION_WEIGHT = 35.0
DURATION_SLACK_SEC = 25.0
DURATION_SLACK_RATIO = 0.20
ARTIST_TITLE_WEIGHT = 14.0
ARTIST_CHANNEL_WEIGHT = 8.0
ARTIST_DESCRIPTION_WEIGHT = 2.0
ARTIST_CREDIT_WEIGHT = 2.0
CHANNEL_TRUST_WEIGHT = 2.0
POPULARITY_WEIGHT = 30.0

MAX_CREDIT_SLOT_TOKENS = 5
MAX_ARTIST_DESCRIPTION_TOKENS = 5
MAX_DESCRIPTION_ARTIST_WORDS = (
    "song",
    "official",
    "album",
    "cover",
    "producer",
    "prod",
    "written",
    "label",
    "year",
    "genre",
    "lyrics",
    "video",
    "http",
)

_APOSTROPHE_RE = re.compile(r"['\u2019\u02bc`]")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_BRACKET_RE = re.compile(
    r"\(([^()]*)\)|\[([^\[\]]*)\]|【([^【】]*)】|（([^（）]*)）|\{([^{}]*)\}|〔([^〔〕]*)〕"
)
_BRACKETS = {"(": ")", "[": "]", "{": "}", "【": "】", "（": "）", "〔": "〕"}
_CLOSERS = frozenset(_BRACKETS.values())
_FREE_SEPARATORS = "\u2013\u2014\u2022\u00b7|:/\u2022~,"
_TITLE_CREDIT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+(.+)$", re.I)
_ARTIST_CREDIT_TAIL = re.compile(r"\s+(?:feat\.?|ft\.?|featuring|with)\s+(.+)$", re.I)
_TOPIC_SUFFIX = re.compile(r"\s*[-\u2013\u2014]\s*topic\s*$", re.I)
_VEVO_SUFFIX = re.compile(r"\s*vevo\s*$", re.I)
_ARTIST_FIELD_RE = re.compile(r"\bartist\s*[:\uff1a]\s*([^\n|;\u2022]+)", re.I)
_ARTIST_FIELD_STOPS = re.compile(
    r"\s+(?:song|songs|official|album|cover|producer|produced|prod|written|label|year|genre|lyrics|video|http\S*)\b.*$",
    re.I,
)


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _APOSTROPHE_RE.sub("", stripped.lower())


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(_TOKEN_RE.findall(_fold(text)))


def _name_tokens(text: str) -> frozenset[str]:
    """Tokens of an artist/channel name: drop articles and 1-char fragments."""
    toks = list(_tokens(text))
    if toks and toks[0] == "the":
        toks = toks[1:]
    toks = [t for t in toks if t not in {"and", "of"}] or toks
    long = [t for t in toks if len(t) >= 2] or toks
    return frozenset(long)


def _significant(tokens: frozenset[str] | set[str]) -> frozenset[str]:
    long = {t for t in tokens if len(t) >= 3}
    return frozenset(long or set(tokens))


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", _fold(text))


def _scan_title(text: str) -> tuple[list[str], list[str]]:
    """Split a title into top-level segments and bracket contents.

    Bracketed text is removed from the segments so "(KARAOKE)" does not hide a
    foreign credit in "Brandon Flowers (KARAOKE)". Dashes split only when
    surrounded by spaces; en/em dashes, bullets, pipes, colons and slashes
    split anywhere outside brackets.
    """
    segments: list[str] = []
    brackets: list[str] = []
    buf: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        closer = _BRACKETS.get(ch)
        if closer is not None:
            j = text.find(closer, i + 1)
            if j == -1:
                buf.append(ch)
                i += 1
                continue
            brackets.append(text[i + 1 : j])
            buf.append(" ")
            i = j + 1
            continue
        if ch in _CLOSERS:
            i += 1
            continue
        if ch == "-":
            segments.append("".join(buf))
            buf = []
            i += 1
            continue
        if ch in _FREE_SEPARATORS:
            segments.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    segments.append("".join(buf))
    return [" ".join(s.split()) for s in segments if s.strip()], brackets


def _neutral_version_block(tokens: set[str], keywords: set[str]) -> bool:
    return keywords <= _NEUTRAL_VERSION_KEYWORDS and tokens <= _NEUTRAL_VERSION_TOKENS


def _version_blocks(brackets: list[str]) -> tuple[set[str], set[str]]:
    tokens: set[str] = set()
    keywords: set[str] = set()
    for inner in brackets:
        inner_tokens = set(_tokens(inner))
        found = inner_tokens & VERSION_KEYWORDS
        if found and not _neutral_version_block(inner_tokens, found):
            tokens |= inner_tokens
            keywords |= found
    return tokens, keywords


@dataclass(frozen=True)
class SongIdentity:
    artist_tokens: frozenset[str]
    artist_credit_tokens: frozenset[str]
    title_tokens: frozenset[str]
    title_all_tokens: frozenset[str]
    version_tokens: frozenset[str]
    version_keywords: frozenset[str]
    title_compact: str


@dataclass(frozen=True)
class CandidateIdentity:
    title_tokens: frozenset[str]
    title_compact: str
    channel_tokens: frozenset[str]
    description_tokens: frozenset[str]
    description_artist_tokens: frozenset[str]
    credit_slots: tuple[frozenset[str], ...]
    version_tokens: frozenset[str]
    version_keywords: frozenset[str]
    channel_artist_tokens: frozenset[str]
    channel_is_artist_channel: bool
    channel_is_verified: bool
    channel_is_karaoke: bool
    channel_is_instrumental: bool


@dataclass(frozen=True)
class ArtistSignals:
    title_recall: float
    credit_recall: float
    channel_recall: float
    description_recall: float
    conflict: str | None


@dataclass(frozen=True)
class CandidateEvaluation:
    score: float | None
    reason: str


def build_queries(artist: str, title: str) -> list[str]:
    artist = artist.strip()
    title = title.strip()
    out: list[str] = []
    seen: set[str] = set()
    for template in INSTRUMENTAL_QUERIES:
        if "{artist}" in template and not artist:
            continue
        query = " ".join(template.format(artist=artist, title=title).split())
        key = query.lower()
        if query and key not in seen:
            seen.add(key)
            out.append(query)
    return out


def song_identity(artist: str, title: str) -> SongIdentity:
    artist_clean, featured = _split_artist_credit(normalize_artist(artist))
    artist_tokens = _name_tokens(artist_clean)
    credit_tokens = set(_name_tokens(featured)) if featured else set()

    cleaned = title
    credit_match = _TITLE_CREDIT_TAIL.search(cleaned)
    if credit_match:
        credit_tokens.update(_name_tokens(credit_match.group(1)))
        cleaned = cleaned[: credit_match.start()]
    cleaned, bracket_credits = _strip_bracket_credits(cleaned)
    credit_tokens.update(bracket_credits)
    credit_tokens -= artist_tokens

    _, brackets = _scan_title(cleaned)
    version_tokens, version_keywords = _version_blocks(brackets)
    all_title_tokens = set(_tokens(cleaned))
    return SongIdentity(
        artist_tokens=artist_tokens,
        artist_credit_tokens=frozenset(credit_tokens),
        title_tokens=_significant(all_title_tokens),
        title_all_tokens=frozenset(all_title_tokens),
        version_tokens=frozenset(version_tokens),
        version_keywords=frozenset(version_keywords),
        title_compact=_compact(cleaned),
    )


def _split_artist_credit(artist: str) -> tuple[str, str]:
    match = _ARTIST_CREDIT_TAIL.search(artist)
    if match:
        return artist[: match.start()], match.group(1)
    return artist, ""


def _strip_bracket_credits(title: str) -> tuple[str, set[str]]:
    credits: set[str] = set()

    def replace(match: re.Match[str]) -> str:
        inner = next(group for group in match.groups() if group is not None)
        toks = _tokens(inner)
        if toks and toks[0] in _CREDIT_WORDS:
            credits.update(_name_tokens(" ".join(toks[1:])))
            return " "
        return match.group(0)

    return _BRACKET_RE.sub(replace, title), credits


def _misspelling(a: str, b: str) -> bool:
    """True for a one-letter edit in a name of 5+ characters ("Caesers"/"Caesars")."""
    if a == b:
        return True
    if len(a) < 5 or len(b) < 5 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(1 for x, y in zip(a, b) if x != y) <= 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = j = 0
    skipped = False
    while i < len(short) and j < len(long_):
        if short[i] == long_[j]:
            i += 1
            j += 1
            continue
        if skipped:
            return False
        skipped = True
        j += 1
    return True


def _artist_hits(tokens, artist_tokens: frozenset[str]) -> frozenset[str]:
    hits = set(tokens & artist_tokens)
    if hits or not artist_tokens:
        return frozenset(hits)
    for token in tokens:
        for artist_token in artist_tokens:
            if artist_token not in hits and _misspelling(token, artist_token):
                hits.add(artist_token)
    return frozenset(hits)


def _matches_artist(tokens, artist_tokens: frozenset[str]) -> bool:
    """At least half the artist's name appears in the token set."""
    if not artist_tokens:
        return False
    hits = _artist_hits(tokens, artist_tokens)
    return len(hits) * 2 >= len(artist_tokens)


def _description_artist_tokens(description: str) -> frozenset[str]:
    match = _ARTIST_FIELD_RE.search(description or "")
    if not match:
        return frozenset()
    value = _ARTIST_FIELD_STOPS.sub("", match.group(1)).strip(" -–—:|,")
    toks = list(_tokens(value))[:MAX_ARTIST_DESCRIPTION_TOKENS]
    return frozenset(toks)


def candidate_identity(candidate: SearchResult) -> CandidateIdentity:
    title = candidate.title or ""
    channel = candidate.channel or ""
    description = candidate.description or ""
    segments, brackets = _scan_title(title)
    title_tokens = frozenset(_tokens(title))
    version_tokens, version_keywords = _version_blocks(brackets)

    channel_tokens = _name_tokens(normalize_artist(channel))
    folded_channel = _fold(channel)
    is_topic = bool(_TOPIC_SUFFIX.search(channel.strip()))
    is_vevo = bool(_VEVO_SUFFIX.search(channel.strip()))
    is_artist_channel = is_topic or is_vevo
    channel_artist_tokens = _name_tokens(normalize_artist(channel)) if is_artist_channel else frozenset()
    channel_karaoke = any(word in folded_channel for word in _KARAOKE_CHANNEL_WORDS)
    channel_instrumental = any(word in folded_channel for word in _INSTRUMENTAL_CHANNEL_WORDS)

    credit_slots: list[frozenset[str]] = []
    for segment in segments:
        toks = {tok for tok in _tokens(segment) if len(tok) >= 2 or tok.isdigit()}
        if not toks:
            continue
        if toks & _SLOT_STOP_WORDS:
            # A descriptor around a foreign name ("Black Pumas karaoke") still
            # names that artist; a lone brand word ("Rare Karaoke") does not.
            name_tokens = {
                tok for tok in toks if tok not in _SLOT_STOP_WORDS and not tok.isdigit()
            }
            if len(name_tokens) < 2:
                continue
            slot = frozenset(name_tokens)
        else:
            if all(tok.isdigit() for tok in toks):
                continue
            slot = frozenset(toks)
        if len(slot) > MAX_CREDIT_SLOT_TOKENS:
            continue
        if slot & channel_tokens:
            continue
        credit_slots.append(slot)
    for inner in brackets:
        toks = {tok for tok in _tokens(inner) if len(tok) >= 2 or tok.isdigit()}
        # "(Cosmo Sheldrake)" is an artist credit; "(Karaoke Version)" or
        # "(Acid Jazz Version)" is a descriptor and carries a stop word.
        if not toks or toks & _SLOT_STOP_WORDS or all(tok.isdigit() for tok in toks):
            continue
        slot = frozenset(toks)
        if len(slot) > MAX_CREDIT_SLOT_TOKENS or slot & channel_tokens:
            continue
        credit_slots.append(slot)

    return CandidateIdentity(
        title_tokens=title_tokens,
        title_compact=_compact(title),
        channel_tokens=channel_tokens,
        description_tokens=frozenset(_tokens(description)),
        description_artist_tokens=_description_artist_tokens(description),
        credit_slots=tuple(credit_slots),
        version_tokens=frozenset(version_tokens),
        version_keywords=frozenset(version_keywords),
        channel_artist_tokens=channel_artist_tokens,
        channel_is_artist_channel=is_artist_channel,
        channel_is_verified=bool(candidate.channel_is_verified),
        channel_is_karaoke=channel_karaoke,
        channel_is_instrumental=channel_instrumental,
    )


def _title_coverage(song: SongIdentity, cand: CandidateIdentity) -> float:
    if not song.title_tokens:
        # CJK and other untokenizable titles: fall back to a substring check.
        return 1.0 if song.title_compact and song.title_compact in cand.title_compact else 0.0
    found = len(song.title_tokens & cand.title_tokens)
    return found / len(song.title_tokens)


def _has_reject_term(folded_title: str, cand: CandidateIdentity, song: SongIdentity) -> str | None:
    exempt = song.title_tokens | song.artist_tokens
    for term in REJECT_TERMS:
        if term in exempt or term in song.title_compact:
            continue
        if term.isascii() and term.isalnum():
            if term in cand.title_tokens:
                return term
        elif term in folded_title:
            return term
    return None


def artist_signals(song: SongIdentity, cand: CandidateIdentity) -> ArtistSignals:
    artist = song.artist_tokens
    if not artist:
        return ArtistSignals(0.0, 0.0, 0.0, 0.0, None)
    title_hits = _artist_hits(cand.title_tokens, artist)
    title_recall = len(title_hits) / len(artist)
    credit_hits = (
        _artist_hits(cand.title_tokens, song.artist_credit_tokens)
        if song.artist_credit_tokens
        else frozenset()
    )
    credit_recall = (
        len(credit_hits) / len(song.artist_credit_tokens) if song.artist_credit_tokens else 0.0
    )
    channel_hits = _artist_hits(cand.channel_tokens, artist)
    channel_recall = len(channel_hits) / len(artist)
    owner_hits = (
        _artist_hits(cand.channel_artist_tokens, artist)
        if cand.channel_artist_tokens
        else frozenset()
    )
    if len(owner_hits) * 2 >= len(artist):
        channel_recall = 1.0
    description_recall = len(_artist_hits(cand.description_tokens, artist)) / len(artist)

    title_confirms = len(title_hits) * 2 >= len(artist)
    if song.artist_credit_tokens and len(credit_hits) * 2 >= len(song.artist_credit_tokens):
        title_confirms = True
    channel_confirms = channel_recall >= 0.5
    artist_evidence = title_confirms or channel_confirms

    conflict: str | None = None
    foreign_slots = [
        slot
        for slot in cand.credit_slots
        if slot
        and not _matches_artist(slot, artist)
        and not _matches_artist(slot, song.artist_credit_tokens)
        and not (slot & song.title_all_tokens)
    ]
    if foreign_slots and not artist_evidence:
        conflict = "artist_credit:" + " ".join(sorted(foreign_slots[0]))
    else:
        karaoke_phrase = any(phrase in cand.title_compact for phrase in _KARAOKE_TITLE_PHRASES)
        if (
            conflict is None
            and cand.channel_is_artist_channel
            and not cand.channel_is_karaoke
            and cand.channel_artist_tokens
            and not _matches_artist(cand.channel_artist_tokens, artist)
            and not _matches_artist(cand.channel_artist_tokens, song.artist_credit_tokens)
            and not karaoke_phrase
        ):
            conflict = "artist_channel:" + " ".join(sorted(cand.channel_artist_tokens))
        desc_artist = cand.description_artist_tokens
        if (
            conflict is None
            and desc_artist
            and not _matches_artist(desc_artist, artist)
            and not _matches_artist(desc_artist, song.artist_credit_tokens)
            and not artist_evidence
            and description_recall == 0.0
            and "various" not in desc_artist
            and "karaoke" not in desc_artist
        ):
            conflict = "description_artist:" + " ".join(sorted(desc_artist))
        if (
            conflict is None
            and cand.channel_is_verified
            and not cand.channel_is_karaoke
            and not cand.channel_is_instrumental
            and not artist_evidence
        ):
            # A verified channel is an official brand/artist identity; when the
            # title names no requested artist, the upload belongs to someone else.
            conflict = "verified_channel:" + " ".join(sorted(cand.channel_tokens))
    return ArtistSignals(
        title_recall=title_recall,
        credit_recall=credit_recall,
        channel_recall=channel_recall,
        description_recall=description_recall,
        conflict=conflict,
    )


def _popularity_score(view_count: int) -> float:
    if view_count <= 0:
        return 0.0
    return POPULARITY_WEIGHT * min(1.0, math.log10(1 + view_count) / 6.0)


def explain_candidate(candidate: SearchResult, original: SongInput) -> CandidateEvaluation:
    if candidate.video_id == original.video_id:
        return CandidateEvaluation(None, "original")
    if candidate.duration_sec <= 0 or original.duration_sec <= 0:
        return CandidateEvaluation(None, "no_duration")

    song = song_identity(original.artist, original.title)
    cand = candidate_identity(candidate)
    folded_title = _fold(candidate.title)

    rejected = _has_reject_term(folded_title, cand, song)
    if rejected is not None:
        return CandidateEvaluation(None, f"reject_term:{rejected}")

    hint = max((weight for term, weight in HINT_WEIGHTS if term in folded_title), default=0)
    if hint == 0:
        return CandidateEvaluation(None, "no_hint")

    delta = abs(candidate.duration_sec - original.duration_sec)
    if delta > DURATION_SLACK_SEC and delta > DURATION_SLACK_RATIO * original.duration_sec:
        return CandidateEvaluation(None, "duration_outlier")

    coverage = _title_coverage(song, cand)
    if coverage < 1.0:
        missing = sorted(song.title_tokens - cand.title_tokens)
        return CandidateEvaluation(None, "title_missing:" + ",".join(missing[:4]))

    if song.version_tokens - cand.title_tokens:
        return CandidateEvaluation(None, "version_missing")
    extra_versions = cand.version_keywords - song.version_keywords
    if extra_versions:
        return CandidateEvaluation(None, "version_conflict:" + ",".join(sorted(extra_versions)))

    signals = artist_signals(song, cand)
    if signals.conflict is not None:
        return CandidateEvaluation(None, signals.conflict)

    duration_score = max(0.0, DURATION_WEIGHT - 1.5 * delta)
    artist_score = (
        ARTIST_TITLE_WEIGHT * signals.title_recall
        + ARTIST_CHANNEL_WEIGHT * signals.channel_recall
        + ARTIST_DESCRIPTION_WEIGHT * signals.description_recall
        + ARTIST_CREDIT_WEIGHT * signals.credit_recall
    )
    channel_trust = 0.0
    if cand.channel_is_karaoke or cand.channel_is_instrumental or cand.channel_is_verified:
        channel_trust = CHANNEL_TRUST_WEIGHT
    score = (
        hint
        + duration_score
        + TITLE_MATCH_WEIGHT * coverage
        + artist_score
        + channel_trust
        + _popularity_score(candidate.view_count)
    )
    return CandidateEvaluation(score, "ok")


def score_candidate(candidate: SearchResult, original: SongInput) -> float | None:
    return explain_candidate(candidate, original).score


def rank_instrumentals(original: SongInput, candidates: list[SearchResult]) -> list[SearchResult]:
    scored: list[tuple[float, int, int, SearchResult]] = []
    for index, candidate in enumerate(candidates):
        score = score_candidate(candidate, original)
        if score is None:
            continue
        delta = abs(candidate.duration_sec - original.duration_sec)
        scored.append((-score, delta, index, candidate))
    scored.sort(key=lambda row: row[:3])
    return [row[3] for row in scored]

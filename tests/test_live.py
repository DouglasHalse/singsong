import tempfile
from pathlib import Path

import pytest

from singsong.lyrics import LyricsService
from singsong.youtube import YouTubeGateway


@pytest.mark.live
def test_live_lyrics_returns_synced_lines():
    doc = LyricsService().lookup("Radiohead", "Creep", 239)
    assert doc is not None
    assert doc.synced is True
    assert len(doc.lines) >= 10


@pytest.mark.live
def test_live_youtube_search_returns_results():
    with tempfile.TemporaryDirectory(prefix="singsong-live-") as tmp:
        gateway = YouTubeGateway(Path(tmp))
        results = gateway.search("Radiohead Creep official audio", 3)
    assert results, "yt-dlp returned no search results"
    assert all(result.video_id and result.title for result in results)

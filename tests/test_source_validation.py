import pytest

from providers.source_validation import valid_https_source


@pytest.mark.parametrize(
    "name,url",
    [
        ("Official League", "https://league.example/match/1"),
        ("Official League", "HTTPS://league.example/match/1"),
    ],
)
def test_accepts_named_https_sources(name, url):
    assert valid_https_source(name, url)


@pytest.mark.parametrize(
    "name,url",
    [
        ("", "https://league.example/match/1"),
        ("   ", "https://league.example/match/1"),
        ("Official League", "http://league.example/match/1"),
        ("Official League", "https://"),
        ("Official League", "https:///missing-host"),
        ("Official League", "https://user:password@league.example/match/1"),
        ("Official League", "https://league.example:badport/match/1"),
        ("Official League", "https://league.example:65536/match/1"),
        ("Official League", " https://league.example/match/1"),
        ("Official League", "https://league.example/a path"),
        ("Official League", None),
    ],
)
def test_rejects_invalid_or_ambiguous_sources(name, url):
    assert not valid_https_source(name, url)

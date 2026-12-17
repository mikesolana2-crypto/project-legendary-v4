from pathlib import Path


def test_dashboard_exposes_ambiguous_and_unmatched_cross_provider_rows():
    html = (Path(__file__).parents[1] / "app" / "dashboard.html").read_text(encoding="utf-8")
    assert "Rows needing review" in html
    assert 'x.match_status==="ambiguous"||x.match_status==="unmatched"' in html
    assert "openfoot_candidates" in html
    assert "Ambiguous matches are not auto-selected" in html

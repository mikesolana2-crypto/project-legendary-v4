from pathlib import Path


def test_dashboard_validates_legacy_evidence_urls_before_rendering_links():
    dashboard = (Path(__file__).resolve().parents[1] / "app" / "dashboard.html").read_text()
    assert 'function safeEvidenceUrl(value)' in dashboard
    assert 'u.protocol==="https:"&&!u.username&&!u.password' in dashboard
    assert 'safeEvidenceUrl(f.verification_source_url)' in dashboard
    assert 'safeEvidenceUrl(f.outcome_source_url)' in dashboard
    assert 'safeEvidenceUrl(prediction.snapshot_source_url)' in dashboard
    assert 'safeEvidenceUrl(p.snapshot_source_url)' in dashboard
    assert 'esc(prediction.snapshot_source_url)' not in dashboard
    assert 'esc(p.snapshot_source_url)' not in dashboard



def test_fixture_ids_are_safe_inside_inline_javascript_handlers():
    dashboard = (Path(__file__).resolve().parents[1] / "app" / "dashboard.html").read_text()
    assert 'encodeURIComponent(f.id).replace(/\\x27/g,"%27")' in dashboard

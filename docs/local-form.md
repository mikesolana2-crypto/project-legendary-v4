# Local recent-form report

`providers.local_form.local_form_report(database_path, fixture_id, cutoff, limit=5)` summarizes recorded results for each team in a fixture. It is descriptive, not a prediction.

The cutoff must be timezone-aware and no later than kickoff. Only matches played and outcomes recorded strictly before the cutoff are included. Results are restricted to the fixture's provider league and season. Missing fixture metadata raises `ValueError`.

The forecast builder automatically embeds this report in each new source snapshot under `recent_form`. It also records `recent_form_usage: descriptive_only_not_used_in_probabilities`. This adds no API requests because it uses results already stored locally. The form summary is not yet a model input: changing probabilities based on form requires a separate, out-of-sample evaluation and calibration check.

```python
from datetime import datetime, timezone
from providers.local_form import local_form_report

report = local_form_report('local.db', 'fixture-id', datetime.now(timezone.utc))
```

Use a historical cutoff for historical fixtures. An empty sample means no qualifying local results, not a team's actual full season record.

# Development

## Running the report standalone

The report itself (`custom_components/ha_energy_report/energy_report_core/`)
has no Home Assistant dependency, so its design can be worked on without
Home Assistant, using synthetic demo data or an energy dashboard CSV export.

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/). For PDF output
on macOS, WeasyPrint also needs `brew install pango gdk-pixbuf`.

```
uv sync --extra pdf
uv run energy-report --demo                       # output/report.pdf from synthetic data (January 2026)
uv run energy-report --demo 2026                  # a yearly report
uv run energy-report --demo 2026-07 --html-only   # another month, HTML only (no WeasyPrint needed)
uv run energy-report --demo --language de         # the German report
uv run energy-report path/to/export.csv -o output/report.pdf --title "Home Energy Report"
```

Without arguments, `energy-report` reads `sample_data/energy.csv`. Put your
own export there: the folder is gitignored, as it holds real household data.

## Tests

```
uv run pytest        # report core (tests/core); tests that need sample_data/energy.csv skip without it
```

The integration tests (`tests/integration`) run against a real Home
Assistant with a test recorder. They were last run against Home Assistant
2026.10.4. They need Python 3.14.2+ and
`pytest-homeassistant-custom-component`, plus the frontend package pinned by
that Home Assistant version (`home-assistant-frontend`, see
`homeassistant/components/frontend/manifest.json`):

```
uv venv -p 3.14 .venv-ha
uv pip install -p .venv-ha pytest-homeassistant-custom-component home-assistant-frontend==<pinned version>
.venv-ha/bin/python -m pytest tests/integration
```

The Energy Reports page (`frontend/panel.js`) isn't covered by these tests.
It was checked in Chrome against a local Home Assistant 2026.10, including
switching to a newly generated report. On iPhone and iPad, **Print** opens
the report's PDF (or HTML) through a signed link instead, because printing a
framed report does nothing there; that path is covered by an integration test
for the signed link only, not on a device.

## Project layout

```
custom_components/ha_energy_report/
  __init__.py, config_flow.py,     Home Assistant integration: setup, monthly schedule,
  button.py, generator.py,         generate action, button, notifications,
  statistics.py, api.py            recorder statistics → daily data, authenticated API
  translations/                    setup dialogs, action, button, errors (en, de)
  frontend/panel.js                Energy Reports page (plain web component, no build step)
  energy_report_core/              Home Assistant-independent report:
                                   aggregate.py · flows.py · render.py · charts.py (SVG) ·
                                   models.py · i18n.py (report texts, en/de) ·
                                   parser.py (CSV) · demo.py (synthetic data) · cli.py
    templates/                     report.html.j2 · styles.css · icons/
docs/                              reference.md · images/ (README preview, demo data)
sample_data/                       your own energy dashboard export (gitignored)
tests/core, tests/integration
```

## Releases

Bump `version` in `custom_components/ha_energy_report/manifest.json` and
`pyproject.toml`, then create a GitHub release `vX.Y.Z` on that commit. HACS
offers released versions, so a change reaches installations only with a
release.

# Home Energy Report

A Home Assistant custom integration that turns your energy dashboard data
(grid, solar, water, gas: consumption, cost, weekly trend) into a polished
report: an overview page, plus a detail page each for electricity, gas and
water (whichever are configured) with usage and cost per day as a chart:

- **Monthly, automatically:** on the 1st of every month at a configurable
  time, covering the previous month.
- **On request:** pick a month and press **Generate** on the *Energy Reports*
  page, use the button entity, or call the `ha_energy_report.generate` action
  (any date range).
- **In the sidebar:** the *Energy Reports* page lists all reports and shows
  them, with print and PDF download. It's only reachable when logged in to
  Home Assistant (optionally: admins only).
- **With a notification (optional):** when the monthly report is ready, any
  notify actions you pick (e.g. your phone via the companion app, or a
  persistent notification) get a short summary and a link to the report
  page.

Data comes straight from the recorder's long-term statistics, using the
sources configured in **Settings → Dashboards → Energy**. No CSV export is
needed. The self-consumption and self-sufficiency figures use the same
calculation as the energy dashboard.

Cost per day comes from the energy dashboard's cost tracking: the cost
statistic you picked for a source, or the one Home Assistant computes from
the price entity or fixed price set there. Sources without cost tracking get
a usage-only chart. The cost axis is the usage axis times the period's
average price, so a day's cost dot sits on top of its column at the average
price (always, with a fixed price), above it on pricier days and below it on
cheaper ones. The electricity chart stacks solar production on top of grid
import; the cost dot belongs to the grid segment, as only grid import is
billed.

The electricity page also lists the top 10 **individual devices** from the
energy dashboard by consumption, with each one's share of the household's
electricity use. Below the list: what the remaining devices used together, and
how much no device measured (as the energy dashboard's "untracked
consumption").

Devices measured inside another device (the *upstream device* set in the
energy dashboard, e.g. plugs in a room with its own meter) count only once:
each device is ranked by what only its own meter measured. A room meter's
row is what its plugs don't account for, shown as e.g. "Living room
(other)", and every plug has its own row. So the rows never overlap and the
shares add up.
The list only appears if individual devices are configured.

Every configured source counts. Several meters of one kind (e.g. three water
meters, or two grid connections) are added up, and the card lists each meter
with its own total. The list uses the name set in the energy dashboard, or
else the sensor's name. Both the current grid configuration (Home Assistant
2026.3 and later) and the older format are supported.

## Output: HTML, plus PDF where possible

Every report is written as a self-contained **HTML** file, which you can open
in any browser and print to PDF from there. A **PDF** is written as well
if [WeasyPrint](https://weasyprint.org) is installed and can load its system
libraries (Pango, fontconfig). That works for e.g. Home Assistant Core in a
venv on a regular Linux host (`pip install weasyprint` into HA's venv). The
**Home Assistant OS / Container images don't ship those libraries**, so there
you get HTML only. The log says which mode is active at startup.

Files go to `<config>/energy_reports/` (`energy_report_2026-09.html`, or
`energy_report_2026-09-01_2026-09-15.html` for custom ranges).

Each page of the report is one A4 sheet when printed or saved as PDF. Reports
generated before version 0.5.0 only have the overview page: generate the
month again (Energy Reports page or the `ha_energy_report.generate` action)
to add the detail pages.

## Languages

English and German. The report and the notifications follow Home
Assistant's language (**Settings → System → General**), including number and
date formats (`1.234,5 kWh`, `89,20 €`, `1. Januar – 31. Januar 2026`). The
Energy Reports page follows each user's own language setting. Any other
language falls back to English. A report keeps the language it was generated
in; generate it again after changing the language.

The setup and options dialogs, the action, the button and error messages use
Home Assistant's regular translations (`translations/en.json`, `de.json`).

## Viewing reports and access

Reports are viewed on the **Energy Reports** sidebar page
(`/ha-energy-report`, deep link `/ha-energy-report?report=2026-09`). The page loads
them through Home Assistant's authenticated API with your login. There's no
public URL. A link opened without a login (in a browser, or forwarded to
someone) shows Home Assistant's login screen first. In the companion app it
opens directly. The report is displayed in a sandboxed frame that can't run
scripts.

With **Only administrators can view reports** enabled, the page is hidden from
non-admin users and the API refuses their requests.

## Installation

**HACS:** add this repository as a custom repository (type *Integration*),
install *Energy Report*, and restart Home Assistant.

**Manually:** copy `custom_components/ha_energy_report` into your config's
`custom_components/` folder and restart.

Then go to **Settings → Devices & services → Add integration → Energy
Report**. The energy dashboard must already be configured.

### Options

| Option | Default | Description |
|---|---|---|
| Report title | `Energy Report` | Shown in the report header. Left at the default, it's shown translated (e.g. *Energiebericht*) |
| Time of the monthly report | `07:00` | When the report runs on the 1st (anything after ~00:15 sees the complete previous month) |
| Notify when the monthly report is ready | none | Notify actions to message, e.g. `mobile_app_pixel_8`, `persistent_notification`. Companion-app notifications open the report page when tapped |
| Only administrators can view reports | off | Hide the Energy Reports page from non-admin users and block their access to the report files |

All options can be changed later from the integration's **Configure** button.

## Generating a report on request

- **Energy Reports page:** choose month and year and press **Generate**. For
  the current month it generates the month so far. The new report opens when
  it's ready. A month-so-far report is replaced when you generate that month
  again later, and when the complete month's report is generated (e.g. by
  the monthly run on the 1st), so there's one report per month. Other custom
  ranges (e.g. the 7th to the 13th) are kept.
- **Button:** `button.energy_report_generate_last_month_s_report` generates the
  previous month. Pressing it posts a Home Assistant notification (bell icon)
  with a link to the report, or the error if it failed.
- **Action:** `ha_energy_report.generate`. Without dates it covers the previous
  month. It returns the report's page URL and file paths as a response:

  ```yaml
  action: ha_energy_report.generate
  data:
    start_date: "2026-09-01"   # optional, together with end_date
    end_date: "2026-09-15"
    notify: true               # optional: also send the configured notification
  response_variable: report    # report.url, report.report_id, report.html_path, report.pdf_path
  ```

Every generated report also fires an `ha_energy_report_generated` event (with
`period_start`, `period_end`, `report_id`, `url`, `html_path`, `pdf_path` and
`trigger`: `schedule` / `action` / `button`). You can use it in your own
automations, e.g. to email the PDF as an attachment.

If the monthly run fails (e.g. the energy dashboard isn't configured), the
configured notify actions get an error message instead.

## Development

The report logic (`custom_components/ha_energy_report/energy_report_core/`) has
no Home Assistant dependency, so the design can be iterated on standalone
with the bundled sample export.

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/). For PDF output
on macOS, WeasyPrint also needs `brew install pango gdk-pixbuf`.

```
uv sync --extra pdf
uv run energy-report --demo             # -> output/report.pdf from synthetic data (January 2026)
uv run energy-report --demo 2026-07 --html-only   # synthetic data for another month, HTML only
uv run energy-report --demo --language de          # the German report
uv run energy-report                    # -> output/report.pdf from sample_data/energy.csv
uv run energy-report --html-only        # -> output/report.html, no WeasyPrint needed
uv run energy-report path/to/export.csv -o output/report.pdf --title "Home Energy Report"
```

### Tests

```
uv run pytest                           # report core (tests/core); tests that need
                                        # sample_data/energy.csv skip without it
```

The integration tests (`tests/integration`) run against a real Home Assistant
with a test recorder. They were last run against Home Assistant 2026.10.4. They
need Python 3.14.2+ and `pytest-homeassistant-custom-component`, plus the
frontend package pinned by that Home Assistant version
(`home-assistant-frontend`, see `homeassistant/components/frontend/manifest.json`):

```
uv venv -p 3.14 .venv-ha
uv pip install -p .venv-ha pytest-homeassistant-custom-component home-assistant-frontend==<pinned version>
.venv-ha/bin/python -m pytest tests/integration
```

The panel itself (`frontend/panel.js`) isn't covered by these tests. It was
checked in Chrome against a local Home Assistant 2026.10 (including switching to a newly generated report).

## Project layout

See [DESIGN.md](DESIGN.md) for the design doc. Quick map:

```
custom_components/ha_energy_report/
  __init__.py, config_flow.py,     HA integration: setup, monthly schedule,
  button.py, generator.py,         generate action, button, notifications,
  statistics.py, api.py            recorder statistics → daily data, authenticated API
  frontend/panel.js                sidebar panel (plain web component, no build step)
  energy_report_core/              HA-independent: aggregate.py · flows.py ·
                                   render.py · charts.py (SVG) · models.py ·
                                   parser.py (CSV) · demo.py (synthetic data) ·
                                   i18n.py (report texts, en/de) · cli.py
    templates/                     report.html.j2 · styles.css · icons/
sample_data/                       your own HA export (gitignored: real household data)
tests/core, tests/integration
```

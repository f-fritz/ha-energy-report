# Reference

The details behind the [Energy Report](../README.md): automations, files,
access, and how the figures are calculated.

- [Generating reports](#generating-reports)
- [Regenerating and deleting reports](#regenerating-and-deleting-reports)
- [Notifications](#notifications)
- [Report files: HTML and PDF](#report-files-html-and-pdf)
- [Viewing reports and access](#viewing-reports-and-access)
- [Where the figures come from](#where-the-figures-come-from)
- [Languages](#languages)

## Generating reports

| Trigger | Period | Notes |
|---|---|---|
| Monthly schedule | previous month | On the 1st at the configured time. Anything after ~00:15 sees the complete previous month. |
| **Generate** on the Energy Reports page | chosen month or year | For the current month or year: up to today. The new report opens when it's ready. |
| Button `button.energy_report_generate_last_month_s_report` | previous month | Posts a Home Assistant notification (bell icon) with a link, or the error. |
| Action `ha_energy_report.generate` | any range | Without dates: the previous month. |

### Action

```yaml
action: ha_energy_report.generate
data:
  start_date: "2026-09-01"   # optional, together with end_date
  end_date: "2026-09-15"
  notify: true               # optional: also send the configured notification
response_variable: report
```

The response holds `url` (the report on the Energy Reports page),
`report_id`, `period_start`, `period_end`, `html_path` and `pdf_path` (`null`
without PDF support).

### Event

Every generated report fires `ha_energy_report_generated` with the same
fields as the response, plus `trigger` (`schedule`, `action` or `button`).
Use it in your own automations, e.g. to send the PDF as an email attachment.

### One report per month

A month-so-far report (e.g. 1–20 November) is replaced when you generate
that month again later, and when the complete month's report is generated.
Ranges that don't start on the 1st (e.g. the 7th to the 13th) are kept, and
so is a month-so-far report that reaches further than the new one.

### Yearly reports

A report for a whole year (id `2026`), or for the year so far from February
on, has one bar per month instead of per day and week, and shows monthly
averages and the highest month. So does any other period longer than two
months. Averages count only days that have data, so a year in which you
started measuring in July isn't averaged over twelve months.

Yearly reports aren't created automatically: use the Energy Reports page, or
the `generate` action with 1 January and 31 December. A year-so-far report is
replaced when you generate that year again later. One that ends on the last
day of a month is kept, as it may be e.g. a quarter you created on purpose.

## Regenerating and deleting reports

**Regenerate all** generates every existing report again for its own period,
with the current version, language and title, e.g. after an update that
changes the reports. It's available as:

- **Regenerate all** on the Energy Reports page (asks first),
- the button `button.energy_report_regenerate_all_reports` (posts a
  notification with the result),
- the action `ha_energy_report.regenerate_all`, whose response lists
  `regenerated` report ids and the `failed` ones with their error.

It sends no notifications to your notify actions, keeps the set of reports as
it is, and carries on if a single report fails. Each report fires
`ha_energy_report_generated` with `trigger: regenerate`, so automations
reacting to new reports can skip these.

**Delete** reports with the action `ha_energy_report.delete`: one report, or
all of them. It removes the HTML and PDF and can't be undone.

```yaml
action: ha_energy_report.delete
data:
  report_id: "2026-09"         # or: all: true
```

## Notifications

When the monthly report is ready, each notify action chosen in the options
gets a summary (e.g. *Grid 300.0 kWh (90.00 EUR) · Solar …*) and a link:

- **Companion app** (`mobile_app_…`): tapping the notification opens the report.
- **Persistent notification:** an *Open report* link.
- **Other notify actions:** the full URL in the message, using Home
  Assistant's external URL if one is set.

If the monthly run fails (e.g. the energy dashboard isn't configured), they
get an error message instead; the details are in the Home Assistant log.
The action only sends these notifications when asked to (`notify: true`);
the button posts its own Home Assistant notification instead.

## Report files: HTML and PDF

Reports are stored in `<config>/energy_reports/`, named
`energy_report_2026-09.html` for a calendar month and
`energy_report_2026-09-01_2026-09-15.html` for other ranges.

Every report is a self-contained **HTML** file. A **PDF** is written next to
it if [WeasyPrint](https://weasyprint.org) is installed and can load its
system libraries (Pango, fontconfig), e.g. Home Assistant Core in a venv on a
regular Linux host (`pip install weasyprint` into Home Assistant's venv). The
Home Assistant OS and Container images don't ship those libraries, so there
you get HTML only; **Print** on the Energy Reports page saves a PDF instead.
The log says which mode is active at startup.

Each page is one A4 sheet when printed.

## Viewing reports and access

The selector on the **Energy Reports** page lists the years and months
in which a meter or device in your energy dashboard has data, the current
month, and all your existing reports, even empty ones. **Show**, **Print**,
**Download PDF** and **Generate** all act on the selected period.

Reports open on the **Energy Reports** page (`/ha-energy-report`; a single
report: `/ha-energy-report?report=2026-09`). The page loads them through Home
Assistant's API with your login; there's no public URL. A link opened
without a login (e.g. forwarded to someone) shows the Home Assistant login
first; in the companion app it opens directly. Reports are shown in a
sandboxed frame that can't run scripts.

With **Only administrators can view reports**, the page is hidden from other
users and the API refuses their requests.

## Where the figures come from

Everything is read from the recorder's long-term statistics for the sources
configured under **Settings → Dashboards → Energy**. No CSV export is needed.

- **Several meters of one kind** (e.g. three water meters, or two grid
  connections) are added up, and the card lists each with its own total,
  using the name from the energy dashboard or else the sensor's name. Both
  the current grid configuration (Home Assistant 2026.3 and later) and the
  older one are supported.
- **Self-consumption and self-sufficiency** use the same calculation as the
  energy dashboard.
- **Cost per day** comes from the energy dashboard's cost tracking: the cost
  statistic picked for a source, or the one Home Assistant computes from its
  price entity or fixed price. Sources without it get a usage-only chart.
- **Daily charts:** the cost axis is the usage axis times the period's
  average price. So a day's cost dot sits on top of its column at the
  average price (always, with a fixed price), above it on pricier days and
  below it on cheaper ones. The average price only counts usage that has a
  cost, so usage from before cost tracking started doesn't lower it. In a
  yearly report, the month it started in has its dot below the column, as
  only part of that month has a cost. On the electricity page, solar production is
  stacked on top of grid import; the cost belongs to the grid part, as only
  grid import is billed.
- **Devices:** the top 10 individual devices by consumption, with their
  share of household consumption (grid import + solar used directly +
  battery output, as in the energy dashboard). Below them: the remaining
  devices' total, and how much no device measured.
- **Devices inside other devices** (the *upstream device* set in the energy
  dashboard, e.g. plugs in a room with its own meter) count once. Each device
  is ranked by what only its own meter measured: a room meter's row is what
  its plugs don't account for, shown as e.g. *Living room (other)*. If the
  plugs read more than the room, the room's row is left out; a device whose
  upstream device isn't configured counts on its own.
- **Gas in kWh:** gas metered in m³ is converted with the factor from the
  options (default 10.5 kWh/m³), shown with "≈" as it's approximate. On your
  gas bill it's the calorific value (*Brennwert*, around 11–11.5 kWh/m³)
  times the volume correction factor (*Zustandszahl*, around 0.95), and it
  changes a little from bill to bill. Gas metered in kWh is shown as it is.
- **Per m² of living area:** the period's gas usage (in kWh, or in m³ with
  the conversion set to 0) divided by the living area entity's state when
  the report is generated. A state in ft² is converted; an unavailable or
  non-numeric state leaves the figure out. Regenerated reports use the
  current living area.

## Languages

English and German. The report and notifications follow Home Assistant's
language (**Settings → System → General**), including number and date
formats (`1.234,5 kWh`, `89,20 €`). The Energy Reports page follows each
user's own language. Other languages fall back to English.

A report keeps the language it was generated in; generate it again after
changing the language. A report title left at the default *Energy Report* is
shown translated (*Energiebericht*). After changing Home Assistant's
language, restart it to rename the sidebar entry too.

# Energy Report for Home Assistant

**Your home's energy use and costs as a clear monthly report: created
automatically from your energy dashboard, ready to read on your phone, print
or save as PDF.**

[![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=f-fritz&repository=ha-energy-report&category=integration)
[![Latest release](https://img.shields.io/github/v/release/f-fritz/ha-energy-report)](https://github.com/f-fritz/ha-energy-report/releases)

![Example report: overview and electricity page](./docs/images/report-preview.png)

<sub>Example report with made-up data.</sub>

## What you get

- **The month at a glance:** electricity, solar, water and gas, with totals,
  costs, price per unit, weekly trend and how self-sufficient your solar
  made you.
- **A page for each of electricity, gas and water:** usage and cost for every
  day of the month, with solar stacked onto the electricity chart.
- **Gas in kWh too:** gas metered in m³ is also shown in approximate kWh and
  price per kWh, comparable with gas tariffs, and per m² of living area if
  you set it.
- **Your biggest consumers:** the top 10 devices from your energy dashboard
  and their share of your electricity use.
- **Yearly reports:** a whole year, or the year so far, with one bar per
  month.
- **Automatic every month:** on the 1st, for the previous month. Or for any
  month you like, whenever you want.
- **A notification when it's ready,** e.g. on your phone, with a summary and a
  link to the report.
- **In English and German,** following your Home Assistant language.
- **Private:** reports stay on your Home Assistant and only open when you're
  logged in. No cloud, no extra accounts.

## Installation

1. **Install via HACS:** click the *Open in HACS* button above (or add this
   repository in HACS as a custom repository of type *Integration*), install
   **Energy Report** and restart Home Assistant.
2. **Add the integration:**
   [![Add integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ha_energy_report)
   or go to **Settings → Devices & services → Add integration → Energy Report**.

Your [energy dashboard](https://www.home-assistant.io/docs/energy/) needs to
be set up, as the report uses its sources, prices and devices.

### Options

| Option | Default | |
|---|---|---|
| Report title | Energy Report | Shown at the top of the report |
| Time of the monthly report | 07:00 | When the report is created on the 1st |
| Notify when the monthly report is ready | none | Where to send the notification, e.g. your phone via the companion app |
| Only administrators can view reports | off | Hide the reports from users who aren't administrators |
| Gas: kWh per m³ | 10.5 | Shows gas metered in m³ also in approximate kWh; take the factor from your gas bill, 0 for m³ only |
| Living area | none | A sensor or number with your living area in m², for gas usage per m² |

You can change them anytime under **Configure** on the integration.

## Using it

Open **Energy Reports** in the sidebar to read, print or download your
reports. Pick a month or a whole year at the top; a tick marks the ones that
already have a report. **Show** and **Print** open or print it, **Generate**
creates it or brings it up to date. The current month and year cover the time
up to today.

There are also button entities (*Generate last month's report*, *Regenerate
all reports*) and actions for your own automations, e.g. to email the PDF or
delete reports. See the
[reference](https://github.com/f-fritz/ha-energy-report/blob/main/docs/reference.md).

## Good to know

- **Costs** come from the prices set in your energy dashboard. A source
  without a price shows usage only.
- **PDF:** use **Print** on the Energy Reports page to save a PDF. A PDF file
  is also created directly on installations that support it (not Home
  Assistant OS or Container); see the
  [reference](https://github.com/f-fritz/ha-energy-report/blob/main/docs/reference.md#report-files-html-and-pdf).
- **Devices inside other devices** (e.g. plugs in a room with its own meter)
  are counted once: the room shows what its plugs don't cover.
- **After an update,** press **Regenerate all** on the Energy Reports page to
  bring your existing reports up to date with the new version.

## More

- [Reference](https://github.com/f-fritz/ha-energy-report/blob/main/docs/reference.md):
  action, event, files, access and how every figure is calculated
- [Development](https://github.com/f-fritz/ha-energy-report/blob/main/DEVELOPMENT.md):
  running the report standalone, tests, project layout
- [Releases](https://github.com/f-fritz/ha-energy-report/releases): what's new
  in each version

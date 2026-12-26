// Sidebar panel for the Energy Report integration.
//
// Lists the generated reports, shows one, and generates new ones for a chosen
// month. Files are fetched through the authenticated API (hass.fetchWithAuth),
// so nothing is reachable without logging in to Home Assistant.
// Deep link: /ha-energy-report?report=2026-09
//
// Plain web component, no build step. Home Assistant sets the `hass`,
// `narrow`, `route` and `panel` properties.

const DOMAIN = "ha_energy_report";
const API = `${DOMAIN}/reports`; // relative to /api/
const YEARS_BACK = 5;
// How long a signed report link (for printing on iOS) stays valid, seconds.
const SIGNED_URL_TTL = 3600;

// iPhone and iPad (iPadOS reports itself as a Mac, but with touch). There,
// print() on a framed report does nothing (the Home Assistant app's web view
// doesn't print at all), so the Print button opens the report on its own,
// where the share sheet offers Print.
const IS_IOS =
  /iPad|iPhone|iPod/.test(navigator.userAgent) ||
  (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);

// UI texts per language (the panel follows the user's language setting).
const STRINGS = {
  en: {
    title: "Energy Reports",
    report: "Report",
    print: "Print",
    downloadPdf: "Download PDF",
    newReport: "New report:",
    month: "Month",
    year: "Year",
    generate: "Generate",
    generateMonthSoFar: "Generate (month so far)",
    generating: "Generating…",
    generated: "Generated: {label}",
    generateFailed: "Generating failed: {error}",
    adminOnly: "Only administrators can view energy reports.",
    loadReportsFailed: "Couldn't load the reports ({error}).",
    noReports: "No reports yet. Pick a month above and press Generate.",
    loading: "Loading…",
    loadReportFailed: "Couldn't load the report ({error}).",
    downloadFailed: "Couldn't download the PDF ({error}).",
    regenerateAll: "Regenerate all",
    regenerateConfirm:
      "Generate all {count} reports again with the current version? This replaces them and can take a while.",
    regenerating: "Regenerating all reports…",
    regenerated: "{count} reports regenerated.",
    regeneratedFailed: "{count} reports regenerated, {failed} failed: {ids}",
  },
  de: {
    title: "Energieberichte",
    report: "Bericht",
    print: "Drucken",
    downloadPdf: "PDF herunterladen",
    newReport: "Neuer Bericht:",
    month: "Monat",
    year: "Jahr",
    generate: "Erstellen",
    generateMonthSoFar: "Erstellen (Monat bis heute)",
    generating: "Wird erstellt …",
    generated: "Erstellt: {label}",
    generateFailed: "Erstellen fehlgeschlagen: {error}",
    adminOnly: "Nur Administratoren dürfen Energieberichte ansehen.",
    loadReportsFailed: "Die Berichte konnten nicht geladen werden ({error}).",
    noReports: "Noch keine Berichte. Wähle oben einen Monat und tippe auf Erstellen.",
    loading: "Wird geladen …",
    loadReportFailed: "Der Bericht konnte nicht geladen werden ({error}).",
    downloadFailed: "Das PDF konnte nicht heruntergeladen werden ({error}).",
    regenerateAll: "Alle neu erstellen",
    regenerateConfirm:
      "Alle {count} Berichte mit der aktuellen Version neu erstellen? Sie werden ersetzt; das kann etwas dauern.",
    regenerating: "Alle Berichte werden neu erstellt …",
    regenerated: "{count} Berichte neu erstellt.",
    regeneratedFailed: "{count} Berichte neu erstellt, {failed} fehlgeschlagen: {ids}",
  },
};

class EnergyReportPanel extends HTMLElement {
  constructor() {
    super();
    this._reports = null;
    this._selected = null;
    this._pdfUrl = null;
    this.attachShadow({ mode: "open" }).innerHTML = `
      <style>
        :host {
          /* Size to the viewport ourselves instead of relying on the parent's
             height, which differs between frontend versions and the app. */
          display: flex;
          flex-direction: column;
          height: 100vh;
          height: 100dvh;
          background: var(--primary-background-color);
          color: var(--primary-text-color);
          font-family: var(--ha-font-family-body, var(--paper-font-body1_-_font-family, Roboto, sans-serif));
        }
        header, .toolbar {
          display: flex;
          align-items: center;
          gap: 8px;
          flex-wrap: wrap;
          flex: none;
        }
        header {
          min-height: var(--header-height, 56px);
          padding: 0 12px 0 4px;
          background: var(--app-header-background-color, var(--primary-color));
          color: var(--app-header-text-color, #fff);
          border-bottom: var(--app-header-border-bottom, none);
        }
        .toolbar {
          padding: 8px 12px;
          background: var(--card-background-color, #fff);
          border-bottom: 1px solid var(--divider-color, rgba(0, 0, 0, 0.12));
          font-size: 14px;
        }
        h1 {
          margin: 0 8px;
          font-size: 20px;
          font-weight: 400;
          flex: 1;
          white-space: nowrap;
        }
        select, button {
          font: inherit;
          font-size: 14px;
          height: 36px;
          border-radius: 6px;
          border: 1px solid var(--divider-color, rgba(0, 0, 0, 0.2));
          background: var(--card-background-color, #fff);
          color: var(--primary-text-color);
          padding: 0 10px;
        }
        button { cursor: pointer; }
        button:disabled { cursor: default; opacity: 0.5; }
        button.primary {
          background: var(--primary-color);
          border-color: var(--primary-color);
          color: var(--text-primary-color, #fff);
        }
        [hidden] { display: none !important; }
        .end { margin-left: auto; }
        .status { color: var(--secondary-text-color); }
        .status.error { color: var(--error-color, #db4437); }
        main { flex: 1; min-height: 0; overflow: auto; }
        iframe { display: block; width: 100%; border: 0; background: #f9f9f7; }
        .message {
          margin: 48px auto;
          max-width: 520px;
          padding: 0 16px;
          text-align: center;
          color: var(--secondary-text-color);
          line-height: 1.5;
        }
      </style>
      <header>
        <ha-menu-button></ha-menu-button>
        <h1 data-i18n="title"></h1>
        <select id="picker" hidden data-i18n-label="report"></select>
        <button id="print" hidden data-i18n="print"></button>
        <button id="pdf" hidden data-i18n="downloadPdf"></button>
      </header>
      <div class="toolbar" id="toolbar" hidden>
        <label for="month" data-i18n="newReport"></label>
        <select id="month" data-i18n-label="month"></select>
        <select id="year" data-i18n-label="year"></select>
        <button id="generate" class="primary" data-i18n="generate"></button>
        <span id="status" class="status" role="status"></span>
        <button id="regenerate" class="end" hidden data-i18n="regenerateAll"></button>
      </div>
      <main id="main"></main>
    `;
    const $ = (id) => this.shadowRoot.getElementById(id);
    this._picker = $("picker");
    this._printButton = $("print");
    this._pdfButton = $("pdf");
    this._toolbar = $("toolbar");
    this._monthSelect = $("month");
    this._yearSelect = $("year");
    this._generateButton = $("generate");
    this._regenerateButton = $("regenerate");
    this._status = $("status");
    this._main = $("main");
    this._picker.addEventListener("change", () => this._select(this._picker.value, true));
    this._printButton.addEventListener("click", () => this._print());
    this._pdfButton.addEventListener("click", () => this._downloadPdf());
    this._monthSelect.addEventListener("change", () => this._updateGenerateButton());
    this._yearSelect.addEventListener("change", () => this._updateGenerateButton());
    this._generateButton.addEventListener("click", () => this._generate());
    this._regenerateButton.addEventListener("click", () => this._regenerateAll());
    // Re-fit the report frame when the available width changes (reflow).
    this._resizeObserver = new ResizeObserver(() => this._fitFrame());
    this._resizeObserver.observe(this._main);
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    this._updateMenuButton();
    if (first) {
      this._applyTexts();
      this._showMessage(this._t("loading"));
      this._setUpMonthPicker();
      this._load();
    }
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._updateMenuButton();
  }

  set route(_route) {
    // Opening another report link while the panel is already shown. Not while
    // generating: the URL still names the old report until the new one is in.
    if (this._generating) return;
    const requested = this._requestedReport();
    if (this._reports && requested && requested !== this._selected) this._select(requested, false);
  }

  disconnectedCallback() {
    this._revokePdf();
  }

  _updateMenuButton() {
    const button = this.shadowRoot.querySelector("ha-menu-button");
    if (!button) return;
    button.hass = this._hass;
    button.narrow = this._narrow;
  }

  _requestedReport() {
    return new URLSearchParams(window.location.search).get("report");
  }

  _lang() {
    return this._hass.locale?.language || this._hass.language;
  }

  // Translated text: "de", "de-DE", ... use German; everything else English.
  _t(key, values = {}) {
    const lang = (this._lang() || "en").split("-")[0];
    const text = (STRINGS[lang] || STRINGS.en)[key] ?? STRINGS.en[key];
    return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? "");
  }

  _applyTexts() {
    for (const el of this.shadowRoot.querySelectorAll("[data-i18n]")) el.textContent = this._t(el.dataset.i18n);
    for (const el of this.shadowRoot.querySelectorAll("[data-i18n-label]")) {
      el.setAttribute("aria-label", this._t(el.dataset.i18nLabel));
    }
  }

  // Today's date (YYYY-MM-DD) in Home Assistant's time zone, not the browser's.
  _today() {
    return new Intl.DateTimeFormat("en-CA", {
      timeZone: this._hass.config?.time_zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date());
  }

  // ---------- generating ----------

  _setUpMonthPicker() {
    const [year, month] = this._today().split("-").map(Number);
    const monthName = (m) =>
      new Date(Date.UTC(2000, m - 1, 1)).toLocaleDateString(this._lang(), { month: "long", timeZone: "UTC" });
    this._monthSelect.replaceChildren(
      ...Array.from({ length: 12 }, (_, i) => new Option(monthName(i + 1), String(i + 1))),
    );
    this._yearSelect.replaceChildren(
      ...Array.from({ length: YEARS_BACK + 1 }, (_, i) => new Option(String(year - i), String(year - i))),
    );
    // Default: the current month (generated up to today).
    this._yearSelect.value = String(year);
    this._monthSelect.value = String(month);
    this._updateGenerateButton();
  }

  _chosenPeriod() {
    const year = Number(this._yearSelect.value);
    const month = Number(this._monthSelect.value);
    const pad = (n) => String(n).padStart(2, "0");
    const start = `${year}-${pad(month)}-01`;
    const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate();
    const today = this._today();
    let end = `${year}-${pad(month)}-${pad(lastDay)}`;
    if (start > today) return null; // future month
    if (end > today) end = today; // current month: up to today
    const partial = end !== `${year}-${pad(month)}-${pad(lastDay)}`;
    // The report id the integration gives this period (see generator.report_id).
    const id = partial ? `${start}_${end}` : `${year}-${pad(month)}`;
    return { start, end, partial, id };
  }

  _updateGenerateButton() {
    const period = this._chosenPeriod();
    this._generateButton.disabled = !period || this._generating;
    this._regenerateButton.disabled = this._generating;
    this._generateButton.textContent = this._t(period?.partial ? "generateMonthSoFar" : "generate");
  }

  async _generate() {
    const period = this._chosenPeriod();
    if (!period) return;
    this._generating = true;
    this._updateGenerateButton();
    this._setStatus(this._t("generating"));
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: DOMAIN,
        service: "generate",
        service_data: { start_date: period.start, end_date: period.end },
        return_response: true,
      });
      const id = result?.response?.report_id || period.id;
      await this._load(id);
      const report = this._reports?.find((r) => r.id === id);
      this._setStatus(this._t("generated", { label: report ? this._label(report) : id }));
    } catch (err) {
      this._setStatus(this._t("generateFailed", { error: err?.message || err?.code || err }), true);
    } finally {
      this._generating = false;
      this._updateGenerateButton();
    }
  }

  async _regenerateAll() {
    const count = this._reports?.length || 0;
    if (!count || !confirm(this._t("regenerateConfirm", { count }))) return;
    this._generating = true;
    this._updateGenerateButton();
    this._setStatus(this._t("regenerating"));
    try {
      const result = await this._hass.callWS({
        type: "call_service",
        domain: DOMAIN,
        service: "regenerate_all",
        service_data: {},
        return_response: true,
      });
      const { regenerated = [], failed = {} } = result?.response || {};
      const failedIds = Object.keys(failed);
      await this._load(this._selected); // show the regenerated version
      this._setStatus(
        failedIds.length
          ? this._t("regeneratedFailed", { count: regenerated.length, failed: failedIds.length, ids: failedIds.join(", ") })
          : this._t("regenerated", { count: regenerated.length }),
        failedIds.length > 0,
      );
    } catch (err) {
      this._setStatus(this._t("generateFailed", { error: err?.message || err?.code || err }), true);
    } finally {
      this._generating = false;
      this._updateGenerateButton();
    }
  }

  _setStatus(text, error = false) {
    this._status.textContent = text;
    this._status.classList.toggle("error", error);
  }

  // ---------- listing and showing ----------

  async _load(selectId = null) {
    try {
      // Never a cached list: it must include a report generated a moment ago.
      this._reports = await this._hass.callApi("GET", `${API}?t=${Date.now()}`);
    } catch (err) {
      this._toolbar.hidden = true;
      this._showMessage(
        err && err.status_code === 401
          ? this._t("adminOnly")
          : this._t("loadReportsFailed", {
              error: (err && (err.body?.message || err.error || err.status_code)) || err,
            }),
      );
      return;
    }
    this._toolbar.hidden = false;
    this._regenerateButton.hidden = !this._reports.length;
    if (!this._reports.length) {
      this._picker.hidden = true;
      this._showMessage(this._t("noReports"));
      return;
    }
    this._picker.replaceChildren(...this._reports.map((report) => new Option(this._label(report), report.id)));
    this._picker.hidden = false;
    const requested = selectId || this._requestedReport();
    const initial = this._reports.some((r) => r.id === requested) ? requested : this._reports[0].id;
    await this._select(initial, requested !== initial || selectId !== null);
  }

  _label(report) {
    const date = (iso) => new Date(`${iso}T00:00:00Z`);
    if (!report.id.includes("_")) {
      return date(report.period_start).toLocaleDateString(this._lang(), {
        year: "numeric",
        month: "long",
        timeZone: "UTC",
      });
    }
    const fmt = (iso) => date(iso).toLocaleDateString(this._lang(), { dateStyle: "medium", timeZone: "UTC" });
    return `${fmt(report.period_start)} – ${fmt(report.period_end)}`;
  }

  async _select(id, updateUrl) {
    const report = this._reports.find((r) => r.id === id);
    if (!report) return;
    this._selected = id;
    this._picker.value = id;
    if (updateUrl) {
      const url = new URL(window.location.href);
      url.searchParams.set("report", id);
      history.replaceState(history.state, "", url);
    }
    this._revokePdf();
    this._printUrl = null;
    this._printButton.hidden = true;
    this._pdfButton.hidden = !report.pdf;
    this._showMessage(this._t("loading"));

    let html;
    try {
      const response = await this._hass.fetchWithAuth(`/api/${API}/${encodeURIComponent(id)}.html`);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      html = await response.text();
    } catch (err) {
      if (this._selected === id) this._showMessage(this._t("loadReportFailed", { error: err.message }));
      return;
    }
    if (this._selected !== id) return; // another report was picked meanwhile

    const frame = document.createElement("iframe");
    frame.title = this._label(report);
    // No allow-scripts: the report is static HTML and must never run code
    // with this page's (logged-in) origin. allow-same-origin lets this panel
    // size the frame and call print() on it; allow-modals lets the print
    // dialog open.
    frame.setAttribute("sandbox", "allow-same-origin allow-modals");
    frame.addEventListener("load", () => this._fitFrame());
    frame.srcdoc = html;
    this._main.replaceChildren(frame);
    this._frame = frame;
    this._printButton.hidden = false;
    if (IS_IOS) this._signPrintUrl(report);
  }

  // Make the frame as tall as the report, so the panel has a single scrollbar.
  _fitFrame() {
    const frame = this._frame;
    const doc = frame?.contentDocument;
    if (!doc?.body) return;
    // The report stretches to its viewport height (for the A4 PDF layout);
    // measure its natural height instead.
    doc.documentElement.style.height = "auto";
    doc.body.style.height = "auto";
    const page = doc.querySelector(".page");
    if (page) page.style.minHeight = "0";
    this._addPrintStyle(doc);
    // The file name suggested when printing to PDF. Reports generated before
    // 0.9.2 have the report title here.
    doc.title = this._selected;
    const contentHeight = Math.ceil(doc.body.getBoundingClientRect().height);
    frame.style.height = `${Math.max(contentHeight, this._main.clientHeight)}px`;
  }

  // The report's print CSS makes every page exactly one 297mm A4 sheet with
  // no margin, which is right for the WeasyPrint PDF. A browser may print on
  // a shorter area (Safari ignores @page size and margin; Letter paper; margins
  // set in the print dialog), and then each page spills onto an extra, empty
  // sheet. Let pages take their natural height here; break-before still starts
  // each one on a new sheet.
  // The color rules repeat styles.css for reports generated before it had them.
  _addPrintStyle(doc) {
    if (doc.getElementById("panel-print-style")) return;
    const style = doc.createElement("style");
    style.id = "panel-print-style";
    style.textContent = `@media print {
      .page { height: auto; min-height: 0; overflow: visible; }
      html, body { background: #fff; }
      .card, .kpi { box-shadow: none; border-color: #8a8a8a; }
      .page-header, .card-sources, .sparkline { border-color: #8a8a8a; }
      .sparkline { height: 64px; }
      .period, .generated, .version, .card-label, .card-unit, .card-price-ref,
      .card-avg, .card-stat-row, .card-footnote, .card-sources, .spark-label,
      .kpi-label, .kpi-value small, .kpi-sub, .chart-legend, .chart-sub,
      .page-footer p { color: #2b2b2b; }
      svg text[fill="#898781"], svg text[fill="#52514e"] { fill: #2b2b2b; }
      svg text[fill="#b5b3ad"] { fill: #5c5c5c; }
      svg line[stroke="#e6e5e0"] { stroke: #b0b0b0; }
      svg line[stroke="#898781"] { stroke: #5c5c5c; }
    }`;
    doc.head.append(style);
  }

  _print() {
    if (!IS_IOS) {
      this._frame?.contentWindow?.print();
      return;
    }
    // window.open() must run in the tap itself, or Safari blocks it, so the
    // signed link is made in advance (_signPrintUrl) and renewed before it
    // expires.
    const report = this._reports.find((r) => r.id === this._selected);
    if (this._printUrl && Date.now() < this._printUrl.validUntil) {
      window.open(this._printUrl.url, "_blank");
    } else if (report) {
      this._signPrintUrl(report).then(() => this._printUrl && window.open(this._printUrl.url, "_blank"));
    }
  }

  // A link to the report's PDF (or HTML, if there's none) that works without
  // the access token, which a newly opened page can't send. Home Assistant
  // signs it for the logged-in user; it expires after SIGNED_URL_TTL.
  async _signPrintUrl(report) {
    const ext = report.pdf ? "pdf" : "html";
    try {
      const { path } = await this._hass.callWS({
        type: "auth/sign_path",
        path: `/api/${API}/${encodeURIComponent(report.id)}.${ext}`,
        expires: SIGNED_URL_TTL,
      });
      if (this._selected !== report.id) return;
      this._printUrl = {
        url: this._hass.hassUrl ? this._hass.hassUrl(path) : path,
        validUntil: Date.now() + (SIGNED_URL_TTL - 60) * 1000,
      };
    } catch (err) {
      console.warn("Energy report: couldn't sign the print link", err);
    }
  }

  async _downloadPdf() {
    const id = this._selected;
    try {
      if (!this._pdfUrl) {
        const response = await this._hass.fetchWithAuth(`/api/${API}/${encodeURIComponent(id)}.pdf`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        this._pdfUrl = URL.createObjectURL(await response.blob());
      }
    } catch (err) {
      alert(this._t("downloadFailed", { error: err.message }));
      return;
    }
    const link = document.createElement("a");
    link.href = this._pdfUrl;
    link.download = `energy_report_${id}.pdf`;
    link.click();
  }

  _revokePdf() {
    if (this._pdfUrl) URL.revokeObjectURL(this._pdfUrl);
    this._pdfUrl = null;
  }

  _showMessage(text) {
    const message = document.createElement("p");
    message.className = "message";
    message.textContent = text;
    this._main.replaceChildren(message);
    this._frame = null;
  }
}

customElements.define("ha-energy-report-panel", EnergyReportPanel);

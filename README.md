# CertIFIED — Local Browser Automation & Course Workflow

A professional, fully local automation platform for the course
**[msmehub.org/youthempoweredng](https://msmehub.org/youthempoweredng/)**.

CertIFIED registers generated Nigerian participants, pushes course videos
to the end, completes assessments and surveys, captures certificates, and
keeps every piece of evidence on your Windows machine.

**Stack:** Python + Flask · Playwright/Chromium · SQLite · vanilla HTML/CSS/JS.
No cloud hosting, no cloud databases, no paid infrastructure, no online APIs.

---

## Quick start

```bat
start.bat
```

or manually:

```bat
cd cerTIFIED
python -m pip install -r requirements.txt   (first run only)
python main.py
```

Then open **http://127.0.0.1:8765** in your browser.

> First run also needs the Chromium browser for Playwright:
> `python -m playwright install chromium`

---

## Project layout

```
cerTIFIED/
├── main.py                 Flask server + API + dashboard entry point
├── start.bat               One-click launcher (Windows)
├── requirements.txt       flask, playwright
├── README.md
├── config/
│   └── config.json        All tunables (batch, surveys, selectors, Drive)
├── dashboard/
│   ├── index.html         Dashboard shell
│   ├── style.css          Modern responsive dark theme
│   └── app.js             Live polling UI (no frameworks)
├── automation/
│   ├── browser.py         Playwright/Chromium session helper
│   ├── workflow.py        Course workflow engine (8 stages)
│   ├── engine.py           Batch runner: Start/Pause/Resume/Stop
│   └── evidence.py         Certificate capture, dedupe, index, Drive copy
├── workflows/
│   └── analyzer.py         Baseline capture, stage comparison, diagnosis
├── data/
│   ├── database.py         SQLite schema + DAO (Cert_remote.sqlite3)
│   ├── generator.py        Nigerian profile generator (~2 800-name pool)
│   └── exports.py          CSV / JSON export helpers
├── certificates/           Evidence root, organized YEAR/WEEK_xx/
│   └── _index.json         Local certificate index
├── QA/
│   └── 2026/WEEK_01/
│       ├── screenshots/     Diagnostic screenshots per session
│       └── reports/         Exported session reports
├── logs/                   Runtime logs (DB-backed activity log)
└── tests/
    └── test_all.py          17 unit tests (generator, DB, analyzer,
                             evidence, exports)
```

---

## Dashboard

| Area | What you get |
|---|---|
| Stats | Total / successful / failed / pending sessions, certificates captured, batch progress, execution speed (sessions per hour) |
| Controls | Start · Pause · Resume · Stop · Retry Failed |
| Config | Sessions per batch, interval, scenario, survey defaults, assessment options, Drive folder |
| History | Full session table with stage trace, durations, retries, errors |
| Logs | Live activity log feed |
| Errors | Error table with diagnostic screenshots |
| Certificates | Gallery of captured certificates (click to open, open locally) |
| Exports | Sessions CSV/JSON, certificates CSV/JSON, logs CSV, full report JSON |

## Workflow engine

Stages (each retried, each recorded, each diagnosable):

1. **navigate** — open the course site, wait out the Cloudflare challenge
2. **enter_course** — follow *GET STARTED* to the course platform
3. **register_or_login** — register with the generated profile
4. **complete_lessons** — seek every video to the end, mark lessons complete
5. **assessments** — answer with the configured option (A/B/C/D or cycling)
6. **surveys** — *How did you hear about us* → Adebayo John · Age 22–35 ·
   Student No (~35% answer **Yes** with a real school) · School N/A
7. **certificate** — detect issuance (profile dashboard fallback), crop the
   certificate element only
8. **finalize** — save PNG + JSON metadata, dedupe by SHA-256, update index

Selectors are configurable in `config/config.json` → `selectors`, so page
changes never require code edits.

## Workflow intelligence

- The **first successful execution** is saved as the baseline
  (`workflows/baseline.json` + DB table `workflow_baseline`).
- Later runs compare expected vs actual stages, detect missing elements
  and failed steps, record unexpected page changes, save diagnostic
  screenshots and produce actionable error reports.
- `workflows/analyzer.py::ai_assist` is the hook where a local AI model can
  later analyse reports — modular by design.

## Participant data generator

- ~2 800-name pool (male/female given names + surnames) ⇒ **15 000+ unique
  full names** with no repeats (process-wide registry, seeded from the DB
  on startup so uniqueness survives restarts).
- Nigerian emails (`.com/.ng` domains), 11-digit mobile numbers
  (`0803-456-7890`), readable test passwords, unique session IDs.
- Scenarios: `default` (Option B), `student_yes`, `scenario_a`,
  `scenario_c`, `varied` (A/B/C/D cycling) — option B is **not** assumed
  always correct.
- ~35% of profiles answer the school question with a real Nigerian school.

## Database (`data/Cert_remote.sqlite3`)

Tables: `sessions`, `participants`, `certificates`, `errors`, `logs`,
`workflow_baseline`. Every session carries a unique `session_id`,
execution status, timestamps, stage trace, certificate path, retry count,
batch id and duplicate hashes.

## Google Drive folder (optional)

Set `evidence.drive_folder` in the dashboard (Configuration tab) to an
existing local Google Drive sync path. Approved certificates and metadata
are copied there as ordinary files — no cloud API involved.

## Tests

```bat
python -m unittest discover -s tests -v
```

17 tests cover the generator (pool size, 15k uniqueness, school rate),
database lifecycle, analyzer comparison, evidence dedupe and exports.
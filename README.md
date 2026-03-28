# Naukri Auto-Apply (Windows, Python + Playwright)

A desktop automation tool that logs into Naukri, searches Software Engineering jobs, applies only to native Naukri flows, skips external redirects, tracks deduplication in SQLite, and sends a post-run email summary.

## 1) Prerequisites

- Windows with Python `3.10+`
- `pip` available in PATH
- Chrome/Chromium-compatible desktop environment (Playwright Chromium will be installed)

## 2) Installation

```bash
# 1. Move into project directory
cd naukri-autoapply

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Install Playwright browser
playwright install chromium
```

## 3) Gmail App Password (for SMTP)

Gmail requires an App Password for SMTP if 2-Step Verification is enabled:

1. Open [Google Account Security](https://myaccount.google.com/security).
2. Enable **2-Step Verification** (if not already enabled).
3. Go to **App passwords**.
4. Create a new app password (Mail / Other custom name).
5. Copy the 16-character password and paste it into the app's **SMTP App Password** field.

Use:
- SMTP Host: `smtp.gmail.com`
- SMTP Port: `587`

## 4) Run the app

```bash
python main.py
```

In the UI:
- Fill Naukri credentials and job filters.
- Fill SMTP details and notification email.
- Click **Save SMTP Settings** (first run).
- Click **Start Auto Apply**.

### Optional: LLM-assisted Easy Apply answers

The app can auto-answer screening questions in Naukri Easy Apply:

- It first uses your `Candidate Profile JSON` (skills/experience/etc.).
- For remaining unanswered yes/no questions, it can call an LLM **only when those questions appear**.
- If LLM is not configured or API limit/quota is reached, it falls back to **Yes** by default.

Fill these optional fields in the UI:

- `LLM API Key (optional)` -> your provider key.
- `LLM Model (optional)` -> model name from your provider.
- `LLM Base URL (optional)` -> only if your provider needs custom endpoint.

The current code includes built-in resume context for answering screening questions, so no resume path input is required.

If you leave LLM fields empty, no API calls are made.

## 5) What it does

- Runs Playwright in **non-headless** mode (visible browser).
- Detects CAPTCHA and pauses with a dashboard message until solved.
- Adds random human-like delays (`1.5` to `4.0` seconds).
- Applies only when flow stays on Naukri domain.
- Skips external redirects (Workday, Taleo, Greenhouse, etc.).
- Prevents duplicate applications with SQLite (`applied_jobs.db`).
- Sends an HTML summary email at the end of each run.

## 6) First-run setup (`.env`)

On first launch, SMTP settings can be saved into `.env` automatically from the UI:

- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_SENDER_EMAIL`
- `SMTP_APP_PASSWORD`
- `NOTIFICATION_EMAIL`

These values are loaded automatically in subsequent runs.

Optional LLM values can also be stored:

- `LLM_API_KEY`
- `LLM_MODEL`
- `LLM_BASE_URL`

## 7) Project structure

```text
naukri-autoapply/
├── main.py
├── bot.py
├── emailer.py
├── db.py
├── requirements.txt
└── README.md
```

## 8) Disclaimer

Use this tool responsibly and at your own risk. Automation may violate or conflict with Naukri Terms of Service, and the website UI/flow can change at any time, which may break selectors or behavior. You are responsible for compliance with all platform policies and applicable laws.


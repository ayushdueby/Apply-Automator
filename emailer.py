import html
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Callable, Dict, List


def _build_summary_html(summary: Dict) -> str:
    applied_rows = ""
    applied_jobs: List[Dict[str, str]] = summary.get("applied_jobs", [])

    if applied_jobs:
        for job in applied_jobs:
            title = html.escape(job.get("title", "Unknown Title"))
            company = html.escape(job.get("company", "Unknown Company"))
            url = html.escape(job.get("url", ""))
            applied_rows += (
                f"<tr><td>{title}</td><td>{company}</td>"
                f"<td><a href='{url}'>{url}</a></td></tr>"
            )
    else:
        applied_rows = "<tr><td colspan='3'>No jobs applied in this run.</td></tr>"

    return f"""
    <html>
      <body style="font-family: Arial, sans-serif; color: #222;">
        <h2>Naukri Auto-Apply Summary</h2>
        <p><strong>Date:</strong> {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</p>
        <ul>
          <li>Total jobs found: <strong>{summary.get("total_found", 0)}</strong></li>
          <li>Total applied: <strong>{summary.get("total_applied", 0)}</strong></li>
          <li>Total skipped (external): <strong>{summary.get("skipped_external", 0)}</strong></li>
          <li>Total skipped (already applied): <strong>{summary.get("skipped_already_applied", 0)}</strong></li>
          <li>Total failed: <strong>{summary.get("failed", 0)}</strong></li>
        </ul>
        <h3>Applied Jobs</h3>
        <table border="1" cellpadding="6" cellspacing="0" style="border-collapse: collapse;">
          <thead>
            <tr>
              <th>Title</th>
              <th>Company</th>
              <th>URL</th>
            </tr>
          </thead>
          <tbody>
            {applied_rows}
          </tbody>
        </table>
      </body>
    </html>
    """


def send_summary_email(
    smtp_host: str,
    smtp_port: int,
    sender_email: str,
    app_password: str,
    recipient_email: str,
    summary: Dict,
    logger: Callable[[str], None],
) -> None:
    subject = (
        f"Naukri Auto-Apply Summary - {datetime.now().strftime('%Y-%m-%d')} - "
        f"{summary.get('total_applied', 0)} jobs applied"
    )
    body_html = _build_summary_html(summary)

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = sender_email
    message["To"] = recipient_email
    message.attach(MIMEText(body_html, "html"))

    logger("Sending summary email...")
    with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
        server.starttls()
        server.login(sender_email, app_password)
        server.sendmail(sender_email, [recipient_email], message.as_string())
    logger(f"Summary email sent to {recipient_email}.")


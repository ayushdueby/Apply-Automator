import queue
import threading
import json
from datetime import datetime
from pathlib import Path
from tkinter import END, BOTH, LEFT, RIGHT, TOP, X, messagebox, ttk
import tkinter as tk
from tkinter.scrolledtext import ScrolledText

from dotenv import dotenv_values, load_dotenv, set_key

from bot import BotConfig, run_auto_apply
from db import JobDatabase
from emailer import send_summary_email


class NaukriAutoApplyApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Naukri Auto-Apply Dashboard")
        self.root.geometry("900x740")

        self.base_dir = Path(__file__).resolve().parent
        self.env_path = self.base_dir / ".env"
        self.db_path = self.base_dir / "applied_jobs.db"

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.result_queue: "queue.Queue[dict]" = queue.Queue()
        self.worker_thread = None

        self._build_ui()
        self._load_env_defaults()
        self._log("Ready.")
        if not self.env_path.exists():
            self._log("First run detected: SMTP and LLM fields are optional.")

        self.root.after(250, self._poll_queues)

    def _build_ui(self) -> None:
        main_frame = ttk.Frame(self.root, padding=12)
        main_frame.pack(fill=BOTH, expand=True)

        form_frame = ttk.Frame(main_frame)
        form_frame.pack(fill=X, side=TOP)

        self.inputs = {}
        row = 0

        def add_field(label: str, key: str, show: str = "") -> None:
            nonlocal row
            ttk.Label(form_frame, text=label, width=28).grid(
                row=row, column=0, sticky="w", padx=4, pady=5
            )
            entry = ttk.Entry(form_frame, width=60, show=show)
            entry.grid(row=row, column=1, sticky="ew", padx=4, pady=5)
            self.inputs[key] = entry
            row += 1

        add_field("Naukri Email", "naukri_email")
        add_field("Naukri Password", "naukri_password", show="*")
        add_field("Job Title / Keywords", "keyword")
        add_field("Location", "location")
        add_field("Experience (years)", "experience_years")
        add_field("Max Applications per Run", "max_applications")
        add_field("Candidate Profile JSON", "candidate_profile")
        add_field("LLM API Key (optional)", "llm_api_key", show="*")
        add_field("LLM Model (optional)", "llm_model")
        add_field("LLM Base URL (optional)", "llm_base_url")
        add_field("Email for Notifications", "notify_email")
        add_field("SMTP Host", "smtp_host")
        add_field("SMTP Port", "smtp_port")
        add_field("SMTP Sender Email", "smtp_sender")
        add_field("SMTP App Password", "smtp_password", show="*")

        form_frame.columnconfigure(1, weight=1)

        button_frame = ttk.Frame(main_frame, padding=(0, 10))
        button_frame.pack(fill=X, side=TOP)

        self.start_btn = ttk.Button(
            button_frame, text="Start Auto Apply", command=self.start_bot
        )
        self.start_btn.pack(side=LEFT, padx=4)

        self.save_btn = ttk.Button(
            button_frame, text="Save SMTP Settings", command=self.save_smtp_settings
        )
        self.save_btn.pack(side=LEFT, padx=4)

        self.log_text = ScrolledText(main_frame, height=24, wrap="word")
        self.log_text.pack(fill=BOTH, expand=True, side=RIGHT)
        self.log_text.configure(state="disabled")

        self.inputs["keyword"].insert(0, "Software Developer")
        self.inputs["location"].insert(0, "India")
        self.inputs["experience_years"].insert(0, "1")
        self.inputs["max_applications"].insert(0, "20")
        self.inputs["candidate_profile"].insert(
            0,
            '{"skills":"java,python","notice_period_days":"30","current_ctc":"8 LPA","expected_ctc":"12 LPA","summary":"Backend developer with Java and Python experience."}',
        )
        self.inputs["llm_model"].insert(0, "gemini-2.0-flash")
        self.inputs["llm_base_url"].insert(0, "https://generativelanguage.googleapis.com/v1beta/openai/")
        self.inputs["smtp_host"].insert(0, "smtp.gmail.com")
        self.inputs["smtp_port"].insert(0, "587")

    def _load_env_defaults(self) -> None:
        if self.env_path.exists():
            load_dotenv(self.env_path)
            values = dotenv_values(self.env_path)
            self._set_if_present("smtp_host", values.get("SMTP_HOST"))
            self._set_if_present("smtp_port", values.get("SMTP_PORT"))
            self._set_if_present("smtp_sender", values.get("SMTP_SENDER_EMAIL"))
            self._set_if_present("smtp_password", values.get("SMTP_APP_PASSWORD"))
            self._set_if_present("notify_email", values.get("NOTIFICATION_EMAIL"))
            self._set_if_present("llm_api_key", values.get("LLM_API_KEY"))
            self._set_if_present("llm_model", values.get("LLM_MODEL"))
            self._set_if_present("llm_base_url", values.get("LLM_BASE_URL"))

    def _set_if_present(self, key: str, value: str | None) -> None:
        if value:
            self.inputs[key].delete(0, END)
            self.inputs[key].insert(0, value)

    def _collect_form(self) -> dict:
        values = {name: entry.get().strip() for name, entry in self.inputs.items()}
        return values

    def _validate_form(self, values: dict) -> tuple[bool, str]:
        required = ["naukri_email", "naukri_password"]
        missing = [k for k in required if not values.get(k)]
        if missing:
            return False, f"Please fill all fields. Missing: {', '.join(missing)}"

        try:
            exp_text = values.get("experience_years", "").strip()
            max_apps_text = values.get("max_applications", "").strip()
            smtp_port_text = values.get("smtp_port", "").strip()
            if exp_text:
                int(exp_text)
            max_apps = int(max_apps_text) if max_apps_text else 20
            if max_apps <= 0:
                return False, "Max applications must be greater than 0."
            if smtp_port_text:
                int(smtp_port_text)
        except ValueError:
            return False, "Experience, max applications, and SMTP port must be numbers."

        raw_profile = values.get("candidate_profile", "").strip()
        if raw_profile:
            try:
                parsed = json.loads(raw_profile)
                if not isinstance(parsed, dict):
                    return False, "Candidate Profile JSON must be an object."
            except json.JSONDecodeError:
                return False, "Candidate Profile JSON is invalid. Use valid JSON format."

        return True, ""

    def save_smtp_settings(self) -> None:
        values = self._collect_form()
        smtp_fields = ["smtp_host", "smtp_port", "smtp_sender", "smtp_password", "notify_email"]
        if any(not values[k] for k in smtp_fields):
            messagebox.showerror(
                "Missing SMTP Values",
                "Fill SMTP host/port/sender/app-password and notification email first.",
            )
            return

        self._persist_env(values)
        self._log("SMTP settings saved to .env.")
        messagebox.showinfo("Saved", "SMTP settings were saved to .env successfully.")

    def _persist_env(self, values: dict) -> None:
        if not self.env_path.exists():
            self.env_path.write_text("", encoding="utf-8")
        if values.get("smtp_host"):
            set_key(str(self.env_path), "SMTP_HOST", values["smtp_host"])
        if values.get("smtp_port"):
            set_key(str(self.env_path), "SMTP_PORT", values["smtp_port"])
        if values.get("smtp_sender"):
            set_key(str(self.env_path), "SMTP_SENDER_EMAIL", values["smtp_sender"])
        if values.get("smtp_password"):
            set_key(str(self.env_path), "SMTP_APP_PASSWORD", values["smtp_password"])
        if values.get("notify_email"):
            set_key(str(self.env_path), "NOTIFICATION_EMAIL", values["notify_email"])
        if values.get("llm_api_key"):
            set_key(str(self.env_path), "LLM_API_KEY", values["llm_api_key"])
        if values.get("llm_model"):
            set_key(str(self.env_path), "LLM_MODEL", values["llm_model"])
        if values.get("llm_base_url"):
            set_key(str(self.env_path), "LLM_BASE_URL", values["llm_base_url"])

    def start_bot(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            messagebox.showwarning("Run in Progress", "Automation is already running.")
            return

        values = self._collect_form()
        ok, error = self._validate_form(values)
        if not ok:
            messagebox.showerror("Invalid Input", error)
            return

        self._persist_env(values)
        self.start_btn.configure(state="disabled")
        self._log("Starting auto-apply run...")

        self.worker_thread = threading.Thread(
            target=self._run_bot_worker, args=(values,), daemon=True
        )
        self.worker_thread.start()

    def _run_bot_worker(self, values: dict) -> None:
        def logger(message: str) -> None:
            ts = datetime.now().strftime("%H:%M:%S")
            self.log_queue.put(f"[{ts}] {message}")

        summary = None
        db = JobDatabase(str(self.db_path))
        try:
            candidate_profile = {}
            raw_profile = values.get("candidate_profile", "").strip()
            if raw_profile:
                candidate_profile = json.loads(raw_profile)

            config = BotConfig(
                naukri_email=values["naukri_email"],
                naukri_password=values["naukri_password"],
                keyword=values.get("keyword", "").strip() or "Software Developer -Test -Automation",
                location=values.get("location", "").strip() or "India",
                experience_years=int(values.get("experience_years", "").strip() or "1"),
                max_applications=int(values.get("max_applications", "").strip() or "20"),
                candidate_profile=candidate_profile,
                llm_api_key=values.get("llm_api_key", "").strip(),
                llm_model=values.get("llm_model", "").strip(),
                llm_base_url=values.get("llm_base_url", "").strip(),
            )
            summary = run_auto_apply(config=config, db=db, logger=logger)
            logger("Auto-apply run completed.")

            smtp_fields = ["smtp_host", "smtp_port", "smtp_sender", "smtp_password", "notify_email"]
            if all(values.get(field, "").strip() for field in smtp_fields):
                send_summary_email(
                    smtp_host=values["smtp_host"],
                    smtp_port=int(values["smtp_port"]),
                    sender_email=values["smtp_sender"],
                    app_password=values["smtp_password"],
                    recipient_email=values["notify_email"],
                    summary=summary,
                    logger=logger,
                )
            else:
                logger("SMTP details not fully provided. Skipping summary email.")
        except Exception as exc:
            logger(f"Run failed with error: {exc}")
            if summary is None:
                summary = {
                    "total_found": 0,
                    "total_applied": 0,
                    "skipped_external": 0,
                    "skipped_already_applied": 0,
                    "skipped_filtered": 0,
                    "failed": 1,
                    "applied_jobs": [],
                }
        finally:
            db.close()
            self.result_queue.put(summary)

    def _poll_queues(self) -> None:
        while True:
            try:
                log_line = self.log_queue.get_nowait()
                self._log(log_line)
            except queue.Empty:
                break

        while True:
            try:
                summary = self.result_queue.get_nowait()
            except queue.Empty:
                break
            self.start_btn.configure(state="normal")
            self._show_summary(summary)

        self.root.after(250, self._poll_queues)

    def _show_summary(self, summary: dict) -> None:
        lines = [
            "Run Summary",
            f"Total jobs found: {summary.get('total_found', 0)}",
            f"Total applied: {summary.get('total_applied', 0)}",
            f"Skipped (external): {summary.get('skipped_external', 0)}",
            f"Skipped (already applied): {summary.get('skipped_already_applied', 0)}",
            f"Skipped (title filtered): {summary.get('skipped_filtered', 0)}",
            f"Failed: {summary.get('failed', 0)}",
            "",
            "Applied jobs:",
        ]
        applied_jobs = summary.get("applied_jobs", [])
        if not applied_jobs:
            lines.append("- None")
        else:
            for job in applied_jobs:
                lines.append(f"- {job.get('title')} | {job.get('company')} | {job.get('url')}")

        self._log("=" * 70)
        for line in lines:
            self._log(line)
        self._log("=" * 70)
        messagebox.showinfo("Run Complete", "\n".join(lines[:6]))

    def _log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert(END, f"{message}\n")
        self.log_text.see(END)
        self.log_text.configure(state="disabled")


def main() -> None:
    root = tk.Tk()
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    app = NaukriAutoApplyApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()


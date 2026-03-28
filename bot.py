import random
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Tuple
from urllib.parse import quote_plus

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import BrowserContext, Page, sync_playwright

from db import JobDatabase


LogFn = Callable[[str], None]

DEFAULT_RESUME_CONTEXT = """
Ayush Dubey Software Engineer
linkedin.com/in/ayush-dubey-399a1a231 ayushdubeymanu@gmail.com
github.com/ayushdueby +91-9560752808
Summary
Software Engineer with 1 year of experience building backend systems using Java and Spring Boot in FinTech. Expert in multithreading, concurrency control, transaction management, and REST API development. Proficient in Agile methodologies, ORM with Hibernate and JPA, MySQL, MongoDB, and event-driven architectures.
Technical Skills
Languages: Java, C++, SQL
Frameworks: Spring Boot, Spring Data JPA, Hibernate, React, Microservices
Backend: RESTful APIs, WebSocket, Multithreading, Concurrency, Transaction Management, JDBC, ORM, Distributed Systems
Databases: MySQL, MongoDB Atlas, Query Optimization
Tools: Maven, Git, GitHub, Postman, IntelliJ IDEA, VS Code, Jira
Practices: Agile, Scrum, SDLC, Code Reviews, Unit Testing, Debugging
Experience
FNZ Group (FinTech), Gurgaon, India, Software Developer, Jan 2025 - Present
- Developed REST backend services using Java, Spring Boot, Spring Data JPA, Hibernate, and MySQL supporting 100000+ users.
- Integrated 100+ REST and SOAP APIs improving automation by 60%.
- Engineered transaction management and locking strategies for data consistency.
- Optimized DB queries and indexing for performance.
Coding Ninjas, Remote, Code Solutions Assistant, Sep 2023 - Dec 2023
- Resolved 300+ DSA doubts with strong debugging and optimization.
Projects
Mini Kafka - Distributed Event Streaming System (Java, Spring Boot, JPA, Hibernate, MySQL)
Low-Latency Stock Exchange Matching Engine (Java, Spring Boot, MongoDB, WebSocket, Java Concurrency)
Education
Delhi Technological University, B.Tech Electronics Engineering (Minor CS), GPA 8.0/10.0, Aug 2021 - May 2025
Kendriya Vidyalaya Shalimar Bagh, Class XII CBSE 96%, Apr 2020 - Mar 2021
Achievements
Research paper accepted at ICCCNet 2025 (Springer LNNS, Scopus)
AIR 2 RoboCup Jr. India; AIR 5 ISRO Space Kidz
NPTEL Silver Medalist (Top 10%)
Solved 1500+ DSA problems
""".strip()


@dataclass
class BotConfig:
    naukri_email: str
    naukri_password: str
    keyword: str
    location: str
    experience_years: int
    max_applications: int
    candidate_profile: Dict[str, Any]
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""


def random_delay() -> None:
    time.sleep(random.uniform(1.5, 4.0))


def is_naukri_url(url: str) -> bool:
    return "naukri.com" in (url or "").lower()


def detect_captcha(page: Page) -> bool:
    # Keep detection strict and visibility-based to avoid false positives
    # from hidden/static text nodes that include "captcha".
    selectors = [
        "iframe[src*='captcha']:visible",
        "iframe[title*='captcha' i]:visible",
        "iframe[src*='recaptcha']:visible",
        "iframe[src*='hcaptcha']:visible",
        "div.g-recaptcha:visible",
        "div.h-captcha:visible",
        "div[class*='captcha' i]:visible",
    ]
    for selector in selectors:
        try:
            if page.locator(selector).first.is_visible(timeout=500):
                return True
        except Exception:
            continue
    return False


def wait_for_captcha_resolution(page: Page, logger: LogFn) -> None:
    if not detect_captcha(page):
        return
    logger("CAPTCHA detected - please solve it in the browser window.")
    waited_seconds = 0
    while detect_captcha(page):
        time.sleep(5)
        waited_seconds += 5
        if waited_seconds % 30 == 0:
            logger("Still waiting for CAPTCHA resolution...")
    logger("CAPTCHA resolved. Continuing automation.")


def _safe_inner_text(locator) -> str:
    try:
        if locator.count() > 0:
            return locator.first.inner_text(timeout=1500).strip()
    except Exception:
        return ""
    return ""


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip().lower())


def _profile_text(config: BotConfig, key: str, default: str = "") -> str:
    value = config.candidate_profile.get(key, default)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value or default)


def _profile_skills(config: BotConfig) -> List[str]:
    raw = config.candidate_profile.get("skills", [])
    if isinstance(raw, str):
        raw = [s.strip() for s in raw.split(",") if s.strip()]
    if not isinstance(raw, list):
        return []
    return [_normalize_text(str(skill)) for skill in raw if str(skill).strip()]


def _question_needs_yes_no(block_text: str) -> bool:
    text = _normalize_text(block_text)
    if not text:
        return False
    yes_no_markers = (" yes ", " no ", " yes\n", " no\n", " yes/", "/no")
    if not any(marker in f" {text} " for marker in yes_no_markers):
        return False
    question_markers = ("do you", "have you", "are you", "can you", "will you", "?")
    return any(marker in text for marker in question_markers)


def _extract_yes_no_question_blocks(page: Page) -> List[Tuple[Any, str]]:
    blocks = page.locator("fieldset, div, li")
    max_blocks = min(blocks.count(), 140)
    results: List[Tuple[Any, str]] = []
    for idx in range(max_blocks):
        block = blocks.nth(idx)
        text = _safe_inner_text(block)
        if _question_needs_yes_no(text):
            results.append((block, text))
    return results


def _is_yes_no_already_answered(block) -> bool:
    selected_radio = block.locator("input[type='radio']:checked")
    if selected_radio.count() > 0:
        return True
    selected_aria = block.locator("[aria-checked='true']")
    return selected_aria.count() > 0


def _select_yes_or_no(block, option_text: str, logger: LogFn) -> bool:
    option = block.locator(
        f"label:has-text('{option_text}'), span:has-text('{option_text}'), button:has-text('{option_text}')"
    )
    if option.count() > 0:
        try:
            option.first.click(timeout=1200)
            logger(f"Answered question as {option_text}.")
            return True
        except Exception:
            pass

    radio = block.locator(
        f"input[type='radio'][value='{option_text.lower()}'], input[type='radio'][aria-label*='{option_text}' i]"
    )
    if radio.count() > 0:
        try:
            radio.first.check(timeout=1200)
            logger(f"Answered question as {option_text}.")
            return True
        except Exception:
            pass
    return False


def _is_company_site_apply(page: Page) -> bool:
    btn = page.locator(
        "button:has-text('Apply on company site'), a:has-text('Apply on company site')"
    )
    return btn.count() > 0


def _answer_yes_no_questions(page: Page, config: BotConfig, logger: LogFn) -> int:
    answered = 0
    skills = _profile_skills(config)
    for block, raw_text in _extract_yes_no_question_blocks(page):
        if _is_yes_no_already_answered(block):
            continue
        text = _normalize_text(raw_text)
        if "relevant work ex" not in text and "relevant experience" not in text:
            continue

        if skills:
            should_answer_yes = any(skill in text for skill in skills)
        else:
            should_answer_yes = True
        option_text = "Yes" if should_answer_yes else "No"
        if _select_yes_or_no(block, option_text, logger):
            answered += 1
    return answered


def _llm_is_configured(config: BotConfig) -> bool:
    return bool(config.llm_api_key and config.llm_model)


def _llm_yes_no_answer(question: str, config: BotConfig, logger: LogFn) -> str:
    if not _llm_is_configured(config):
        return "yes"

    resume_context = _profile_text(config, "resume_context", DEFAULT_RESUME_CONTEXT)

    try:
        from openai import OpenAI

        client_kwargs: Dict[str, str] = {"api_key": config.llm_api_key}
        if config.llm_base_url:
            client_kwargs["base_url"] = config.llm_base_url
        client = OpenAI(**client_kwargs)
        response = client.chat.completions.create(
            model=config.llm_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Answer a job screening yes/no question using only resume context. "
                        "If uncertain, answer Yes. Return exactly one word: Yes or No."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Resume Context:\n{resume_context[:12000]}\n\n"
                        f"Question:\n{question}"
                    ),
                },
            ],
            max_tokens=4,
            temperature=0,
        )
        answer = (
            response.choices[0].message.content
            if response.choices and response.choices[0].message
            else ""
        )
        answer = (answer or "").strip().lower()
        if "no" in answer and "yes" not in answer:
            return "no"
        return "yes"
    except Exception as exc:
        text = str(exc).lower()
        if any(k in text for k in ("rate limit", "429", "quota", "insufficient_quota")):
            logger("LLM quota/limit reached. Falling back to Yes.")
        else:
            logger(f"LLM unavailable. Falling back to Yes. ({exc})")
        return "yes"


def _answer_remaining_questions(page: Page, config: BotConfig, logger: LogFn) -> int:
    answered = 0
    for block, raw_text in _extract_yes_no_question_blocks(page):
        if _is_yes_no_already_answered(block):
            continue

        # Call LLM only for remaining unanswered question blocks.
        choice = _llm_yes_no_answer(raw_text, config, logger)
        option_text = "No" if choice == "no" else "Yes"
        if _select_yes_or_no(block, option_text, logger):
            answered += 1
            continue

        # Guaranteed fallback.
        if option_text != "Yes" and _select_yes_or_no(block, "Yes", logger):
            answered += 1
    if answered > 0:
        logger(f"Answered {answered} remaining screening question(s).")
    return answered


def _fill_easy_apply_inputs(page: Page, config: BotConfig, logger: LogFn) -> int:
    filled = 0
    field_rules = [
        ("notice", _profile_text(config, "notice_period_days", "30")),
        ("current ctc", _profile_text(config, "current_ctc", "")),
        ("expected ctc", _profile_text(config, "expected_ctc", "")),
        ("total experience", str(config.experience_years)),
        ("relevant experience", str(config.experience_years)),
        ("current location", _profile_text(config, "current_location", config.location)),
        ("preferred location", _profile_text(config, "preferred_location", config.location)),
        ("phone", _profile_text(config, "phone", "")),
    ]

    for keyword, answer in field_rules:
        if not answer:
            continue
        candidates = page.locator(
            f"input[placeholder*='{keyword}' i], input[name*='{keyword}' i], input[id*='{keyword}' i], textarea[placeholder*='{keyword}' i], textarea[name*='{keyword}' i]"
        )
        count = min(candidates.count(), 3)
        for i in range(count):
            field = candidates.nth(i)
            try:
                if field.is_visible(timeout=500):
                    field.fill(answer, timeout=1200)
                    filled += 1
            except Exception:
                continue

    summary = _profile_text(config, "summary", "")
    if summary:
        cover_fields = page.locator(
            "textarea[placeholder*='cover' i], textarea[name*='cover' i], textarea[placeholder*='why' i]"
        )
        if cover_fields.count() > 0:
            try:
                cover_fields.first.fill(summary, timeout=1200)
                filled += 1
            except Exception:
                pass

    if filled > 0:
        logger(f"Filled {filled} easy-apply fields.")
    return filled


def _advance_easy_apply(page: Page, logger: LogFn) -> bool:
    buttons = page.locator(
        "button:has-text('Continue'), button:has-text('Next'), button:has-text('Review'), button:has-text('Submit'), button:has-text('Apply')"
    )
    count = min(buttons.count(), 6)
    for i in range(count):
        btn = buttons.nth(i)
        label = _normalize_text(_safe_inner_text(btn))
        if not label:
            continue
        try:
            if btn.is_enabled(timeout=500):
                btn.click(timeout=1200)
                page.wait_for_timeout(1500)
                logger(f"Clicked easy-apply action: {label}")
                return True
        except Exception:
            continue
    return False


def _handle_easy_apply(page: Page, config: BotConfig, logger: LogFn) -> None:
    # Multi-step forms often need several passes of answer -> continue.
    for _ in range(5):
        answered = _answer_yes_no_questions(page, config, logger)
        answered += _answer_remaining_questions(page, config, logger)
        filled = _fill_easy_apply_inputs(page, config, logger)
        moved = _advance_easy_apply(page, logger)
        if answered == 0 and filled == 0 and not moved:
            break
        random_delay()


def login(page: Page, config: BotConfig, logger: LogFn) -> None:
    logger("Opening Naukri homepage...")
    page.goto("https://www.naukri.com", wait_until="domcontentloaded", timeout=60000)
    random_delay()

    login_btn = page.locator("a#login_Layer, a[title='Jobseeker Login'], a:has-text('Login')")
    if login_btn.count() == 0:
        raise RuntimeError("Unable to find Naukri login button.")
    login_btn.first.click()
    random_delay()

    email_input = page.locator(
        "input[type='text'][placeholder*='Email'], input[type='text'][id*='usernameField']"
    )
    password_input = page.locator("input[type='password']")
    if email_input.count() == 0 or password_input.count() == 0:
        raise RuntimeError("Unable to locate login form fields.")

    email_input.first.fill(config.naukri_email)
    random_delay()
    password_input.first.fill(config.naukri_password)
    random_delay()

    submit = page.locator("button[type='submit'], button:has-text('Login')")
    if submit.count() == 0:
        raise RuntimeError("Unable to locate login submit button.")
    submit.first.click()
    random_delay()

    wait_for_captcha_resolution(page, logger)

    try:
        page.wait_for_selector(
            "div.nI-gNb-drawer, a[title='View and Update Profile'], div.info__heading",
            timeout=30000,
        )
    except PlaywrightTimeoutError as exc:
        raise RuntimeError(
            "Login may have failed. Please verify credentials and solve any challenges."
        ) from exc

    logger("Login successful.")


def _extract_jobs_from_page(page: Page) -> List[Dict[str, str]]:
    jobs = page.eval_on_selector_all(
        "article.jobTuple, div.srp-jobtuple-wrapper, div.cust-job-tuple",
        """
        (cards) => cards.map(card => {
            const titleNode = card.querySelector("a.title, a.jobTupleHeader, a[title]");
            const companyNode = card.querySelector("a.comp-name, span.comp-name, div.comp-name");
            const title = titleNode ? titleNode.textContent.trim() : "Unknown Title";
            const company = companyNode ? companyNode.textContent.trim() : "Unknown Company";
            const url = titleNode ? (titleNode.href || "") : "";
            return { title, company, url };
        }).filter(j => j.url)
        """,
    )
    return jobs or []


def _goto_search(page: Page, config: BotConfig, logger: LogFn) -> None:
    keyword_q = quote_plus(config.keyword.strip())
    location = config.location.strip()
    if location:
        location_q = quote_plus(location)
        search_url = (
            f"https://www.naukri.com/{keyword_q}-jobs-in-{location_q}"
            f"?k={keyword_q}&l={location_q}&experience={config.experience_years}"
        )
    else:
        search_url = (
            f"https://www.naukri.com/{keyword_q}-jobs"
            f"?k={keyword_q}&experience={config.experience_years}"
        )
    logger("Opening job search results...")
    page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
    random_delay()
    wait_for_captcha_resolution(page, logger)


def _get_apply_button(page: Page):
    selectors = (
        "button:has-text('Apply')",
        "a:has-text('Apply'):not(:has-text('company site'))",
    )
    for selector in selectors:
        locator = page.locator(selector)
        if locator.count() > 0:
            return locator.first
    return None


def _is_target_software_developer_role(title: str) -> bool:
    t = _normalize_text(title)
    if "software developer" not in t:
        return False
    excluded_terms = [
        "test",
        "testing",
        "automation",
        "qa",
        "quality assurance",
        "sdet",
        "quality engineer",
    ]
    return not any(term in t for term in excluded_terms)


def _finalize_native_apply(target_page: Page) -> str:
    random_delay()
    content = target_page.content().lower()

    already_markers = [
        "already applied",
        "you have already applied",
    ]
    success_markers = [
        "applied successfully",
        "application submitted",
        "your application has been sent",
        "successfully applied",
    ]
    for marker in already_markers:
        if marker in content:
            return "already_applied"
    for marker in success_markers:
        if marker in content:
            return "applied"
    return "applied"


def apply_to_job(
    page: Page,
    context: BrowserContext,
    config: BotConfig,
    job: Dict[str, str],
    db: JobDatabase,
    logger: LogFn,
) -> str:
    title = job.get("title", "Unknown Title")
    company = job.get("company", "Unknown Company")
    url = job.get("url", "")
    if not url:
        return "failed"

    if db.has_applied(url):
        logger(f"Already applied earlier - skipping: {title} at {company}")
        return "skipped_already_applied"

    logger(f"Opening job: {title} at {company}")
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    random_delay()
    wait_for_captcha_resolution(page, logger)

    if _is_company_site_apply(page):
        logger(f"Skipped (company-site apply): {title} at {company}")
        return "skipped_external"

    apply_btn = _get_apply_button(page)
    if not apply_btn:
        logger(f"Failed - apply button not found: {title} at {company}")
        return "failed"

    starting_url = page.url
    new_tab = None

    try:
        with context.expect_page(timeout=4000) as page_info:
            apply_btn.click()
        new_tab = page_info.value
        new_tab.wait_for_load_state("domcontentloaded", timeout=10000)
    except PlaywrightTimeoutError:
        pass

    target_page = page
    if new_tab:
        if not is_naukri_url(new_tab.url):
            logger(f"Skipped (external redirect): {title} at {company}")
            new_tab.close()
            return "skipped_external"
        target_page = new_tab
    elif not is_naukri_url(page.url):
        logger(f"Skipped (external redirect): {title} at {company}")
        return "skipped_external"
    elif page.url != starting_url:
        random_delay()

    wait_for_captcha_resolution(target_page, logger)
    _handle_easy_apply(target_page, config, logger)
    status = _finalize_native_apply(target_page)

    if target_page is not page:
        target_page.close()
        page.bring_to_front()

    if status == "already_applied":
        logger(f"Already applied on Naukri - skipping DB insert: {title} at {company}")
        return "skipped_already_applied"

    inserted = db.mark_applied(title=title, company=company, url=url)
    if inserted:
        logger(f"Applied successfully: {title} at {company}")
    else:
        logger(f"Already tracked in DB - skipping: {title} at {company}")
        return "skipped_already_applied"
    return "applied"


def run_auto_apply(config: BotConfig, db: JobDatabase, logger: LogFn) -> Dict:
    summary = {
        "total_found": 0,
        "total_applied": 0,
        "skipped_external": 0,
        "skipped_already_applied": 0,
        "skipped_filtered": 0,
        "failed": 0,
        "applied_jobs": [],
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=False, slow_mo=120)
        context = browser.new_context()
        page = context.new_page()

        try:
            login(page, config, logger)
            _goto_search(page, config, logger)

            page_number = 1
            while summary["total_applied"] < config.max_applications and page_number <= 20:
                logger(f"Scanning results page {page_number}...")
                page.wait_for_timeout(1500)
                wait_for_captcha_resolution(page, logger)

                jobs = _extract_jobs_from_page(page)
                summary["total_found"] += len(jobs)
                logger(f"Found {len(jobs)} jobs on page {page_number}.")

                for job in jobs:
                    if summary["total_applied"] >= config.max_applications:
                        break
                    title = job.get("title", "")
                    if not _is_target_software_developer_role(title):
                        summary["skipped_filtered"] += 1
                        logger(f"Skipped (non-SDE title): {title}")
                        continue
                    try:
                        status = apply_to_job(page, context, config, job, db, logger)
                    except Exception as exc:
                        status = "failed"
                        logger(
                            f"Failed while applying to {job.get('title', 'job')} - {exc}"
                        )

                    if status == "applied":
                        summary["total_applied"] += 1
                        summary["applied_jobs"].append(
                            {
                                "title": job.get("title", "Unknown Title"),
                                "company": job.get("company", "Unknown Company"),
                                "url": job.get("url", ""),
                            }
                        )
                    elif status == "skipped_external":
                        summary["skipped_external"] += 1
                    elif status == "skipped_already_applied":
                        summary["skipped_already_applied"] += 1
                    else:
                        summary["failed"] += 1

                    random_delay()

                if summary["total_applied"] >= config.max_applications:
                    logger("Reached max applications limit for this run.")
                    break

                next_btn = page.locator(
                    "a[title='Next'], a.styles_btn-secondary__2AsIP:has-text('Next'), a:has-text('Next')"
                )
                if next_btn.count() == 0:
                    logger("No more pages found.")
                    break

                classes = next_btn.first.get_attribute("class") or ""
                if "disabled" in classes.lower():
                    logger("Next button disabled. Stopping pagination.")
                    break

                next_btn.first.click()
                page.wait_for_load_state("domcontentloaded", timeout=45000)
                random_delay()
                page_number += 1

        finally:
            context.close()
            browser.close()

    return summary


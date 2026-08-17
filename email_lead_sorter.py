"""Email Lead Sorter - a local Windows desktop utility.

Country labels describe the best evidence available for a lead's domain. They
are deliberately conservative: hosting locations and generic TLDs are not
treated as a business address.
"""

from __future__ import annotations

import csv
import datetime as dt
import html
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any

import requests
import tldextract


APP_NAME = "Email Lead Sorter"
APP_FOLDER = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
DEFAULT_OUTPUT = APP_FOLDER / "output"
APP_DATA = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Email Lead Sorter"
DOMAIN_CACHE_PATH = APP_DATA / "domain_cache.json"
EXTRACT = tldextract.TLDExtract(suffix_list_urls=())
WEB_TIMEOUT_SECONDS = 3.5
MAX_WORKERS = 16
CACHE_DAYS = 30
MAX_VISIBLE_LEADS = 5_000

# ISO 3166 country-code TLDs. Generic and shared TLDs are intentionally absent:
# they cannot reliably establish a business location.
CCTLD_COUNTRIES = {
    "ac": "Ascension Island", "ad": "Andorra", "ae": "United Arab Emirates",
    "af": "Afghanistan", "ag": "Antigua and Barbuda", "ai": "Anguilla",
    "al": "Albania", "am": "Armenia", "ao": "Angola", "aq": "Antarctica",
    "ar": "Argentina", "as": "American Samoa", "at": "Austria",
    "au": "Australia", "aw": "Aruba", "ax": "Aland Islands",
    "az": "Azerbaijan", "ba": "Bosnia and Herzegovina", "bb": "Barbados",
    "bd": "Bangladesh", "be": "Belgium", "bf": "Burkina Faso",
    "bg": "Bulgaria", "bh": "Bahrain", "bi": "Burundi", "bj": "Benin",
    "bm": "Bermuda", "bn": "Brunei", "bo": "Bolivia", "bq": "Caribbean Netherlands",
    "br": "Brazil", "bs": "Bahamas", "bt": "Bhutan", "bw": "Botswana",
    "by": "Belarus", "bz": "Belize", "ca": "Canada", "cc": "Cocos Islands",
    "cd": "Democratic Republic of the Congo", "cf": "Central African Republic",
    "cg": "Republic of the Congo", "ch": "Switzerland", "ci": "Cote d'Ivoire",
    "ck": "Cook Islands", "cl": "Chile", "cm": "Cameroon", "cn": "China",
    "co": "Colombia", "cr": "Costa Rica", "cu": "Cuba", "cv": "Cabo Verde",
    "cw": "Curacao", "cx": "Christmas Island", "cy": "Cyprus",
    "cz": "Czechia", "de": "Germany", "dj": "Djibouti", "dk": "Denmark",
    "dm": "Dominica", "do": "Dominican Republic", "dz": "Algeria",
    "ec": "Ecuador", "ee": "Estonia", "eg": "Egypt", "er": "Eritrea",
    "es": "Spain", "et": "Ethiopia", "fi": "Finland", "fj": "Fiji",
    "fk": "Falkland Islands", "fm": "Micronesia", "fo": "Faroe Islands",
    "fr": "France", "ga": "Gabon", "gd": "Grenada", "ge": "Georgia",
    "gf": "French Guiana", "gg": "Guernsey", "gh": "Ghana", "gi": "Gibraltar",
    "gl": "Greenland", "gm": "Gambia", "gn": "Guinea", "gp": "Guadeloupe",
    "gq": "Equatorial Guinea", "gr": "Greece", "gt": "Guatemala",
    "gu": "Guam", "gw": "Guinea-Bissau", "gy": "Guyana", "hk": "Hong Kong",
    "hm": "Heard Island and McDonald Islands", "hn": "Honduras", "hr": "Croatia",
    "ht": "Haiti", "hu": "Hungary", "id": "Indonesia", "ie": "Ireland",
    "il": "Israel", "im": "Isle of Man", "in": "India", "io": "British Indian Ocean Territory",
    "iq": "Iraq", "ir": "Iran", "is": "Iceland", "it": "Italy", "je": "Jersey",
    "jm": "Jamaica", "jo": "Jordan", "jp": "Japan", "ke": "Kenya",
    "kg": "Kyrgyzstan", "kh": "Cambodia", "ki": "Kiribati", "km": "Comoros",
    "kn": "Saint Kitts and Nevis", "kp": "North Korea", "kr": "South Korea",
    "kw": "Kuwait", "ky": "Cayman Islands", "kz": "Kazakhstan", "la": "Laos",
    "lb": "Lebanon", "lc": "Saint Lucia", "li": "Liechtenstein", "lk": "Sri Lanka",
    "lr": "Liberia", "ls": "Lesotho", "lt": "Lithuania", "lu": "Luxembourg",
    "lv": "Latvia", "ly": "Libya", "ma": "Morocco", "mc": "Monaco",
    "md": "Moldova", "me": "Montenegro", "mg": "Madagascar", "mh": "Marshall Islands",
    "mk": "North Macedonia", "ml": "Mali", "mm": "Myanmar", "mn": "Mongolia",
    "mo": "Macao", "mp": "Northern Mariana Islands", "mq": "Martinique",
    "mr": "Mauritania", "ms": "Montserrat", "mt": "Malta", "mu": "Mauritius",
    "mv": "Maldives", "mw": "Malawi", "mx": "Mexico", "my": "Malaysia",
    "mz": "Mozambique", "na": "Namibia", "nc": "New Caledonia", "ne": "Niger",
    "nf": "Norfolk Island", "ng": "Nigeria", "ni": "Nicaragua", "nl": "Netherlands",
    "no": "Norway", "np": "Nepal", "nr": "Nauru", "nu": "Niue", "nz": "New Zealand",
    "om": "Oman", "pa": "Panama", "pe": "Peru", "pf": "French Polynesia",
    "pg": "Papua New Guinea", "ph": "Philippines", "pk": "Pakistan", "pl": "Poland",
    "pm": "Saint Pierre and Miquelon", "pn": "Pitcairn Islands", "pr": "Puerto Rico",
    "ps": "Palestine", "pt": "Portugal", "pw": "Palau", "py": "Paraguay",
    "qa": "Qatar", "re": "Reunion", "ro": "Romania", "rs": "Serbia",
    "ru": "Russia", "rw": "Rwanda", "sa": "Saudi Arabia", "sb": "Solomon Islands",
    "sc": "Seychelles", "sd": "Sudan", "se": "Sweden", "sg": "Singapore",
    "sh": "Saint Helena", "si": "Slovenia", "sj": "Svalbard and Jan Mayen",
    "sk": "Slovakia", "sl": "Sierra Leone", "sm": "San Marino", "sn": "Senegal",
    "so": "Somalia", "sr": "Suriname", "ss": "South Sudan", "st": "Sao Tome and Principe",
    "su": "Soviet Union", "sv": "El Salvador", "sx": "Sint Maarten",
    "sy": "Syria", "sz": "Eswatini", "tc": "Turks and Caicos Islands",
    "td": "Chad", "tf": "French Southern Territories", "tg": "Togo",
    "th": "Thailand", "tj": "Tajikistan", "tk": "Tokelau", "tl": "Timor-Leste",
    "tm": "Turkmenistan", "tn": "Tunisia", "to": "Tonga", "tr": "Turkiye",
    "tt": "Trinidad and Tobago", "tv": "Tuvalu", "tw": "Taiwan", "tz": "Tanzania",
    "ua": "Ukraine", "ug": "Uganda", "uk": "United Kingdom", "us": "United States",
    "uy": "Uruguay", "uz": "Uzbekistan", "va": "Vatican City", "vc": "Saint Vincent and the Grenadines",
    "ve": "Venezuela", "vg": "British Virgin Islands", "vi": "U.S. Virgin Islands",
    "vn": "Vietnam", "vu": "Vanuatu", "wf": "Wallis and Futuna", "ws": "Samoa",
    "ye": "Yemen", "yt": "Mayotte", "za": "South Africa", "zm": "Zambia",
    "zw": "Zimbabwe",
}

ISO_COUNTRIES = {
    "US": "United States", "GB": "United Kingdom", "DE": "Germany",
    "FR": "France", "CA": "Canada", "AU": "Australia", "NZ": "New Zealand",
    "IE": "Ireland", "NL": "Netherlands", "BE": "Belgium", "CH": "Switzerland",
    "AT": "Austria", "ES": "Spain", "IT": "Italy", "PT": "Portugal",
    "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland",
    "PL": "Poland", "CZ": "Czechia", "JP": "Japan", "KR": "South Korea",
    "CN": "China", "IN": "India", "SG": "Singapore", "HK": "Hong Kong",
    "AE": "United Arab Emirates", "SA": "Saudi Arabia", "BR": "Brazil",
    "MX": "Mexico", "AR": "Argentina", "ZA": "South Africa",
}

EMAIL_RE = re.compile(r"^[^@\s]+@([^@\s]+\.[^@\s]+)$")
COUNTRY_FIELD_RE = re.compile(r'"addressCountry"\s*:\s*"([A-Za-z]{2})"', re.I)
PAGE_COUNTRY_RE = re.compile(
    r"\b(" + "|".join(re.escape(country) for country in sorted(set(ISO_COUNTRIES.values()), key=len, reverse=True)) + r")\b",
    re.I,
)


@dataclass
class Lead:
    email: str
    domain: str
    country: str
    method: str
    confidence: str
    detail: str


def extract_domain(email: str) -> str:
    match = EMAIL_RE.match(email.strip().lower())
    return match.group(1).rstrip(".") if match else ""


def clean_filename(country: str) -> str:
    return re.sub(r'[<>:"/\\|?*]+', "_", country).replace(" ", "_")


def country_from_tld(domain: str) -> tuple[str, str, str, str] | None:
    parsed = EXTRACT(domain)
    suffix_parts = parsed.suffix.lower().split(".")
    for part in reversed(suffix_parts):
        if part in CCTLD_COUNTRIES:
            return (
                CCTLD_COUNTRIES[part],
                "ccTLD",
                "High",
                f".{part} is the domain's country-code registration jurisdiction",
            )
    return None


def json_ld_country(payload: Any) -> str | None:
    if isinstance(payload, dict):
        country = payload.get("addressCountry")
        if isinstance(country, str):
            return ISO_COUNTRIES.get(country.upper())
        for value in payload.values():
            result = json_ld_country(value)
            if result:
                return result
    elif isinstance(payload, list):
        for value in payload:
            result = json_ld_country(value)
            if result:
                return result
    return None


def country_from_website(domain: str) -> tuple[str, str, str, str] | None:
    headers = {"User-Agent": f"{APP_NAME}/1.0 (lead classification)"}
    for scheme in ("https", "http"):
        try:
            response = requests.get(
                f"{scheme}://{domain}",
                headers=headers,
                timeout=WEB_TIMEOUT_SECONDS,
                allow_redirects=True,
            )
            response.raise_for_status()
        except requests.RequestException:
            continue

        page = response.text[:350_000]
        scripts = re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            page,
            flags=re.I | re.S,
        )
        for script in scripts:
            try:
                country = json_ld_country(json.loads(html.unescape(script).strip()))
            except json.JSONDecodeError:
                country = None
            if country:
                return country, "Website structured address", "High", "Public JSON-LD addressCountry"

        code_match = COUNTRY_FIELD_RE.search(page)
        if code_match and (country := ISO_COUNTRIES.get(code_match.group(1).upper())):
            return country, "Website structured address", "High", "Public addressCountry field"

        text = re.sub(r"<[^>]+>", " ", page)
        matches = PAGE_COUNTRY_RE.findall(html.unescape(text))
        normalized = [match.title() for match in matches]
        if normalized:
            count = Counter(normalized)
            country, occurrences = count.most_common(1)[0]
            if occurrences >= 2:
                return country, "Website context", "Low", f"Country mentioned {occurrences} times on public page"
    return None


def classify_domain(domain: str, use_context: bool) -> tuple[str, str, str, str]:
    tld_result = country_from_tld(domain)
    if tld_result:
        return tld_result

    if use_context:
        context_result = country_from_website(domain)
        if context_result:
            return context_result

    return (
        "Needs Review",
        "No reliable evidence",
        "None",
        "Generic/shared TLD and no public business-address evidence",
    )


def load_domain_cache() -> dict[str, dict[str, Any]]:
    try:
        with DOMAIN_CACHE_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_domain_cache(cache: dict[str, dict[str, Any]]) -> None:
    try:
        APP_DATA.mkdir(parents=True, exist_ok=True)
        with DOMAIN_CACHE_PATH.open("w", encoding="utf-8") as handle:
            json.dump(cache, handle, indent=2, sort_keys=True)
    except OSError:
        pass


def cached_result(cache: dict[str, dict[str, Any]], domain: str) -> tuple[str, str, str, str] | None:
    record = cache.get(domain)
    if not isinstance(record, dict):
        return None
    try:
        checked = dt.datetime.fromisoformat(str(record["checked_at"]))
        if dt.datetime.now() - checked > dt.timedelta(days=CACHE_DAYS):
            return None
        result = record["result"]
        if not isinstance(result, list) or len(result) != 4:
            return None
        return tuple(str(value) for value in result)  # type: ignore[return-value]
    except (KeyError, TypeError, ValueError):
        return None


class EmailLeadSorter(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.geometry("980x620")
        self.minsize(780, 500)
        self.configure(bg="#f0f0f0")
        self.leads: list[Lead] = []
        self.loaded_emails: list[str] = []
        self.country_counts: Counter[str] = Counter()
        self.visible_leads = 0
        self.pending = 0
        self.processing = False
        self.events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self.pause_event = threading.Event()
        self.stop_event = threading.Event()
        self.output_dir = DEFAULT_OUTPUT
        self.context_var = tk.BooleanVar(value=False)
        self.path_var = tk.StringVar(value="No CSV selected")
        self.output_var = tk.StringVar(value=str(self.output_dir))
        self.progress_var = tk.DoubleVar(value=0)
        self.status_var = tk.StringVar(value="Import a CSV, then choose Start.")
        self._set_window_icon()
        self._build_styles()
        self._build_ui()
        self.after(100, self._drain_events)

    def _set_window_icon(self) -> None:
        icon_path = Path(__file__).with_name("lead_sorter.ico")
        if icon_path.exists():
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

    def _build_styles(self) -> None:
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Treeview", rowheight=23, font=("Segoe UI", 9), background="#ffffff", fieldbackground="#ffffff")
        style.configure("Treeview.Heading", font=("Segoe UI Semibold", 9))
        style.configure("Accent.TButton", font=("Segoe UI Semibold", 9), padding=(12, 6))
        style.configure("TButton", font=("Segoe UI", 10), padding=(10, 7))
        style.configure("TCheckbutton", font=("Segoe UI", 9))

    def _build_ui(self) -> None:
        header = tk.Frame(self, bg="#f0f0f0", padx=18, pady=12, relief="groove", borderwidth=1)
        header.pack(fill="x")
        tk.Label(header, text=APP_NAME, font=("Segoe UI Semibold", 18), fg="#1f1f1f", bg="#f0f0f0").pack(anchor="w")
        tk.Label(
            header,
            text="Fast local ccTLD sorting. Optional website verification provides additional evidence for generic domains.",
            font=("Segoe UI", 9), fg="#505050", bg="#f0f0f0",
        ).pack(anchor="w", pady=(3, 0))

        controls = tk.Frame(self, bg="#f0f0f0", padx=18, pady=12)
        controls.pack(fill="x")
        self.import_button = ttk.Button(controls, text="Import CSV", style="Accent.TButton", command=self.import_csv)
        self.import_button.grid(row=0, column=0, rowspan=2, padx=(0, 8))
        self.start_button = ttk.Button(controls, text="Start", style="Accent.TButton", command=self.start_processing)
        self.start_button.grid(row=0, column=1, padx=(0, 8))
        self.pause_button = ttk.Button(controls, text="Pause", command=self.toggle_pause, state="disabled")
        self.pause_button.grid(row=1, column=1, padx=(0, 8), pady=(7, 0))
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop_processing, state="disabled")
        self.stop_button.grid(row=0, column=2, rowspan=2, padx=(0, 12))
        ttk.Button(controls, text="Open output folder", command=self.open_output).grid(row=0, column=3, sticky="w")
        self.context_toggle = ttk.Checkbutton(
            controls,
            text="Deep website verification for generic domains (optional)",
            variable=self.context_var,
        )
        self.context_toggle.grid(row=0, column=4, columnspan=2, sticky="w", padx=14)
        ttk.Button(controls, text="Change selected country", command=self.override_selected).grid(row=1, column=4, sticky="w", padx=14, pady=(7, 0))
        ttk.Button(controls, text="Save all now", command=self.save_outputs).grid(row=1, column=5, sticky="w", pady=(7, 0))

        details = tk.Frame(self, bg="#f0f0f0", padx=18)
        details.pack(fill="x", pady=(0, 12))
        tk.Label(details, text="Input:", font=("Segoe UI Semibold", 9), bg="#f0f0f0", fg="#345").grid(row=0, column=0, sticky="nw")
        tk.Label(details, textvariable=self.path_var, font=("Segoe UI", 9), bg="#f0f0f0", fg="#52606d", wraplength=950, justify="left").grid(row=0, column=1, sticky="w")
        tk.Label(details, text="Output:", font=("Segoe UI Semibold", 9), bg="#f0f0f0", fg="#345").grid(row=1, column=0, sticky="nw", pady=(4, 0))
        tk.Label(details, textvariable=self.output_var, font=("Segoe UI", 9), bg="#f0f0f0", fg="#52606d", wraplength=950, justify="left").grid(row=1, column=1, sticky="w", pady=(4, 0))

        body = tk.PanedWindow(self, orient=tk.HORIZONTAL, sashrelief="sunken", bg="#f0f0f0", bd=0)
        body.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        table_frame = tk.Frame(body, bg="white", relief="sunken", borderwidth=1)
        stats_frame = tk.Frame(body, bg="white", width=190, relief="sunken", borderwidth=1)
        body.add(table_frame, stretch="always")
        body.add(stats_frame, minsize=210)

        columns = ("email", "domain", "country", "method", "confidence", "detail")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        headings = {"email": "Email", "domain": "Domain", "country": "Country", "method": "Method", "confidence": "Confidence", "detail": "Evidence"}
        widths = {"email": 230, "domain": 180, "country": 165, "method": 175, "confidence": 85, "detail": 350}
        for key in columns:
            self.tree.heading(key, text=headings[key])
            self.tree.column(key, width=widths[key], minwidth=80, anchor="w")
        vertical_scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        horizontal_scrollbar = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vertical_scrollbar.set, xscrollcommand=horizontal_scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=(1, 0))
        vertical_scrollbar.grid(row=0, column=1, sticky="ns", pady=(1, 0))
        horizontal_scrollbar.grid(row=1, column=0, sticky="ew", padx=(1, 0))
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)
        self.tree.bind("<Double-1>", lambda _: self.override_selected())

        tk.Label(stats_frame, text="Country totals", font=("Segoe UI Semibold", 12), bg="white", fg="#17324d").pack(anchor="w", padx=12, pady=(12, 8))
        self.stats_list = tk.Listbox(stats_frame, borderwidth=0, highlightthickness=0, font=("Segoe UI", 10), activestyle="none")
        stats_scrollbar = ttk.Scrollbar(stats_frame, orient="vertical", command=self.stats_list.yview)
        self.stats_list.configure(yscrollcommand=stats_scrollbar.set)
        self.stats_list.pack(side="left", fill="both", expand=True, padx=(12, 0), pady=(0, 12))
        stats_scrollbar.pack(side="right", fill="y", padx=(0, 8), pady=(0, 12))

        footer = tk.Frame(self, bg="#ffffff", padx=24, pady=13)
        footer.pack(fill="x")
        ttk.Progressbar(footer, variable=self.progress_var, maximum=100).pack(side="left", fill="x", expand=True, padx=(0, 16))
        tk.Label(footer, textvariable=self.status_var, font=("Segoe UI", 9), bg="#ffffff", fg="#435466").pack(side="right")

    def import_csv(self) -> None:
        if self.processing:
            return
        file_path = filedialog.askopenfilename(
            title="Select lead CSV",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not file_path:
            return
        try:
            with open(file_path, "r", newline="", encoding="utf-8-sig") as handle:
                rows = list(csv.DictReader(handle))
        except UnicodeDecodeError:
            with open(file_path, "r", newline="", encoding="latin-1") as handle:
                rows = list(csv.DictReader(handle))
        except OSError as error:
            messagebox.showerror(APP_NAME, f"Could not read the CSV.\n\n{error}")
            return

        if not rows or not rows[0]:
            messagebox.showerror(APP_NAME, "The selected CSV has no header row or leads.")
            return
        columns = {name.lower().strip(): name for name in rows[0] if name}
        email_column = columns.get("emails") or columns.get("email")
        if not email_column:
            messagebox.showerror(APP_NAME, "The CSV must include an 'emails' or 'email' column.")
            return

        emails = [str(row.get(email_column, "")).strip() for row in rows if str(row.get(email_column, "")).strip()]
        if not emails:
            messagebox.showerror(APP_NAME, "No non-empty email values were found.")
            return

        self.loaded_emails = emails
        self.path_var.set(file_path)
        self.output_dir = DEFAULT_OUTPUT / dt.date.today().isoformat()
        self.output_var.set(str(self.output_dir))
        self.status_var.set(f"Loaded {len(emails):,} email lead(s). Choose Start when ready.")

    def start_processing(self) -> None:
        if self.processing:
            return
        if not self.loaded_emails:
            messagebox.showinfo(APP_NAME, "Import a CSV before starting.")
            return
        self.leads = []
        self.country_counts.clear()
        self.visible_leads = 0
        self.tree.delete(*self.tree.get_children())
        self.stats_list.delete(0, tk.END)
        self.pending = len(self.loaded_emails)
        self.progress_var.set(0)
        self.stop_event.clear()
        self.pause_event.clear()
        self.processing = True
        self.import_button.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.context_toggle.configure(state="disabled")
        self.pause_button.configure(state="normal", text="Pause")
        self.stop_button.configure(state="normal")
        mode = "deep website verification" if self.context_var.get() else "local TLD-only sorting"
        self.status_var.set(f"Checking {self.pending:,} lead(s) using {mode}...")
        thread = threading.Thread(
            target=self._process_leads,
            args=(list(self.loaded_emails), self.context_var.get()),
            daemon=True,
        )
        thread.start()

    def toggle_pause(self) -> None:
        if not self.processing:
            return
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.pause_button.configure(text="Pause")
            self.status_var.set("Processing resumed.")
        else:
            self.pause_event.set()
            self.pause_button.configure(text="Resume")
            self.status_var.set("Pausing after active website checks complete...")

    def stop_processing(self) -> None:
        if not self.processing:
            return
        self.stop_event.set()
        self.pause_event.clear()
        self.pause_button.configure(state="disabled")
        self.stop_button.configure(state="disabled")
        self.status_var.set("Stopping after active website checks complete...")

    def _wait_for_permission(self) -> bool:
        while self.pause_event.is_set() and not self.stop_event.is_set():
            time.sleep(0.1)
        return not self.stop_event.is_set()

    def _process_leads(self, emails: list[str], use_context: bool) -> None:
        domain_emails: dict[str, list[str]] = {}
        for email in emails:
            if not self._wait_for_permission():
                self.events.put(("stopped", None))
                return
            domain = extract_domain(email)
            if not domain:
                self.events.put(("lead", Lead(email, "", "Needs Review", "Validation", "None", "Invalid email address")))
                continue
            domain_emails.setdefault(domain, []).append(email)

        cache = load_domain_cache()
        uncached_domains: list[str] = []
        for domain, domain_leads in domain_emails.items():
            if not self._wait_for_permission():
                self.events.put(("stopped", None))
                return
            local_result = country_from_tld(domain)
            if local_result:
                self._emit_domain_leads(domain, domain_leads, local_result)
                continue
            previous_result = cached_result(cache, domain)
            if previous_result:
                country, method, confidence, detail = previous_result
                self._emit_domain_leads(
                    domain,
                    domain_leads,
                    (country, f"{method} (cached)", confidence, detail),
                )
                continue
            uncached_domains.append(domain)

        if not use_context:
            for domain in uncached_domains:
                if not self._wait_for_permission():
                    self.events.put(("stopped", None))
                    return
                self._emit_domain_leads(
                    domain,
                    domain_emails[domain],
                    ("Needs Review", "No reliable evidence", "None", "Generic/shared TLD; deep website verification is disabled"),
                )
            self.events.put(("finished", None))
            return

        executor = ThreadPoolExecutor(max_workers=MAX_WORKERS)
        pending_futures: dict[Future[tuple[str, str, str, str]], str] = {}
        domain_iterator = iter(uncached_domains)
        checked_domains = 0
        try:
            while len(pending_futures) < MAX_WORKERS:
                try:
                    domain = next(domain_iterator)
                except StopIteration:
                    break
                pending_futures[executor.submit(classify_domain, domain, True)] = domain

            while pending_futures:
                if not self._wait_for_permission():
                    executor.shutdown(wait=True, cancel_futures=True)
                    self.events.put(("stopped", None))
                    return
                done, _ = wait(pending_futures, timeout=0.2, return_when=FIRST_COMPLETED)
                for future in done:
                    domain = pending_futures.pop(future)
                    try:
                        result = future.result()
                    except requests.RequestException:
                        result = ("Needs Review", "Website verification failed", "None", "The public website could not be reached")
                    cache[domain] = {"checked_at": dt.datetime.now().isoformat(), "result": list(result)}
                    self._emit_domain_leads(domain, domain_emails[domain], result)
                    checked_domains += 1
                    if checked_domains % 1_000 == 0:
                        save_domain_cache(cache)
                    if not self.stop_event.is_set():
                        try:
                            next_domain = next(domain_iterator)
                        except StopIteration:
                            continue
                        pending_futures[executor.submit(classify_domain, next_domain, True)] = next_domain
        finally:
            executor.shutdown(wait=True, cancel_futures=True)
        if self.stop_event.is_set():
            self.events.put(("stopped", None))
            return
        save_domain_cache(cache)
        self.events.put(("finished", None))

    def _emit_domain_leads(
        self,
        domain: str,
        emails: list[str],
        result: tuple[str, str, str, str],
    ) -> None:
        for email in emails:
            self.events.put(("lead", Lead(email, domain, *result)))

    def _drain_events(self) -> None:
        refresh_stats = False
        try:
            for _ in range(500):
                kind, payload = self.events.get_nowait()
                if kind == "lead":
                    lead: Lead = payload
                    self.leads.append(lead)
                    self.country_counts[lead.country] += 1
                    self._insert_lead(lead)
                    completed = len(self.leads)
                    self.progress_var.set((completed / self.pending) * 100 if self.pending else 0)
                    table_note = "" if completed <= MAX_VISIBLE_LEADS else f" Showing first {MAX_VISIBLE_LEADS:,} rows."
                    self.status_var.set(f"Classified {completed:,} of {self.pending:,} lead(s).{table_note}")
                    refresh_stats = True
                elif kind == "finished":
                    self.save_outputs(silent=True)
                    self._finish_processing(f"Finished {len(self.leads):,} lead(s). Saved to {self.output_dir}.")
                    self.progress_var.set(100)
                    refresh_stats = True
                elif kind == "stopped":
                    self.save_outputs(silent=True)
                    self._finish_processing(f"Stopped. Saved {len(self.leads):,} processed lead(s) to {self.output_dir}.")
                    refresh_stats = True
        except queue.Empty:
            pass
        if refresh_stats:
            self._refresh_stats()
        self.after(100, self._drain_events)

    def _finish_processing(self, message: str) -> None:
        self.processing = False
        self.pause_event.clear()
        self.import_button.configure(state="normal")
        self.start_button.configure(state="normal")
        self.context_toggle.configure(state="normal")
        self.pause_button.configure(state="disabled", text="Pause")
        self.stop_button.configure(state="disabled")
        self.status_var.set(message)

    def _insert_lead(self, lead: Lead) -> None:
        if self.visible_leads >= MAX_VISIBLE_LEADS:
            return
        self.tree.insert("", "end", values=(lead.email, lead.domain, lead.country, lead.method, lead.confidence, lead.detail))
        self.visible_leads += 1

    def _refresh_stats(self) -> None:
        self.stats_list.delete(0, tk.END)
        for country, count in sorted(self.country_counts.items(), key=lambda item: (-item[1], item[0])):
            self.stats_list.insert(tk.END, f"{country}: {count:,}")

    def choose_output(self) -> None:
        directory = filedialog.askdirectory(title="Choose output folder", initialdir=self.output_dir)
        if directory:
            self.output_dir = Path(directory) / dt.date.today().isoformat()
            self.output_var.set(str(self.output_dir))
            if self.leads:
                self.save_outputs(silent=True)

    def save_outputs(self, silent: bool = False) -> None:
        if not self.leads:
            if not silent:
                messagebox.showinfo(APP_NAME, "There are no classified leads to save yet.")
            return
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            grouped: dict[str, list[Lead]] = {}
            for lead in self.leads:
                grouped.setdefault(lead.country, []).append(lead)
            for country, leads in grouped.items():
                base_name = clean_filename(country)
                destination = self.output_dir / f"{base_name}.csv"
                with destination.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(
                        handle,
                        fieldnames=["email", "domain", "country", "method", "confidence", "evidence"],
                    )
                    writer.writeheader()
                    writer.writerows(
                        {
                            "email": lead.email,
                            "domain": lead.domain,
                            "country": lead.country,
                            "method": lead.method,
                            "confidence": lead.confidence,
                            "evidence": lead.detail,
                        }
                        for lead in leads
                    )
                domains = {lead.domain: lead for lead in leads if lead.domain}
                domain_destination = self.output_dir / f"{base_name}_domains.csv"
                with domain_destination.open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(
                        handle,
                        fieldnames=["domain", "country", "method", "confidence", "evidence"],
                    )
                    writer.writeheader()
                    writer.writerows(
                        {
                            "domain": lead.domain,
                            "country": lead.country,
                            "method": lead.method,
                            "confidence": lead.confidence,
                            "evidence": lead.detail,
                        }
                        for _, lead in sorted(domains.items())
                    )
            if not silent:
                self.status_var.set(f"Saved {len(grouped) * 2} lead and domain file(s) to {self.output_dir}.")
        except OSError as error:
            if not silent:
                messagebox.showerror(APP_NAME, f"Could not save the output files.\n\n{error}")
            else:
                self.status_var.set(f"Auto-save failed: {error}")

    def override_selected(self) -> None:
        selected = self.tree.selection()
        if not selected:
            messagebox.showinfo(APP_NAME, "Select a lead first, then choose its country.")
            return
        item = selected[0]
        lead_index = self.tree.index(item)
        lead = self.leads[lead_index]
        dialog = tk.Toplevel(self)
        dialog.title("Set lead country")
        dialog.transient(self)
        dialog.grab_set()
        dialog.resizable(False, False)
        tk.Label(dialog, text=f"Email: {lead.email}", font=("Segoe UI", 10)).pack(padx=20, pady=(18, 8))
        tk.Label(dialog, text="Country:", font=("Segoe UI Semibold", 10)).pack(anchor="w", padx=20)
        country_var = tk.StringVar(value=lead.country)
        entry = ttk.Entry(dialog, textvariable=country_var, width=38)
        entry.pack(padx=20, pady=(4, 14))
        entry.focus_set()

        def apply_override() -> None:
            country = country_var.get().strip()
            if not country:
                messagebox.showerror(APP_NAME, "A country name is required.", parent=dialog)
                return
            self.leads[lead_index] = Lead(lead.email, lead.domain, country, "Manual override", "Manual", "Assigned by reviewer")
            self.country_counts[lead.country] -= 1
            if self.country_counts[lead.country] == 0:
                del self.country_counts[lead.country]
            self.country_counts[country] += 1
            self.tree.item(item, values=(lead.email, lead.domain, country, "Manual override", "Manual", "Assigned by reviewer"))
            self._refresh_stats()
            self.save_outputs(silent=True)
            dialog.destroy()

        ttk.Button(dialog, text="Save country", style="Accent.TButton", command=apply_override).pack(pady=(0, 18))
        dialog.bind("<Return>", lambda _: apply_override())

    def open_output(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        webbrowser.open(self.output_dir.as_uri())


if __name__ == "__main__":
    EmailLeadSorter().mainloop()

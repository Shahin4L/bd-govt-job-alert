import os
import re
import sys
import time
from datetime import datetime
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

PROMPT = """আজকের তারিখ: {today} (বাংলাদেশ সময়)।
গুগল সার্চ করে বাংলাদেশের সরকারি/আধা-সরকারি চাকরির সেই সার্কুলারগুলো খুঁজে বের করো যেগুলো
গত ২৪-৪৮ ঘণ্টায় নতুন প্রকাশিত হয়েছে এবং যেগুলোতে গ্রেড ৬ থেকে ১০ (বেতন স্কেল ২০১৫ অনুযায়ী) পদ আছে।
সোর্স: alljobs.teletalk.com.bd, *.teletalk.com.bd সাবডোমেইন, প্রতিষ্ঠানের অফিসিয়াল সাইট, bdjobs.com, বিপিএসসি, সংবাদপত্রের চাকরির পাতা।

প্রতিটি সার্কুলারের জন্য দাও:
- প্রতিষ্ঠানের নাম
- পদের নাম ও গ্রেড (গ্রেড ৬-১০ এর মধ্যে যেগুলো)
- পদসংখ্যা
- আবেদন শুরুর তারিখ ও সময়
- আবেদনের শেষ তারিখ ও সময়
- আবেদনের লিংক এবং সার্কুলারের লিংক

নিয়ম:
- গ্রেড নিশ্চিত না হলে "গ্রেড অনিশ্চিত" লিখে আলাদা ভাগে রাখো।
- যে তথ্য পাওনি সেখানে "পাওয়া যায়নি" লিখো, অনুমান করো না।
- শেষে আলাদা করে "শিগগির শেষ হচ্ছে" ভাগে ৭ দিনের মধ্যে ডেডলাইন আছে এমন চলমান সার্কুলারগুলো দাও।
- নতুন সার্কুলার না পেলে সেটাই বলো।
- আউটপুট সহজ বাংলা প্লেইন টেক্সটে, কোনো মার্কডাউন চিহ্ন (*, #, _) ছাড়া। লিংক পুরো URL আকারে।
"""


SOURCES = (
    ("Teletalk Alljobs", "https://alljobs.teletalk.com.bd/"),
    ("BPSC", "https://bpsc.gov.bd/pages/static-pages/6ad5e44f3c97e6c4ab675017"),
)
HEADER = "📋 সরকারি চাকরির দৈনিক অ্যালার্ট (গ্রেড ৬–১০)"
UA = {"User-Agent": "BD-Govt-Job-Alert/2.0 (daily public circular reader)"}


class AlertError(Exception):
    pass


def ask_gemini():
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        raise AlertError("Gemini API key unavailable")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
        raise AlertError("Invalid Gemini model")
    today = datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%d %B %Y")
    instruction = PROMPT.format(today=today) + (
        "\nপ্রকাশের তারিখ ও আবেদন শেষের তারিখ আলাদা করে যাচাই করো। "
        "প্রতিটি নিশ্চিত তথ্যের সরকারি উৎস লিংক দাও। মেয়াদোত্তীর্ণ বিজ্ঞপ্তি বাদ দাও। "
        "উৎস যাচাই করতে না পারলে তা স্পষ্টভাবে বলো।"
    )
    try:
        response = requests.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            headers={"x-goog-api-key": key},
            json={"contents": [{"parts": [{"text": instruction}]}],
                  "tools": [{"google_search": {}}]},
            timeout=(15, 120),
        )
    except requests.RequestException:
        raise AlertError("Gemini network failure") from None
    if response.status_code != 200:
        raise AlertError(f"Gemini HTTP {response.status_code}")
    try:
        candidates = response.json().get("candidates") or []
        candidate = candidates[0]
        text = "\n".join(
            p["text"] for p in candidate.get("content", {}).get("parts", [])
            if isinstance(p.get("text"), str) and not p.get("thought")
        ).strip()
        grounded = candidate.get("groundingMetadata", {}).get("groundingChunks", [])
    except (ValueError, IndexError, KeyError, TypeError, AttributeError):
        raise AlertError("Gemini malformed or empty response") from None
    if not text or not grounded or candidate.get("finishReason") not in (None, "STOP"):
        raise AlertError("Gemini incomplete or ungrounded response")
    return text


def official_url(base, href):
    url = urljoin(base, href or "")
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme in ("https", "http") and (
        host == "teletalk.com.bd" or host.endswith(".teletalk.com.bd")
        or host == "bpsc.gov.bd" or host.endswith(".bpsc.gov.bd")
        or host.endswith(".oraclecloud15.com")
    ):
        return url
    return None


def parse_source(name, url, html):
    soup = BeautifulSoup(html, "html.parser")
    entries = []
    if name == "Teletalk Alljobs":
        for heading in soup.find_all("h4"):
            title = heading.get_text(" ", strip=True)
            if not re.search(r"\([A-Z0-9 -]{2,30}\)\s*$", title):
                continue
            link = None
            for parent in [heading, heading.parent, heading.parent.parent]:
                for a in parent.find_all("a", href=True):
                    if re.search(r"/jobs/government/\d+", a["href"]):
                        link = official_url(url, a["href"])
                        if link:
                            break
                if link:
                    break
            entries.append((title, link or url))
    elif name == "BPSC":
        for a in soup.find_all("a", href=True):
            title = a.get_text(" ", strip=True)
            if not re.search(r"বিজ্ঞপ্তির?\s*(ক্রমিক\s*নম্বর|নম্বর)|নিয়োগ\s*বিজ্ঞপ্তি|নিয়োগ\s*বিজ্ঞপ্তি", title):
                continue
            link = official_url(url, a["href"])
            if link and len(title) > 15:
                entries.append((title, link))
    return list(dict.fromkeys(entries))[:25]


def api_job_entries(rows, now):
    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = row.get("job_title_bn") or row.get("job_title")
        org = row.get("org_name_bn") or row.get("org_name")
        if not isinstance(title, str) or not isinstance(org, str):
            continue
        raw = row.get("deadline_date")
        try:
            deadline = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=ZoneInfo("Asia/Dhaka"))
            deadline = deadline.astimezone(ZoneInfo("Asia/Dhaka"))
        except (ValueError, TypeError):
            continue
        # Date-only values have no reliable time; retain today for manual checking.
        if deadline.date() < now.date():
            continue
        link = official_url(SOURCES[0][1], row.get("application_site_url") or "")
        if not link:
            link = SOURCES[0][1]
        vacancy = row.get("vacancy")
        vacancy = str(vacancy) if isinstance(vacancy, (str, int)) and vacancy != "" else "পাওয়া যায়নি"
        label = "৭ দিনের মধ্যে শেষ (তারিখ অনুযায়ী)" if (deadline.date() - now.date()).days <= 7 else "আবেদন শেষের তারিখ"
        summary = f"{org} — {title}\nপদসংখ্যা: {vacancy} | {label}: {deadline:%d-%m-%Y}\nগ্রেড ও প্রকাশের তারিখ: যাচাই প্রয়োজন"
        result.append((deadline, summary, link))
    result.sort(key=lambda entry: entry[0])
    return list(dict.fromkeys((title, link) for _, title, link in result))


def teletalk_api_entries():
    # Public search endpoint; small, bounded keyword requests, not exhaustive.
    rows = []
    for keyword in ("engineer", "officer", "director", "lecturer"):
        try:
            response = requests.get(
                "https://alljobs.teletalk.com.bd/api/v1/published-jobs/search",
                params={"searchKeyword": keyword},
                headers={"User-Agent": UA["User-Agent"], "Accept": "application/json"},
                timeout=(8, 12),
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                continue
            jobs = data.get("govtJobs")
            if not isinstance(jobs, list) and isinstance(data.get("data"), dict):
                jobs = data["data"].get("govtJobs")
            if isinstance(jobs, list):
                rows.extend(jobs)
        except (requests.RequestException, ValueError):
            print("WARNING: Teletalk public search unavailable for " + keyword, flush=True)
        time.sleep(0.4)
    now = datetime.now(ZoneInfo("Asia/Dhaka"))
    return api_job_entries(rows, now)[:12]


def fallback_report(reason):
    lines = [
        "⚠️ সীমিত তথ্য মোড — " + reason,
        "AI অনুসন্ধান সম্ভব হয়নি। নিচে সরকারি উৎস থেকে সরাসরি পাওয়া তালিকা।",
        "গ্রেড ৬–১০, প্রকাশের তারিখ, শূন্যপদ ও আবেদনের শেষ সময় নিশ্চিত নয়।",
        "এগুলো নতুন বিজ্ঞপ্তি বা ৭ দিনের মধ্যে শেষ হচ্ছে বলে ধরে নেবেন না।",
    ]
    count = 0
    for name, url in SOURCES:
        lines.extend(["", name, url])
        if name == "Teletalk Alljobs":
            api_entries = teletalk_api_entries()
            if api_entries:
                lines.append("কিছু পদভিত্তিক অনুসন্ধান ফল (সম্পূর্ণ তালিকা নয়):")
                for title, link in api_entries:
                    lines.append(f"• {title}\n{link}")
                count += len(api_entries)
                print(f"Teletalk public search: {len(api_entries)} entries", flush=True)
                continue
        try:
            response = requests.get(url, headers=UA, timeout=(10, 25))
            response.raise_for_status()
            entries = parse_source(name, url, response.text)
        except (requests.RequestException, ValueError):
            entries = []
            lines.append("উৎসে সংযোগ/পাঠের সমস্যা।")
            print(f"WARNING: {name} request failed", flush=True)
        else:
            if not entries:
                lines.append("স্বয়ংক্রিয়ভাবে তালিকা পড়া যায়নি; মূল লিংক দেখুন।")
                print(f"WARNING: {name} no extractable listings", flush=True)
        for title, link in entries:
            lines.append(f"• {title}\n{link}")
        count += len(entries)
        print(f"{name}: {len(entries)} unverified source entries", flush=True)
    if not count:
        lines.append("\nকোনো বিজ্ঞপ্তি যাচাই করা যায়নি; এর অর্থ নতুন চাকরি নেই নয়।")
    return "\n".join(lines), count


def split_message(text, limit=3500):
    # Reserve room for page labels, and avoid cutting normal lines or links.
    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit + 1)
        if cut <= 0:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        chunks.append(text)
    return chunks


def send_telegram(text):
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        raise AlertError("Telegram secrets missing")
    chunks = split_message(text)
    for i, chunk in enumerate(chunks, 1):
        payload = {"chat_id": chat, "text": f"[{i}/{len(chunks)}]\n{chunk}" if len(chunks) > 1 else chunk,
                   "disable_web_page_preview": True}
        for attempt in range(2):
            try:
                response = requests.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json=payload, timeout=(10, 40),
                )
            except requests.RequestException:
                # Avoid duplicate delivery if the request reached Telegram before timing out.
                raise AlertError("Telegram network error; delivery uncertain") from None
            try:
                data = response.json()
            except ValueError:
                data = {}
            if response.ok and data.get("ok") is True:
                break
            if response.status_code == 429 and attempt == 0:
                delay = data.get("parameters", {}).get("retry_after", 1)
                if isinstance(delay, int) and 0 <= delay <= 60:
                    time.sleep(delay + 1)
                    continue
            raise AlertError(f"Telegram HTTP {response.status_code}; check bot and chat permissions")
        print(f"Telegram message {i}/{len(chunks)} delivered", flush=True)


def main():
    stamp = datetime.now(ZoneInfo("Asia/Dhaka")).strftime("%d-%b-%Y | %I:%M %p")
    count = None
    try:
        report = ask_gemini()
        print("MODE: Gemini grounded", flush=True)
    except AlertError as exc:
        print(f"MODE: fallback; {exc}", flush=True)
        report, count = fallback_report(str(exc))
    try:
        send_telegram(f"{HEADER}\n{stamp} (BDT)\n\n{report}")
    except AlertError as exc:
        print(f"ERROR: {exc}", flush=True)
        return 1
    if count == 0:
        print("ERROR: no source listings extracted; warning delivered", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

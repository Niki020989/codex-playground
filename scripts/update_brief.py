"""Update the public edition using official releases and ECB reference rates."""

import json
import re
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

INDIA = ZoneInfo("Asia/Kolkata")
EDITION = Path("data/brief.json")
FEEDS = {
    "Reserve Bank of India": (
        "https://rbi.org.in/pressreleases_rss.xml",
        {"rbi.org.in", "www.rbi.org.in", "rbidocs.rbi.org.in", "website.rbi.org.in"},
    ),
    "Press Information Bureau": (
        "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=1",
        {"pib.gov.in", "www.pib.gov.in", "static.pib.gov.in"},
    ),
}
ECB_XML = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
TOPICS = (
    (r"\b(?:monetary policy|repo rate|mpc|interest rates?)\b", "Rates and policy",
     "Policy decisions and guidance can affect borrowing costs and bond yields."),
    (r"\b(?:cpi|wpi|consumer price|wholesale price|inflation)\b", "Inflation",
     "Price releases help track purchasing power and the outlook for interest rates."),
    (r"\b(?:gdp|iip|industrial production|growth estimates|national income)\b", "Economic growth",
     "Activity releases help show where economic growth is strengthening or slowing."),
    (r"\b(?:government securities|treasury bills?|state government securities|bond auctions?)\b", "Government bonds",
     "Government borrowing and auction results offer a read on bond demand and funding costs."),
    (r"\b(?:foreign exchange|forex reserves|foreign exchange reserves|balance of payments|exchange rate)\b", "Rupee and external sector",
     "External balances and currency developments help explain India's exposure to global markets."),
    (r"\b(?:exports?|imports?|trade balance|trade deficit|international trade)\b", "Trade",
     "Trade releases help track external demand and India's import costs."),
    (r"\b(?:tax revenue|gst collections?|fiscal deficit|union budget)\b", "Public finances",
     "Revenue and spending figures help track the government's borrowing outlook."),
    (r"\b(?:lending and deposit rates|bank credit|money market operations|liquidity)\b", "Banking and liquidity",
     "Banking and liquidity releases help track how financial conditions are changing."),
)


def fetch_xml(url):
    request = Request(url, headers={"User-Agent": "WealthGPT-India-Daily-Brief/1.0"})
    with urlopen(request, timeout=25) as response:
        content = response.read(2_000_001)
    if len(content) > 2_000_000:
        raise ValueError("source response exceeded 2 MB")
    return ElementTree.fromstring(content)


def clean_text(text):
    return " ".join(re.sub(r"<[^>]*>", " ", unescape(text or "")).split())


def release_date(value):
    try:
        stamp = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=INDIA)
    return stamp.astimezone(UTC)


def read_releases(source, url, allowed_hosts, now):
    root = fetch_xml(url)
    if root.find("channel") is None:
        raise ValueError("source did not return an RSS channel")

    releases = []
    for item in root.findall("./channel/item"):
        title = clean_text(item.findtext("title"))
        link = (item.findtext("link") or "").strip()
        parsed = urlsplit(link)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in allowed_hosts:
            continue
        link = parsed._replace(scheme="https").geturl()

        topic = next((entry for entry in TOPICS if re.search(entry[0], title, re.I)), None)
        if topic is None:
            continue
        try:
            published = release_date(item.findtext("pubDate") or "")
        except ValueError:
            continue
        if not now - timedelta(days=7) <= published <= now:
            continue

        description = clean_text(item.findtext("description"))
        sentence = re.split(r"(?<=[.!?])\s+", description, maxsplit=1)[0]
        summary = sentence if sentence and sentence != title and len(sentence) <= 140 else ""
        releases.append({
            "title": title,
            "summary": summary,
            "topic": topic[1],
            "context": topic[2],
            "source": source,
            "url": link,
            "publishedAt": published.isoformat(),
        })
    return releases


def read_rates(today):
    root = fetch_xml(ECB_XML)
    rates = {}
    for day in root.findall(".//{*}Cube[@time]"):
        observed = date.fromisoformat(day.attrib["time"])
        quote = day.find("{*}Cube[@currency='INR']")
        if quote is None or observed > today:
            continue
        value = quote.attrib.get("rate", "")
        try:
            amount = Decimal(value)
        except InvalidOperation:
            continue
        if amount.is_finite() and amount > 0:
            rates[observed.isoformat()] = value
    if len(rates) < 2:
        raise ValueError("fewer than two valid EUR/INR reference rates")
    return [{"date": day, "value": rates[day]} for day in sorted(rates)]


def main():
    now = datetime.now(UTC).replace(microsecond=0)
    prior = json.loads(EDITION.read_text()) if EDITION.exists() else {}
    current = prior.copy()
    incoming = []
    accessible = 0
    for source, (url, hosts) in FEEDS.items():
        try:
            releases = read_releases(source, url, hosts, now)
            incoming.extend(releases)
            accessible += 1
            print(f"::notice::{source}: {len(releases)} recent releases matched.")
        except (URLError, TimeoutError, ValueError, ElementTree.ParseError) as exc:
            print(f"::warning::{source}: {exc}")

    previous_news = prior.get("news", [])
    candidates = sorted(
        incoming + previous_news, key=lambda item: item["publishedAt"], reverse=True
    )
    news = []
    urls = set()
    titles = set()
    for item in candidates:
        title = item["title"].casefold()
        if item["url"] not in urls and title not in titles:
            news.append(item)
            urls.add(item["url"])
            titles.add(title)
        if len(news) == 5:
            break
    if news and news != previous_news:
        current["news"] = news
        current["newsUpdatedAt"] = now.isoformat()

    try:
        rates = read_rates(now.astimezone(INDIA).date())
        accessible += 1
        old_rates = prior.get("eurInr", [])
        if not old_rates or rates[-1]["date"] >= old_rates[-1]["date"]:
            current["eurInr"] = rates
    except (URLError, TimeoutError, ValueError, ElementTree.ParseError) as exc:
        print(f"::warning::European Central Bank: {exc}")

    if not accessible:
        raise SystemExit("No official data source responded. Previous edition retained.")
    if current == prior:
        print("No changes to the edition.")
        return

    EDITION.parent.mkdir(parents=True, exist_ok=True)
    temp = EDITION.with_suffix(".tmp")
    temp.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(EDITION)
    print(f"Saved {len(current.get('news', []))} releases and "
          f"{len(current.get('eurInr', []))} EUR/INR observations.")


if __name__ == "__main__":
    main()

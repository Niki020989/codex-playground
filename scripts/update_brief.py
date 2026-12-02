"""Update the public edition using official releases and ECB reference rates."""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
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
    "Federal Reserve": (
        "https://www.federalreserve.gov/feeds/press_monetary.xml",
        {"federalreserve.gov", "www.federalreserve.gov"},
    ),
}
FED_YIELDS = "https://www.federalreserve.gov/releases/h15/"
BRENT_PAGE = "https://www.eia.gov/dnav/pet/hist/RBRTED.htm"
ECB_XML = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
TOPICS = (
    (r"\b(?:monetary policy|repo rate|mpc|fomc|interest rates?)\b", "Rates and policy",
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


def fetch(url):
    request = Request(url, headers={"User-Agent": "WealthGPT-India-Daily-Brief/1.0"})
    with urlopen(request, timeout=25) as response:
        content = response.read(5_000_001)
    if len(content) > 5_000_000:
        raise ValueError("source response exceeded 5 MB")
    return content


def fetch_xml(url):
    return ElementTree.fromstring(fetch(url))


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


def recent_observations(values, today):
    earliest = today - timedelta(days=95)
    points = []
    for day, raw_value in sorted(values.items()):
        if not earliest <= day <= today:
            continue
        try:
            value = Decimal(raw_value)
        except InvalidOperation:
            continue
        if value.is_finite() and value > 0:
            points.append({"date": day.isoformat(), "value": raw_value})
    if len(points) < 2:
        raise ValueError("fewer than two valid observations")
    return points


def read_exchange_rates(today):
    root = fetch_xml(ECB_XML)
    euro, dollar = {}, {}
    for day in root.findall(".//{*}Cube[@time]"):
        observed = date.fromisoformat(day.attrib["time"])
        rates = {quote.get("currency"): quote.get("rate") for quote in day}
        if "INR" not in rates or "USD" not in rates:
            continue
        euro[observed] = rates["INR"]
        try:
            cross = Decimal(rates["INR"]) / Decimal(rates["USD"])
            dollar[observed] = str(cross.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
        except ArithmeticError:
            continue
    return {"eur": recent_observations(euro, today), "usd": recent_observations(dollar, today)}


class TableRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in {"th", "td"} and self.row is not None:
            self.cell = []
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"th", "td"} and self.cell is not None and self.row is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None


def read_treasury_yield(today):
    parser = TableRows()
    parser.feed(fetch(FED_YIELDS).decode("utf-8", errors="replace"))
    dates = []
    nominal = False
    for row in parser.rows:
        if not row:
            continue
        if row[0].strip().lower() == "instruments":
            dates = [datetime.strptime(cell.rstrip("* "), "%Y %b %d").date()
                     for cell in row[1:]]
        elif row[0].startswith("Nominal"):
            nominal = True
        elif nominal and row[0] == "10-year" and len(row) == len(dates) + 1:
            return {"yield": recent_observations(dict(zip(dates, row[1:])), today)}
    raise ValueError("nominal 10-year row was not found in H.15")


def read_brent(today):
    parser = TableRows()
    parser.feed(fetch(BRENT_PAGE).decode("utf-8", errors="replace"))
    values = {}
    for row in parser.rows:
        if len(row) != 6:
            continue
        week = re.match(r"(\d{4}) ([A-Za-z]{3})-\s*(\d{1,2}) to ", row[0])
        if not week:
            continue
        monday = datetime.strptime(" ".join(week.groups()), "%Y %b %d").date()
        for offset, value in enumerate(row[1:]):
            if value:
                values[monday + timedelta(days=offset)] = value
    return {"oil": recent_observations(values, today)}


def update_market_series(prior, today):
    series = prior.copy()
    sources = {"ECB exchange rates": read_exchange_rates,
               "Federal Reserve H.15": read_treasury_yield, "EIA Brent": read_brent}
    successes = 0
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        jobs = {source: pool.submit(reader, today) for source, reader in sources.items()}
        for source, job in jobs.items():
            try:
                for name, rates in job.result().items():
                    if not series.get(name) or rates[-1]["date"] >= series[name][-1]["date"]:
                        if name == "yield":
                            previous = {date.fromisoformat(point["date"]): point["value"]
                                        for point in series.get(name, [])}
                            previous.update({date.fromisoformat(point["date"]): point["value"] for point in rates})
                            rates = recent_observations(previous, today)
                        series[name] = rates
                    print(f"::notice::{name}: {len(rates)} observations through {rates[-1]['date']}.")
                successes += 1
            except (URLError, TimeoutError, ValueError, ElementTree.ParseError) as exc:
                print(f"::warning::{source}: {exc}")
    return series, successes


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
        if len(news) == 8:
            break
    if news and news != previous_news:
        current["news"] = news
        current["newsUpdatedAt"] = now.isoformat()

    prior_series = prior.get("marketSeries", {})
    if not prior_series and prior.get("eurInr"):
        prior_series = {"eur": prior["eurInr"]}
    series, rate_sources = update_market_series(prior_series, now.astimezone(INDIA).date())
    accessible += rate_sources
    if series:
        current["marketSeries"] = series
        current["eurInr"] = series.get("eur", [])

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
          f"{len(current.get('marketSeries', {}))} market series.")


if __name__ == "__main__":
    main()

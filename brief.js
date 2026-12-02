const remoteBrief = 'https://raw.githubusercontent.com/Niki020989/codex-playground/main/data/brief.json';
const indiaTimezone = 'Asia/Kolkata';
const indiaDate = new Intl.DateTimeFormat('en-IN', {dateStyle: 'medium', timeZone: indiaTimezone});
const indiaTime = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: indiaTimezone,
});
const indianNumber = new Intl.NumberFormat('en-IN', {maximumFractionDigits: 4});
const formatMonth = new Intl.DateTimeFormat('en-IN', {month: 'long', year: 'numeric', timeZone: indiaTimezone});
const chartSelect = document.getElementById('chartSelect');

const ecb = 'https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html';
const seriesInfo = {
  eur: ['EUR/INR', '₹', 'per euro · reference rate', 'ECB statistics', ecb],
  usd: ['USD/INR', '₹', 'per US dollar · calculated from ECB EUR reference rates', 'ECB statistics', ecb],
  oil: ['Brent crude', '$', 'per barrel · Europe Brent spot', 'US EIA', 'https://www.eia.gov/dnav/pet/hist/RBRTED.htm'],
  yield: ['US 10-year yield', '', '% · nominal constant maturity', 'Federal Reserve H.15', 'https://www.federalreserve.gov/releases/h15/'],
};
let series = {};

function element(tag, text, className) {
  const result = document.createElement(tag);
  if (text != null) result.textContent = text;
  if (className) result.className = className;
  return result;
}

function sourceLink(record) {
  const link = element('a', record.source + ' ↗', 'source');
  const url = new URL(record.url);
  if (url.protocol === 'https:') link.href = url.href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

function dateLabel(date) {
  const value = new Date(date);
  return date.length === 7 ? formatMonth.format(value) : indiaDate.format(value);
}

function timeElement(date, label = dateLabel(date)) {
  const time = element('time', label);
  time.dateTime = date;
  return time;
}

function renderStories(records, id) {
  const host = document.getElementById(id);
  host.replaceChildren();
  for (const record of records) {
    const card = element('article', null, 'story');
    const body = element('div', null, 'story-body');
    body.append(element('span', record.topic, 'tag'), element('h3', record.title));
    if (record.summary) body.append(element('p', record.summary));
    const context = element('p');
    context.append(element('strong', 'Why it matters. '), record.context);
    const date = timeElement(record.publishedAt);
    date.className = 'meta';
    body.append(context, date, element('br'), sourceLink(record));
    card.append(body);
    host.append(card);
  }
}

function seriesValue(key, value) {
  return seriesInfo[key][1] + indianNumber.format(value) + (key === 'yield' ? '%' : '');
}

function renderRadar(snapshots) {
  const host = document.getElementById('radarCards');
  host.replaceChildren();
  const benchmarks = ['eur', 'usd', 'oil', 'yield'].map(key => {
    const info = seriesInfo[key];
    const point = series[key]?.at(-1);
    return {
      label: info[0], detail: info[2], source: info[3], url: info[4],
      value: point ? seriesValue(key, point.value) : 'Awaiting source',
      date: point?.date,
    };
  });
  for (const record of [...snapshots, ...benchmarks]) {
    const card = element('article', null, 'radar');
    card.append(element('h3', record.label), element('div', record.value, 'value'), element('p', record.detail));
    if (record.date) {
      const date = timeElement(record.date);
      date.className = 'meta';
      card.append(date);
    }
    card.append(sourceLink(record));
    host.append(card);
  }
}

function renderCalendar(records) {
  const indiaToday = new Intl.DateTimeFormat('en-CA', {timeZone: indiaTimezone}).format(new Date());
  const upcoming = records.filter(event => (event.end || event.date) >= indiaToday);
  const host = document.getElementById('events');
  for (const event of upcoming) {
    const row = element('tr');
    const when = element('td');
    when.append(timeElement(event.date));
    if (event.end) when.append(' – ', timeElement(event.end));
    if (event.time) when.append(element('br'), event.time);
    const source = element('td');
    source.append(sourceLink(event));
    row.append(element('td', event.title), element('td', event.region), when, element('td', event.context), source);
    host.append(row);
  }
  document.getElementById('calendarStatus').hidden = upcoming.length > 0;
}

function renderBullion(bullion) {
  const latest = bullion.rows.at(-1);
  for (const [key, label, unit] of [['gold', 'Gold 999', 'per 10 g'], ['silver', 'Silver 999', 'per kg']]) {
    seriesInfo[key] = [label, '₹', unit, bullion.source, bullion.url];
    series[key] = bullion.rows.map(row => ({date: row.date, value: row[key]}));
    const quote = document.getElementById(key + 'Quote');
    quote.append(element('div', seriesValue(key, latest[key]) + ' ' + unit, 'value'));
    const detail = element('p', 'Evening benchmark · ');
    detail.append(timeElement(latest.date));
    quote.append(detail, sourceLink(bullion));
  }
  document.getElementById('wealthMetals').textContent =
    'IBJA’s ' + dateLabel(latest.date) + ' benchmarks were ' + seriesValue('gold', latest.gold) +
    ' per 10 g for gold and ' + seriesValue('silver', latest.silver) + ' per kg for silver.';
}

function renderChart() {
  const key = chartSelect.value;
  const points = series[key] || [];
  const status = document.getElementById('chartStatus');
  const host = document.getElementById('trendChart');
  const readings = document.getElementById('chartValues');
  host.replaceChildren();
  readings.replaceChildren();
  if (points.length < 2) {
    status.textContent = 'Historical observations are temporarily unavailable for this series.';
    host.setAttribute('aria-label', status.textContent);
    return;
  }

  const values = points.map(point => Number(point.value));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const dates = points.map(point => Date.parse(point.date));
  const span = dates.at(-1) - dates[0];
  const coordinates = values.map((value, index) => {
    const x = 24 + 852 * (dates[index] - dates[0]) / span;
    const y = min === max ? 95 : 168 - 146 * (value - min) / (max - min);
    return x + ',' + y;
  });
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 900 190');
  svg.setAttribute('width', '100%');
  svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS(ns, 'polyline');
  line.setAttribute('points', coordinates.join(' '));
  line.setAttribute('fill', 'none');
  line.setAttribute('stroke', '#6ed9a1');
  line.setAttribute('stroke-width', '3');
  svg.append(line);
  host.append(svg);

  const [label, , unit, source, url] = seriesInfo[key];
  status.textContent = dateLabel(points[0].date) + ' to ' + dateLabel(points.at(-1).date) +
    ' · ' + points.length + ' observations · range ' + seriesValue(key, min) + '–' + seriesValue(key, max);
  host.setAttribute('aria-label', label + ': ' + status.textContent);
  const table = element('table', null, 'calendar');
  table.append(element('caption', label + ' · ' + unit));
  const header = element('tr');
  header.append(element('th', 'Date'), element('th', 'Value'));
  table.createTHead().append(header);
  const body = table.createTBody();
  for (const point of points.slice(-10).reverse()) {
    const row = body.insertRow();
    row.insertCell().append(timeElement(point.date));
    row.insertCell().textContent = seriesValue(key, point.value);
  }
  readings.append(table, sourceLink({source, url}));
}

async function getJson(url) {
  const response = await fetch(url, {signal: AbortSignal.timeout(7000)});
  if (!response.ok) throw new Error('Data request failed');
  return response.json();
}

function renderFeed(edition) {
  const briefStatus = document.getElementById('briefStatus');
  if (!edition.news?.length) {
    briefStatus.textContent = 'Official releases are temporarily unavailable.';
    return;
  }

  const updated = document.getElementById('updated');
  updated.dateTime = edition.newsUpdatedAt;
  updated.textContent = indiaTime.format(new Date(edition.newsUpdatedAt)) + ' IST';
  renderStories(edition.news, 'stories');
  briefStatus.hidden = true;
}

function applyMarketSeries(edition) {
  for (const [key, points] of Object.entries(edition.marketSeries || {})) {
    if (points.length && (!series[key] || points.at(-1).date >= series[key].at(-1).date)) {
      series[key] = points;
    }
  }
}

async function loadPage() {
  const remoteRequest = getJson(remoteBrief).catch(() => null);
  const [editorial, fallback] = await Promise.allSettled([
    getJson('data/editorial.json'),
    getJson('data/brief.json'),
  ]);
  const saved = fallback.value || {};
  applyMarketSeries(saved);
  renderFeed(saved);

  const snapshots = editorial.value?.snapshots || [];
  if (editorial.value) {
    const {highlights, bullion, calendar} = editorial.value;
    renderStories(highlights, 'highlights');
    renderBullion(bullion);
    renderCalendar(calendar);
    const nifty = snapshots.find(record => record.label === 'Nifty 50');
    const repo = snapshots.find(record => record.label === 'RBI repo rate');
    document.getElementById('wealthEquity').textContent =
      'The Nifty 50 closed at ' + nifty.value + ' on ' + dateLabel(nifty.date) + '.';
    document.getElementById('wealthDebt').textContent =
      'The policy repo rate was set at ' + repo.value + ' on ' + dateLabel(repo.date) + '.';
  } else {
    document.getElementById('calendarStatus').hidden = false;
  }
  renderRadar(snapshots);
  renderChart();

  const latest = await remoteRequest;
  if (latest) {
    applyMarketSeries(latest);
    if ((latest.newsUpdatedAt || '') > (saved.newsUpdatedAt || '')) renderFeed(latest);
    renderRadar(snapshots);
    renderChart();
  }
}

document.getElementById('year').textContent = new Date().getFullYear();
chartSelect.addEventListener('change', renderChart);
loadPage();

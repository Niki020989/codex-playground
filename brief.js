const briefUrl = 'https://raw.githubusercontent.com/Niki020989/codex-playground/main/data/brief.json';
const indiaDate = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium',
  timeZone: 'Asia/Kolkata',
});
const indiaTime = new Intl.DateTimeFormat('en-IN', {
  dateStyle: 'medium',
  timeStyle: 'short',
  timeZone: 'Asia/Kolkata',
});

const briefStatus = document.getElementById('briefStatus');
const chartSelect = document.getElementById('chartSelect');
let eurInr = [];

function textElement(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}

function renderRelease(release) {
  const link = new URL(release.url);
  if (link.protocol !== 'https:') return;

  const article = document.createElement('article');
  article.className = 'story';
  const body = document.createElement('div');
  body.className = 'story-body';
  body.append(textElement('span', release.topic, 'tag'), textElement('h3', release.title));
  if (release.summary) body.append(textElement('p', release.summary));
  body.append(textElement('p', 'Why it matters. ' + release.context));

  const date = textElement('time', indiaDate.format(new Date(release.publishedAt)), 'meta');
  date.dateTime = release.publishedAt;
  body.append(date, document.createElement('br'));

  const source = textElement('a', release.source + ' ↗', 'source');
  source.href = link.href;
  source.target = '_blank';
  source.rel = 'noopener noreferrer';
  body.append(source);
  article.append(body);
  document.getElementById('stories').append(article);
}

function renderChart() {
  const points = chartSelect.value === 'eur' ? eurInr : [];
  const status = document.getElementById('chartStatus');
  const host = document.getElementById('trendChart');
  host.replaceChildren();
  if (points.length < 2) {
    status.textContent = 'No verified historical observations are available for this series.';
    host.setAttribute('aria-label', status.textContent);
    return;
  }

  const values = points.map(point => Number(point.value));
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  const width = 900;
  const height = 250;
  const pad = 32;
  const coordinates = values.map((value, index) => {
    const x = pad + index * (width - 2 * pad) / (values.length - 1);
    const y = height - pad - (value - min) / range * (height - 2 * pad);
    return x + ',' + y;
  });

  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 900 250');
  svg.setAttribute('width', '100%');
  svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS(ns, 'polyline');
  line.setAttribute('points', coordinates.join(' '));
  line.setAttribute('fill', 'none');
  line.setAttribute('stroke', '#6ed9a1');
  line.setAttribute('stroke-width', '3');
  svg.append(line);
  host.append(svg);

  const start = indiaDate.format(new Date(points[0].date));
  const end = indiaDate.format(new Date(points.at(-1).date));
  status.textContent = start + ' to ' + end + ' · ' + points.length + ' observations · Source: ECB statistics';
  host.setAttribute('aria-label', 'EUR/INR reference rate trend, ' + status.textContent);
}

async function loadBrief() {
  try {
    const response = await fetch(briefUrl);
    if (!response.ok) throw new Error('Edition unavailable');
    const edition = await response.json();
    if (edition.news?.length) {
      const updated = document.getElementById('updated');
      updated.dateTime = edition.newsUpdatedAt;
      updated.textContent = indiaTime.format(new Date(edition.newsUpdatedAt)) + ' IST';
      edition.news.forEach(renderRelease);
      briefStatus.textContent = '';
    } else {
      briefStatus.textContent = 'The first brief is awaiting official releases.';
    }

    eurInr = edition.eurInr || [];
    if (eurInr.length) {
      const latest = eurInr.at(-1);
      document.getElementById('eurRate').textContent = '₹' + latest.value;
      const date = document.getElementById('eurDate');
      date.dateTime = latest.date;
      date.textContent = 'Reference rate for ' + indiaDate.format(new Date(latest.date));
    }
  } catch {
    briefStatus.textContent = 'The brief could not be loaded. Try refreshing the page.';
  }
  renderChart();
}

chartSelect.addEventListener('change', renderChart);
loadBrief();

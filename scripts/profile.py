"""Render the public GitHub activity cards. Runs on GitHub Actions with Python 3.10+."""

from datetime import date, datetime, timedelta, timezone
from collections import deque
import json
import os
from pathlib import Path
import sys
import time
from urllib.error import URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET


ACTIVITY = """
query Activity($login: String!, $start: DateTime!, $end: DateTime!) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $start, to: $end) {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""
REPOSITORIES = """
query Projects($login: String!, $after: String) {
  user(login: $login) {
    createdAt
    repositories(first: 100, after: $after, ownerAffiliations: [OWNER],
                 privacy: PUBLIC, isFork: false) {
      nodes { stargazerCount }
      pageInfo { hasNextPage endCursor }
    }
  }
}
"""


def github(query, **variables):
    data = json.dumps({"query": query, "variables": variables}).encode()
    req = Request("https://api.github.com/graphql", data=data, headers={
        "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        "Content-Type": "application/json",
        "User-Agent": "profile-cards",
    })
    for attempt in range(3):
        try:
            with urlopen(req, timeout=25) as response:
                result = json.load(response)
            if result.get("errors"):
                raise RuntimeError(result["errors"][0]["message"])
            if not result["data"]["user"]:
                raise RuntimeError("The public GitHub account could not be found.")
            return result["data"]["user"]
        except (URLError, TimeoutError, json.JSONDecodeError):
            if attempt == 2:
                raise
            time.sleep(2 ** (attempt + 1))


def collect(login, now):
    """Read complete public history in disjoint UTC windows of at most 365 days."""
    last = now.date()
    counts = {}
    commits = prs = issues = 0
    while True:
        first = last - timedelta(days=364)
        stop = now.strftime("%Y-%m-%dT%H:%M:%SZ") if last == now.date() else last.isoformat()+"T23:59:59Z"
        result = github(ACTIVITY, login=login, start=first.isoformat()+"T00:00:00Z", end=stop)
        created = date.fromisoformat(result["createdAt"][:10])
        info = result["contributionsCollection"]
        commits += info["totalCommitContributions"]
        prs += info["totalPullRequestContributions"]
        issues += info["totalIssueContributions"]
        weeks = info["contributionCalendar"]["weeks"]
        if not weeks:
            raise RuntimeError("No data from GitHub. Keeping the last successful SVGs.")
        for week in weeks:
            for item in week["contributionDays"]:
                day = date.fromisoformat(item["date"])
                if max(first, created) <= day <= last:
                    counts[day] = item["contributionCount"]
        if first <= created:
            break
        last = first - timedelta(days=1)

    days = [(created + timedelta(days=i), counts.get(created + timedelta(days=i), 0))
            for i in range((now.date() - created).days + 1)]
    stars = repos = 0
    cursor = None
    while True:
        page = github(REPOSITORIES, login=login, after=cursor)["repositories"]
        repos += len(page["nodes"])
        stars += sum(n["stargazerCount"] for n in page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]
    return days, commits, prs, issues, repos, stars


def streaks(days):
    """Return the two inclusive date ranges. Keep yesterday's run until today ends."""
    runs = []
    start = None
    for day, value in days:
        if value:
            start = start or day
        elif start is not None:
            runs.append((start, day - timedelta(days=1)))
            start = None
    if start:
        runs.append((start, days[-1][0]))
    if not runs:
        return None, None
    current = runs[-1] if (days[-1][0] - runs[-1][1]).days <= 1 else None
    longest = max(runs, key=lambda r: (r[1] - r[0], r[1]))
    return current, longest


def length(period):
    return (period[1] - period[0]).days + 1 if period else 0


def dates(period):
    if not period:
        return "No active days"
    a, b = period
    if a == b:
        return f"{a:%b} {a.day}, {a.year}"
    if a.year != b.year:
        return f"{a:%b} {a.day}, {a.year} – {b:%b} {b.day}, {b.year}"
    return f"{a:%b} {a.day} – {b:%b} {b.day}, {b.year}"


PINK, BLUE, DIM = "#ff729c", "#75e1ff", "#d1d6e7"
STYLE = """
text{font-family:'Segoe UI',Arial,'Liberation Sans',sans-serif;font-variant-numeric:tabular-nums}
@keyframes arrive{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:translateY(0)}}
@keyframes trace{from{stroke-dashoffset:435}to{stroke-dashoffset:0}}
@keyframes burn{0%,100%{transform:scale(1) rotate(0deg)}50%{transform:scale(.93,1.09) rotate(4deg)}}
@keyframes breathe{0%,100%{opacity:.14}50%{opacity:.38}}
@media (prefers-reduced-motion:no-preference){
 .ring{stroke-dasharray:435;animation:trace 1.35s ease-out both}
 .flame{animation:burn 2s ease-in-out infinite;transform-origin:540px 65px}
 .aura{animation:breathe 3s ease-in-out infinite}
 .values{animation:arrive .72s ease-out both}
}
"""


def text(x, y, value, size, fill=DIM, weight=500):
    return (f'<text text-anchor="middle" x="{x}" y="{y}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}">{value}</text>')


def card(title, height, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="{height}"
viewBox="0 0 1080 {height}" role="img"><title>{title}</title>
<style>{STYLE}</style>
<defs>
  <linearGradient id="background" x2="1" y2=".5">
    <stop stop-color="#191b2a"/><stop offset=".48" stop-color="#202235"/><stop offset="1" stop-color="#191b2a"/>
  </linearGradient>
  <linearGradient id="hot" x2=".3" y2="1">
    <stop stop-color="#ff8aab"/><stop offset=".62" stop-color="#ff6598"/><stop offset="1" stop-color="#c681ff"/>
  </linearGradient>
  <radialGradient id="halo"><stop stop-color="#ff6091" stop-opacity=".42"/><stop offset="1" stop-color="#ff6091" stop-opacity="0"/></radialGradient>
</defs>
<rect x="1" y="1" width="1078" height="{height-2}" rx="22" fill="url(#background)" stroke="#404357" stroke-width="2"/>
{body}
</svg>"""


def stats(days):
    current, longest = streaks(days)
    total = sum(n for _, n in days)
    n, best = length(current), length(longest)
    start = days[0][0]
    heading = f"{total:,} total contributions. Current streak {n} days. Longest streak {best} days."
    parts = [
        '<path d="M360 48V284M720 48V284" stroke="#484b61" stroke-width="1.7"/>',
        '<circle class="aura" cx="540" cy="120" r="130" fill="url(#halo)" opacity=".2"/>',
        '<path d="M518 55A70 70 0 1 0 562 55" fill="none" stroke="#35384f" stroke-width="9" stroke-linecap="round"/>',
        '<path class="ring" d="M518 55A70 70 0 1 0 562 55" fill="none" stroke="url(#hot)" stroke-width="9" stroke-linecap="round"/>',
        '<g class="flame"><path d="M538 22C541 36 524 39 524 52C524 74 557 73 557 52C557 43 551 36 549 34Q549 42 543 44C548 34 544 26 538 22Z" fill="url(#hot)"/>',
        '<path d="M540 45C540 51 533 54 533 58C533 67 547 67 547 57C547 53 544 48 540 45Z" fill="#222338"/></g>',
        '<g class="values">',
        text(180,148,f"{total:,}",60 if total < 100000 else 51,PINK,700),
        text(540,141,n,58 if n < 1000 else 44,BLUE,700),
        text(900,148,best,60,PINK,700),
        text(180,220,"Total Contributions",30,PINK,600),
        text(540,234,"Current Streak",31,BLUE,700),
        text(900,220,"Longest Streak",30,PINK,600),
        text(180,271,f"{start:%b} {start.day}, {start.year} – Present",23),
        text(540,277,dates(current) if current else "No current streak",22),
        text(900,271,dates(longest),22),
        '</g>'
    ]
    return card(heading,326,"".join(parts))


def details(commits, prs, issues, repos, stars):
    data = [("Commits",commits),("Pull requests",prs),("Issues",issues),
            ("Public repos",repos),("Stars",stars)]
    body = ['<g class="values">']
    for i,(title,value) in enumerate(data):
        x = 108 + 216*i
        body += [text(x,63,f"{value:,}",39,BLUE if i%2 else PINK,700),
                 text(x,103,title,22)]
    body.append('</g>')
    return card(". ".join(f"{k} {v}" for k,v in data),139,"".join(body))


# Sunday is the first row, just like GitHub's graph. Keep all 53 columns.
def calendar(days):
    last = days[-1][0]
    start = last - timedelta(days=364 + (last.weekday()+1) % 7)
    return {((day-start).days//7, (day-start).days%7): n
            for day, n in days[-365:] if n and day >= start}


def route(food):
    """Find the closest remaining square. Never turn back through the body."""
    left = set(food)
    trail = [(-4,3),(-3,3),(-2,3),(-1,3)]
    hits = {}
    while left:
        head = trail[-1]
        prev = {head: None}
        queue = deque([head])
        while queue:
            cell = queue.popleft()
            if cell in left:
                break
            x,y = cell
            for nxt in ((x+1,y),(x,y-1),(x,y+1),(x-1,y)):
                if not (-1 <= nxt[0] <= 53 and -1 <= nxt[1] <= 7):
                    continue
                if nxt in prev or nxt in trail[-3:-1]:
                    continue
                prev[nxt] = cell
                queue.append(nxt)
        else:
            raise RuntimeError("Could not finish the snake path.")
        target = cell
        steps = []
        while cell != head:
            steps.append(cell)
            cell = prev[cell]
        trail.extend(reversed(steps))
        hits[target] = len(trail)-1
        left.remove(target)
    # Exit along the current heading when possible. Continue until the tail clears.
    x,y = trail[-1]
    dx,dy = x-trail[-2][0], y-trail[-2][1]
    for _ in range(62):
        x,y = x+dx,y+dy
        trail.append((x,y))
        if all(a < -1 or a > 53 or b < -1 or b > 7 for a,b in trail[-4:]):
            break
    return trail, hits


def snake(days):
    food = calendar(days)
    trail, hits = route(food)
    distance = len(trail)-1
    duration = max(14, round(distance * .114, 2))
    # At 90% the snake has left the grid. Restore the board during the last 10%.
    def when(i):
        return 90*i/distance

    def point(x,y):
        return 30+22*x, 28+22*y

    phase = .05 * duration
    keyframes = []
    for i, (col,row) in enumerate(trail):
        x, y = point(col,row)
        keyframes.append(f"{when(i):.4f}%{{transform:translate({x}px,{y}px)}}")
    keyframes.append(f"100%{{transform:translate({x}px,{y}px)}}")
    css = ["@media (prefers-reduced-motion:no-preference){",
           "@keyframes run{"+"".join(keyframes)+"}"]
    body = ['<defs><clipPath id="clip"><rect x="15" y="13" width="1174" height="162"/></clipPath></defs>',
            '<rect width="1204" height="222" rx="17" fill="#0d1117"/>']
    peak = max(food.values(), default=1)
    colors = ["#074333","#006c43","#00a250","#18dd6a"]
    def green(value):
        return colors[min(3,int(3*(value/peak)**.6))]

    for col in range(53):
        for row in range(7):
            x, y = point(col,row)
            body.append(f'<rect x="{x-8.6}" y="{y-8.6}" width="17.2" height="17.2" rx="3.3" fill="#181f29"/>')
            cell = (col,row)
            if cell not in food:
                continue
            at = when(hits[cell])
            ident = f"p{col}_{row}"
            color = green(food[cell])
            body.append(f'<rect id="{ident}" x="{x-8.6}" y="{y-8.6}" width="17.2" height="17.2" rx="3.3" fill="{color}"/>')
            css.append(f"@keyframes {ident}{{0%,{at:.4f}%{{opacity:1}}"
                       f"{at+.09:.4f}%,93%{{opacity:0}}99.9%,100%{{opacity:1}}}}"
                       f"#{ident}{{animation:{ident} {duration}s linear -{phase}s infinite}}")
    # This small strip shows how many weighted contributions have been collected.
    body.append('<rect x="22" y="198" width="1160" height="7" rx="3.5" fill="#181f29"/>')
    x = 22
    for i, (cell, index) in enumerate(hits.items()):
        width = 1160 * food[cell] / sum(food.values())
        at = when(index)
        body.append(f'<rect id="bar{i}" x="{x:.3f}" y="198" width="{width+.06:.3f}" height="7" fill="{green(food[cell])}"/>')
        css.append(f"@keyframes fill{i}{{0%,{at:.4f}%{{opacity:0}}"
                   f"{at+.09:.4f}%,93%{{opacity:1}}99.9%,100%{{opacity:0}}}}"
                   f"#bar{i}{{animation:fill{i} {duration}s linear -{phase}s infinite}}")
        x += width

    body.append('<g clip-path="url(#clip)">')
    for segment, (color, size) in enumerate([("#8f1bb6",13),("#aa22d0",15),("#c62ddd",17),("#df41f4",19)]):
        delay = (3-segment) * duration * .9 / distance - phase
        x, y = point(9+segment,4)
        css.append(f"#s{segment}{{animation:run {duration}s linear {delay:.6f}s infinite both}}")
        body.append(f'<g id="s{segment}" transform="translate({x} {y})">'
                    f'<rect x="{-size/2}" y="{-size/2}" width="{size}" height="{size}" '
                    f'rx="5" fill="{color}"/></g>')
    body.append("</g>")
    css.append("}")
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="1204" height="222" '
            'viewBox="0 0 1204 222" role="img"><title>Contribution snake · Last 365 days</title>'
            '<style>'+''.join(css)+'</style>'+''.join(body)+'</svg>')


def render(folder, data):
    folder.mkdir(parents=True, exist_ok=True)
    for name, svg in [("stats",stats(data[0])),("snake",snake(data[0])),("details",details(*data[1:]))]:
        ET.fromstring(svg)
        (folder/f"{name}.svg").write_text(svg+"\n", encoding="utf-8")


if __name__ == "__main__":
    render(Path(sys.argv[1]), collect(os.environ["PROFILE_USER"], datetime.now(timezone.utc)))
    print("Built stats.svg, snake.svg and details.svg")

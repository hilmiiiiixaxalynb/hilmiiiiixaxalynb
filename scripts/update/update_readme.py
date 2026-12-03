#!/usr/bin/env python3
"""Ngisi section Codeforces, GitHub stats, sama WakaTime di README pakai teks polos.

Cuma pakai standard library, jadi gak perlu pip install apa-apa.
Tiap section ditulis di antara marker:
    <!--CF:START-->   ... <!--CF:END-->
    <!--GH:START-->   ... <!--GH:END-->
    <!--WAKA:START--> ... <!--WAKA:END-->
Kalau satu section gagal (API down, dll), isinya yang lama dibiarin.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter

README = os.environ.get("README_PATH", "README.md")
GH_USER = os.environ.get("GH_USER", "")
GH_TOKEN = os.environ.get("GH_TOKEN", "")
CF_HANDLE = os.environ.get("CF_HANDLE", "")
WAKA_KEY = os.environ.get("WAKATIME_API_KEY", "")
WAKA_RANGE = os.environ.get("WAKA_RANGE", "all_time")  # last_7_days, last_30_days, last_year, all_time
TOP_N = int(os.environ.get("TOP_N", "5"))

BAR_WIDTH = 25
BLOCKS = "⣀⣄⣤⣦⣶⣷⣿"  # kosong -> penuh


# ---------- formatting ----------

def bar(pct):
    filled = max(0.0, min(pct, 100.0)) / 100 * BAR_WIDTH
    full = int(filled)
    if full >= BAR_WIDTH:
        return BLOCKS[-1] * BAR_WIDTH
    partial = BLOCKS[int((filled - full) * (len(BLOCKS) - 1))]
    return BLOCKS[-1] * full + partial + BLOCKS[0] * (BAR_WIDTH - full - 1)


def row(label, value, pct=None):
    line = f"{label:<20}{value:<22}"
    if pct is not None:
        line += f"{bar(pct)}   {pct:05.2f} %"
    return line.rstrip()


def http_json(url, headers=None, data=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    req.add_header("User-Agent", "readme-stats-script")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


# ---------- WakaTime ----------

def wakatime_section():
    if not WAKA_KEY:
        raise RuntimeError("WAKATIME_API_KEY kosong")
    auth = base64.b64encode(WAKA_KEY.encode()).decode()
    data = http_json(
        f"https://wakatime.com/api/v1/users/current/stats/{WAKA_RANGE}",
        {"Authorization": f"Basic {auth}"},
    )["data"]
    langs = data.get("languages") or []
    if not langs:
        raise RuntimeError("WakaTime belum selesai ngitung stats (coba lagi nanti)")
    total = data.get("human_readable_total_including_other_language") or data.get("human_readable_total", "-")
    lines = [row("Total", total), ""]
    lines += [row(l["name"], l["text"], l["percent"]) for l in langs[:TOP_N]]
    return "\n".join(lines)


# ---------- GitHub ----------

GH_QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, first: 100, after: $after) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes { stargazerCount }
    }
    contributionsCollection {
      totalCommitContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}
"""


def gh_query(after=None):
    body = json.dumps({"query": GH_QUERY, "variables": {"login": GH_USER, "after": after}}).encode()
    res = http_json(
        "https://api.github.com/graphql",
        {"Authorization": f"bearer {GH_TOKEN}", "Content-Type": "application/json"},
        body,
    )
    if "errors" in res:
        raise RuntimeError(res["errors"])
    return res["data"]["user"]


def streaks(days):
    counts = [d["contributionCount"] for d in sorted(days, key=lambda d: d["date"])]
    longest = run = 0
    for c in counts:
        run = run + 1 if c > 0 else 0
        longest = max(longest, run)
    current = 0
    for i, c in enumerate(reversed(counts)):
        if c > 0:
            current += 1
        elif i == 0:
            continue  # hari ini belum commit, streak belum putus
        else:
            break
    return current, longest


def github_section():
    if not (GH_USER and GH_TOKEN):
        raise RuntimeError("GH_USER / GH_TOKEN kosong")
    user = gh_query()
    stars = sum(n["stargazerCount"] for n in user["repositories"]["nodes"])
    page = user["repositories"]["pageInfo"]
    while page["hasNextPage"]:
        more = gh_query(page["endCursor"])["repositories"]
        stars += sum(n["stargazerCount"] for n in more["nodes"])
        page = more["pageInfo"]

    cc = user["contributionsCollection"]
    days = [d for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    current, longest = streaks(days)
    lines = [
        row("Contributions (1y)", f"{cc['contributionCalendar']['totalContributions']:,}"),
        row("Commits (1y)", f"{cc['totalCommitContributions'] + cc['restrictedContributionsCount']:,}"),
        row("Pull Requests", f"{user['pullRequests']['totalCount']:,}"),
        row("Issues", f"{user['issues']['totalCount']:,}"),
        row("Repositories", f"{user['repositories']['totalCount']:,}"),
        row("Stars Earned", f"{stars:,}"),
        row("Followers", f"{user['followers']['totalCount']:,}"),
        row("Current Streak", f"{current} days"),
        row("Longest Streak (1y)", f"{longest} days"),
    ]
    return "\n".join(lines)


# ---------- Codeforces ----------

def cf_api(method, **params):
    time.sleep(2)  # limit Codeforces: 1 request / 2 detik
    res = http_json(f"https://codeforces.com/api/{method}?{urllib.parse.urlencode(params)}")
    if res.get("status") != "OK":
        raise RuntimeError(res.get("comment", "Codeforces API error"))
    return res["result"]


def lang_group(name):
    l = name.lower()
    if "c++" in l or "g++" in l:
        return "C++"
    if "py" in l:
        return "Python"
    if "java" in l and "script" not in l:
        return "Java"
    if l.startswith("gnu c") or l.startswith("c11") or "gcc" in l:
        return "C"
    return name


def codeforces_section():
    if not CF_HANDLE:
        raise RuntimeError("CF_HANDLE kosong")
    info = cf_api("user.info", handles=CF_HANDLE)[0]
    subs = cf_api("user.status", handle=CF_HANDLE)
    contests = cf_api("user.rating", handle=CF_HANDLE)

    solved = {}
    for s in subs:
        if s.get("verdict") == "OK":
            p = s["problem"]
            solved.setdefault((p.get("contestId"), p.get("index"), p.get("name")),
                              lang_group(s["programmingLanguage"]))
    langs = Counter(solved.values())
    total = len(solved)

    lines = [
        row("Handle", info["handle"]),
        row("Rating", f"{info.get('rating', '-')} ({info.get('rank', 'unrated')})"),
        row("Max Rating", f"{info.get('maxRating', '-')} ({info.get('maxRank', 'unrated')})"),
        row("Contests", str(len(contests))),
        row("Problems Solved", str(total)),
    ]
    if total:
        lines.append("")
        lines += [row(lang, f"{n} solved", n / total * 100) for lang, n in langs.most_common(TOP_N)]
    return "\n".join(lines)


# ---------- main ----------

def replace_section(text, name, body):
    pat = re.compile(rf"(<!--{name}:START-->).*?(<!--{name}:END-->)", re.S)
    if not pat.search(text):
        print(f"[skip] marker {name} gak ketemu di README")
        return text
    return pat.sub(lambda m: f"{m.group(1)}\n```text\n{body}\n```\n{m.group(2)}", text)


def main():
    with open(README, encoding="utf-8") as f:
        original = f.read()
    text = original
    for name, fn in (("CF", codeforces_section), ("GH", github_section), ("WAKA", wakatime_section)):
        try:
            text = replace_section(text, name, fn())
            print(f"[ok] {name}")
        except Exception as e:  # satu gagal, yang lain tetep jalan
            print(f"[fail] {name}: {e}", file=sys.stderr)
    if text != original:
        with open(README, "w", encoding="utf-8") as f:
            f.write(text)
        print("README updated")
    else:
        print("Gak ada perubahan")


if __name__ == "__main__":
    main()

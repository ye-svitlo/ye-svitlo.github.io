# Читає публічну сторінку каналу і записує data.json
import json, re, sys, html, urllib.request
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

CHANNEL = "yaroslavshanko"

# тільки повідомлення про світло; ті самі правила на сайті
POWER = re.compile(r"(відключенн|вимкненн)[а-яіїєґ]* (електро|світла)|графік[а-яіїєґ]* [а-яіїєґ ]{0,20}(відключен|вимкнен)|(без|немає|нема|зникло|дали|повернули|увімкнули|вимкнули) (світла|світло|електро)|світл[ао] (немає|нема|зникло|дали|вимкнули|увімкнули|повернули)|знеструмл|(відновил|відновлен)[а-яіїєґ]* (електро|світло)|(електро|світло)постачанн[а-яіїєґ]* (відновлен|припинен|відсутн)|аварійн[а-яіїєґ]* відключен|(перебо[а-яіїєґ]*|перевантаж[а-яіїєґ]*|перенавантаж[а-яіїєґ]*)[^.!?\n]{0,60}(світл(а|о|ом|і)(?![а-яіїєґ])|електр(?!отранспорт|ичк)|знеструм)|(світл(а|о|ом|і)(?![а-яіїєґ])|електр(?!отранспорт|ичк)|знеструм)[^.!?\n]{0,60}(перебо[а-яіїєґ]*|перевантаж[а-яіїєґ]*|перенавантаж[а-яіїєґ]*)|(вимикають|вимикається|пропадає|зникає) (світло|електрику)|обленерго")
OTHER = re.compile(r"тролейбус|електротранспорт|трамва|прям[а-яіїєґ]* (етер|ефір)|телеканал|суспільн|інтерв|підсумк|пункт[а-яіїєґ]* незламност")


def clean(fragment):
    text = re.sub(r"<br\s*/?>", "\n", fragment)
    return html.unescape(re.sub(r"<[^>]+>", "", text)).strip()

def parse_outage(text, posted):
    day = re.search(r"(?:сьогодні|завтра),?\s*(\d{1,2})\.(\d{2})", text, re.I)
    span = re.search(r"з\s*(\d{1,2}):(\d{2})\s*до\s*(\d{1,2}):(\d{2})", text)
    named = {int(n) for n in re.findall(r"черг[аиу]\s+([1-6])(?!\d|\.\d)", text)}
    listed = {}
    for n, k in re.findall(r"(?<![\d.])([1-6])\.([1-3])(?!\d|\.\d)", text):
        listed.setdefault(int(n), set()).add(f"{n}.{k}")
    queues = sorted(named | set(listed))
    if not (span and queues and re.search(r"відключен", text)):
        return None
    start = int(span[1]) * 60 + int(span[2])
    end = int(span[3]) * 60 + int(span[4]) or 1440
    if not (0 <= start < end <= 1440 and int(span[2]) < 60 and int(span[4]) < 60):
        return None
    local = posted.astimezone(ZoneInfo("Europe/Kyiv"))
    if day:
        d, m = int(day[1]), int(day[2])
        year = local.year
        if local.month == 12 and m == 1: year += 1
        if local.month == 1 and m == 12: year -= 1
    else:
        # дати в тексті немає: беремо день публікації, а якщо ці години вже минули, то наступний
        ahead = re.search(r"завтра", text, re.I) or end <= local.hour * 60
        when = local + timedelta(days=1 if ahead else 0)
        d, m, year = when.day, when.month, when.year
    # черга, з якої названо не всі три підчерги, вимикається частково
    parts = {str(n): sorted(v) for n, v in listed.items() if len(v) < 3}
    return {"date": f"{year}-{m:02}-{d:02}", "from": start // 60, "to": (end + 59) // 60,
            "start": start, "end": end, "queues": queues, "parts": parts}

def parse_page(page):
    posts = []
    for block in page.split('class="tgme_widget_message_wrap')[1:]:
        link = re.search(r'data-post="([^"]+)"', block)
        body = re.search(r'class="tgme_widget_message_text js-message_text"[^>]*>(.*?)</div>', block, re.S)
        when = re.search(r'<time datetime="([^"]+)"', block)
        if not (link and body and when):
            continue
        text = clean(body[1])
        posted = datetime.fromisoformat(when[1])
        outage = parse_outage(text, posted)
        low = text.lower()
        if not (outage or (POWER.search(low) and not OTHER.search(low))):
            continue
        posts.append({"url": "https://t.me/" + link[1], "posted": when[1], "text": text,
                      "outage": outage})
    return posts

def fetch(before=None):
    url = f"https://t.me/s/{CHANNEL}" + (f"?before={before}" if before else "")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

def collect(get=fetch, now=None):
    # гортаємо канал назад, доки не назбираємо 2 дні
    now = now or datetime.now(timezone.utc)
    limit, before, posts, oldest = now - timedelta(days=2), None, {}, None
    for _ in range(40):
        try:
            page = get(before)
        except OSError:
            if before is None:
                raise
            break
        ids = [int(x) for x in re.findall(r'data-post="[^"/]+/(\d+)"', page)]
        if not ids:
            if before is None:
                sys.exit("Сторінка каналу не містить постів")
            break
        for p in parse_page(page):
            posts[p["url"]] = p
        times = [datetime.fromisoformat(t) for t in re.findall(r'<time datetime="([^"]+)"', page)]
        if times:
            oldest = min(times + ([oldest] if oldest else []))
        if (oldest and oldest < limit) or min(ids) <= 1 or (before and min(ids) >= before):
            break
        before = min(ids)
    return {"checked": now.isoformat(), "since": oldest.date().isoformat() if oldest else None,
            "posts": sorted(posts.values(), key=lambda p: datetime.fromisoformat(p["posted"]))}

if __name__ == "__main__":
    data = collect()
    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

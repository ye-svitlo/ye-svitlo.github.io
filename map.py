# Бере будинки Херсона з OpenStreetMap, додає черги з addresses.json і пише map.json
import json, re, sys, urllib.request, urllib.parse

TYPES = r"\b(вулиця|вул|проспект|просп|провулок|пров|проїзд|площа|пл|шосе|бульвар|узвіз|тупик|м|Херсон|с)\b\.?"
AREAS = r"^(м\.\s*)?Херсон\b,?\s*((2 та [34]|Центр|Забалка|Житлоселищ?е|Воєнка|Сухарка|Північний|Таврійський|Дніпровський|Шуменський( район)?)\b,?\s*)*"

def tokens(name):
    name = re.sub(r"(?<=[а-яіїєґ])[А-ЯІЇЄҐ]{1,2}(?![а-яіїєґ])", " ", name)  # ініціали: КуликаІ, ШевченкаТГ
    name = re.sub(r"(?<=[а-яіїєґ])(?=[А-ЯІЇЄҐ])", " ", name)
    name = re.sub(TYPES, " ", name, flags=re.I).replace("’", "'")
    name = re.sub(r"(?<=[^\W\d])(?=\d)|(?<=\d)(?=[^\W\d]{2})", " ", name)
    return frozenset(w for w in re.findall(r"[\w']+", name.lower()) if len(w) > 1 or w.isdigit())

def number(text):
    m = re.match(r"\s*(\d+)", text)
    return int(m[1]) if m else None

def house_ranges(text):
    out = []
    for part in text.split(","):
        ends = part.split("-")
        a = number(ends[0])
        if a is None: continue
        b = number(ends[1]) if len(ends) > 1 else None
        out.append((a, b if b and b >= a else a))
    return out

NEW_STREET = r"[А-ЯІЇЄҐа-яіїєґ’']{3}.*?\s\d+[А-Яа-я]?(?=\s*($|[:/]|-\s*\d))"

def parse(addresses):
    entries, village, last = [], False, None
    for sub, segment in addresses:
        if sub != last: village, last = False, sub
        # іноді між вулицями немає ";" перед назвою міста чи села
        for block in re.split(r"(?<=\d[\s])(?=(?:м\.\s*)?Херсон\s|с\.)", segment):
            if re.search(r"(^|\s)с\.\s*[А-ЯІЄ]", block): village = True
            if re.match(r"(м\.\s*)?Херсон\b", block): village = False
            block = re.sub(AREAS, "", block)
            current = None  # вулиця, до якої належать наступні номери
            for part in re.split(r",(?![^()]*\))", block):
                if re.search(r"(^|\s)с\.\s*[А-ЯІЄ]", part): village = True
                aliases = re.findall(r"\(([^)\d]*)\)", part)
                plain = re.sub(r"\([^)]*\)", " ", part).strip()
                m = None if plain.startswith("корп") else re.search(NEW_STREET, plain)
                if m:
                    number_at = re.search(r"\d+[А-Яа-я]?$", m[0]).start() + m.start()
                    names = [plain[:number_at]] + aliases
                    current = [k for k in map(tokens, names) if k]
                    rest = plain[number_at:]
                elif re.match(r"\d", plain):
                    rest = plain
                else:
                    continue
                if current and not village:
                    ranges = house_ranges(rest)
                    entries.extend((key, ranges, sub) for key in current)
    return entries

def find(entries, street, house):
    key, n = tokens(street), number(house)
    if not key or n is None: return []
    same = [e for e in entries if e[0] == key]
    if not same:  # у графіку часто лише прізвище
        near = [e for e in entries if e[0] < key]
        if len({e[0] for e in near}) == 1: same = near
    return sorted({sub for _, ranges, sub in same if any(a <= n <= b for a, b in ranges)})

QUERY = """[out:json][timeout:180];
area["name"="Херсон"]["place"="city"]->.a;
(way["building"](area.a);relation["building"](area.a);way["highway"](area.a);node["place"~"^(suburb|neighbourhood|quarter)$"](area.a););
out body geom;"""
FALLBACK = QUERY.replace('area["name"="Херсон"]["place"="city"]->.a;\n', "").replace("(area.a)", "(46.60,32.52,46.72,32.70)")

def fetch(query):
    req = urllib.request.Request("https://overpass-api.de/api/interpreter",
        data=urllib.parse.urlencode({"data": query}).encode(), headers={"User-Agent": "kherson-svitlo"})
    return json.load(urllib.request.urlopen(req, timeout=240))["elements"]

if __name__ == "__main__":
    entries = parse(json.load(open("addresses.json", encoding="utf-8")))
    ways = fetch(QUERY) or fetch(FALLBACK)
    old, places, buildings, streets = {}, [], [], []
    for w in ways:
        tags = w.get("tags", {})
        if "place" in tags:
            places.append([tags.get("name:uk") or tags.get("name"), w["lat"], w["lon"]])
        elif "highway" in tags:
            for key in ("old_name", "old_name:uk", "alt_name", "name:uk"):
                if key in tags:
                    old.setdefault(tags.get("name"), set()).update(tags[key].split(";"))
            if "geometry" in w:
                streets.append([tags.get("name:uk") or tags.get("name"), tags["highway"],
                    [[round(p["lat"], 5), round(p["lon"], 5)] for p in w["geometry"]]])
        else:
            buildings.append(w)
    houses = []
    for w in buildings:
        tags = w.get("tags", {})
        street, house = tags.get("addr:street", ""), tags.get("addr:housenumber", "")
        for name in [street, *sorted(old.get(street, []))]:  # нова назва, потім старі
            subs = find(entries, name, house)
            if subs: break
        rings = [w["geometry"]] if "geometry" in w else [m["geometry"] for m in w.get("members", []) if m.get("role") == "outer" and "geometry" in m]
        for ring in rings:
            shape = [[round(p["lat"], 5), round(p["lon"], 5)] for p in ring]
            houses.append([", ".join(filter(None, [street, house])), subs, shape])
    print(f"Будинків у OSM: {len(houses)}, знайдено чергу: {sum(bool(h[1]) for h in houses)}")
    if not houses: sys.exit("Порожня карта")
    json.dump({"houses": houses, "places": places, "streets": streets}, open("map.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))

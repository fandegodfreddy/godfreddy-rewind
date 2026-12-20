import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CHANNEL = "godfreddy"
YEAR = 2026
TZ_OFFSET_HOURS = -6  # Hora CDMX (GMT-6) para horarios y capsula del minuto pico
RAW_CACHE_DIR = Path("raw_logs_cache")
OUTPUT_DATA_FILE = Path("data_2026.json")
OUTPUT_USERS_FILE = Path("users_2026.json")

USER_AGENT = "GoDFreddY-Rewind-2026/2.0 (https://github.com/fandegodfreddy/godfreddy-wrapped-2026)"

# Bots comunes que no deben aparecer en rankings, frases ni premios
BOTS = {
    "nightbot", "streamelements", "streamlabs", "moobot", "fossabot",
    "wizebot", "soundalerts", "botrixoficial", "botrix", "commanderroot",
    "kofistreambot", "creatisbot", "sery_bot", "pokemoncommunitygame",
    "dixperbot", "tangiabot", "songlistbot", "stay_hydrated_bot",
    "own3d", "thepositivebot", "supibot", "pajbot", "anotherttvviewer",
    "frostytoolsdotcom", "drapsnatt", "streamstickers", "blerp",
}

# Si quitaste algun emote de 7TV en 2026 y quieres incluirlo igual:
# {"name": "NombreExacto", "url": "https://cdn.7tv.app/emote/ID/2x.webp", "id": "ID"}
EXTRA_EMOTES = []

LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})\] #\S+ ([^:]+): (.*)$")
URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
EDGE_PUNCT_RE = re.compile(r"^[\s.,;:!?¿¡\"'()\[\]{}<>\-_*~`]+|[\s.,;:!?¿¡\"'()\[\]{}<>\-_*~`]+$")
WORD_ALPHA_RE = re.compile(r"[a-zA-ZáéíóúÁÉÍÓÚñÑüÜ]{2,}")
MULTI_SPACE_RE = re.compile(r"\s+")

LAUGH_PATTERNS = [
    ("xd", "xd", re.compile(r"^xd$", re.IGNORECASE)),
    ("xdd", "xdd / ddx", re.compile(r"^(?:x+d{2,}|d{2,}x+)$", re.IGNORECASE)),
    ("jaja", "jaja", re.compile(r"^(?:a?(?:ja){2,}j?a?|(?=.*j)(?=.*a)[aj]{5,})$", re.IGNORECASE)),
    ("jeje", "jeje / jiji", re.compile(r"^(?:e?(?:je){2,}j?e?|i?(?:ji){2,}j?i?)$", re.IGNORECASE)),
    ("jsjs", "jsjs / ksjs", re.compile(r"^(?:s?(?:js){2,}j?s?|(?:sj){2,}s?j?|s?(?:ks){2,}k?s?)$", re.IGNORECASE)),
    ("haha", "haha", re.compile(r"^a?(?:ha){2,}h?a?$", re.IGNORECASE)),
    ("lol", "lol / lmao", re.compile(r"^(?:lo+l+|l+m+a+o+|lmfao+|rofl+)$", re.IGNORECASE)),
    ("kek", "kek / kekw", re.compile(r"^(?:kekw*|kekl)$", re.IGNORECASE)),
    ("lul", "lul / omegalul", re.compile(r"^(?:l+u+l+w*|omegalul)$", re.IGNORECASE)),
]

MONTH_NAMES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


def http_get_bytes(url: str, timeout: int = 25, retries: int = 2):
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read(), resp.status
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None, 404
            if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                retry_after = e.headers.get("Retry-After") if e.headers else None
                wait = min(max(float(retry_after), 1.0), 10.0) if (retry_after and retry_after.isdigit()) else 1.5 * (attempt + 1)
                time.sleep(wait)
                continue
            return None, e.code
        except Exception:
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
                continue
            return None, 0
    return None, 0


def http_get_json(url: str, timeout: int = 20):
    raw, status = http_get_bytes(url, timeout=timeout, retries=2)
    if raw and status == 200:
        try:
            return json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            return None
    return None


def get_channel_info():
    """Solo metadatos basicos (ID, nombre, avatar) y lista de dias con logs en 2026."""
    info = {
        "login": CHANNEL,
        "displayName": "GoDFreddY",
        "id": None,
        "avatarUrl": None,
        "loggedDays": [],
    }

    zonian = http_get_json(f"https://logs.zonian.dev/api/{CHANNEL}")
    if zonian:
        ch = (zonian.get("request") or {}).get("channel") or {}
        if ch.get("id"):
            info["id"] = str(ch["id"])
        logged = ((zonian.get("loggedData") or {}).get("list")) or []
        for entry in logged:
            try:
                y, m, d = int(entry["year"]), int(entry["month"]), int(entry["day"])
                if y == YEAR:
                    info["loggedDays"].append(date(y, m, d))
            except Exception:
                continue

    lurk = http_get_json(f"https://api.lurkology.com/v1/channels/{CHANNEL}")
    if lurk:
        if lurk.get("id") and not info["id"]:
            info["id"] = str(lurk["id"])
        if lurk.get("displayName"):
            info["displayName"] = lurk["displayName"]
        if lurk.get("avatarUrl"):
            info["avatarUrl"] = lurk["avatarUrl"]

    if not info["id"] or not info["avatarUrl"]:
        ivr = http_get_json(f"https://api.ivr.fi/v2/twitch/user?login={CHANNEL}")
        if isinstance(ivr, list) and ivr:
            u = ivr[0]
            if u.get("id") and not info["id"]:
                info["id"] = str(u["id"])
            if u.get("displayName") and info["displayName"] == "GoDFreddY":
                info["displayName"] = u["displayName"]
            if u.get("logo") and not info["avatarUrl"]:
                info["avatarUrl"] = u["logo"]

    return info


def get_7tv_emotes(twitch_id: str | None):
    channel_emotes = {}
    global_emotes = {}
    set_name = None

    if twitch_id:
        data = http_get_json(f"https://7tv.io/v3/users/twitch/{twitch_id}")
        if data:
            emote_set = data.get("emote_set") or {}
            set_name = emote_set.get("name")
            for em in emote_set.get("emotes") or []:
                eid = em.get("id")
                name = em.get("name")
                if eid and name:
                    channel_emotes[name] = {
                        "id": eid,
                        "name": name,
                        "url": f"https://cdn.7tv.app/emote/{eid}/2x.webp",
                        "isGlobal": False,
                    }

    for extra in EXTRA_EMOTES:
        if extra.get("name") and extra["name"] not in channel_emotes:
            channel_emotes[extra["name"]] = {
                "id": extra.get("id", ""),
                "name": extra["name"],
                "url": extra.get("url", ""),
                "isGlobal": False,
            }

    gdata = http_get_json("https://7tv.io/v3/emote-sets/global")
    if gdata:
        for em in gdata.get("emotes") or []:
            eid = em.get("id")
            name = em.get("name")
            if eid and name and name not in channel_emotes:
                global_emotes[name] = {
                    "id": eid,
                    "name": name,
                    "url": f"https://cdn.7tv.app/emote/{eid}/2x.webp",
                    "isGlobal": True,
                }

    return channel_emotes, global_emotes, set_name


def load_or_fetch_day(d: date, today_utc: date) -> str:
    RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path = RAW_CACHE_DIR / f"{d.isoformat()}.txt.gz"
    is_recent = d >= (today_utc - timedelta(days=1))

    if cache_path.exists() and not is_recent:
        try:
            with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                return f.read()
        except Exception:
            pass

    urls = [
        f"https://logs.cyex.app/channel/{CHANNEL}/{d.year}/{d.month}/{d.day}",
        f"https://logs.twitchmetrics.xyz/channel/{CHANNEL}/{d.year}/{d.month}/{d.day}",
    ]

    text = None
    got_404 = False
    for url in urls:
        raw, status = http_get_bytes(url, timeout=25, retries=2)
        if status == 200 and raw is not None:
            text = raw.decode("utf-8", errors="replace")
            break
        if status == 404:
            got_404 = True
        time.sleep(0.15)

    time.sleep(0.10)

    if text is None:
        if got_404 and not is_recent:
            with gzip.open(cache_path, "wt", encoding="utf-8") as f:
                f.write("")
            return ""
        if cache_path.exists():
            try:
                with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                    return f.read()
            except Exception:
                pass
        return ""

    with gzip.open(cache_path, "wt", encoding="utf-8") as f:
        f.write(text)
    return text


def utc_to_local_str(d_str: str, t_str: str):
    try:
        dt_utc = datetime.fromisoformat(f"{d_str}T{t_str}+00:00")
        dt_loc = dt_utc + timedelta(hours=TZ_OFFSET_HOURS)
        return dt_loc.strftime("%Y-%m-%d"), dt_loc.strftime("%H:%M")
    except Exception:
        return d_str, t_str[:5]


def extract_laugh_id(token: str):
    clean = token.strip(".,;:!?¡¿()[]{}\"'*~`")
    if not clean or len(clean) < 2:
        return None
    for lid, _, regex in LAUGH_PATTERNS:
        if regex.match(clean):
            return lid
    return None


def is_shout_message(non_emote_tokens: list[str]) -> bool:
    letters = [ch for tok in non_emote_tokens for ch in tok if ch.isalpha()]
    if len(letters) < 5:
        return False
    upper_count = sum(1 for ch in letters if ch.isupper())
    return (upper_count / len(letters)) >= 0.8


def extract_phrase(msg_strip: str, non_emote_tokens: list[str]):
    """Devuelve (norm_key, display_text) si es una frase valida de 3+ palabras."""
    if not msg_strip or msg_strip.startswith(("!", "/")):
        return None
    if not non_emote_tokens:
        return None

    clean_words = []
    for tok in non_emote_tokens:
        w = EDGE_PUNCT_RE.sub("", tok)
        if w:
            clean_words.append(w)

    if not (3 <= len(clean_words) <= 18):
        return None

    alpha_words = [w.lower() for w in clean_words if WORD_ALPHA_RE.search(w)]
    if len(alpha_words) < 3 or len(set(alpha_words)) < 2:
        return None

    norm = MULTI_SPACE_RE.sub(" ", " ".join(w.lower() for w in clean_words)).strip()
    if not (10 <= len(norm) <= 120):
        return None

    # Evitar copias literales de la respuesta automatica de !horarios
    if norm.startswith("hoy vemos") and ("hora cdmx" in norm or "viernes" in norm or "lunes" in norm):
        return None

    disp = MULTI_SPACE_RE.sub(" ", " ".join(clean_words)).strip()
    return norm, disp


def track_phrase(norm: str, disp: str, uid: int, counts, first_user, multi_users, displays, max_set: int = 5000):
    counts[norm] += 1
    fu = first_user.get(norm)
    if fu is None:
        first_user[norm] = uid
        displays[norm] = disp
    elif fu != uid:
        u_set = multi_users.get(norm)
        if u_set is None:
            multi_users[norm] = {fu, uid}
        elif len(u_set) < max_set:
            u_set.add(uid)


def pick_top_phrases(counts, multi_users, displays, min_users: int, limit: int):
    items = []
    for norm, cnt in counts.items():
        if cnt < 2:
            continue
        uc = len(multi_users[norm]) if norm in multi_users else 1
        if uc >= min_users:
            items.append((uc, cnt, norm))
    items.sort(key=lambda x: (x[0], x[1]), reverse=True)
    out = []
    for uc, cnt, norm in items[:limit]:
        out.append({
            "text": displays.get(norm, norm),
            "count": cnt,
            "uniqueUsers": uc,
        })
    return out


def assign_user_title(rank: int, msgs: int, streak: int, avg_words: float, emote_ratio: float, shout_pct: float, peak_tod: int) -> str:
    if rank <= 3:
        return "Leyenda del teclado"
    if rank <= 10:
        return "Pilar del chat"
    if streak >= 60:
        return "Incondicional"
    if msgs >= 500 and shout_pct >= 30:
        return "Pura energía"
    if msgs >= 100 and avg_words >= 9.0:
        return "Escritor de biblias"
    if msgs >= 80 and emote_ratio >= 0.85:
        return "Alma de 7TV"
    if msgs >= 40 and peak_tod == 0:
        return "Búho nocturno"
    if msgs >= 40 and peak_tod == 1:
        return "Madrugador fiel"
    if msgs >= 150:
        return "Voz frecuente"
    if msgs >= 30:
        return "Parte de la banda"
    if msgs >= 5:
        return "Presencia estelar"
    return "Pasó a saludar"


def build_peak_minute_capsule(minute_counts: Counter):
    """Relee un solo archivo local en cache para armar la capsula del minuto pico."""
    if not minute_counts:
        return None

    chosen_key = None
    chosen_rows = []

    for m_key, _ in minute_counts.most_common(12):
        d_iso = m_key[:10]
        hhmm = m_key[11:16]
        cache_path = RAW_CACHE_DIR / f"{d_iso}.txt.gz"
        if not cache_path.exists():
            continue
        rows = []
        users_in_min = set()
        try:
            with gzip.open(cache_path, "rt", encoding="utf-8", errors="replace") as f:
                for line in f:
                    m = LINE_RE.match(line.strip())
                    if not m:
                        continue
                    d_str, t_str, raw_user, msg = m.groups()
                    if d_str != d_iso or t_str[:5] != hhmm:
                        continue
                    user = raw_user.strip().lower()
                    if not user or user in BOTS:
                        continue
                    rows.append((t_str, raw_user.strip(), user, msg.strip()))
                    users_in_min.add(user)
        except Exception:
            continue

        if len(users_in_min) >= 2 and rows:
            chosen_key = m_key
            chosen_rows = rows
            break
        if chosen_key is None and rows:
            chosen_key = m_key
            chosen_rows = rows

    if not chosen_key or not chosen_rows:
        return None

    # Elegir hasta 8 mensajes representativos, priorizando usuarios distintos
    if len(chosen_rows) <= 8:
        picked_indices = list(range(len(chosen_rows)))
    else:
        n = len(chosen_rows)
        step_indices = [round(i * (n - 1) / 15) for i in range(16)]
        picked_indices = []
        seen_users = set()
        for idx in step_indices:
            if idx in picked_indices:
                continue
            u = chosen_rows[idx][2]
            if u not in seen_users:
                picked_indices.append(idx)
                seen_users.add(u)
                if len(picked_indices) == 8:
                    break
        if len(picked_indices) < 8:
            for idx in range(0, n, max(1, n // 12)):
                if idx not in picked_indices:
                    picked_indices.append(idx)
                    if len(picked_indices) == 8:
                        break
        picked_indices.sort()

    unique_users_count = len({r[2] for r in chosen_rows})
    loc_date, loc_hhmm = utc_to_local_str(chosen_key[:10], f"{chosen_key[11:16]}:00")

    messages_out = []
    for idx in picked_indices:
        t_str, raw_user, user, msg = chosen_rows[idx]
        _, msg_loc_hhmm = utc_to_local_str(chosen_key[:10], t_str)
        text = msg if len(msg) <= 180 else (msg[:177] + "...")
        messages_out.append({
            "user": raw_user,
            "login": user,
            "timeUtc": t_str,
            "timeLocal": f"{msg_loc_hhmm}:{t_str[6:8]}",
            "text": text,
            "isStreamer": user == CHANNEL,
        })

    return {
        "dateUtc": chosen_key[:10],
        "timeUtc": chosen_key[11:16],
        "dateLocal": loc_date,
        "timeLocal": loc_hhmm,
        "messagesInMinute": len(chosen_rows),
        "uniqueChatters": unique_users_count,
        "messages": messages_out,
    }


def main():
    force = "--force" in sys.argv
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    # Una vez cerrado 2026 (2 ene 2027 UTC), congelar resultado definitivo
    if not force and today_utc >= date(YEAR + 1, 1, 2) and OUTPUT_DATA_FILE.exists() and OUTPUT_USERS_FILE.exists():
        try:
            existing = json.loads(OUTPUT_DATA_FILE.read_text(encoding="utf-8"))
            if existing.get("isComplete"):
                print("Rewind 2026 ya esta cerrado y completo. Nada que actualizar.")
                return
        except Exception:
            pass

    print(f"Obteniendo info del canal {CHANNEL}...")
    info = get_channel_info()
    channel_emotes, global_emotes, emote_set_name = get_7tv_emotes(info["id"])
    print(f"Emotes 7TV del canal: {len(channel_emotes)} | Globales: {len(global_emotes)}")

    end_date = min(today_utc, date(YEAR, 12, 31))
    start_date = date(YEAR, 1, 1)

    if info["loggedDays"]:
        day_set = {d for d in info["loggedDays"] if start_date <= d <= end_date}
        for offset in (0, 1):
            cand = end_date - timedelta(days=offset)
            if start_date <= cand <= end_date:
                day_set.add(cand)
        days_list = sorted(day_set)
    else:
        days_list = []
        cur = start_date
        while cur <= end_date:
            days_list.append(cur)
            cur += timedelta(days=1)

    print(f"Procesando {len(days_list)} dias de {YEAR} ({start_date} a {end_date})...")

    # Identificadores compactos (int) para ahorrar RAM
    uid_map: dict[str, int] = {}
    uid_login: list[str] = []
    uid_display: list[str] = []

    def get_uid(login: str, display: str) -> int:
        uid = uid_map.get(login)
        if uid is None:
            uid = len(uid_login)
            uid_map[login] = uid
            uid_login.append(login)
            uid_display.append(display)
        else:
            uid_display[uid] = display
        return uid

    total_messages = 0
    bot_messages = 0
    streamer_messages = 0
    total_words = 0
    laugh_messages = 0

    user_msgs = Counter()
    user_words = Counter()
    user_active_days = Counter()
    user_last_ord: dict[int, int] = {}
    user_cur_streak: dict[int, int] = {}
    user_max_streak: dict[int, int] = {}
    user_first_msg: dict[int, tuple[str, str]] = {}
    user_tod: dict[int, list[int]] = {}  # [0=mad, 1=man, 2=tar, 3=noc]
    user_shout_msgs = Counter()
    user_alpha_msgs = Counter()
    user_ch_emote_uses = Counter()
    user_gl_emote_uses = Counter()

    ch_emote_totals = Counter()
    gl_emote_totals = Counter()
    ch_emote_users: dict[str, Counter] = defaultdict(Counter)
    gl_emote_users: dict[str, Counter] = defaultdict(Counter)

    laugh_totals = Counter()
    daily_counts = Counter()
    minute_counts = Counter()
    hourly_counts = [0] * 24

    month_counts = [0] * 12
    month_unique_uids = [set() for _ in range(12)]
    month_daily_counts = [Counter() for _ in range(12)]
    month_emote_counts = [Counter() for _ in range(12)]

    phrase_counts = Counter()
    phrase_first_user: dict[str, int] = {}
    phrase_multi_users: dict[str, set[int]] = {}
    phrase_displays: dict[str, str] = {}

    m_phrase_counts = [Counter() for _ in range(12)]
    m_phrase_first_user = [{} for _ in range(12)]
    m_phrase_multi_users = [{} for _ in range(12)]
    m_phrase_displays = [{} for _ in range(12)]

    first_message = None
    last_log_date = None

    for idx, d in enumerate(days_list, start=1):
        content = load_or_fetch_day(d, today_utc)
        if idx % 30 == 0 or idx == len(days_list):
            print(f"  Progreso: {idx}/{len(days_list)} dias ({d.isoformat()})")
        if not content:
            continue

        day_ord_default = d.toordinal()
        for line in content.splitlines():
            m = LINE_RE.match(line.strip())
            if not m:
                continue
            d_str, t_str, raw_user, msg = m.groups()
            if not d_str.startswith(f"{YEAR}-"):
                continue
            user = raw_user.strip().lower()
            if not user:
                continue
            if user in BOTS:
                bot_messages += 1
                continue

            msg_strip = msg.strip()
            last_log_date = d_str
            total_messages += 1
            daily_counts[d_str] += 1
            minute_counts[f"{d_str} {t_str[:5]}"] += 1

            try:
                month_idx = int(d_str[5:7]) - 1
                utc_hour = int(t_str[0:2])
                local_hour = (utc_hour + TZ_OFFSET_HOURS) % 24
                if 0 <= month_idx < 12:
                    month_counts[month_idx] += 1
                    month_daily_counts[month_idx][d_str] += 1
                hourly_counts[local_hour] += 1
                tod_bucket = local_hour // 6  # 0:00-05, 1:06-11, 2:12-17, 3:18-23
            except Exception:
                month_idx = -1
                tod_bucket = 3

            is_streamer = user == CHANNEL
            uid = None
            if is_streamer:
                streamer_messages += 1
            else:
                display = raw_user.strip()
                uid = get_uid(user, display)
                user_msgs[uid] += 1

                if uid not in user_first_msg:
                    snippet = msg_strip if len(msg_strip) <= 95 else (msg_strip[:92] + "...")
                    user_first_msg[uid] = (d_str, snippet)

                if first_message is None:
                    first_message = {
                        "date": d_str,
                        "timeUtc": t_str,
                        "user": display,
                        "login": user,
                        "text": msg_strip,
                    }

                tod_arr = user_tod.get(uid)
                if tod_arr is None:
                    tod_arr = [0, 0, 0, 0]
                    user_tod[uid] = tod_arr
                tod_arr[tod_bucket] += 1

                if 0 <= month_idx < 12:
                    month_unique_uids[month_idx].add(uid)

                last_ord = user_last_ord.get(uid)
                if last_ord != day_ord_default:
                    user_active_days[uid] += 1
                    if last_ord == day_ord_default - 1:
                        cur_st = user_cur_streak[uid] + 1
                    else:
                        cur_st = 1
                    user_cur_streak[uid] = cur_st
                    user_last_ord[uid] = day_ord_default
                    if cur_st > user_max_streak.get(uid, 0):
                        user_max_streak[uid] = cur_st

            # Tokenizacion unica (reutilizada para emotes, risometro, frases y mayusculas)
            no_url = URL_RE.sub("", msg_strip)
            raw_tokens = msg_strip.split()
            total_words += len(raw_tokens)
            if uid is not None:
                user_words[uid] += len(raw_tokens)

            msg_has_laugh = False
            non_emote_tokens = []

            for tok in no_url.split():
                in_ch = tok in channel_emotes
                in_gl = (not in_ch) and (tok in global_emotes)

                if in_ch:
                    ch_emote_totals[tok] += 1
                    if 0 <= month_idx < 12:
                        month_emote_counts[month_idx][tok] += 1
                    if uid is not None:
                        user_ch_emote_uses[uid] += 1
                        ch_emote_users[tok][uid] += 1
                elif in_gl:
                    gl_emote_totals[tok] += 1
                    if uid is not None:
                        user_gl_emote_uses[uid] += 1
                        gl_emote_users[tok][uid] += 1

                lid = extract_laugh_id(tok)
                if lid is not None:
                    laugh_totals[lid] += 1
                    msg_has_laugh = True
                elif not in_ch and not in_gl:
                    non_emote_tokens.append(tok)

            if msg_has_laugh:
                laugh_messages += 1

            # Mayusculas y frases solo para miembros de la comunidad (no streamer)
            if uid is not None:
                letters_count = sum(1 for tok in non_emote_tokens for ch in tok if ch.isalpha())
                if letters_count >= 5:
                    user_alpha_msgs[uid] += 1
                    if is_shout_message(non_emote_tokens):
                        user_shout_msgs[uid] += 1

                phrase_res = extract_phrase(msg_strip, non_emote_tokens)
                if phrase_res is not None:
                    norm, disp = phrase_res
                    track_phrase(norm, disp, uid, phrase_counts, phrase_first_user, phrase_multi_users, phrase_displays, max_set=5000)
                    if 0 <= month_idx < 12:
                        track_phrase(
                            norm, disp, uid,
                            m_phrase_counts[month_idx],
                            m_phrase_first_user[month_idx],
                            m_phrase_multi_users[month_idx],
                            m_phrase_displays[month_idx],
                            max_set=500,
                        )

        # Valvula de seguridad de RAM solo para canales gigantes
        if len(phrase_counts) > 400_000:
            to_drop = [k for k, v in phrase_counts.items() if v == 1]
            for k in to_drop:
                phrase_counts.pop(k, None)
                phrase_first_user.pop(k, None)
                phrase_displays.pop(k, None)

    print("Calculando rankings, premios, capsula del minuto pico y archivo de usuarios...")

    # Emote favorito por usuario (sin duplicar contadores grandes)
    user_best_ch: dict[int, tuple[str, int]] = {}
    emote_wins_by_uid = Counter()

    total_channel_emote_uses = sum(ch_emote_totals.values())
    all_emotes = []

    for name, meta in channel_emotes.items():
        cnt = ch_emote_totals.get(name, 0)
        uc = ch_emote_users.get(name)
        top_owner = None
        unique_users = 0
        if uc:
            unique_users = len(uc)
            owner_uid, owner_cnt = uc.most_common(1)[0]
            top_owner = {
                "login": uid_login[owner_uid],
                "displayName": uid_display[owner_uid],
                "count": owner_cnt,
            }
            if cnt >= 5:
                emote_wins_by_uid[owner_uid] += 1
            for u_id, u_cnt in uc.items():
                prev = user_best_ch.get(u_id)
                if prev is None or u_cnt > prev[1] or (u_cnt == prev[1] and name < prev[0]):
                    user_best_ch[u_id] = (name, u_cnt)

        all_emotes.append({
            "name": name,
            "url": meta["url"],
            "count": cnt,
            "uniqueUsers": unique_users,
            "sharePct": round((cnt / total_channel_emote_uses) * 100, 1) if total_channel_emote_uses else 0,
            "topUser": top_owner,
        })

    all_emotes.sort(key=lambda e: (-e["count"], e["name"].lower()))
    unused_emotes_count = sum(1 for e in all_emotes if e["count"] == 0)
    distinct_emotes_used = len(all_emotes) - unused_emotes_count

    user_best_gl: dict[int, tuple[str, int]] = {}
    global_emotes_out = []
    for name, cnt in gl_emote_totals.most_common(100):
        meta = global_emotes.get(name)
        if not meta:
            continue
        uc = gl_emote_users.get(name)
        top_owner = None
        unique_users = 0
        if uc:
            unique_users = len(uc)
            owner_uid, owner_cnt = uc.most_common(1)[0]
            top_owner = {
                "login": uid_login[owner_uid],
                "displayName": uid_display[owner_uid],
                "count": owner_cnt,
            }
            for u_id, u_cnt in uc.items():
                prev = user_best_gl.get(u_id)
                if prev is None or u_cnt > prev[1] or (u_cnt == prev[1] and name < prev[0]):
                    user_best_gl[u_id] = (name, u_cnt)

        global_emotes_out.append({
            "name": name,
            "url": meta["url"],
            "count": cnt,
            "uniqueUsers": unique_users,
            "topUser": top_owner,
        })

    # Ranking de usuarios + users_2026.json compacto
    ranked_uids = sorted(
        user_msgs.keys(),
        key=lambda u: (-user_msgs[u], -user_active_days[u], uid_login[u]),
    )
    total_users = len(ranked_uids)
    users_payload_list = []
    top_chatters_summary = []

    for rank, uid in enumerate(ranked_uids, start=1):
        msgs = user_msgs[uid]
        words = user_words[uid]
        act_days = user_active_days[uid]
        streak = user_max_streak.get(uid, 1)
        ch_eu = user_ch_emote_uses.get(uid, 0)
        avg_words = (words / msgs) if msgs else 0.0
        emote_ratio = (ch_eu / msgs) if msgs else 0.0
        alpha_m = user_alpha_msgs.get(uid, 0)
        shout_pct = (user_shout_msgs.get(uid, 0) / alpha_m * 100.0) if alpha_m else 0.0

        tod_arr = user_tod.get(uid, [0, 0, 0, 0])
        peak_tod = int(max(range(4), key=lambda b: tod_arr[b]))

        title = assign_user_title(rank, msgs, streak, avg_words, emote_ratio, shout_pct, peak_tod)
        row = {
            "l": uid_login[uid],
            "d": uid_display[uid],
            "r": rank,
            "m": msgs,
            "w": words,
            "ad": act_days,
            "st": streak,
            "eu": ch_eu,
            "tod": peak_tod,
            "t": title,
        }

        best_ch = user_best_ch.get(uid)
        best_gl = user_best_gl.get(uid)
        if best_ch:
            row["fe"] = best_ch[0]
            row["fc"] = best_ch[1]
        elif best_gl:
            row["fe"] = best_gl[0]
            row["fc"] = best_gl[1]
            row["fg"] = 1

        fm = user_first_msg.get(uid)
        if fm:
            row["fmd"] = fm[0]
            row["fmt"] = fm[1]

        users_payload_list.append(row)

        if rank <= 15:
            top_chatters_summary.append({
                "login": uid_login[uid],
                "displayName": uid_display[uid],
                "messages": msgs,
                "activeDays": act_days,
                "streak": streak,
            })

    # Frases repetidas por varios usuarios (sin emotes ni comandos)
    top_phrases = pick_top_phrases(phrase_counts, phrase_multi_users, phrase_displays, min_users=3, limit=30)
    if len(top_phrases) < 5:
        top_phrases = pick_top_phrases(phrase_counts, phrase_multi_users, phrase_displays, min_users=2, limit=30)

    # Linea de tiempo mes a mes
    months_out = []
    for m_idx in range(12):
        mc = month_counts[m_idx]
        m_emote = None
        if month_emote_counts[m_idx]:
            e_name, e_cnt = month_emote_counts[m_idx].most_common(1)[0]
            e_meta = channel_emotes.get(e_name)
            if e_meta:
                m_emote = {"name": e_name, "url": e_meta["url"], "count": e_cnt}

        m_peak = None
        if month_daily_counts[m_idx]:
            pd, pc = month_daily_counts[m_idx].most_common(1)[0]
            m_peak = {"date": pd, "messages": pc}

        m_phrases = pick_top_phrases(
            m_phrase_counts[m_idx],
            m_phrase_multi_users[m_idx],
            m_phrase_displays[m_idx],
            min_users=2,
            limit=1,
        )

        months_out.append({
            "month": m_idx + 1,
            "name": MONTH_NAMES[m_idx],
            "messages": mc,
            "uniqueChatters": len(month_unique_uids[m_idx]),
            "activeDays": len(month_daily_counts[m_idx]),
            "topEmote": m_emote,
            "peakDay": m_peak,
            "topPhrase": m_phrases[0] if m_phrases else None,
        })

    # Risometro
    total_laughs = sum(laugh_totals.values())
    risometro = []
    for lid, label, _ in LAUGH_PATTERNS:
        cnt = laugh_totals.get(lid, 0)
        if cnt > 0:
            risometro.append({
                "id": lid,
                "label": label,
                "count": cnt,
                "sharePct": round((cnt / total_laughs) * 100, 1) if total_laughs else 0,
            })
    risometro.sort(key=lambda r: r["count"], reverse=True)

    # Premios / superlativos de la comunidad
    awards = []
    if ranked_uids:
        # Mas constante (racha mas larga de dias seguidos)
        st_uid = max(ranked_uids, key=lambda u: (user_max_streak.get(u, 0), user_active_days[u], user_msgs[u]))
        awards.append({
            "id": "streak",
            "icon": "📅",
            "title": "El más constante",
            "subtitle": "Mayor racha de días seguidos en el chat",
            "winner": {"login": uid_login[st_uid], "displayName": uid_display[st_uid]},
            "valueLabel": f"{user_max_streak.get(st_uid, 0)} días seguidos",
            "detail": f"{user_active_days[st_uid]} días activos en 2026",
        })

        # Rey de los emotes
        if user_ch_emote_uses:
            em_uid, em_cnt = user_ch_emote_uses.most_common(1)[0]
            fav = user_best_ch.get(em_uid)
            fav_txt = f"Favorito: {fav[0]} ({fav[1]:,})" if fav else ""
            awards.append({
                "id": "emotes",
                "icon": "🎭",
                "title": "Rey de los emotes",
                "subtitle": "Más usos de emotes 7TV del canal",
                "winner": {"login": uid_login[em_uid], "displayName": uid_display[em_uid]},
                "valueLabel": f"{em_cnt:,} emotes".replace(",", "."),
                "detail": fav_txt,
            })

        # Acaparador de emotes (#1 en mas emotes distintos)
        if emote_wins_by_uid:
            hoard_uid, hoard_cnt = emote_wins_by_uid.most_common(1)[0]
            if hoard_cnt >= 2:
                awards.append({
                    "id": "hoarder",
                    "icon": "🏆",
                    "title": "Acaparador de emotes",
                    "subtitle": "Fue el #1 en más emotes distintos",
                    "winner": {"login": uid_login[hoard_uid], "displayName": uid_display[hoard_uid]},
                    "valueLabel": f"Dueño de {hoard_cnt} emotes",
                    "detail": "Con mínimo 5 usos en el año",
                })

        # Mas griton (mayusculas)
        shout_candidates = [u for u in ranked_uids if user_alpha_msgs.get(u, 0) >= 40]
        if not shout_candidates:
            shout_candidates = [u for u in ranked_uids if user_alpha_msgs.get(u, 0) >= 15]
        if shout_candidates:
            sh_uid = max(shout_candidates, key=lambda u: (user_shout_msgs.get(u, 0) / user_alpha_msgs[u], user_shout_msgs.get(u, 0)))
            sh_pct = round((user_shout_msgs.get(sh_uid, 0) / user_alpha_msgs[sh_uid]) * 100, 1)
            if sh_pct > 0:
                awards.append({
                    "id": "shout",
                    "icon": "📢",
                    "title": "El más gritón",
                    "subtitle": "Mayor % de mensajes en MAYÚSCULAS",
                    "winner": {"login": uid_login[sh_uid], "displayName": uid_display[sh_uid]},
                    "valueLabel": f"{sh_pct}% gritando",
                    "detail": f"{user_shout_msgs.get(sh_uid, 0)} de {user_alpha_msgs[sh_uid]} mensajes",
                })

        # Mas biblias (promedio de palabras/mensaje)
        bible_candidates = [u for u in ranked_uids if user_msgs[u] >= 50]
        if not bible_candidates:
            bible_candidates = [u for u in ranked_uids if user_msgs[u] >= 20]
        if bible_candidates:
            bi_uid = max(bible_candidates, key=lambda u: (user_words[u] / user_msgs[u], user_words[u]))
            bi_avg = round(user_words[bi_uid] / user_msgs[bi_uid], 1)
            awards.append({
                "id": "bibles",
                "icon": "📖",
                "title": "El más biblias",
                "subtitle": "Mayor promedio de palabras por mensaje",
                "winner": {"login": uid_login[bi_uid], "displayName": uid_display[bi_uid]},
                "valueLabel": f"{bi_avg} palabras/msg",
                "detail": f"{user_words[bi_uid]:,} palabras totales".replace(",", "."),
            })

        # Buho nocturno (00:00 - 05:59 CDMX)
        night_candidates = [u for u in ranked_uids if user_tod.get(u, [0, 0, 0, 0])[0] >= 30]
        if not night_candidates:
            night_candidates = [u for u in ranked_uids if user_tod.get(u, [0, 0, 0, 0])[0] >= 10]
        if night_candidates:
            ni_uid = max(night_candidates, key=lambda u: user_tod[u][0])
            awards.append({
                "id": "night",
                "icon": "🦉",
                "title": "Búho nocturno",
                "subtitle": "Más mensajes entre 00:00 y 05:59 (CDMX)",
                "winner": {"login": uid_login[ni_uid], "displayName": uid_display[ni_uid]},
                "valueLabel": f"{user_tod[ni_uid][0]:,} mensajes".replace(",", "."),
                "detail": "Guardian de la madrugada",
            })

        # Madrugador (06:00 - 11:59 CDMX)
        early_candidates = [u for u in ranked_uids if user_tod.get(u, [0, 0, 0, 0])[1] >= 30]
        if not early_candidates:
            early_candidates = [u for u in ranked_uids if user_tod.get(u, [0, 0, 0, 0])[1] >= 10]
        if early_candidates:
            ea_uid = max(early_candidates, key=lambda u: user_tod[u][1])
            awards.append({
                "id": "early",
                "icon": "🌅",
                "title": "El más madrugador",
                "subtitle": "Más mensajes entre 06:00 y 11:59 (CDMX)",
                "winner": {"login": uid_login[ea_uid], "displayName": uid_display[ea_uid]},
                "valueLabel": f"{user_tod[ea_uid][1]:,} mensajes".replace(",", "."),
                "detail": "Presente desde temprano",
            })

    # Capsula del minuto pico
    peak_minute = build_peak_minute_capsule(minute_counts)

    # Dia pico
    busiest_day = None
    if daily_counts:
        bd_date, bd_cnt = daily_counts.most_common(1)[0]
        busiest_day = {"date": bd_date, "messages": bd_cnt}

    peak_hour = int(max(range(24), key=lambda h: hourly_counts[h])) if total_messages else 0
    active_days = len(daily_counts)
    is_complete = today_utc >= date(YEAR + 1, 1, 2)
    days_elapsed = (end_date - start_date).days + 1
    days_total = 365
    days_remaining = max(0, (date(YEAR, 12, 31) - today_utc).days)

    data_payload = {
        "schemaVersion": 2,
        "year": YEAR,
        "channel": {
            "login": CHANNEL,
            "displayName": info["displayName"],
            "id": info["id"],
            "avatarUrl": info["avatarUrl"],
            "emoteSetName": emote_set_name,
            "channelEmoteSetSize": len(all_emotes),
            "unusedEmotesCount": unused_emotes_count,
        },
        "period": {
            "start": f"{YEAR}-01-01",
            "end": f"{YEAR}-12-31",
            "lastLogDate": last_log_date or end_date.isoformat(),
            "daysElapsed": days_elapsed,
            "daysTotal": days_total,
            "daysRemaining": days_remaining,
            "isComplete": is_complete,
        },
        "isComplete": is_complete,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tzLabel": "Hora CDMX (GMT-6)",
        "sources": {
            "chatLogs": "logs.cyex.app / logs.twitchmetrics.xyz",
            "emotes": "7TV API (set actual del canal)",
        },
        "summary": {
            "totalMessages": total_messages,
            "uniqueChatters": total_users,
            "activeDays": active_days,
            "avgMessagesPerDay": round(total_messages / active_days) if active_days else 0,
            "totalWords": total_words,
            "totalChannelEmoteUses": total_channel_emote_uses,
            "distinctChannelEmotesUsed": distinct_emotes_used,
            "unusedChannelEmotes": unused_emotes_count,
            "streamerMessages": streamer_messages,
            "botMessagesExcluded": bot_messages,
            "totalLaughs": total_laughs,
            "laughMessages": laugh_messages,
            "laughPct": round((laugh_messages / total_messages) * 100, 1) if total_messages else 0,
        },
        "highlights": {
            "firstMessage": first_message,
            "busiestDay": busiest_day,
            "peakHourLocal": peak_hour,
            "peakMinute": peak_minute,
        },
        "topPhrases": top_phrases,
        "risometro": risometro,
        "months": months_out,
        "hourlyCounts": hourly_counts,
        "awards": awards,
        "topChatters": top_chatters_summary,
        "allEmotes": all_emotes,
        "globalEmotes": global_emotes_out,
    }

    users_payload = {
        "year": YEAR,
        "updatedAt": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "totalUsers": total_users,
        "users": users_payload_list,
    }

    OUTPUT_DATA_FILE.write_text(
        json.dumps(data_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    OUTPUT_USERS_FILE.write_text(
        json.dumps(users_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    print(
        f"Listo! {total_messages:,} msgs | {total_users:,} usuarios | "
        f"{len(all_emotes)} emotes ({unused_emotes_count} sin usar) | "
        f"{len(top_phrases)} frases | {len(awards)} premios."
    )


if __name__ == "__main__":
    main()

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
TZ_OFFSET_HOURS = -6  # Hora CDMX (GMT-6) para el grafico de horas
RAW_CACHE_DIR = Path("raw_logs_cache")
OUTPUT_FILE = Path("data_2026.json")

USER_AGENT = "GoDFreddY-Wrapped-2026/1.0 (https://github.com/fandegodfreddy/godfreddy-wrapped-2026)"

# Bots comunes que no deben ensuciar Top Chatters ni Top Emotes
BOTS = {
    "nightbot", "streamelements", "streamlabs", "moobot", "fossabot",
    "wizebot", "soundalerts", "botrixoficial", "botrix", "commanderroot",
    "kofistreambot", "creatisbot", "sery_bot", "pokemoncommunitygame",
    "dixperbot", "tangiabot", "songlistbot", "stay_hydrated_bot",
    "own3d", "thepositivebot", "supibot", "pajbot", "anotherttvviewer",
    "frostytoolsdotcom", "drapsnatt", "streamstickers", "blerp",
}

# Si durante 2026 quitaste algun emote de 7TV importante y quieres contarlo igual,
# puedes agregarlo aqui como {"name": "NombreExacto", "url": "https://..."}
EXTRA_EMOTES = []

LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})\] #\S+ ([^:]+): (.*)$")
CMD_RE = re.compile(r"^![a-zA-Z0-9áéíóúÁÉÍÓÚñÑüÜ_]{1,32}$")
MONTH_NAMES = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


def http_get_bytes(url: str, timeout: int = 25, retries: int = 2):
    """Descarga una URL con reintentos suaves. Devuelve (bytes | None, status_code)."""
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
    """Obtiene ID numerico de Twitch, nombre visible y avatar."""
    info = {
        "login": CHANNEL,
        "displayName": "GoDFreddY",
        "id": None,
        "avatarUrl": None,
        "followers": None,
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
        if lurk.get("followers") is not None:
            info["followers"] = lurk["followers"]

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
            if u.get("followers") is not None and info["followers"] is None:
                info["followers"] = u["followers"]

    return info


def get_7tv_emotes(twitch_id: str | None):
    """Devuelve dos diccionarios name -> {name, url, id, isGlobal}."""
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


def get_lurkology_year_stats():
    """Obtiene stats de Lurkology (nota: su historial diario arranca el 9 oct 2026)."""
    data = http_get_json(f"https://api.lurkology.com/v1/channels/{CHANNEL}/stats?period=1y")
    if not data or not isinstance(data.get("days"), list):
        return None

    days = [d for d in data["days"] if isinstance(d, dict) and d.get("day")]
    if not days:
        return None

    days_sorted = sorted(days, key=lambda d: d["day"])
    first_day = days_sorted[0]["day"][:10]
    last_day = days_sorted[-1]["day"][:10]

    cat_map = data.get("categories") or {}
    cat_agg = defaultdict(lambda: {"hoursLive": 0.0, "hoursWatched": 0.0, "days": 0})
    for row in days_sorted:
        cid = str(row.get("categoryId") or "")
        if not cid:
            continue
        cat_agg[cid]["hoursLive"] += float(row.get("hoursLive") or 0.0)
        cat_agg[cid]["hoursWatched"] += float(row.get("hoursWatched") or 0.0)
        cat_agg[cid]["days"] += 1

    categories = []
    for cid, agg in cat_agg.items():
        meta = cat_map.get(cid) or {}
        if meta.get("name"):
            categories.append({
                "id": cid,
                "name": meta["name"],
                "boxArtUrl": meta.get("boxArtUrl"),
                "hoursLive": round(agg["hoursLive"], 1),
                "hoursWatched": round(agg["hoursWatched"], 0),
                "days": agg["days"],
            })
    categories.sort(key=lambda c: c["hoursLive"], reverse=True)

    peak_obj = data.get("peakViewers") or {}
    return {
        "firstDay": first_day,
        "lastDay": last_day,
        "trackedDays": len(days_sorted),
        "streams": int(data.get("streams") or 0),
        "avgViewers": round(float((data.get("avgViewers") or {}).get("value") or 0), 1),
        "peakViewers": int(peak_obj.get("value") or 0),
        "peakAt": peak_obj.get("peakAt"),
        "hoursStreamed": round(float((data.get("hoursStreamed") or {}).get("value") or 0), 1),
        "hoursWatched": round(float((data.get("hoursWatched") or {}).get("value") or 0), 0),
        "followersGained": int((data.get("followersGained") or {}).get("value") or 0),
        "chatMessages": int((data.get("chatMessages") or {}).get("value") or 0),
        "uniqueChatters": int((data.get("uniqueChatters") or {}).get("value") or 0),
        "categories": categories[:6],
    }


def load_or_fetch_day(d: date, today_utc: date) -> str:
    """Usa cache comprimida para dias pasados; refresca siempre ayer y hoy."""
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

    time.sleep(0.12)

    if text is None:
        if got_404 and not is_recent:
            with gzip.open(cache_path, "wt", encoding="utf-8") as f:
                f.write("")
            return ""
        # Si fallo temporalmente pero habia cache vieja, conservarla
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


def main():
    force = "--force" in sys.argv
    now_utc = datetime.now(timezone.utc)
    today_utc = now_utc.date()

    # Una vez cerrado 2026 (a partir del 2 ene 2027 UTC), congelar el resultado final
    if not force and today_utc >= date(YEAR + 1, 1, 2) and OUTPUT_FILE.exists():
        try:
            existing = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
            if existing.get("isComplete"):
                print("Wrapped 2026 ya esta cerrado y completo. Nada que actualizar.")
                return
        except Exception:
            pass

    print(f"Obteniendo info del canal {CHANNEL}...")
    info = get_channel_info()
    channel_emotes, global_emotes, emote_set_name = get_7tv_emotes(info["id"])
    print(f"Emotes 7TV del canal cargados: {len(channel_emotes)} | Globales: {len(global_emotes)}")

    end_date = min(today_utc, date(YEAR, 12, 31))
    start_date = date(YEAR, 1, 1)

    if info["loggedDays"]:
        day_set = {d for d in info["loggedDays"] if start_date <= d <= end_date}
        # Asegurar siempre los ultimos 2 dias por si el indice tarda en listarse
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

    total_messages = 0
    bot_messages = 0
    streamer_messages = 0
    total_words = 0

    chatter_counts = Counter()
    display_names = {}
    channel_emote_counts = Counter()
    global_emote_counts = Counter()
    command_counts = Counter()
    daily_counts = Counter()
    monthly_counts = [0] * 12
    hourly_counts = [0] * 24  # En TZ_OFFSET_HOURS (CDMX GMT-6)

    first_message = None
    last_message = None
    last_log_date = None

    for idx, d in enumerate(days_list, start=1):
        content = load_or_fetch_day(d, today_utc)
        if idx % 30 == 0 or idx == len(days_list):
            print(f"  Progreso: {idx}/{len(days_list)} dias ({d.isoformat()})")
        if not content:
            continue

        for line in content.splitlines():
            m = LINE_RE.match(line.strip())
            if not m:
                continue
            d_str, t_str, raw_user, msg = m.groups()
            user = raw_user.strip().lower()
            if not user:
                continue

            if user in BOTS:
                bot_messages += 1
                continue

            # Guardar ultima fecha real con actividad
            last_log_date = d_str

            if user == CHANNEL:
                streamer_messages += 1
            else:
                chatter_counts[user] += 1
                display_names[user] = raw_user.strip()

            total_messages += 1
            daily_counts[d_str] += 1

            try:
                month_idx = int(d_str[5:7]) - 1
                if 0 <= month_idx < 12:
                    monthly_counts[month_idx] += 1
                utc_hour = int(t_str[0:2])
                local_hour = (utc_hour + TZ_OFFSET_HOURS) % 24
                hourly_counts[local_hour] += 1
            except Exception:
                pass

            msg_obj = {
                "date": d_str,
                "timeUtc": t_str,
                "user": raw_user.strip(),
                "text": msg,
            }
            if first_message is None and user != CHANNEL:
                first_message = msg_obj
            if user != CHANNEL:
                last_message = msg_obj

            tokens = msg.split()
            total_words += len(tokens)

            if tokens and CMD_RE.match(tokens[0]):
                command_counts[tokens[0].lower()] += 1

            for tok in tokens:
                if tok in channel_emotes:
                    channel_emote_counts[tok] += 1
                elif tok in global_emotes:
                    global_emote_counts[tok] += 1

    active_days = len(daily_counts)
    busiest_day = None
    if daily_counts:
        bd_date, bd_count = daily_counts.most_common(1)[0]
        busiest_day = {"date": bd_date, "messages": bd_count}

    total_channel_emote_uses = sum(channel_emote_counts.values())
    top_emotes = []
    for name, count in channel_emote_counts.most_common(25):
        meta = channel_emotes[name]
        top_emotes.append({
            "name": name,
            "count": count,
            "url": meta["url"],
            "sharePct": round((count / total_channel_emote_uses) * 100, 1) if total_channel_emote_uses else 0,
        })

    top_global_emotes = []
    for name, count in global_emote_counts.most_common(15):
        meta = global_emotes[name]
        top_global_emotes.append({
            "name": name,
            "count": count,
            "url": meta["url"],
        })

    top_chatters = [
        {
            "login": user,
            "displayName": display_names.get(user, user),
            "messages": count,
        }
        for user, count in chatter_counts.most_common(15)
    ]

    top_commands = [
        {"command": cmd, "count": count}
        for cmd, count in command_counts.most_common(10)
    ]

    months = [
        {"month": idx + 1, "name": MONTH_NAMES[idx], "messages": monthly_counts[idx]}
        for idx in range(12)
    ]

    peak_hour = int(max(range(24), key=lambda h: hourly_counts[h])) if total_messages else 0
    lurkology_stats = get_lurkology_year_stats()

    is_complete = today_utc >= date(YEAR + 1, 1, 2)
    days_elapsed = (end_date - start_date).days + 1
    days_total = 365
    days_remaining = max(0, (date(YEAR, 12, 31) - today_utc).days)

    payload = {
        "year": YEAR,
        "channel": {
            "login": CHANNEL,
            "displayName": info["displayName"],
            "id": info["id"],
            "avatarUrl": info["avatarUrl"],
            "followers": info["followers"],
            "emoteSetName": emote_set_name,
            "channelEmoteSetSize": len(channel_emotes),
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
        "sources": {
            "chatLogs": "logs.cyex.app / logs.twitchmetrics.xyz",
            "emotes": "7TV API (set actual del canal)",
            "lurkology": "api.lurkology.com",
        },
        "summary": {
            "totalMessages": total_messages,
            "uniqueChatters": len(chatter_counts),
            "activeDays": active_days,
            "avgMessagesPerDay": round(total_messages / active_days) if active_days else 0,
            "totalWords": total_words,
            "totalChannelEmoteUses": total_channel_emote_uses,
            "distinctChannelEmotesUsed": len(channel_emote_counts),
            "streamerMessages": streamer_messages,
            "botMessagesExcluded": bot_messages,
        },
        "highlights": {
            "firstMessage": first_message,
            "lastMessage": last_message,
            "busiestDay": busiest_day,
            "peakHourLocal": peak_hour,
            "tzLabel": "Hora CDMX (GMT-6)",
        },
        "topEmotes": top_emotes,
        "topGlobalEmotes": top_global_emotes,
        "topChatters": top_chatters,
        "topCommands": top_commands,
        "months": months,
        "hourlyCounts": hourly_counts,
        "lurkologyStats": lurkology_stats,
    }

    OUTPUT_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Listo! Guardado {OUTPUT_FILE} con {total_messages:,} mensajes y {len(top_emotes)} top emotes.")


if __name__ == "__main__":
    main()

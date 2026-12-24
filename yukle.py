"""kuyruk/TARIH.json içindeki videoları YouTube'a yükler, sonucu sonuc/TARIH.json'a yazar.
Sonucu "yuklendi" ya da "belirsiz" olan bir video asla yeniden denenmez (çift paylaşım olmasın)."""
import datetime, glob, json, os, re, sys, urllib.error, urllib.parse, urllib.request

KANAL = "UCF_ilez5T7XlYn0tb-8eUyw"  # Emoji Hunter

def gizli(ad):
    return os.environ.get(ad, "").strip()

def hata_metni(e):
    try:
        d = json.loads(e.read().decode())
        h = d.get("error")
        if isinstance(h, dict):
            return f"{e.code} {(h.get('errors') or [{}])[0].get('reason', '')}: {h.get('message', '')}"[:300]
        return f"{e.code} {h}: {d.get('error_description', '')}"[:300]
    except Exception:
        return f"HTTP {e.code}"

def erisim_anahtari():
    eksik = [a for a in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not gizli(a)]
    if eksik:
        raise RuntimeError("Eksik secret: " + ", ".join(eksik))
    veri = urllib.parse.urlencode({
        "client_id": gizli("YT_CLIENT_ID"), "client_secret": gizli("YT_CLIENT_SECRET"),
        "refresh_token": gizli("YT_REFRESH_TOKEN"), "grant_type": "refresh_token"}).encode()
    try:
        with urllib.request.urlopen("https://oauth2.googleapis.com/token", veri, timeout=60) as r:
            return json.load(r)["access_token"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("Google izni alınamadı: " + hata_metni(e))

HAM = "https://raw.githubusercontent.com/petimino00-ctrl/emoji-hunter-videos/"

def indir(v, alan):
    """Uzun videolar geçmişi şişirmesin diye "uzun" dalında durur; oradan indirilir."""
    adres = v.get(alan + "_adres")
    if not adres:
        return
    if not adres.startswith(HAM):
        raise RuntimeError("izin verilmeyen adres")
    os.makedirs("videos", exist_ok=True)
    urllib.request.urlretrieve(adres, v[alan])

def kapak_koy(anahtar, video_id, yol):
    try:
        istek = urllib.request.Request(
            "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId=" + video_id,
            open(yol, "rb").read(), {"Authorization": "Bearer " + anahtar, "Content-Type": "image/jpeg"})
        urllib.request.urlopen(istek, timeout=60).read()
        return "tamam"
    except urllib.error.HTTPError as e:
        return hata_metni(e)
    except Exception as e:
        return type(e).__name__

def durum_alani(v):
    """"yayin" (ISO, saat dilimiyle) gelecekteyse video o saatte herkese açılır, değilse hemen."""
    d = {"privacyStatus": "public", "selfDeclaredMadeForKids": False}
    if v.get("yayin"):
        an = datetime.datetime.fromisoformat(v["yayin"])
        if an > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5):
            d.update(privacyStatus="private", publishAt=an.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return d

def yukle(anahtar, v):
    dosya = v["dosya"]
    try:
        indir(v, "dosya")
    except Exception as e:
        return {"durum": "hata", "neden": "video indirilemedi: " + type(e).__name__}
    if not re.fullmatch(r"videos/[\w.-]+\.mp4", dosya) or not os.path.isfile(dosya):
        return {"durum": "hata", "neden": "dosya bulunamadı: " + dosya}
    icerik = open(dosya, "rb").read()
    govde = json.dumps({
        "snippet": {"title": v["baslik"], "description": v["aciklama"], "categoryId": v.get("kategori", "22"),
                    "tags": v.get("etiketler", []), "defaultLanguage": "tr", "defaultAudioLanguage": "tr"},
        "status": durum_alani(v)}).encode()
    istek = urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        govde, {"Authorization": "Bearer " + anahtar, "Content-Type": "application/json; charset=UTF-8",
                "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(icerik))})
    try:
        with urllib.request.urlopen(istek, timeout=60) as r:
            adres = r.headers["Location"]
    except urllib.error.HTTPError as e:
        return {"durum": "hata", "neden": hata_metni(e)}
    except Exception as e:
        return {"durum": "hata", "neden": type(e).__name__}
    try:
        istek = urllib.request.Request(adres, icerik, {"Content-Type": "video/mp4"}, method="PUT")
        with urllib.request.urlopen(istek, timeout=900) as r:
            d = json.load(r)
    except urllib.error.HTTPError as e:
        return {"durum": "hata" if e.code < 500 else "belirsiz", "neden": hata_metni(e)}
    except Exception as e:
        return {"durum": "belirsiz", "neden": type(e).__name__}
    ek = {}
    if d["status"].get("publishAt"):
        ek["yayin"] = d["status"]["publishAt"]
    if v.get("kapak"):
        try:
            indir(v, "kapak")
            ek["kapak"] = kapak_koy(anahtar, d["id"], v["kapak"])
        except Exception as e:
            ek["kapak"] = type(e).__name__
    return {**ek, "durum": "yuklendi", "link": "https://www.youtube.com/watch?v=" + d["id"],
            "gorunurluk": d["status"]["privacyStatus"], "kanal": d["snippet"].get("channelTitle"),
            "kanal_id": d["snippet"].get("channelId")}

def main():
    bugun = datetime.datetime.now(datetime.timezone.utc).date()
    anahtar, sorun = None, False
    for yol in sorted(glob.glob("kuyruk/*.json")):
        ad = os.path.basename(yol)
        try:
            gun = datetime.date.fromisoformat(ad[:-5])
        except ValueError:
            continue
        if abs((bugun - gun).days) > 1:
            continue
        cikti = "sonuc/" + ad
        sonuc = json.load(open(cikti)) if os.path.exists(cikti) else {}
        for v in json.load(open(yol)):
            if sonuc.get(v["dosya"], {}).get("durum") in ("yuklendi", "belirsiz"):
                continue
            try:
                anahtar = anahtar or erisim_anahtari()
                s = yukle(anahtar, v)
            except Exception as e:
                s = {"durum": "hata", "neden": str(e)[:300]}
            print(v["dosya"], s)
            sorun |= s["durum"] != "yuklendi"
            sonuc[v["dosya"]] = s
            os.makedirs("sonuc", exist_ok=True)
            with open(cikti, "w") as f:
                json.dump(sonuc, f, ensure_ascii=False, indent=1)
            if s["durum"] == "yuklendi" and s["kanal_id"] != KANAL:
                sys.exit("DUR: video yanlış kanala yüklendi: " + str(s["kanal"]))
    sys.exit(1 if sorun else 0)

if __name__ == "__main__":
    main()

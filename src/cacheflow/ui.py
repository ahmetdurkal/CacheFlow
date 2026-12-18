import json
from collections.abc import Callable

HELP = """PING                  Komut testi
SET anahtar değer     Kaydet veya güncelle
SET anahtar değer EX 30   30 saniyeliğine kaydet
TTL anahtar           Kalan saniye (-1 süresiz, -2 yok)
GET anahtar           Değeri oku
DEL anahtar           Kaydı sil
EXISTS anahtar        Varsa 1, yoksa 0
KEYS [desen]          En eski kullanımdan en yeniye listele
INCR anahtar          Bir artır
INCRBY anahtar miktar Belirtilen sayıyı ekle
DECRBY anahtar miktar Belirtilen sayıyı çıkar
DECR anahtar          Bir azalt
MEMORY                UTF-8 veri boyutu ve boş kapasite
AOFINFO               Günlük boyutu ve kayıt sayısı
REWRITE               AOF günlüğünü güncel değerlerle yenile
SAVE                  Kalıcı sunucuda diske kaydet
EXIT                  Bu oturumdan çık"""


def prompt(send: Callable[[str], object]) -> None:
    print("Başlangıç için SET A 123 yaz. Komut listesi için HELP.")
    while True:
        try:
            line = input("cacheflow> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line.upper() == "EXIT":
            break
        if line.upper() == "HELP":
            print(HELP)
            continue
        try:
            result = send(line)
        except ValueError as exc:
            print(f"Hata · {exc}")
            continue
        if result is None:
            print("(nil)")
        elif line.split()[0].upper() in {"PING", "SET"}:
            print(result)
        else:
            print(json.dumps(result, ensure_ascii=False))

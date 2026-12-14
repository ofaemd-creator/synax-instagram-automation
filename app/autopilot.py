"""SYNAX Social Studio — Auto-Pilot Content & 1080x1080 Branded Visual Generator.

Generates ready-to-publish Turkish Instagram posts + clean 1080x1080 JPEG cards
(zero third-party watermarks) tailored for @acilyandal, @acilsariseron, and custom brands.
"""

from __future__ import annotations

import io
import textwrap
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

IST_TZ = ZoneInfo("Europe/Istanbul")

BRAND_PRESETS: dict[str, dict[str, Any]] = {
    "acilyandal": {
        "brand_name": "AcilYanDal",
        "handle": "acilyandal",
        "tagline": "ACİL TIP · YDUS · BOARD · KLİNİK SPOT",
        "bg_top": (7, 18, 28),
        "bg_bottom": (10, 36, 48),
        "accent": (14, 165, 164),
        "accent_light": (142, 226, 219),
        "badge_text": "ACİLYANDAL · KLİNİK İNCİ",
        "footer": "acilyandal.com  •  @acilyandal",
        "default_slots": [(12, 30), (19, 30), (21, 0)],
        "series": [
            {
                "kicker": "EKG SPOT · 60 SANİYE",
                "headline": "Sgarbossa Kriterleri: Sol Dal Bloğunda STEMI Nasıl Yakalanır?",
                "bullets": [
                    "1. Konkordan ST elevasyonu ≥ 1 mm (5 puan)",
                    "2. V1–V3'te konkordan ST depresyonu ≥ 1 mm (3 puan)",
                    "3. Modifiye Smith: ST/S oranı ≤ -0.25 (yüksek duyarlılık)",
                ],
                "caption": (
                    "⚡ Sol dal bloğunda (LBBB) göğüs ağrısı geldiğinde tek bakışta neye bakıyoruz?\n\n"
                    "Modifiye Sgarbossa (Smith) kriteri, orantısız diskordan ST elevasyonunu (ST/S ≤ -0.25) yakalayarak "
                    "reperfüzyon gecikmesini önler.\n\n"
                    "📌 Yorumlara \"EKG\" yazın — Sgarbossa + de Winter + Wellens özet kartını DM'den hemen gönderelim!\n\n"
                    "Eğitim amaçlıdır; kişisel tanı/tedavi önerisi değildir.\n"
                    "#aciltip #ydus #ekg #acilyandal #kardiyoloji #nobetcihekim"
                ),
                "cta_keyword": "EKG",
            },
            {
                "kicker": "KAN GAZI · HIZLI ANALİZ",
                "headline": "Yüksek Anyon Açıklı Metabolik Asidozda 3 Adımlı Yaklaşım",
                "bullets": [
                    "1. Albümin düzeltmesi: Her 1 g/dL düşüşte AG +2.5 ekle",
                    "2. Winter formülü ile solunumsal kompanzasyonu kontrol et",
                    "3. Delta-Delta oranı ile gizli eşlik eden bozukluğu yakala",
                ],
                "caption": (
                    "🧪 Kan gazı kağıdına bakıp 30 saniyede gizli metabolik alkalozu yakalamak mümkün.\n\n"
                    "GOLDMARK ayırıcı tanısını yapmadan önce mutlaka albümin düzeltilmiş anyon açığını ve Delta-Delta oranını kontrol edin.\n\n"
                    "📌 Yorumlara \"YDUS\" yazın — Kan Gazı 5 Dakika Tekrar PDF linkini DM'den iletelim!\n\n"
                    "Eğitim amaçlıdır; güncel kılavuzlar ve hasta bazlı değerlendirme esastır.\n"
                    "#kangazi #aciltip #ydus #acilyandal #tipfakultesi"
                ),
                "cta_keyword": "YDUS",
            },
            {
                "kicker": "TOKSİKOLOJİ · NÖBET SPOTU",
                "headline": "Parasetamol Zehirlenmesinde Rumack-Matthew Nomogramı Ne Zaman Geçerlidir?",
                "bullets": [
                    "• Tek seferlik akut alım ve bilinen saat (≥ 4. saat düzeyi)",
                    "• Tekrarlayan supraterapötik alımda nomogram KULLANILMAZ",
                    "• Gecikmiş başvuruda NAC tedavisini beklemeden değerlendir",
                ],
                "caption": (
                    "💊 Acilde en sık yapılan nomogram hatası: Çoklu/zamanı belirsiz alımda Rumack-Matthew çizgisine güvenmek!\n\n"
                    "4. saat öncesi alınan düzey tedavi kararını tek başına dışlamaz; klinik ve zaman çizelgesi birlikte okunmalıdır.\n\n"
                    "📌 Yorumlara \"KILAVUZ\" yazın — Toksikoloji 10 Altın Antidot özetini DM kutunuza gönderelim!\n\n"
                    "Sağlık profesyonelleri için eğitim içeriğidir.\n"
                    "#toksikoloji #aciltip #acilyandal #ydus #antidot"
                ),
                "cta_keyword": "KILAVUZ",
            },
            {
                "kicker": "RESÜSİTASYON · SEPTİK ŞOK",
                "headline": "Septik Şokta İlk 1 Saat Paketi: MAP ≥ 65 mmHg Hedefi",
                "bullets": [
                    "• Kan kültürleri + geniş spektrumlu antibiyotik gecikmeden",
                    "• Dinamik sıvı yanıtlılığı (PLR / VTI) ile kontrollü sıvı",
                    "• İlk seçenek vazopresör: Noradrenalin (erken başla)",
                ],
                "caption": (
                    "🚨 Septik şokta her 1 saatlik antibiyotik gecikmesi mortaliteyi anlamlı artırır.\n\n"
                    "Körlemesine aşırı sıvı yüklemek yerine dinamik yanıtlılık ölçümü ve erken noradrenalin modern yaklaşımın merkezindedir.\n\n"
                    "📌 Yorumlara \"KILAVUZ\" yazın — Septik Şok hızlı cep algoritmasını DM'den paylaşalım!\n\n"
                    "Eğitim amaçlıdır.\n"
                    "#septiksok #resusitasyon #aciltip #acilyandal #yogunbakim"
                ),
                "cta_keyword": "KILAVUZ",
            },
            {
                "kicker": "USG · POCUS İPUCU",
                "headline": "RUSH Protokolü: Şoktaki Hastada 3 Dakikada Yatak Başı Ayırıcı Tanı",
                "bullets": [
                    "1. Pump (Kalp): EF, tamponad, sağ ventrikül yüklenmesi",
                    "2. Tank (VCI / Akciğer / FAST): Volüm, pnömotoraks, serbest sıvı",
                    "3. Pipes (Aort / DVT): AAA rüptürü ve proksimal venöz tromboz",
                ],
                "caption": (
                    "🩻 Stetoskop yetmediğinde yatak başı USG (RUSH) hipovolemik, kardiyojenik, obstrüktif ve distribütif şoku dakikalar içinde ayırır.\n\n"
                    "📌 Yorumlara \"YDUS\" yazın — POCUS kontrol listesini DM'den gönderelim!\n\n"
                    "#pocus #usg #aciltip #acilyandal #ydus"
                ),
                "cta_keyword": "YDUS",
            },
            {
                "kicker": "HAVA YOLU · RSI",
                "headline": "Hızlı Ardışık Entübasyonda (RSI) 'Önce Resüsite Et, Sonra Entübe Et'",
                "bullets": [
                    "• Hipotansif hastada indüksiyon öncesi vazopresör hazırla",
                    "• Preoksijenasyon + apneik oksijenasyon ile desatürasyonu önle",
                    "• Şok indeksi > 0.9 ise hemodinamik olarak stabil ajan seç",
                ],
                "caption": (
                    "🫁 Fizyolojik olarak zor hava yolunda en büyük tehlike tüpü geçirememek değil, indüksiyon sonrası peri-entübasyon arrestidir.\n\n"
                    "📌 Yorumlara \"EKG\" veya \"KILAVUZ\" yazın — RSI Cep Kartı DM kutunuza gelsin!\n\n"
                    "#entubasyon #rsi #aciltip #acilyandal #nobet"
                ),
                "cta_keyword": "KILAVUZ",
            },
            {
                "kicker": "YDUS · HAFTALIK TEKRAR",
                "headline": "Bu Haftanın 5 Kritik Acil Tıp Sorusu — Kendini Test Et!",
                "bullets": [
                    "• Hiperkalemide ilk adım: Kalsiyum glukonat (membran stabilizasyonu)",
                    "• Akut aort diseksiyonunda ilk hedef: Nabız < 60, SKB 100–120",
                    "• Anafilakside tek ilk basamak ilaç: IM Adrenalin (uyluk dış yan)",
                ],
                "caption": (
                    "🎯 Pazar akşamı 2 dakikalık YDUS & Board hızlı tekrarı!\n\n"
                    "Kaydedin, nöbet öncesi göz gezdirin ve eksik bulduğunuz konuyu yoruma bırakın.\n\n"
                    "📌 Yorumlara \"YDUS\" yazın — ücretsiz haftalık soru seti linkini DM'den gönderelim!\n\n"
                    "#ydus #aciltip #acilyandal #tipogrencisi #asistan"
                ),
                "cta_keyword": "YDUS",
            },
        ],
    },
    "acilsariseron": {
        "brand_name": "Acil Sarı Seron",
        "handle": "acilsariseron",
        "tagline": "ACİL SERVİS KÜLTÜRÜ · BİLİMSEL GERÇEKLER · NÖBET MİZAHI",
        "bg_top": (24, 18, 8),
        "bg_bottom": (48, 34, 8),
        "accent": (245, 158, 11),
        "accent_light": (253, 224, 71),
        "badge_text": "ACİL SARI SERON · GERÇEKLER",
        "footer": "@acilsariseron  •  Acil Servis Kültürü",
        "default_slots": [(13, 0), (20, 0), (21, 30)],
        "series": [
            {
                "kicker": "MİT VS GERÇEK · #01",
                "headline": "Sarı Serum Gerçekten 'Mucize' mi, Yoksa Riskli Bir Alışkanlık mı?",
                "bullets": [
                    "• İçindeki sarı renk genellikle B vitamini kompleksinden gelir",
                    "• Damar yoluyla kontrolsüz kokteyl ciddi alerji/anafilaksi riski taşır",
                    "• Basit viral enfeksiyonda dinlenme + ağızdan sıvı çok daha güvenlidir",
                ],
                "caption": (
                    "🟡 \"Hocam bir sarı serum taksanız hemen toparlarım\" cümlesini acilde günde kaç kez duyuyoruz? 😅\n\n"
                    "Peki o meşhur sarı rengin sırrı ne ve neden hekimler her hastaya önermiyor? "
                    "Bilimsel gerçeği 3 maddede özetledik.\n\n"
                    "👇 Yorumlara \"SERUM\" yazın — sarı serum gerçekleri kısa rehberini DM'den gönderelim!\n\n"
                    "Bilgilendirme amaçlıdır; tanı ve tedavi için hekiminize başvurun.\n"
                    "#acilsariseron #sariserum #acilservis #saglikokuryazarligi #nobet"
                ),
                "cta_keyword": "SERUM",
            },
            {
                "kicker": "NÖBET GÜNLÜĞÜ · 03:40",
                "headline": "Gece 03:40'ta Acil Servise '3 Haftadır Var' Diye Gelmek",
                "bullets": [
                    "• Kırmızı alan: Hayat kurtaran saniyeler yarışır",
                    "• Sarı alan: Akut değerlendirme ve takip gerekir",
                    "• Yeşil alan: Acil olmayan başvurular gerçek acilleri yavaşlatır",
                ],
                "caption": (
                    "🌙 Saat 03:40… Acil servisin en gerçek sorusu: \"Şikayetiniz ne zaman başladı?\" — \"Geçen ay hocam.\" 😂\n\n"
                    "Triyaj renkleri neden var? Doğru zamanda doğru polikliniğe başvurmak, bir başka hastanın hayatını kurtarabilir.\n\n"
                    "👇 Nöbette duyduğunuz en unutulmaz cümleyi yoruma yazın! \"NOBET\" yazanlara mini acil rehberini DM'den atıyoruz.\n\n"
                    "#acilsariseron #nobet #acilservis #saglikcalisanlari #triyaj"
                ),
                "cta_keyword": "NOBET",
            },
            {
                "kicker": "ACİLDE İLK 5 DAKİKA",
                "headline": "Evde Ateş Yükselince Yapılan 3 Klasik Hata",
                "bullets": [
                    "1. Buz gibi su veya alkol/sirke ile vücut silmek (titreme ateşi artırır)",
                    "2. Üst üste farklı ateş düşürücüleri doz hesabı olmadan vermek",
                    "3. Sıvı alımını ihmal edip kalın battaniye altına sokmak",
                ],
                "caption": (
                    "🌡️ Ateş bir hastalık değil, vücudun savunma sinyalidir — ama yanlış müdahale panik yaratır!\n\n"
                    "Ilık duş, bol sıvı ve hekim önerisine uygun doz takibi en güvenli yaklaşımdır. Kırmızı bayrak belirtilerinde vakit kaybetmeden acile başvurun.\n\n"
                    "📌 Yorumlara \"LINK\" yazın — Evde İlk Yardım kontrol listesini DM kutunuza gönderelim!\n\n"
                    "#acilsariseron #ilkyardim #ates #saglik #acilservis"
                ),
                "cta_keyword": "LINK",
            },
            {
                "kicker": "SAĞLIK OKURYAZARLIĞI",
                "headline": "Hangi Göğüs Ağrısı Beklemez? 4 Kırmızı Bayrak",
                "bullets": [
                    "• Baskı, sıkışma tarzında ve sol kola/çeneye/sırta yayılan ağrı",
                    "• Soğuk terleme, bulantı veya ani nefes darlığı eşlik ediyorsa",
                    "• Eforla artıyor ve dinlenmekle geçmiyorsa — 112'yi arayın!",
                ],
                "caption": (
                    "❤️ \"Üşüttüm herhalde, geçer\" deyip saatlerce beklenen göğüs ağrıları acilde en çok üzüldüğümüz tablo.\n\n"
                    "Bu 4 uyarı işaretini bilmek sevdiklerinizin hayatını kurtarabilir. Kaydedin ve paylaşın!\n\n"
                    "📌 Yorumlara \"LINK\" yazın — Acil Kırmızı Bayraklar özet kartı DM'nize gelsin.\n\n"
                    "#acilsariseron #gogusagrisi #kalpkrizi #112 #acilservis"
                ),
                "cta_keyword": "LINK",
            },
            {
                "kicker": "NÖBET KÜLTÜRÜ · EKİP",
                "headline": "24 Saatlik Nöbetten Çıkan Sağlık Çalışanının 3 Süper Gücü",
                "bullets": [
                    "1. Soğuk çayı 12 saniyede bitirebilme yeteneği",
                    "2. Monitör sesinden kalp ritmini uyurken bile ayırt etme",
                    "3. Kaosun ortasında sakin kalıp ekipçe hayat kurtarma",
                ],
                "caption": (
                    "☕ Tüm doktor, hemşire, paramedik ve sağlık ekibine nöbet çıkışı selam olsun! 💛\n\n"
                    "Bu gönderiyi nöbet arkadaşına gönder — o kendini biliyor 😄\n\n"
                    "📌 Yorumlara \"NOBET\" yazın — acil servis duvar kağıdı & sürpriz link DM'den gelsin!\n\n"
                    "#acilsariseron #nobet #hemsire #doktor #paramedik #acilservis"
                ),
                "cta_keyword": "NOBET",
            },
            {
                "kicker": "MİT VS GERÇEK · #02",
                "headline": "Burun Kanamasında Başını Geriye Atmak Neden Yanlış?",
                "bullets": [
                    "• Baş geriye atılınca kan boğaza akar, bulantı/kusma yapar",
                    "• Doğrusu: Baş hafif ÖNE eğilir, burun kanatlarına 10 dk baskı",
                    "• 20 dakikada durmuyorsa veya tansiyon çok yüksekse acile gelin",
                ],
                "caption": (
                    "🩸 Küçüklükten beri yanlış bildiğimiz en yaygın ilk yardım refleksi: Başı geriye atmak!\n\n"
                    "Doğru tekniği 15 saniyede öğrenin, sevdiklerinize de gönderin.\n\n"
                    "📌 Yorumlara \"LINK\" yazın — Doğru İlk Yardım Kartları DM kutunuza düşsün!\n\n"
                    "#acilsariseron #ilkyardim #burunkanamasi #saglikbilgisi"
                ),
                "cta_keyword": "LINK",
            },
            {
                "kicker": "HAFTA SONU ÖZETİ",
                "headline": "Acil Serviste En Çok Sorulan 3 Soruyu Tek Postta Cevapladık",
                "bullets": [
                    "1. Her grip için antibiyotik gerekir mi? → Hayır, virüslere etki etmez",
                    "2. Sarı serum bağışıklığı uçurur mu? → Hayır, bilimsel kanıt yok",
                    "3. 112 ne zaman aranmalı? → Bilinç kaybı, nefes darlığı, göğüs ağrısı",
                ],
                "caption": (
                    "💛 Haftanın en çok merak edilen 3 sorusunu net, bilimsel ve anlaşılır şekilde özetledik.\n\n"
                    "Bir sonraki videoda hangi acil servis mitini konuşalım? Yorumlara yazın!\n\n"
                    "👇 \"SERUM\" yazan herkese mini bilgi kartımız otomatik DM ile geliyor!\n\n"
                    "#acilsariseron #saglik #acilservis #bilimselsaglik #sariserum"
                ),
                "cta_keyword": "SERUM",
            },
        ],
    },
}


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_instagram_card_jpeg(
    *,
    brand_preset: dict[str, Any],
    kicker: str,
    headline: str,
    bullets: list[str],
    cta_keyword: str = "",
) -> bytes:
    """Render a clean 1080x1080 branded Instagram JPEG card (zero third-party watermarks)."""
    w, h = 1080, 1080
    img = Image.new("RGB", (w, h), brand_preset["bg_top"])
    draw = ImageDraw.Draw(img)

    # Vertical gradient background
    r1, g1, b1 = brand_preset["bg_top"]
    r2, g2, b2 = brand_preset["bg_bottom"]
    for y in range(h):
        t = y / (h - 1)
        color = (int(r1 + (r2 - r1) * t), int(g1 + (g2 - g1) * t), int(b1 + (b2 - b1) * t))
        draw.line([(0, y), (w, y)], fill=color)

    accent = brand_preset["accent"]
    accent_light = brand_preset["accent_light"]

    # Subtle framing card
    draw.rounded_rectangle([54, 54, w - 54, h - 54], radius=36, outline=accent, width=3)

    # Top brand badge
    f_badge = _load_font(26, bold=True)
    f_kicker = _load_font(28, bold=True)
    f_head = _load_font(54, bold=True)
    f_body = _load_font(33, bold=False)
    f_cta = _load_font(28, bold=True)
    f_foot = _load_font(24, bold=False)

    draw.rounded_rectangle([96, 98, 590, 152], radius=24, fill=accent)
    draw.text((124, 111), brand_preset["badge_text"], fill=(8, 14, 20), font=f_badge)

    draw.text((98, 194), kicker.upper(), fill=accent_light, font=f_kicker)

    # Wrapped headline
    y_cur = 250
    for line in textwrap.wrap(headline, width=26)[:4]:
        draw.text((98, y_cur), line, fill=(242, 248, 250), font=f_head)
        y_cur += 68

    # Divider
    y_cur += 18
    draw.rectangle([98, y_cur, 280, y_cur + 5], fill=accent)
    y_cur += 36

    # Bullets
    for b in bullets[:4]:
        for bl in textwrap.wrap(b, width=42)[:2]:
            draw.text((98, y_cur), bl, fill=(212, 229, 236), font=f_body)
            y_cur += 46
        y_cur += 14

    # ManyChat CTA pill at bottom
    if cta_keyword:
        cta_text = f'Yoruma "{cta_keyword}" yaz → Rehber DM kutuna gelsin'
        draw.rounded_rectangle([96, h - 220, w - 96, h - 150], radius=20, fill=(14, 28, 38), outline=accent_light, width=2)
        draw.text((126, h - 201), cta_text, fill=accent_light, font=f_cta)

    # Footer
    draw.text((98, h - 112), brand_preset["footer"], fill=(154, 178, 190), font=f_foot)
    draw.text((w - 310, h - 112), "SYNAX Social Studio", fill=(116, 142, 156), font=f_foot)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, optimize=True)
    return buf.getvalue()


def get_brand_preset(handle: str) -> dict[str, Any]:
    key = handle.strip().lstrip("@").lower()
    if key in BRAND_PRESETS:
        return BRAND_PRESETS[key]
    if "sari" in key or "seron" in key or "serum" in key:
        return BRAND_PRESETS["acilsariseron"]
    if "acil" in key or "yandal" in key:
        return BRAND_PRESETS["acilyandal"]
    # Generic SYNAX brand preset for any custom client account
    clean = handle.strip().lstrip("@") or "marka"
    return {
        **BRAND_PRESETS["acilyandal"],
        "brand_name": clean,
        "handle": clean,
        "badge_text": f"@{clean.upper()} · SYNAX",
        "footer": f"@{clean}  •  SYNAX Social Studio",
    }


def build_weekly_schedule_slots(days: int = 7, slots: list[tuple[int, int]] | None = None) -> list[str]:
    """Generate optimal Europe/Istanbul ISO-8601 timestamps starting tomorrow."""
    use_slots = slots or [(12, 30), (19, 30), (21, 0)]
    now = datetime.now(IST_TZ)
    base = (now + timedelta(days=1)).replace(second=0, microsecond=0)
    out = []
    for i in range(days):
        hh, mm = use_slots[i % len(use_slots)]
        dt = (base + timedelta(days=i)).replace(hour=hh, minute=mm)
        out.append(dt.isoformat())
    return out

#!/usr/bin/env python3
"""Telefon numarası bilgisi — çevrimdışı, Google'ın libphonenumber verisiyle.

Numaranın geçerli olup olmadığını, ülkesini, hat türünü, ilk tahsis edildiği
operatörü ve saat dilimini gösterir. Hiçbir siteye istek göndermez.
(Numara taşındıysa operatör bilgisi güncel olmayabilir.)
"""
import argparse
import sys

try:
    import phonenumbers
    from phonenumbers import carrier, geocoder, timezone
    from phonenumbers.phonenumberutil import NumberParseException, PhoneNumberType
except ImportError:
    sys.exit("phonenumbers kurulu değil. Termux'ta: pip install phonenumbers")

TURLER = {
    PhoneNumberType.MOBILE: "Mobil",
    PhoneNumberType.FIXED_LINE: "Sabit hat",
    PhoneNumberType.FIXED_LINE_OR_MOBILE: "Sabit hat veya mobil",
    PhoneNumberType.TOLL_FREE: "Ücretsiz hat (0800)",
    PhoneNumberType.PREMIUM_RATE: "Özel ücretli hat (0900)",
    PhoneNumberType.SHARED_COST: "Paylaşımlı ücret",
    PhoneNumberType.VOIP: "VoIP",
    PhoneNumberType.PERSONAL_NUMBER: "Kişisel numara",
    PhoneNumberType.PAGER: "Çağrı cihazı",
    PhoneNumberType.UAN: "Kurumsal tek numara (444)",
    PhoneNumberType.VOICEMAIL: "Sesli mesaj",
    PhoneNumberType.UNKNOWN: "Bilinmiyor",
}


def main():
    p = argparse.ArgumentParser(description="Telefon numarası bilgisi (çevrimdışı)")
    p.add_argument("numara", help="Numara, tercihen +90 ile başlayan uluslararası biçimde")
    p.add_argument("-b", "--bolge", default="TR", help="Numara + ile başlamıyorsa varsayılan ülke kodu (ör. TR, DE)")
    p.add_argument("-d", "--dil", default="tr", help="Ülke/operatör adlarının dili (tr, en)")
    a = p.parse_args()

    try:
        n = phonenumbers.parse(a.numara, a.bolge.upper())
    except NumberParseException as e:
        sys.exit("Numara çözümlenemedi: %s" % e)

    gecerli = phonenumbers.is_valid_number(n)
    satirlar = [
        ("Girilen", a.numara),
        ("Uluslararası", phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.INTERNATIONAL)),
        ("E.164", phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)),
        ("Ulusal", phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.NATIONAL)),
        ("Geçerli mi", "Evet" if gecerli else "Hayır"),
        ("Olası mı", "Evet" if phonenumbers.is_possible_number(n) else "Hayır"),
        ("Ülke kodu", "+%d (%s)" % (n.country_code, phonenumbers.region_code_for_number(n) or "?")),
        ("Konum", geocoder.description_for_number(n, a.dil) or "-"),
        ("Hat türü", TURLER.get(phonenumbers.number_type(n), "Bilinmiyor")),
        ("Operatör (ilk tahsis)", carrier.name_for_number(n, a.dil) or "-"),
        ("Saat dilimi", ", ".join(timezone.time_zones_for_number(n)) or "-"),
    ]
    genislik = max(len(k) for k, _ in satirlar)
    renk = "\x1b[32m" if gecerli else "\x1b[33m"
    print("\x1b[1mTelefon numarası bilgisi\x1b[0m")
    for k, v in satirlar:
        print("  %s%s\x1b[0m : %s" % (renk, k.ljust(genislik), v))
    if not gecerli:
        print("\n\x1b[33mNot: Numara bu ülke için geçerli görünmüyor; ülke kodunu kontrol et.\x1b[0m")
    print("\n\x1b[90mOperatör bilgisi numaranın ilk tahsis edildiği şirkettir; numara taşındıysa farklı olabilir.\x1b[0m")


if __name__ == "__main__":
    main()

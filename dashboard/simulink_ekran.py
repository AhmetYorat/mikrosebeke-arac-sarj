"""Dinamik sekmesi: EM ekibinin Simulink modeli ve Scope kayıtları (ekran görüntüleri).

CSV çıktıları (simulink/outputs/) gelene kadar sekmede EM ekibinin gerçek Simulink
görüntüleri gösterilir. Görseller: simulink/ekran/.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

import notlar

KLASOR = Path(__file__).resolve().parents[1] / "simulink" / "ekran"

MODEL = [
    ("1_guc_devresi.jpg", "Güç devresi",
     "Üstte PV dizisi, ortada iki batarya, altta şebeke bağlantısı. MPPT, panelin en yüksek güç noktasını izler."),
    ("2_kontrol_bloklari.jpg", "Kontrol blokları",
     "PI, DC bara gerilimini 400 V'a yaklaştırır. PLL şebekenin fazını izler, PWM anahtarların iletim süresini ayarlar."),
    ("3_guc_hesabi.jpg", "Güç hesabı",
     "Panel, yük ve iki bataryanın anlık güçleri gerilim ve akım çarpımından bulunur."),
    ("4_izleme.jpg", "İzleme",
     "Bataryaların doluluğu ve güç akışları Scope ekranlarında karşılaştırılır."),
]

NOTLAR = [
    ("bilgi", "Simulink katmanı saniyeler mertebesindeki olayları inceler; Python simülasyonu ise günü 15 dakikalık adımlarla "
    "planlar. İkisi aynı sistemin farklı zaman ölçekleri."),
    ("bilgi", "Scope7'de 0,50 saniyedeki basamaktan sonra mavi iz yaklaşık 440'tan 305'e, kırmızı iz 160'tan 110'a iner. "
    "Mavideki göreli azalma yaklaşık (440 − 305) / 440, yani %31. Sayılar grafikten yaklaşık okunuyor."),
    ("dikkat", "Scope9 ve Scope11'de başlangıçta hızlı bir değişim, ardından yavaş bir yaklaşma var; en büyük sapma 0,2–0,3 s "
    "civarında. Ölçüm noktasını bilmeden işaretlerden enerji akış yönü çıkarmıyoruz."),
]


def var_mi() -> bool:
    return KLASOR.is_dir() and any(KLASOR.iterdir())


def render(show_notes: bool) -> None:
    if not var_mi():
        return
    st.subheader("Simulink modeli (EM-1, EM-2)")
    st.caption("Dönüştürücüler 400 V DC barayı paylaşır; trafonun 400 V çıkışı alternatif akımdır (AC). "
               "Görseller EM ekibinin Simulink modelinden alınmıştır (4 Aralık 2026 kayıtları).")
    cols = st.columns([3.2, 2.9, 1, 1], gap="medium")
    for col, (dosya, baslik, aciklama) in zip(cols, MODEL):
        with col:
            st.markdown(f"**{baslik}**")
            st.image(str(KLASOR / dosya), width="stretch")
            st.caption(aciklama)

    st.subheader("Dinamik kayıtlar (Scope)")
    st.caption("Yatay eksen saniye (0–1 s); düşey eksenler her kaydın kendi ölçeğidir.")
    sol, sag = st.columns([1.6, 1], gap="large")
    with sol:
        st.markdown("**Scope7 · yarım saniyede iki sinyal de değişiyor**")
        st.image(str(KLASOR / "scope7.png"), width="stretch")
    with sag:
        st.markdown("&nbsp;")
        st.metric("Mavi iz (yaklaşık)", "440 → 305", help="Yaklaşık %31 azalma")
        st.metric("Kırmızı iz (yaklaşık)", "160 → 110", help="Yaklaşık %31 azalma")
        st.caption("0,50 s'deki basamak değişiminden sonra kısa bir geçiş ve yeni bir denge seviyesi; iki izde de yaklaşık %31 azalma. "
                   "Değerler grafikten yaklaşık okunmuştur.")
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("**Scope9 · sarı iz**")
        st.image(str(KLASOR / "scope9.png"), width="stretch")
        st.caption("Yaklaşık −340'a iner, ilk saniyenin sonunda −320'ye yaklaşır.")
    with b:
        st.markdown("**Scope11 · mavi iz**")
        st.image(str(KLASOR / "scope11.png"), width="stretch")
        st.caption("Yaklaşık 340'a çıkar, ilk saniyenin sonunda 320'ye yaklaşır.")
    if show_notes:
        st.html(notlar.box(NOTLAR, "Sunum notu · Simulink"))

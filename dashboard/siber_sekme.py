"""Dashboard 'Siber güvenlik' sekmesi (YM-4): akıllı şarja yapılan bir saldırının şebekeye etkisi ve savunma.

Aynı gün üç kez çalıştırılır: normal, saldırı altında, saldırı + savunma. Model: microgrid/siber.py.
"""
from __future__ import annotations

import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import notlar
from microgrid.grid import PandapowerGrid
from microgrid.sim.loop import time_index
from microgrid.sim.scenarios import SCENARIOS, simulate
from microgrid.sim.setup import load_inputs
from microgrid.siber import TURLER, Saldiri, saldiri_penceresi, simulate_attack
from sema import BAD, CYAN, GOOD, SUN, tr

# Her saldırının etkisini en iyi gösteren varsayılan ayar (gerçek veriyle denendi)
VARSAYILAN = {
    "yuk": dict(senaryo="S3 Akıllı şarj", saat="19:00", sure=60),
    "veri": dict(senaryo="S5 Optimizasyon (MILP)", saat="04:00", sure=120),
    "tarife": dict(senaryo="S3 Akıllı şarj", saat="17:00", sure=300),
}
AKILLI = ["S3 Akıllı şarj", "S4 Akıllı şarj + batarya", "S5 Optimizasyon (MILP)"]


@st.cache_data(show_spinner="Saldırı simülasyonu çalışıyor…")
def calistir(cfg_json: str, senaryo: str, tur: str, saat: str, sure: int, with_grid: bool):
    cfg = json.loads(cfg_json)
    inputs, _ = load_inputs(cfg, time_index(cfg))
    grid = (lambda: PandapowerGrid(cfg)) if with_grid else (lambda: None)
    normal = simulate(cfg, SCENARIOS[senaryo], inputs, grid())
    bas, bit = saldiri_penceresi(cfg, saat, sure)
    sa = Saldiri(tur, bas, bit, veri_carpani=0.0)
    saldirili, _ = simulate_attack(cfg, SCENARIOS[senaryo], inputs, sa, False, grid())
    savunmali, olaylar = simulate_attack(cfg, SCENARIOS[senaryo], inputs, sa, True, grid())
    return normal, saldirili, savunmali, [(o.zaman, o.tur, o.metin) for o in olaylar], (bas, bit)


def _ozet(r, cfg) -> dict:
    s, ss = r.steps, r.sessions
    lim = cfg["grid"]["site_import_limit_kw"]
    dk = cfg["simulation"]["step_minutes"]
    return {
        "Şebeke tepe alımı": f"{tr(s.grid_kw.max())} kW ({s.grid_kw.idxmax():%H:%M})",
        "Site sınırı aşımı": f"{int((s.grid_kw > lim + 1e-3).sum()) * dk} dakika",
        "İstasyon en yüksek gücü": f"{tr(s.ev_kw.max())} kW",
        "En yüklü kablo": "—" if s.max_line_loading_pct.isna().all() else f"%{s.max_line_loading_pct.max():.0f}",
        "En düşük gerilim": "—" if s.min_vm_pu.isna().all() else f"{tr(s.min_vm_pu.min(), 3)} p.u.",
        "Günlük maliyet": f"{tr(s.cost_tl.sum())} TL",
        "Hedefe ulaşan araç": f"{int(ss.reached_target.sum())}/{len(ss)}" if len(ss) else "—",
    }


def _grafik(normal, saldirili, savunmali, pencere, cfg) -> go.Figure:
    fig = go.Figure()
    bas, bit = pencere
    fig.add_vrect(x0=bas, x1=bit, fillcolor=BAD, opacity=0.12, line_width=0,
                  annotation_text="saldırı", annotation_position="top left")
    for r, ad, renk, kalin, kesik in [(normal, "Normal gün", "#7D8FB3", 2, None),
                                      (saldirili, "Saldırı altında", BAD, 3, None),
                                      (savunmali, "Saldırı + savunma", GOOD, 2.5, "dot")]:
        fig.add_trace(go.Scatter(x=r.steps.index, y=r.steps.grid_kw, name=ad, mode="lines",
                                 line=dict(color=renk, width=kalin, dash=kesik),
                                 hovertemplate=ad + " %{x|%H:%M}: %{y:.0f} kW<extra></extra>"))
    lim = cfg["grid"]["site_import_limit_kw"]
    fig.add_hline(y=lim, line_dash="dash", line_color=SUN, line_width=1.4,
                  annotation_text=f"site sınırı {lim:.0f} kW", annotation_position="top right")
    fig.update_layout(height=420, margin=dict(t=30, b=10, l=10, r=10), yaxis_title="Şebekeden alım (kW)",
                      legend=dict(orientation="h", y=-0.15), xaxis=dict(tickformat="%H:%M"))
    return fig


def _notlar(tur, ozetler, senaryo) -> list[tuple[str, str]]:
    n, s, d = ozetler
    out = []
    if tur == "yuk":
        out.append(("dikkat", f"Saldırgan istasyonun yönetimini ele geçirip bütün ünitelere tam güç verdi: şebeke alımı "
                              f"<b>{s['Şebeke tepe alımı']}</b>, site sınırı <b>{s['Site sınırı aşımı']}</b> aşıldı, "
                              f"kablo <b>{s['En yüklü kablo']}</b>."))
        out.append(("iyi", f"Yerel güç sınırlayıcı EMS'e güvenmeden sahadaki ölçüme bakıyor: sınır aşımı "
                           f"<b>{d['Site sınırı aşımı']}</b>, kablo <b>{d['En yüklü kablo']}</b>."))
        out.append(("bilgi", f"Savunma sınırı koruyor ama faturayı tamamen kurtarmıyor ({n['Günlük maliyet']} → "
                             f"{d['Günlük maliyet']}): saldırı şarjı yine pahalı saate çekti. Asıl çözüm iletişimi "
                             "korumak (TLS ve sertifikalı kimlik doğrulama)."))
    elif tur == "veri":
        out.append(("dikkat", f"EMS'e bina yükü sıfır bildirildi; EMS kalan gücü fazla sanıp dağıttı: tepe "
                              f"<b>{s['Şebeke tepe alımı']}</b>, sınır aşımı <b>{s['Site sınırı aşımı']}</b>."))
        out.append(("iyi", "Anomali dedektörü bildirilen değeri sahadaki sayaçla karşılaştırdı, tutmayınca sahte "
                           f"ölçümü kullanmadı: sınır aşımı <b>{d['Site sınırı aşımı']}</b>."))
        out.append(("bilgi", "Bu saldırı en çok optimizasyonlu EMS'i (S5) etkiliyor, çünkü sınıra kadar planlıyor ve "
                             "ölçüme güveniyor. Kural tabanlı EMS'te (S3, S4) istasyon sınırı önce devreye girdiği için "
                             "etkisi görülmedi."))
    else:
        out.append(("dikkat", f"Puant saatleri EMS'e en ucuz tarife gibi gösterildi; şarj en pahalı saatlere yığıldı: "
                              f"günlük maliyet <b>{n['Günlük maliyet']} → {s['Günlük maliyet']}</b>."))
        out.append(("iyi", "Savunma gelen fiyat tablosunu resmî tarifeyle karşılaştırdı ve sahte sinyali reddetti: "
                           f"maliyet <b>{d['Günlük maliyet']}</b>."))
        out.append(("bilgi", "Bu saldırı sınırları aşmıyor, sessizce para kaybettiriyor; fark edilmesi en zor türü."))
    return out


def render(cfg_json: str, with_grid: bool, show_notes: bool) -> None:
    cfg = json.loads(cfg_json)
    st.markdown("##### Akıllı şarja siber saldırı: ne olur, nasıl korunur?")
    st.caption("Akıllı şarj iletişime ve veriye dayanıyor; bu da yeni bir saldırı yüzeyi demek. Aynı gün üç kez "
               "çalıştırılıyor: normal, saldırı altında ve saldırı + savunma.")
    c1, c2 = st.columns([1.4, 1])
    with c1:
        tur = st.radio("Saldırı türü", list(TURLER), format_func=TURLER.get, key="siber_tur")
    v = VARSAYILAN[tur]
    labels = [t.strftime("%H:%M") for t in time_index(cfg)]
    with c2:
        senaryo = st.selectbox("Saldırılan senaryo", AKILLI, index=AKILLI.index(v["senaryo"]), key=f"siber_s_{tur}")
        a, b = st.columns(2)
        saat = a.selectbox("Başlangıç", labels, index=labels.index(v["saat"]), key=f"siber_saat_{tur}")
        sure = b.selectbox("Süre (dk)", [15, 30, 60, 120, 180, 300], index=[15, 30, 60, 120, 180, 300].index(v["sure"]),
                           key=f"siber_sure_{tur}")
    if not st.button("Saldırıyı çalıştır", type="primary", key="siber_calistir") and \
            st.session_state.get("siber_son") != (tur, senaryo, saat, sure, cfg_json, with_grid):
        st.info("Ayarları seçip **Saldırıyı çalıştır**'a basın. Her saldırı türü için etkisini en iyi gösteren saat "
                "ve senaryo önceden seçili.")
        return
    st.session_state["siber_son"] = (tur, senaryo, saat, sure, cfg_json, with_grid)
    normal, saldirili, savunmali, olaylar, pencere = calistir(cfg_json, senaryo, tur, saat, sure, with_grid)
    st.plotly_chart(_grafik(normal, saldirili, savunmali, pencere, cfg), width="stretch")
    ozetler = [_ozet(r, cfg) for r in (normal, saldirili, savunmali)]
    tablo = pd.DataFrame(ozetler, index=["Normal gün", "Saldırı altında", "Saldırı + savunma"]).T
    st.dataframe(tablo, width="stretch")
    if show_notes:
        st.html(notlar.box(_notlar(tur, ozetler, senaryo), "Sunum notu · siber güvenlik"))
    with st.expander(f"Savunma kayıtları ({len(olaylar)})"):
        if olaylar:
            st.dataframe(pd.DataFrame([(z.strftime("%H:%M"), {"saldiri": "Saldırı", "tespit": "Tespit",
                                                              "kirpma": "Sınırlama"}[t], m) for z, t, m in olaylar],
                                      columns=["Saat", "Olay", "Açıklama"]), hide_index=True, width="stretch")
        else:
            st.write("Kayıt yok.")
    st.caption("Savunma, EMS'ten bağımsız iki katman: (1) sahadaki ölçüme göre istasyonu sınırda tutan yerel güç "
               "sınırlayıcı, (2) bildirilen ölçümü sayaçla, fiyatı resmî tarifeyle karşılaştıran anomali dedektörü.")

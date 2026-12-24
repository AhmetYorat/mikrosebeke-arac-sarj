"""Siber güvenlik senaryoları (YM-4): akıllı şarja yapılan saldırılar ve basit savunmalar.

Amaç, bir saldırının şebekeye etkisini simülasyonla göstermek; saldırı tekniği değil. Saldırı, EMS'in önüne ya da
arkasına takılan bir "sarmalayıcı" (AttackedEMS) ile modellenir; istasyon, batarya ve döngü değişmez.

Saldırı türleri:
    yuk     İstasyonun yönetimi ele geçirilir (ör. istasyon-merkez iletişimi, OCPP): saldırı penceresinde bütün
            ünitelere en yüksek güç komutu gider. Literatürde "yük değiştirme saldırısı" (load-altering attack).
    veri    Sahte ölçüm verisi (false data injection): EMS'e bina yükü olduğundan düşük bildirilir; EMS buna güvenip
            araçlara fazla güç dağıtır.
    tarife  Sahte fiyat sinyali: saldırı penceresi EMS'e en ucuz tarife gibi gösterilir; şarj o saatlere yığılır.

Savunma (defense=True), EMS'ten bağımsız iki katman:
    1. Yerel güç sınırlayıcı: istasyon toplamını, sahadaki GERÇEK ölçüme göre istasyon ve site sınırına kırpar
       (EMS ne derse desin). Gerçekte istasyonda donanımsal güç sınırı / yük yönetimi rölesi gibi düşünülür.
    2. Anomali dedektörü: bildirilen ölçümü sahadaki sayaçla, gelen fiyatı resmî tarife tablosuyla karşılaştırır;
       tutarsızlıkta uyarı üretir ve sahte değeri kullanmaz.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import pandas as pd

from microgrid.interfaces import Decision, EmsInputs
from microgrid.sim.loop import SimResult, run, time_index

TURLER = {
    "yuk": "İstasyonun ele geçirilmesi: bütün ünitelere tam güç",
    "veri": "Sahte ölçüm: bina yükü düşük bildiriliyor",
    "tarife": "Sahte tarife: saldırı saatleri en ucuz gösteriliyor",
}


@dataclass(frozen=True)
class Saldiri:
    tur: str                      # "yuk" | "veri" | "tarife"
    baslangic: pd.Timestamp       # pencere başı (dahil)
    bitis: pd.Timestamp           # pencere sonu (hariç)
    veri_carpani: float = 0.2     # "veri": bildirilen bina yükü = gerçek × bu çarpan

    def aktif(self, ts: pd.Timestamp) -> bool:
        return self.baslangic <= ts < self.bitis


@dataclass
class Olay:
    zaman: pd.Timestamp
    tur: str                      # "saldiri" | "tespit" | "kirpma"
    metin: str


@dataclass
class AttackedEMS:
    """Gerçek EMS'i sarar; saldırı penceresinde girdisini ya da çıktısını bozar, savunma açıksa düzeltir."""

    base: object
    saldiri: Saldiri
    cfg: dict
    defense: bool = False
    olaylar: list[Olay] = field(default_factory=list)

    def prepare(self, forecast: pd.DataFrame) -> None:
        f = forecast
        if self.saldiri.tur == "tarife":
            pencere = (f.index >= self.saldiri.baslangic) & (f.index < self.saldiri.bitis)
            sahte = f.copy()
            sahte.loc[pencere, "price_tl_per_kwh"] = float(f["price_tl_per_kwh"].min()) - 1.0
            if self.defense:
                # Gelen fiyat tablosu resmî tarifeyle karşılaştırılır; tutmayan sinyal reddedilir.
                self.olaylar.append(Olay(self.saldiri.baslangic, "tespit",
                                         "Fiyat sinyali resmî tarifeyle uyuşmuyor; sahte sinyal reddedildi."))
            else:
                f = sahte
        self.base.prepare(f)

    def decide(self, inp: EmsInputs) -> Decision:
        ts = inp.ctx.timestamp
        aktif = self.saldiri.aktif(ts)
        gorunen = inp
        if aktif and self.saldiri.tur == "veri":
            sahte_yuk = inp.base_load_kw * self.saldiri.veri_carpani
            if self.defense and abs(sahte_yuk - inp.base_load_kw) > max(5.0, 0.2 * inp.base_load_kw):
                self.olaylar.append(Olay(ts, "tespit", f"Bildirilen bina yükü {sahte_yuk:.0f} kW, sayaç "
                                                       f"{inp.base_load_kw:.0f} kW: sahte ölçüm kullanılmadı."))
            else:
                gorunen = replace(inp, base_load_kw=sahte_yuk)
        if aktif and self.saldiri.tur == "tarife" and not self.defense:
            gorunen = replace(gorunen, price_tl_per_kwh=0.0)

        karar = self.base.decide(gorunen)

        if aktif and self.saldiri.tur == "yuk":
            karar = Decision(ev_kw={v.charger_id: v.max_charge_kw for v in inp.vehicles}, bess_kw=karar.bess_kw)
            if ts == self.saldiri.baslangic or not self.olaylar or self.olaylar[-1].tur != "saldiri":
                self.olaylar.append(Olay(ts, "saldiri", "Bütün ünitelere tam güç komutu gönderildi."))

        if self.defense:
            karar = self._sinirla(inp, karar)
        return karar

    def _sinirla(self, inp: EmsInputs, karar: Decision) -> Decision:
        """Yerel güç sınırlayıcı: GERÇEK ölçümlerle istasyon ve site sınırını korur."""
        sarj = {k: v for k, v in karar.ev_kw.items() if v > 0}
        toplam = sum(sarj.values())
        diger = inp.base_load_kw - inp.pv_kw + max(karar.bess_kw, 0.0) + sum(v for v in karar.ev_kw.values() if v < 0)
        tavan = max(0.0, min(inp.station_limit_kw, inp.site_limit_kw - diger))
        if toplam <= tavan + 1e-6:
            return karar
        oran = tavan / toplam
        self.olaylar.append(Olay(inp.ctx.timestamp, "kirpma",
                                 f"İstenen şarj {toplam:.0f} kW; yerel sınırlayıcı {tavan:.0f} kW'a indirdi."))
        yeni = {k: (v * oran if v > 0 else v) for k, v in karar.ev_kw.items()}
        return Decision(ev_kw=yeni, bess_kw=karar.bess_kw)


def saldiri_penceresi(cfg: dict, baslangic_saat: str, sure_dk: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    """'19:00' ve 120 dk → temsili günün zaman ekseninde pencere (gün öğlen başladığı için saat ertesi güne de düşebilir)."""
    index = time_index(cfg)
    bas = next(t for t in index if t.strftime("%H:%M") == baslangic_saat)
    return bas, bas + pd.Timedelta(minutes=sure_dk)


def simulate_attack(cfg: dict, scenario, inputs: pd.DataFrame, saldiri: Saldiri, defense: bool,
                    grid=None) -> tuple[SimResult, list[Olay]]:
    """Senaryoyu, EMS'i saldırı sarmalayıcısıyla değiştirerek çalıştırır (sim/scenarios.simulate ile aynı kurulum)."""
    from microgrid.sim.scenarios import apply_overrides

    c = apply_overrides(cfg, scenario.config)
    index = time_index(c)
    station = scenario.station(c, index[0])
    ems = AttackedEMS(scenario.ems(c), saldiri, c, defense=defense)
    result = run(c, inputs, station, ems, scenario.battery(c), grid)
    if hasattr(station, "sessions"):
        result.sessions = station.sessions()
    return result, ems.olaylar

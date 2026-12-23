"""Siber güvenlik senaryoları: saldırı etkisini gösteriyor, savunma sınırları geri getiriyor (sahte girdilerle, hızlı)."""
import pandas as pd

from microgrid.config import load_config
from microgrid.interfaces import Decision, EmsInputs, StepContext, VehicleRequest
from microgrid.siber import AttackedEMS, Saldiri


class SabitEMS:
    def __init__(self):
        self.gordugu = []

    def prepare(self, forecast):
        self.fiyat = forecast["price_tl_per_kwh"].tolist()

    def decide(self, inp):
        self.gordugu.append(inp)
        return Decision(ev_kw={v.charger_id: 1.0 for v in inp.vehicles})


def _inp(ts, base=40.0, pv=0.0, n=10, pmax=22.0):
    vs = [VehicleRequest(f"AC{i}", f"EV{i}", 0.4, 60, 0.8, ts + pd.Timedelta(hours=10), pmax) for i in range(n)]
    return EmsInputs(StepContext(0, ts, 0.25), pv, base, 6.17, vs, 0.5, 150.0, 180.0)


T = pd.Timestamp("2023-12-20 19:00", tz="Europe/Istanbul")
PENCERE = (T, T + pd.Timedelta(hours=1))


def test_yuk_saldirisi_tam_guc_verir_savunma_sinirda_tutar():
    cfg = load_config()
    saldiri = Saldiri("yuk", *PENCERE)
    acik = AttackedEMS(SabitEMS(), saldiri, cfg).decide(_inp(T))
    assert sum(acik.ev_kw.values()) == 220.0                       # 10 × 22 kW, istasyon sınırı yok sayıldı
    korunan = AttackedEMS(SabitEMS(), saldiri, cfg, defense=True).decide(_inp(T))
    assert sum(korunan.ev_kw.values()) <= 140.0 + 1e-6               # site 180 − bina 40 = 140 kW
    disari = AttackedEMS(SabitEMS(), saldiri, cfg).decide(_inp(T - pd.Timedelta(hours=1)))
    assert sum(disari.ev_kw.values()) == 10.0                        # pencere dışında EMS'in kendi kararı


def test_sahte_olcum_ems_e_ulasir_savunma_reddeder():
    cfg = load_config()
    saldiri = Saldiri("veri", *PENCERE, veri_carpani=0.0)
    ems = SabitEMS()
    AttackedEMS(ems, saldiri, cfg).decide(_inp(T))
    assert ems.gordugu[-1].base_load_kw == 0.0
    ems2 = SabitEMS()
    sar = AttackedEMS(ems2, saldiri, cfg, defense=True)
    sar.decide(_inp(T))
    assert ems2.gordugu[-1].base_load_kw == 40.0 and any(o.tur == "tespit" for o in sar.olaylar)


def test_sahte_tarife_tahmine_islenir_savunma_reddeder():
    cfg = load_config()
    idx = pd.date_range(T - pd.Timedelta(hours=2), periods=16, freq="15min")
    f = pd.DataFrame({"pv_kw": 0.0, "base_load_kw": 30.0, "price_tl_per_kwh": 6.17}, index=idx)
    ems = SabitEMS()
    AttackedEMS(ems, Saldiri("tarife", *PENCERE), cfg).prepare(f)
    assert min(ems.fiyat) < 6.0
    ems2 = SabitEMS()
    AttackedEMS(ems2, Saldiri("tarife", *PENCERE), cfg, defense=True).prepare(f)
    assert min(ems2.fiyat) == 6.17

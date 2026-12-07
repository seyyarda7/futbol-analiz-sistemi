import io
import math
import streamlit as st
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.backends.backend_pdf import PdfPages
import plotly.express as px
import plotly.graph_objects as go
from mplsoccer import Pitch
from statsbombpy import sb

st.set_page_config(page_title="Otomatik Futbol Rakip Takip", layout="wide")
st.title("⚽ Otomatik Futbol Rakip Takip & Optimizasyon Sistemi")

# ==========================================
# SABİTLER (LİGLER & SEZONLAR)
# ==========================================
LIGLER = {
    "🇹🇷 Süper Lig": "T1",
    "🇬🇧 Premier Lig": "E0",
    "🇪🇸 La Liga": "SP1",
    "🇮🇹 Serie A": "I1",
    "🇩🇪 Bundesliga": "D1",
}

SEZONLAR = {
    "2024-25": "2425",
    "2023-24": "2324",
}

# ==========================================
# YARDIMCI & PDF FONKSİYONLARI
# ==========================================
def poisson_olasilik(k, lam):
    return (lam ** k) * math.exp(-lam) / math.factorial(k)

def grafigi_pdf_yap(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="pdf", bbox_inches="tight", facecolor=fig.get_facecolor())
    buf.seek(0)
    return buf

def coklu_pdf_yap(fig_listesi):
    buf = io.BytesIO()
    with PdfPages(buf) as pdf:
        for fig in fig_listesi:
            if fig is not None:
                pdf.savefig(fig, bbox_inches="tight", facecolor=fig.get_facecolor())
    buf.seek(0)
    return buf

# ==========================================
# VERİ ÇEKME & ANALİZ FONKSİYONLARI (CACHE)
# ==========================================
@st.cache_data(ttl=86400)
def lig_maclari_getir(lig_kodu: str, sezon_kodu: str):
    url = f"https://www.football-data.co.uk/mmz4281/{sezon_kodu}/{lig_kodu}.csv"
    try:
        cevap = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        cevap.raise_for_status()
        df = pd.read_csv(io.StringIO(cevap.text))
    except Exception as e:
        return {"hata": f"Veri kaynağına bağlanılamadı: {e}"}

    df = df.dropna(subset=["HomeTeam", "AwayTeam", "FTHG", "FTAG"]).copy()
    df["TarihDT"] = pd.to_datetime(df["Date"], dayfirst=True, errors="coerce")
    df = df.dropna(subset=["TarihDT"]).sort_values("TarihDT", ascending=False)

    def guvenli_int(val):
        try:
            return int(float(val)) if pd.notna(val) else 0
        except Exception:
            return 0

    maclar = []
    for _, row in df.iterrows():
        ev_gol = guvenli_int(row["FTHG"])
        dep_gol = guvenli_int(row["FTAG"])
        maclar.append({
            "tarih": row["TarihDT"].strftime("%Y-%m-%d"),
            "ev_sahibi": str(row["HomeTeam"]).strip(),
            "deplasman": str(row["AwayTeam"]).strip(),
            "ev_gol": ev_gol,
            "dep_gol": dep_gol,
            "skor": f"{ev_gol} - {dep_gol}",
            "ev_sut": guvenli_int(row.get("HS", 0)),
            "dep_sut": guvenli_int(row.get("AS", 0)),
            "ev_isabetli": guvenli_int(row.get("HST", 0)),
            "dep_isabetli": guvenli_int(row.get("AST", 0)),
            "ev_korner": guvenli_int(row.get("HC", 0)),
            "dep_korner": guvenli_int(row.get("AC", 0)),
            "ev_faul": guvenli_int(row.get("HF", 0)),
            "dep_faul": guvenli_int(row.get("AF", 0)),
            "ev_sari": guvenli_int(row.get("HY", 0)),
            "dep_sari": guvenli_int(row.get("AY", 0)),
            "ev_kirmizi": guvenli_int(row.get("HR", 0)),
            "dep_kirmizi": guvenli_int(row.get("AR", 0)),
        })

    return {"maclar": maclar}

def puan_durumu_hesapla(kronolojik_df: pd.DataFrame, takim_listesi: list):
    tablo = {t: {"O": 0, "G": 0, "B": 0, "M": 0, "AG": 0, "YG": 0, "P": 0, "Form": []} for t in takim_listesi}
    for _, r in kronolojik_df.iterrows():
        ev, dep, eg, dg = r["ev_sahibi"], r["deplasman"], r["ev_gol"], r["dep_gol"]
        tablo[ev]["O"] += 1; tablo[dep]["O"] += 1
        tablo[ev]["AG"] += eg; tablo[ev]["YG"] += dg
        tablo[dep]["AG"] += dg; tablo[dep]["YG"] += eg

        if eg > dg:
            tablo[ev]["G"] += 1; tablo[ev]["P"] += 3; tablo[ev]["Form"].append("🟢")
            tablo[dep]["M"] += 1; tablo[dep]["Form"].append("🔴")
        elif eg < dg:
            tablo[dep]["G"] += 1; tablo[dep]["P"] += 3; tablo[dep]["Form"].append("🟢")
            tablo[ev]["M"] += 1; tablo[ev]["Form"].append("🔴")
        else:
            tablo[ev]["B"] += 1; tablo[ev]["P"] += 1; tablo[ev]["Form"].append("🟡")
            tablo[dep]["B"] += 1; tablo[dep]["P"] += 1; tablo[dep]["Form"].append("🟡")

    puan_listesi = [
        {"Takım": t, "O": v["O"], "G": v["G"], "B": v["B"], "M": v["M"],
         "AG": v["AG"], "YG": v["YG"], "Av": v["AG"] - v["YG"],
         "Puan": v["P"], "Son 5": " ".join(v["Form"][-5:])}
        for t, v in tablo.items()
    ]
    puan_df = pd.DataFrame(puan_listesi).sort_values(["Puan", "Av", "AG"], ascending=False).reset_index(drop=True)
    puan_df.index = puan_df.index + 1
    return puan_df

def elo_hesapla(kronolojik_df: pd.DataFrame, takim_listesi: list):
    elo = {t: 1500.0 for t in takim_listesi}
    gecmis = {t: [1500.0] for t in takim_listesi}
    k_faktor = 25.0
    ev_avantaji = 60.0

    for _, r in kronolojik_df.iterrows():
        ev, dep = r["ev_sahibi"], r["deplasman"]
        eg, dg = r["ev_gol"], r["dep_gol"]

        beklenen_ev = 1.0 / (1.0 + 10.0 ** ((elo[dep] - (elo[ev] + ev_avantaji)) / 400.0))
        skor_ev = 1.0 if eg > dg else (0.0 if eg < dg else 0.5)
        fark_carpani = 1.0 + 0.25 * max(0, abs(eg - dg) - 1)
        degisim = k_faktor * fark_carpani * (skor_ev - beklenen_ev)

        elo[ev] += degisim
        elo[dep] -= degisim
        gecmis[ev].append(round(elo[ev], 1))
        gecmis[dep].append(round(elo[dep], 1))

    elo_df = pd.DataFrame([
        {"Takım": t, "Elo Puanı": round(v, 1), "Başlangıca Göre": round(v - 1500.0, 1)}
        for t, v in elo.items()
    ]).sort_values("Elo Puanı", ascending=False).reset_index(drop=True)
    elo_df.index = elo_df.index + 1
    return elo_df, gecmis

def takim_istatistik_ozeti(df: pd.DataFrame, takim_listesi: list):
    satirlar = []
    for t in takim_listesi:
        ev = df[df["ev_sahibi"] == t]
        dep = df[df["deplasman"] == t]
        o = len(ev) + len(dep)
        if o == 0:
            continue
        satirlar.append({
            "Takım": t,
            "Gol/Maç": (ev["ev_gol"].sum() + dep["dep_gol"].sum()) / o,
            "Yenen Gol/Maç": (ev["dep_gol"].sum() + dep["ev_gol"].sum()) / o,
            "Şut/Maç": (ev["ev_sut"].sum() + dep["dep_sut"].sum()) / o,
            "İsabetli Şut/Maç": (ev["ev_isabetli"].sum() + dep["dep_isabetli"].sum()) / o,
            "Korner/Maç": (ev["ev_korner"].sum() + dep["dep_korner"].sum()) / o,
            "Faul/Maç": (ev["ev_faul"].sum() + dep["dep_faul"].sum()) / o,
        })
    return pd.DataFrame(satirlar).set_index("Takım")

def zscore_hesapla(ozet_df: pd.DataFrame):
    metrik_haritasi = [
        ("Gol/Maç", "Hücum (Gol)", False),
        ("Yenen Gol/Maç", "Savunma", True),
        ("Şut/Maç", "Şut Hacmi", False),
        ("İsabetli Şut/Maç", "Şut İsabeti", False),
        ("Korner/Maç", "Baskı (Korner)", False),
        ("Faul/Maç", "Disiplin", True),
    ]
    z_df = pd.DataFrame(index=ozet_df.index)
    for col, yeni_ad, ters in metrik_haritasi:
        ort = ozet_df[col].mean()
        std = ozet_df[col].std(ddof=0)
        z = (ozet_df[col] - ort) / std if std > 0 else 0.0
        z_df[yeni_ad] = -z if ters else z

    z_df["Bileşik Z-Score"] = z_df.mean(axis=1)
    return z_df

def aykiri_maclari_bul(tum_maclar_df: pd.DataFrame, esik: float = 2.0):
    df = tum_maclar_df.copy()
    df["Toplam Gol"] = df["ev_gol"] + df["dep_gol"]
    df["Skor Farkı"] = (df["ev_gol"] - df["dep_gol"]).abs()
    df["Toplam Şut"] = df["ev_sut"] + df["dep_sut"]
    df["Toplam Faul"] = df["ev_faul"] + df["dep_faul"]
    df["Toplam Kart"] = df["ev_sari"] + df["dep_sari"] + df["ev_kirmizi"] + df["dep_kirmizi"]

    metrikler = ["Toplam Gol", "Skor Farkı", "Toplam Şut", "Toplam Faul", "Toplam Kart"]
    for m in metrikler:
        std = df[m].std(ddof=0)
        df[f"z_{m}"] = (df[m] - df[m].mean()) / std if std > 0 else 0.0

    satirlar = []
    for _, r in df.iterrows():
        tetikleyenler = []
        max_abs_z = 0.0
        for m in metrikler:
            z_val = float(r[f"z_{m}"])
            if abs(z_val) >= esik:
                isaret = "+" if z_val > 0 else ""
                tetikleyenler.append(f"{m}: {int(r[m])} ({isaret}{z_val:.2f}σ)")
                if abs(z_val) > max_abs_z:
                    max_abs_z = abs(z_val)
        if tetikleyenler:
            satirlar.append({
                "Tarih": r["tarih"],
                "Maç": f"{r['ev_sahibi']} {r['skor']} {r['deplasman']}",
                "Maks |Z|": round(max_abs_z, 2),
                "Aykırı Metrikler": " | ".join(tetikleyenler),
            })

    if not satirlar:
        return pd.DataFrame(columns=["Tarih", "Maç", "Maks |Z|", "Aykırı Metrikler"])
    return pd.DataFrame(satirlar).sort_values("Maks |Z|", ascending=False).reset_index(drop=True)

def radar_grafigi_ciz(ozet_df: pd.DataFrame, t1: str, t2: str):
    metrikler = [
        ("Gol/Maç", "Hücum (Gol)", False),
        ("Yenen Gol/Maç", "Savunma", True),
        ("Şut/Maç", "Şut Hacmi", False),
        ("İsabetli Şut/Maç", "Şut İsabeti", False),
        ("Korner/Maç", "Baskı (Korner)", False),
        ("Faul/Maç", "Disiplin", True),
    ]

    etiketler = [m[1] for m in metrikler]
    v1, v2 = [], []
    for col, _, ters in metrikler:
        mn, mx = ozet_df[col].min(), ozet_df[col].max()
        span = (mx - mn) if mx != mn else 1.0
        n1 = (ozet_df.loc[t1, col] - mn) / span
        n2 = (ozet_df.loc[t2, col] - mn) / span
        if ters:
            n1, n2 = 1.0 - n1, 1.0 - n2
        v1.append(0.15 + 0.85 * n1)
        v2.append(0.15 + 0.85 * n2)

    acilar = np.linspace(0, 2 * np.pi, len(etiketler), endpoint=False).tolist()
    v1 += v1[:1]
    v2 += v2[:1]
    acilar += acilar[:1]

    fig, ax = plt.subplots(figsize=(6.5, 5.5), subplot_kw=dict(polar=True))
    fig.patch.set_facecolor("#0e1117")
    ax.set_facecolor("#161b22")

    ax.plot(acilar, v1, color="#00d4ff", linewidth=2.5, label=t1)
    ax.fill(acilar, v1, color="#00d4ff", alpha=0.25)
    ax.plot(acilar, v2, color="#ff4b4b", linewidth=2.5, label=t2)
    ax.fill(acilar, v2, color="#ff4b4b", alpha=0.25)

    ax.set_xticks(acilar[:-1])
    ax.set_xticklabels(etiketler, color="white", fontsize=10, fontweight="bold")
    ax.set_ylim(0, 1.05)
    ax.set_yticklabels([])
    ax.grid(color="#333b48", linestyle="--", linewidth=0.8)
    ax.spines["polar"].set_color("#444c5c")
    ax.legend(loc="upper right", bbox_to_anchor=(1.28, 1.12), facecolor="#1e222b", edgecolor="none", labelcolor="white")
    ax.set_title(f"{t1} vs {t2} — Lig İçi Profil Kıyaslaması", color="white", fontsize=12, pad=18)
    return fig

def kmeans_ve_pca_calistir(ozet_df: pd.DataFrame, k: int = 3):
    X = ozet_df.values.astype(float)
    std = np.where(X.std(axis=0) == 0, 1.0, X.std(axis=0))
    X_std = (X - X.mean(axis=0)) / std

    _, S, Vt = np.linalg.svd(X_std, full_matrices=False)
    pca_2d = X_std @ Vt[:2].T
    varyans_orani = (S ** 2) / np.sum(S ** 2)

    rng = np.random.default_rng(42)
    merkezler = X_std[rng.choice(len(X_std), size=k, replace=False)]
    etiketler = np.zeros(len(X_std), dtype=int)
    for _ in range(100):
        mesafeler = np.linalg.norm(X_std[:, None, :] - merkezler[None, :, :], axis=2)
        yeni_etiketler = np.argmin(mesafeler, axis=1)
        if np.array_equal(etiketler, yeni_etiketler):
            break
        etiketler = yeni_etiketler
        for i in range(k):
            if np.any(etiketler == i):
                merkezler[i] = X_std[etiketler == i].mean(axis=0)

    sonuc_df = ozet_df.copy()
    sonuc_df["Küme"] = [f"Küme {e + 1}" for e in etiketler]
    sonuc_df["PC1"] = pca_2d[:, 0]
    sonuc_df["PC2"] = pca_2d[:, 1]
    return sonuc_df, varyans_orani[:2]

@st.cache_data(ttl=3600)
def monte_carlo_simule_et(tum_maclar_df: pd.DataFrame, takim_listesi: list, n_sim: int = 5000):
    n_takim = len(takim_listesi)
    t_idx = {t: i for i, t in enumerate(takim_listesi)}

    lig_ev_ort = max(0.5, tum_maclar_df["ev_gol"].mean())
    lig_dep_ort = max(0.5, tum_maclar_df["dep_gol"].mean())

    ev_hucum, ev_sav, dep_hucum, dep_sav = {}, {}, {}, {}
    for t in takim_listesi:
        em = tum_maclar_df[tum_maclar_df["ev_sahibi"] == t]
        dm = tum_maclar_df[tum_maclar_df["deplasman"] == t]
        ev_hucum[t] = (em["ev_gol"].mean() / lig_ev_ort) if len(em) > 0 else 1.0
        ev_sav[t] = (em["dep_gol"].mean() / lig_dep_ort) if len(em) > 0 else 1.0
        dep_hucum[t] = (dm["dep_gol"].mean() / lig_dep_ort) if len(dm) > 0 else 1.0
        dep_sav[t] = (dm["ev_gol"].mean() / lig_ev_ort) if len(dm) > 0 else 1.0

    oynanan = set(zip(tum_maclar_df["ev_sahibi"], tum_maclar_df["deplasman"]))
    tum_fikstur = [(e, d) for e in takim_listesi for d in takim_listesi if e != d]
    kalan_maclar = [m for m in tum_fikstur if m not in oynanan]

    if len(kalan_maclar) == 0:
        mod = "Tam Sezon (Mevcut Güçlerle Yeniden Simülasyon)"
        simulasyon_maclari = tum_fikstur
        mevcut_puan = np.zeros(n_takim, dtype=int)
        mevcut_av = np.zeros(n_takim, dtype=int)
    else:
        mod = f"Kalan {len(kalan_maclar)} Maç Simülasyonu"
        simulasyon_maclari = kalan_maclar
        mevcut_puan = np.zeros(n_takim, dtype=int)
        mevcut_av = np.zeros(n_takim, dtype=int)
        for _, r in tum_maclar_df.iterrows():
            ei, di = t_idx[r["ev_sahibi"]], t_idx[r["deplasman"]]
            eg, dg = r["ev_gol"], r["dep_gol"]
            mevcut_av[ei] += eg - dg
            mevcut_av[di] += dg - eg
            if eg > dg:
                mevcut_puan[ei] += 3
            elif eg < dg:
                mevcut_puan[di] += 3
            else:
                mevcut_puan[ei] += 1
                mevcut_puan[di] += 1

    rng = np.random.default_rng(42)
    puanlar = np.tile(mevcut_puan, (n_sim, 1))
    averajlar = np.tile(mevcut_av, (n_sim, 1))

    for ev, dep in simulasyon_maclari:
        lam_ev = max(0.2, ev_hucum[ev] * dep_sav[dep] * lig_ev_ort)
        lam_dep = max(0.2, dep_hucum[dep] * ev_sav[ev] * lig_dep_ort)
        eg = rng.poisson(lam_ev, size=n_sim)
        dg = rng.poisson(lam_dep, size=n_sim)
        ei, di = t_idx[ev], t_idx[dep]

        puanlar[:, ei] += np.where(eg > dg, 3, np.where(eg == dg, 1, 0))
        puanlar[:, di] += np.where(dg > eg, 3, np.where(eg == dg, 1, 0))
        averajlar[:, ei] += eg - dg
        averajlar[:, di] += dg - eg

    skor_anahtari = puanlar * 1000 + averajlar
    siralamalar = np.argsort(-skor_anahtari, axis=1)

    sampiyon = np.zeros(n_takim)
    ilk4 = np.zeros(n_takim)
    kume_dusme = np.zeros(n_takim)

    for s in range(n_sim):
        sira = siralamalar[s]
        sampiyon[sira[0]] += 1
        ilk4[sira[:4]] += 1
        kume_dusme[sira[-3:]] += 1

    sonuc_df = pd.DataFrame({
        "Takım": takim_listesi,
        "Beklenen Puan": np.round(puanlar.mean(axis=0), 1),
        "Şampiyonluk (%)": np.round(sampiyon / n_sim * 100, 1),
        "İlk 4 (%)": np.round(ilk4 / n_sim * 100, 1),
        "Küme Düşme (%)": np.round(kume_dusme / n_sim * 100, 1),
    }).sort_values(["Beklenen Puan", "Şampiyonluk (%)"], ascending=False).reset_index(drop=True)
    sonuc_df.index = sonuc_df.index + 1
    return sonuc_df, mod

@st.cache_data
def euro2024_takim_takip(takim: str):
    matches = sb.matches(competition_id=55, season_id=282)
    takim_maclari = matches[(matches["home_team"] == takim) | (matches["away_team"] == takim)].sort_values("match_date")
    if takim_maclari.empty:
        return {"hata": f"{takim} için Euro 2024 maçı bulunamadı."}

    sonuclar = []
    for _, row in takim_maclari.iterrows():
        m_id = int(row["match_id"])
        rakip = row["away_team"] if row["home_team"] == takim else row["home_team"]
        events = sb.events(match_id=m_id)
        t_ev = events[events["team"] == takim]

        sutlar = t_ev[t_ev["type"] == "Shot"]
        xg = float(sutlar["shot_statsbomb_xg"].sum()) if "shot_statsbomb_xg" in sutlar.columns else 0.0
        paslar = t_ev[t_ev["type"] == "Pass"]
        basarili_pas = paslar["pass_outcome"].isna().sum() if "pass_outcome" in paslar.columns else 0
        pas_orani = (basarili_pas / len(paslar) * 100) if len(paslar) > 0 else 0.0
        baski = len(t_ev[t_ev["type"] == "Pressure"])

        sonuclar.append({
            "match_id": m_id,
            "tarih": row["match_date"],
            "rakip": rakip,
            "sut": len(sutlar),
            "xg": round(xg, 2),
            "pas_basari_orani": round(pas_orani, 1),
            "baski_sayisi": baski
        })
    return {"toplam_mac": len(sonuclar), "mac_bazli_takip": sonuclar}

@st.cache_data
def euro2024_mac_detay_analiz(match_id: int, rakip_takim: str):
    events = sb.events(match_id=match_id)
    t_ev = events[events["team"] == rakip_takim]

    pres_events = t_ev[t_ev["type"] == "Pressure"].dropna(subset=["location"])
    pres_matrisi = np.zeros((5, 6), dtype=int)
    for loc in pres_events["location"]:
        x, y = loc[0], loc[1]
        c = min(5, max(0, int(x // 20)))
        r = min(4, max(0, int(y // 16)))
        pres_matrisi[r, c] += 1

    dp = np.full((5, 6), np.inf)
    yol = np.zeros((5, 6), dtype=int)
    dp[:, 0] = pres_matrisi[:, 0]

    for c in range(1, 6):
        for r in range(5):
            for prev_r in range(max(0, r - 1), min(5, r + 2)):
                maliyet = dp[prev_r, c - 1] + pres_matrisi[r, c]
                if maliyet < dp[r, c]:
                    dp[r, c] = maliyet
                    yol[r, c] = prev_r

    son_satir = int(np.argmin(dp[:, 5]))
    toplam_risk = int(dp[son_satir, 5])
    optimum_satirlar = [0] * 6
    optimum_satirlar[5] = son_satir
    for c in range(5, 0, -1):
        optimum_satirlar[c - 1] = int(yol[optimum_satirlar[c], c])

    bolge_adlari = ["Sol Kanat", "Sol İç", "Merkez", "Sağ İç", "Sağ Kanat"]
    rota_bolgeleri = [bolge_adlari[r] for r in optimum_satirlar]

    pres_liderleri = t_ev[t_ev["type"] == "Pressure"]["player"].value_counts().head(5).to_dict()
    pas_liderleri = t_ev[t_ev["type"] == "Pass"]["player"].value_counts().head(5).to_dict()

    pas_ev = t_ev[t_ev["type"] == "Pass"].copy()
    if "pass_outcome" in pas_ev.columns:
        pas_ev = pas_ev[pas_ev["pass_outcome"].isna()]
    pas_ev = pas_ev.dropna(subset=["player", "pass_recipient", "location"])
    pas_ev["x"] = pas_ev["location"].apply(lambda l: l[0])
    pas_ev["y"] = pas_ev["location"].apply(lambda l: l[1])

    top11 = pas_ev["player"].value_counts().head(11).index.tolist()
    pas_top11 = pas_ev[pas_ev["player"].isin(top11) & pas_ev["pass_recipient"].isin(top11)]

    oyuncu_konum = (
        pas_top11.groupby("player")
        .agg(x=("x", "mean"), y=("y", "mean"), pas_sayisi=("x", "count"))
        .reset_index()
    )
    baglantilar = (
        pas_top11.assign(
            p1=lambda d: np.minimum(d["player"], d["pass_recipient"]),
            p2=lambda d: np.maximum(d["player"], d["pass_recipient"])
        )
        .groupby(["p1", "p2"])
        .size()
        .reset_index(name="sayi")
    )

    sut_ev = t_ev[t_ev["type"] == "Shot"].dropna(subset=["location"]).copy()
    sut_listesi = []
    for _, s_row in sut_ev.iterrows():
        loc = s_row["location"]
        sut_listesi.append({
            "x": float(loc[0]),
            "y": float(loc[1]),
            "xg": float(s_row["shot_statsbomb_xg"]) if "shot_statsbomb_xg" in s_row and pd.notna(s_row["shot_statsbomb_xg"]) else 0.05,
            "gol": str(s_row.get("shot_outcome", "")) == "Goal",
            "oyuncu": str(s_row.get("player", "")),
            "sonuc": str(s_row.get("shot_outcome", ""))
        })

    # Saha İçi Aksiyon Isı Haritası Verisi (Tüm Oyuncular)
    aksiyon_ev = t_ev.dropna(subset=["location", "player"])
    aksiyon_listesi = [
        {"oyuncu": str(r["player"]), "x": float(r["location"][0]), "y": float(r["location"][1])}
        for _, r in aksiyon_ev.iterrows()
    ]

    return {
        "toplam_pres_riski": toplam_risk,
        "onerilen_hucum_rotasi": rota_bolgeleri,
        "optimum_satirlar": optimum_satirlar,
        "pres_matrisi": pres_matrisi.tolist(),
        "pres_liderleri": pres_liderleri,
        "pas_liderleri": pas_liderleri,
        "oyuncu_konum": oyuncu_konum.to_dict("records"),
        "baglantilar": baglantilar.to_dict("records"),
        "sutlar": sut_listesi,
        "aksiyonlar": aksiyon_listesi,
    }

# ==========================================
# EURO 2024 SAHA ÇİZİM FONKSİYONLARI
# ==========================================
def euro_pres_fig_olustur(detay, aktif_takim, rakip_adi):
    pres_matrisi = np.array(detay["pres_matrisi"])
    optimum_satirlar = detay["optimum_satirlar"]
    pitch = Pitch(pitch_type='statsbomb', pitch_color='#1b4332', line_color='white')
    fig, ax = pitch.draw(figsize=(10, 6))
    fig.patch.set_facecolor('#0e1117')

    max_pres = pres_matrisi.max() if pres_matrisi.max() > 0 else 1
    for r in range(5):
        for c in range(6):
            deger = pres_matrisi[r, c]
            renk = plt.cm.YlOrRd(deger / max_pres)
            rect = patches.Rectangle((c * 20, r * 16), 20, 16, linewidth=0.8, edgecolor='white', facecolor=renk, alpha=0.65)
            ax.add_patch(rect)
            ax.text(c * 20 + 10, r * 16 + 8, f"{int(deger)}", color='black', ha='center', va='center', fontsize=11, fontweight='bold')

    xs = [c * 20 + 10 for c in range(6)]
    ys = [r * 16 + 8 for r in optimum_satirlar]
    for i in range(5):
        ax.annotate("", xy=(xs[i+1], ys[i+1]), xytext=(xs[i], ys[i]), arrowprops=dict(arrowstyle="->", color="#00ffff", lw=4))
    ax.scatter(xs, ys, color="#00ffff", s=120, zorder=5, edgecolors="black")
    ax.set_title(f"{aktif_takim} vs {rakip_adi} — Pres & Optimum Rota (Risk: {detay['toplam_pres_riski']})", color="white", fontsize=12, pad=12)
    return fig

def euro_pas_fig_olustur(detay, aktif_takim, rakip_adi, min_pas=3):
    konum_df = pd.DataFrame(detay["oyuncu_konum"])
    bag_df = pd.DataFrame(detay["baglantilar"])
    if konum_df.empty:
        return None

    pitch_p = Pitch(pitch_type='statsbomb', pitch_color='#1b4332', line_color='white')
    fig_p, ax_p = pitch_p.draw(figsize=(10, 6))
    fig_p.patch.set_facecolor('#0e1117')

    konum_map = {r["player"]: (r["x"], r["y"], r["pas_sayisi"]) for _, r in konum_df.iterrows()}
    filtre_bag = bag_df[bag_df["sayi"] >= min_pas] if not bag_df.empty else pd.DataFrame()
    max_bag = filtre_bag["sayi"].max() if not filtre_bag.empty else 1

    for _, b in filtre_bag.iterrows():
        if b["p1"] in konum_map and b["p2"] in konum_map:
            x1, y1, _ = konum_map[b["p1"]]
            x2, y2, _ = konum_map[b["p2"]]
            lw = 1.0 + 5.5 * (b["sayi"] / max_bag)
            alpha = 0.25 + 0.65 * (b["sayi"] / max_bag)
            ax_p.plot([x1, x2], [y1, y2], color="#00d4ff", linewidth=lw, alpha=alpha, zorder=2)

    max_p = konum_df["pas_sayisi"].max() if konum_df["pas_sayisi"].max() > 0 else 1
    for _, r in konum_df.iterrows():
        boyut = 180 + 520 * (r["pas_sayisi"] / max_p)
        ax_p.scatter(r["x"], r["y"], s=boyut, color="#ffbe0b", edgecolors="black", linewidth=1.5, zorder=4)
        kisa_ad = r["player"].split()[-1]
        ax_p.text(r["x"], r["y"] + 3.2, kisa_ad, color="white", ha="center", va="top", fontsize=8.5, fontweight="bold", zorder=5)

    ax_p.set_title(f"{aktif_takim} vs {rakip_adi} — Pas Ağı (İlk 11 En Aktif Oyuncu)", color="white", fontsize=12, pad=12)
    return fig_p

def euro_sut_fig_olustur(detay, aktif_takim, rakip_adi):
    sut_df = pd.DataFrame(detay["sutlar"])
    if sut_df.empty:
        return None, 0, 0, 0.0

    toplam_sut = len(sut_df)
    toplam_gol = int(sut_df["gol"].sum())
    toplam_xg = float(sut_df["xg"].sum())

    pitch_s = Pitch(pitch_type='statsbomb', pitch_color='#1b4332', line_color='white')
    fig_s, ax_s = pitch_s.draw(figsize=(10, 6))
    fig_s.patch.set_facecolor('#0e1117')
    ax_s.set_xlim(55, 122)

    gol_df = sut_df[sut_df["gol"]]
    kacan_df = sut_df[~sut_df["gol"]]

    if not kacan_df.empty:
        ax_s.scatter(
            kacan_df["x"], kacan_df["y"],
            s=kacan_df["xg"] * 900 + 70,
            color="#ff4b4b", alpha=0.7, edgecolors="white", linewidth=1,
            label="Şut (Gol Değil)", zorder=3
        )
    if not gol_df.empty:
        ax_s.scatter(
            gol_df["x"], gol_df["y"],
            s=gol_df["xg"] * 1000 + 160,
            color="#00e676", marker="*", edgecolors="black", linewidth=1,
            label="GOL", zorder=5
        )
        for _, g in gol_df.iterrows():
            kisa_ad = g["oyuncu"].split()[-1]
            ax_s.text(g["x"], g["y"] - 2.5, f"{kisa_ad} ({g['xg']:.2f})", color="#00e676", ha="center", fontsize=8.5, fontweight="bold", zorder=6)

    ax_s.legend(loc="lower left", facecolor="#1e222b", edgecolor="none", labelcolor="white")
    ax_s.set_title(f"{aktif_takim} vs {rakip_adi} — xG Şut Haritası (Toplam xG: {toplam_xg:.2f})", color="white", fontsize=12, pad=12)
    return fig_s, toplam_sut, toplam_gol, toplam_xg

def euro_isi_haritasi_olustur(aksiyon_df, baslik):
    pitch_h = Pitch(pitch_type='statsbomb', pitch_color='#0e1117', line_color='#c7d5cc', line_zorder=2)
    fig_h, ax_h = pitch_h.draw(figsize=(10, 6))
    fig_h.patch.set_facecolor('#0e1117')

    bin_stat = pitch_h.bin_statistic(aksiyon_df["x"], aksiyon_df["y"], statistic="count", bins=(12, 8))
    hm = pitch_h.heatmap(bin_stat, ax=ax_h, cmap="hot", edgecolors="#22312b", alpha=0.85, zorder=1)
    cbar = fig_h.colorbar(hm, ax=ax_h, shrink=0.75, pad=0.02)
    cbar.ax.yaxis.set_tick_params(color="white")
    plt.setp(plt.getp(cbar.ax.axes, "yticklabels"), color="white")
    cbar.set_label("Aksiyon Yoğunluğu", color="white")
    ax_h.set_title(baslik, color="white", fontsize=12, pad=12)
    return fig_h

# ==========================================
# SOL MENÜ (LİG & SEZON SEÇİMİ)
# ==========================================
with st.sidebar:
    st.header("⚙️ Lig & Sezon Ayarları")
    secilen_lig_adi = st.selectbox("Lig Seç:", list(LIGLER.keys()), index=0)
    secilen_sezon_adi = st.selectbox("Sezon Seç:", list(SEZONLAR.keys()), index=0)
    if st.button("🔄 Verileri Zorla Yenile"):
        st.cache_data.clear()
        st.rerun()
    st.caption("Veri Kaynakları: football-data.co.uk & StatsBomb Open Data")

# ==========================================
# ARAYÜZ SEKMELERİ
# ==========================================
tab_lig, tab_radar, tab_ml, tab_zscore, tab_euro = st.tabs([
    f"{secilen_lig_adi} (Puan, Tahmin & Maç)",
    "📈 Elo & Radar Kıyaslama",
    "🤖 ML Kümeleme & Monte Carlo",
    "📊 Z-Score & Anomali",
    "🇪🇺 Euro 2024 (Saha, Pas Ağı & Isı)"
])

with st.spinner(f"{secilen_lig_adi} ({secilen_sezon_adi}) verileri yükleniyor..."):
    lig_cevap = lig_maclari_getir(LIGLER[secilen_lig_adi], SEZONLAR[secilen_sezon_adi])

if "hata" in lig_cevap:
    st.error(lig_cevap["hata"])
    tum_maclar_df = pd.DataFrame()
    takim_listesi = []
else:
    tum_maclar_df = pd.DataFrame(lig_cevap["maclar"])
    takim_listesi = sorted(list(set(tum_maclar_df["ev_sahibi"]).union(set(tum_maclar_df["deplasman"]))))

# --- SEKME 1: LİG ANALİZİ ---
with tab_lig:
    st.markdown(f"**{secilen_lig_adi} {secilen_sezon_adi}** sezonu puan durumu, Poisson skor tahmini ve maç istatistikleri.")

    if not tum_maclar_df.empty:
        kronolojik = tum_maclar_df.sort_values("tarih")
        ozet_df_lig = takim_istatistik_ozeti(tum_maclar_df, takim_listesi)
        puan_df = puan_durumu_hesapla(kronolojik, takim_listesi)

        with st.expander(f"🏆 {secilen_lig_adi} Puan Durumu & Son 5 Maç Formu", expanded=True):
            st.dataframe(puan_df, use_container_width=True)

        st.divider()
        st.subheader("🔮 Maç Sonucu Tahmin Modeli (Poisson Dağılımı)")
        t_col1, t_col2 = st.columns(2)
        with t_col1:
            ev_sec = st.selectbox("Ev Sahibi Takım:", takim_listesi, index=0, key="ev_tahmin")
        with t_col2:
            dep_sec = st.selectbox("Deplasman Takımı:", takim_listesi, index=1, key="dep_tahmin")

        if ev_sec != dep_sec:
            lig_ev_ort = tum_maclar_df["ev_gol"].mean()
            lig_dep_ort = tum_maclar_df["dep_gol"].mean()
            ev_maclar = tum_maclar_df[tum_maclar_df["ev_sahibi"] == ev_sec]
            dep_maclar = tum_maclar_df[tum_maclar_df["deplasman"] == dep_sec]

            ev_hucum = (ev_maclar["ev_gol"].mean() / lig_ev_ort) if len(ev_maclar) > 0 else 1.0
            ev_savunma = (ev_maclar["dep_gol"].mean() / lig_dep_ort) if len(ev_maclar) > 0 else 1.0
            dep_hucum = (dep_maclar["dep_gol"].mean() / lig_dep_ort) if len(dep_maclar) > 0 else 1.0
            dep_savunma = (dep_maclar["ev_gol"].mean() / lig_ev_ort) if len(dep_maclar) > 0 else 1.0

            beklenen_ev = max(0.2, ev_hucum * dep_savunma * lig_ev_ort)
            beklenen_dep = max(0.2, dep_hucum * ev_savunma * lig_dep_ort)

            ev_kazanir, beraberlik, dep_kazanir = 0.0, 0.0, 0.0
            en_olasi_skor, max_olasilik = (0, 0), 0.0
            skor_matrisi = np.zeros((6, 6))
            for i in range(6):
                for j in range(6):
                    p = poisson_olasilik(i, beklenen_ev) * poisson_olasilik(j, beklenen_dep)
                    skor_matrisi[i, j] = round(p * 100, 1)
                    if i > j: ev_kazanir += p
                    elif i == j: beraberlik += p
                    else: dep_kazanir += p
                    if p > max_olasilik:
                        max_olasilik = p
                        en_olasi_skor = (i, j)

            p1, p2, p3, p4 = st.columns(4)
            p1.metric(f"{ev_sec} Kazanır", f"%{ev_kazanir * 100:.1f}")
            p2.metric("Beraberlik", f"%{beraberlik * 100:.1f}")
            p3.metric(f"{dep_sec} Kazanır", f"%{dep_kazanir * 100:.1f}")
            p4.metric("En Olası Skor", f"{en_olasi_skor[0]} - {en_olasi_skor[1]} (%{max_olasilik * 100:.1f})")

            # YENİ: Poisson Skor Olasılık Isı Haritası
            fig_p_hm = px.imshow(
                skor_matrisi,
                x=[str(j) for j in range(6)],
                y=[str(i) for i in range(6)],
                text_auto=True,
                color_continuous_scale="YlOrRd",
                labels=dict(x=f"{dep_sec} Gol", y=f"{ev_sec} Gol", color="Olasılık (%)"),
                title=f"🔥 {ev_sec} vs {dep_sec} — Skor Olasılık Isı Haritası (%)"
            )
            fig_p_hm.update_layout(
                template="plotly_dark", height=380,
                paper_bgcolor="#0e1117", plot_bgcolor="#161b22"
            )
            st.plotly_chart(fig_p_hm, use_container_width=True)
        else:
            st.info("Tahmin için iki farklı takım seç.")

        st.divider()
        secilen_sl_takim = st.selectbox("🔍 Maçlarını Filtrele:", ["Tüm Takımlar"] + takim_listesi)
        if secilen_sl_takim != "Tüm Takımlar":
            sl_df = tum_maclar_df[
                (tum_maclar_df["ev_sahibi"] == secilen_sl_takim) |
                (tum_maclar_df["deplasman"] == secilen_sl_takim)
            ].copy()
        else:
            sl_df = tum_maclar_df.head(15).copy()

        sl_df["etiket"] = sl_df.apply(lambda x: f"{x['tarih']} | {x['ev_sahibi']} {x['skor']} {x['deplasman']}", axis=1)
        secilen_sl_etiket = st.selectbox("🎯 Detaylı analizini görmek istediğin maçı seç:", sl_df["etiket"].tolist())

        if st.button("📊 Maçı Analiz Et", type="primary"):
            s = sl_df[sl_df["etiket"] == secilen_sl_etiket].iloc[0]

            st.subheader(f"⚔️ {s['ev_sahibi']}  {s['skor']}  {s['deplasman']}")
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Toplam Şut", f"{s['ev_sut']} - {s['dep_sut']}")
            k2.metric("İsabetli Şut", f"{s['ev_isabetli']} - {s['dep_isabetli']}")
            k3.metric("Korner", f"{s['ev_korner']} - {s['dep_korner']}")
            k4.metric("Faul", f"{s['ev_faul']} - {s['dep_faul']}")

            etiketler = ["Toplam Şut", "İsabetli Şut", "Korner", "Faul", "Sarı Kart", "Kırmızı Kart"]
            ev_degerler = [s["ev_sut"], s["ev_isabetli"], s["ev_korner"], s["ev_faul"], s["ev_sari"], s["ev_kirmizi"]]
            dep_degerler = [s["dep_sut"], s["dep_isabetli"], s["dep_korner"], s["dep_faul"], s["dep_sari"], s["dep_kirmizi"]]

            fig_plotly = go.Figure()
            fig_plotly.add_trace(go.Bar(y=etiketler, x=ev_degerler, name=s["ev_sahibi"], orientation="h", marker_color="#00d4ff", text=ev_degerler, textposition="outside"))
            fig_plotly.add_trace(go.Bar(y=etiketler, x=dep_degerler, name=s["deplasman"], orientation="h", marker_color="#ff4b4b", text=dep_degerler, textposition="outside"))
            fig_plotly.update_layout(
                barmode="group", template="plotly_dark", height=420,
                title=f"{s['ev_sahibi']} {s['skor']} {s['deplasman']} — İnteraktif Maç Raporu",
                yaxis=dict(autorange="reversed"),
                paper_bgcolor="#0e1117", plot_bgcolor="#161b22"
            )
            st.plotly_chart(fig_plotly, use_container_width=True)

            fig_pdf1, ax = plt.subplots(figsize=(9, 4.5))
            fig_pdf1.patch.set_facecolor("#0e1117"); ax.set_facecolor("#0e1117")
            y = np.arange(len(etiketler)); h = 0.35
            b1 = ax.barh(y - h/2, ev_degerler, h, label=s["ev_sahibi"], color="#00d4ff")
            b2 = ax.barh(y + h/2, dep_degerler, h, label=s["deplasman"], color="#ff4b4b")
            ax.set_yticks(y); ax.set_yticklabels(etiketler, color="white", fontsize=10)
            ax.invert_yaxis(); ax.tick_params(axis="x", colors="white")
            for sp in ["top", "right"]: ax.spines[sp].set_visible(False)
            for sp in ["bottom", "left"]: ax.spines[sp].set_color("#444444")
            ax.bar_label(b1, padding=4, color="white", fmt="%g", fontsize=9)
            ax.bar_label(b2, padding=4, color="white", fmt="%g", fontsize=9)
            ax.legend(facecolor="#1e222b", edgecolor="none", labelcolor="white")
            ax.set_title(f"{s['ev_sahibi']} {s['skor']} {s['deplasman']} — Maç Raporu", color="white", fontsize=12, pad=10)

            fig_pdf2 = radar_grafigi_ciz(ozet_df_lig, s["ev_sahibi"], s["deplasman"])
            tam_pdf = coklu_pdf_yap([fig_pdf1, fig_pdf2])
            plt.close(fig_pdf1); plt.close(fig_pdf2)

            st.download_button(
                label="📚 Tam Maç & Radar Raporunu İndir (2 Sayfa PDF)",
                data=tam_pdf,
                file_name=f"tam_rapor_{s['ev_sahibi']}_{s['deplasman']}.pdf",
                mime="application/pdf"
            )

# --- SEKME 2: ELO & RADAR KIYASLAMA ---
with tab_radar:
    if not tum_maclar_df.empty:
        kronolojik = tum_maclar_df.sort_values("tarih")
        elo_df, elo_gecmis = elo_hesapla(kronolojik, takim_listesi)
        ozet_df = takim_istatistik_ozeti(tum_maclar_df, takim_listesi)

        st.subheader(f"📈 {secilen_lig_adi} Dinamik Elo Güç Sıralaması")
        e_col1, e_col2 = st.columns([1, 1.4])
        with e_col1:
            st.dataframe(elo_df, use_container_width=True, height=390)
        with e_col2:
            varsayilan_takimlar = elo_df["Takım"].head(4).tolist()
            trend_takimlar = st.multiselect(
                "Sezon İçi Elo Trendini Karşılaştır (İnteraktif):",
                takim_listesi,
                default=varsayilan_takimlar
            )
            if trend_takimlar:
                fig_elo = go.Figure()
                for t in trend_takimlar:
                    seri = elo_gecmis[t]
                    fig_elo.add_trace(go.Scatter(x=list(range(len(seri))), y=seri, mode="lines+markers", name=t, marker=dict(size=4)))
                fig_elo.update_layout(
                    template="plotly_dark", height=325,
                    xaxis_title="Maç Sayısı", yaxis_title="Elo Puanı",
                    hovermode="x unified",
                    paper_bgcolor="#0e1117", plot_bgcolor="#161b22",
                    margin=dict(l=20, r=20, t=20, b=20)
                )
                st.plotly_chart(fig_elo, use_container_width=True)

        st.divider()
        st.subheader("🕸️ Takım Profil Kıyaslaması (Radar Grafiği)")
        r_col1, r_col2 = st.columns(2)
        with r_col1:
            r_t1 = st.selectbox("1. Takım (Mavi):", takim_listesi, index=0, key="radar_t1")
        with r_col2:
            r_t2 = st.selectbox("2. Takım (Kırmızı):", takim_listesi, index=1, key="radar_t2")

        if r_t1 != r_t2:
            g_col, t_col = st.columns([1.2, 1])
            with g_col:
                radar_fig = radar_grafigi_ciz(ozet_df, r_t1, r_t2)
                st.pyplot(radar_fig)
                st.download_button(
                    label="📄 Radar Kıyaslamasını PDF İndir",
                    data=grafigi_pdf_yap(radar_fig),
                    file_name=f"radar_{r_t1}_vs_{r_t2}.pdf",
                    mime="application/pdf"
                )
                plt.close(radar_fig)
            with t_col:
                st.markdown("**Maç Başına Ortalama Değerler**")
                kiyas_df = ozet_df.loc[[r_t1, r_t2]].T.round(2)
                st.dataframe(kiyas_df, use_container_width=True)
        else:
            st.info("Kıyaslama için iki farklı takım seç.")

# --- SEKME 3: ML KÜMELEME & MONTE CARLO ---
with tab_ml:
    if not tum_maclar_df.empty:
        ozet_df = takim_istatistik_ozeti(tum_maclar_df, takim_listesi)

        st.subheader(f"🧩 {secilen_lig_adi} Oyun Stili Kümeleme (K-Means + PCA — İnteraktif)")
        k_sayisi = st.slider("Küme Sayısı (K):", min_value=2, max_value=5, value=3)
        kume_df, varyans = kmeans_ve_pca_calistir(ozet_df, k=k_sayisi)

        plot_df = kume_df.reset_index().round(2)
        fig_pca = px.scatter(
            plot_df, x="PC1", y="PC2", color="Küme", text="Takım",
            hover_data=["Gol/Maç", "Yenen Gol/Maç", "Şut/Maç", "İsabetli Şut/Maç", "Korner/Maç", "Faul/Maç"],
            color_discrete_sequence=["#00d4ff", "#ff4b4b", "#00e676", "#ffbe0b", "#c77dff"],
            template="plotly_dark",
            title=f"{secilen_lig_adi} — K-Means (K={k_sayisi}) & PCA Oyun Stili Haritası",
            labels={"PC1": f"PC1 (Varyans: %{varyans[0]*100:.1f})", "PC2": f"PC2 (Varyans: %{varyans[1]*100:.1f})"}
        )
        fig_pca.update_traces(textposition="top center", marker=dict(size=13, line=dict(width=1, color="white")))
        fig_pca.update_layout(height=500, paper_bgcolor="#0e1117", plot_bgcolor="#161b22")
        st.plotly_chart(fig_pca, use_container_width=True)

        st.markdown("**Küme Bazlı Ortalama İstatistik Profilleri**")
        kume_ozet = kume_df.groupby("Küme")[["Gol/Maç", "Yenen Gol/Maç", "Şut/Maç", "İsabetli Şut/Maç", "Korner/Maç", "Faul/Maç"]].mean().round(2)
        st.dataframe(kume_ozet, use_container_width=True)

        st.divider()
        st.subheader(f"🎲 {secilen_lig_adi} Monte Carlo Sezon Simülasyonu")
        n_sim = st.slider("Simülasyon Sayısı:", min_value=1000, max_value=10000, value=5000, step=1000)

        if st.button("🚀 Monte Carlo Simülasyonunu Çalıştır", type="primary"):
            with st.spinner(f"{n_sim:,} sezon simüle ediliyor..."):
                mc_df, mc_mod = monte_carlo_simule_et(tum_maclar_df, takim_listesi, n_sim=n_sim)
            st.caption(f"Simülasyon Modu: **{mc_mod}**")
            st.dataframe(mc_df, use_container_width=True)

            c_mc1, c_mc2 = st.columns(2)
            with c_mc1:
                fig_s = px.bar(mc_df.head(6), x="Takım", y="Şampiyonluk (%)", text="Şampiyonluk (%)", template="plotly_dark", title="🏆 Şampiyonluk Olasılıkları (%)")
                fig_s.update_traces(marker_color="#00d4ff", textposition="outside")
                fig_s.update_layout(paper_bgcolor="#0e1117", plot_bgcolor="#161b22", height=350)
                st.plotly_chart(fig_s, use_container_width=True)
            with c_mc2:
                risk_df = mc_df.sort_values("Küme Düşme (%)", ascending=False).head(6)
                fig_r = px.bar(risk_df, x="Takım", y="Küme Düşme (%)", text="Küme Düşme (%)", template="plotly_dark", title="⬇️ Küme Düşme Riski (%)")
                fig_r.update_traces(marker_color="#ff4b4b", textposition="outside")
                fig_r.update_layout(paper_bgcolor="#0e1117", plot_bgcolor="#161b22", height=350)
                st.plotly_chart(fig_r, use_container_width=True)

# --- SEKME 4: Z-SCORE & ANOMALİ ANALİZİ ---
with tab_zscore:
    if not tum_maclar_df.empty:
        kronolojik = tum_maclar_df.sort_values("tarih")
        ozet_df = takim_istatistik_ozeti(tum_maclar_df, takim_listesi)
        puan_df = puan_durumu_hesapla(kronolojik, takim_listesi)
        z_df = zscore_hesapla(ozet_df)

        # 1. Takım Z-Score Profil Kartı
        st.subheader(f"📐 {secilen_lig_adi} Takım Z-Score Profil Kartı (Lig Ortalamasından Sapma)")
        st.caption("Z-Score = (Takım Değeri − Lig Ortalaması) / Standart Sapma. Savunma ve Disiplin ters çevrildiği için pozitif (+σ) her zaman daha iyi performansı gösterir.")

        secilen_z_takim = st.selectbox("Profilini İncele:", takim_listesi, index=0, key="z_takim_sec")
        metrik_kolonlari = ["Hücum (Gol)", "Savunma", "Şut Hacmi", "Şut İsabeti", "Baskı (Korner)", "Disiplin"]
        takim_z = z_df.loc[secilen_z_takim, metrik_kolonlari]
        bilesik_z = float(z_df.loc[secilen_z_takim, "Bileşik Z-Score"])

        zc1, zc2, zc3 = st.columns(3)
        en_guclu = takim_z.idxmax()
        en_zayif = takim_z.idxmin()
        zc1.metric("Bileşik Güç Z-Score", f"{bilesik_z:+.2f} σ")
        zc2.metric("En Güçlü Yön", f"{en_guclu} ({takim_z[en_guclu]:+.2f} σ)")
        zc3.metric("En Zayıf Yön", f"{en_zayif} ({takim_z[en_zayif]:+.2f} σ)")

        renk_listesi = ["#00e676" if v >= 0 else "#ff4b4b" for v in takim_z.values]
        fig_z_bar = go.Figure(go.Bar(
            x=takim_z.values,
            y=metrik_kolonlari,
            orientation="h",
            marker_color=renk_listesi,
            text=[f"{v:+.2f}σ" for v in takim_z.values],
            textposition="outside"
        ))
        fig_z_bar.add_vline(x=0, line_color="white", line_width=1.2)
        fig_z_bar.add_vline(x=1, line_color="#00e676", line_dash="dash", line_width=0.8)
        fig_z_bar.add_vline(x=-1, line_color="#ff4b4b", line_dash="dash", line_width=0.8)
        fig_z_bar.update_layout(
            template="plotly_dark", height=380,
            title=f"{secilen_z_takim} — Lig Ortalamasına Göre Z-Score Dağılımı",
            xaxis_title="Standart Sapma (σ)",
            yaxis=dict(autorange="reversed"),
            paper_bgcolor="#0e1117", plot_bgcolor="#161b22"
        )
        st.plotly_chart(fig_z_bar, use_container_width=True)

        st.divider()

        # YENİ: Lig Geneli Z-Score Performans Isı Haritası
        st.subheader(f"🔥 {secilen_lig_adi} Lig Geneli Z-Score Isı Haritası")
        z_sirali = z_df.sort_values("Bileşik Z-Score", ascending=False)[metrik_kolonlari].round(2)
        fig_z_hm = px.imshow(
            z_sirali,
            text_auto=True,
            color_continuous_scale="RdYlGn",
            zmin=-2.2, zmax=2.2,
            aspect="auto",
            labels=dict(x="Metrik", y="Takım", color="Z-Score (σ)"),
            title="Tüm Takımların Lig Ortalamasına Göre Performans Isı Haritası"
        )
        fig_z_hm.update_layout(
            template="plotly_dark", height=max(480, len(z_sirali) * 28),
            paper_bgcolor="#0e1117", plot_bgcolor="#161b22"
        )
        st.plotly_chart(fig_z_hm, use_container_width=True)

        st.divider()

        # 2. Bileşik Z-Score Güç Endeksi vs. Puan Sıralaması
        st.subheader("⚖️ Bileşik Z-Score Güç Endeksi vs. Gerçek Puan Sıralaması")
        z_sira_df = z_df[["Bileşik Z-Score"]].sort_values("Bileşik Z-Score", ascending=False).reset_index()
        z_sira_df["Z-Score Sırası"] = z_sira_df.index + 1

        puan_sira_df = puan_df[["Takım", "Puan"]].copy()
        puan_sira_df["Puan Sırası"] = puan_sira_df.index

        kiyas_z = pd.merge(puan_sira_df, z_sira_df, on="Takım")
        kiyas_z["Bileşik Z-Score"] = kiyas_z["Bileşik Z-Score"].round(2)
        kiyas_z["Sıra Farkı"] = kiyas_z["Z-Score Sırası"] - kiyas_z["Puan Sırası"]
        kiyas_z["Durum"] = kiyas_z["Sıra Farkı"].apply(
            lambda f: "🔥 Overperforming" if f >= 3 else ("❄️ Şanssız / Underperforming" if f <= -3 else "⚖️ Dengeli")
        )

        zk1, zk2 = st.columns([1.1, 1.3])
        with zk1:
            st.dataframe(
                kiyas_z[["Takım", "Puan", "Puan Sırası", "Bileşik Z-Score", "Z-Score Sırası", "Durum"]],
                use_container_width=True, height=400, hide_index=True
            )
        with zk2:
            fig_z_sc = px.scatter(
                kiyas_z, x="Bileşik Z-Score", y="Puan", text="Takım", color="Durum",
                color_discrete_map={
                    "🔥 Overperforming": "#00e676",
                    "❄️ Şanssız / Underperforming": "#ff4b4b",
                    "⚖️ Dengeli": "#00d4ff"
                },
                template="plotly_dark",
                title="İstatistiksel Güç (Z-Score) vs. Gerçek Puan"
            )
            fig_z_sc.update_traces(textposition="top center", marker=dict(size=12, line=dict(width=1, color="white")))
            fig_z_sc.add_vline(x=0, line_color="#555", line_dash="dash")
            fig_z_sc.update_layout(height=400, paper_bgcolor="#0e1117", plot_bgcolor="#161b22")
            st.plotly_chart(fig_z_sc, use_container_width=True)

        st.divider()

        # 3. Aykırı Maç Tespiti (Outlier / Anomaly Detection)
        st.subheader("🚨 Aykırı Maç Tespiti (Outlier / Anomaly Detection)")
        z_esik = st.slider("Anomali Eşiği (|Z-Score| ≥):", min_value=1.5, max_value=3.0, value=2.0, step=0.1)
        aykiri_df = aykiri_maclari_bul(tum_maclar_df, esik=z_esik)
        st.caption(f"Toplam **{len(aykiri_df)}** adet istatistiksel olarak sıra dışı maç tespit edildi (|Z| ≥ {z_esik:.1f}σ).")
        st.dataframe(aykiri_df, use_container_width=True, hide_index=True)

# --- SEKME 5: EURO 2024 ---
with tab_euro:
    st.markdown("Euro 2024 verileriyle rakip analiz, minimum riskli hücum koridoru, pas ağı, xG şut haritası, **aksiyon ısı haritası** ve **3 sayfalık Tam Scout PDF Raporu**.")

    takimlar = ["Austria", "Turkey", "Spain", "Germany", "France", "England", "Netherlands", "Portugal"]
    secilen_takim = st.selectbox("Takip Edilecek Rakip Takım:", takimlar)

    if st.button("Euro 2024 Analizini Başlat", type="primary"):
        with st.spinner(f"{secilen_takim} verileri hesaplanıyor..."):
            cevap = euro2024_takim_takip(secilen_takim)
            if "hata" in cevap:
                st.error(cevap["hata"])
            else:
                st.session_state["takim_verisi"] = cevap
                st.session_state["aktif_takim"] = secilen_takim

    if "takim_verisi" in st.session_state:
        cevap = st.session_state["takim_verisi"]
        aktif_takim = st.session_state["aktif_takim"]
        df = pd.DataFrame(cevap["mac_bazli_takip"])
        df["mac_etiketi"] = [f"{i+1:02d}. {r} ({t})" for i, (r, t) in enumerate(zip(df["rakip"], df["tarih"]))]

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Toplam Maç", cevap["toplam_mac"])
        col2.metric("Ortalama xG", f"{df['xg'].mean():.2f}")
        col3.metric("Ortalama Pas %", f"%{df['pas_basari_orani'].mean():.1f}")
        col4.metric("Ortalama Pres", f"{df['baski_sayisi'].mean():.0f}")

        st.divider()
        secilen_mac_etiketi = st.selectbox("🎯 Analiz etmek istediğin maçı seç:", df["mac_etiketi"].tolist(), index=len(df) - 1)
        secilen_mac = df[df["mac_etiketi"] == secilen_mac_etiketi].iloc[0]

        with st.spinner(f"{secilen_mac['rakip']} maçı için saha, pas ağı, xG ve ısı haritası hesaplanıyor..."):
            detay = euro2024_mac_detay_analiz(int(secilen_mac["match_id"]), aktif_takim)

        fig_pres = euro_pres_fig_olustur(detay, aktif_takim, secilen_mac["rakip"])
        fig_pas_pdf = euro_pas_fig_olustur(detay, aktif_takim, secilen_mac["rakip"], min_pas=3)
        fig_sut, toplam_sut, toplam_gol, toplam_xg = euro_sut_fig_olustur(detay, aktif_takim, secilen_mac["rakip"])

        tam_scout_pdf = coklu_pdf_yap([fig_pres, fig_pas_pdf, fig_sut])
        st.download_button(
            label=f"📚 {aktif_takim} vs {secilen_mac['rakip']} — Tam Scout Dosyasını İndir (3 Sayfa PDF)",
            data=tam_scout_pdf,
            file_name=f"tam_scout_{aktif_takim}_vs_{secilen_mac['rakip']}.pdf",
            mime="application/pdf",
            type="primary"
        )

        sub_pres, sub_pas, sub_sut, sub_isi = st.tabs([
            "🛡️ Pres & Optimum Rota",
            "🕸️ Pas Ağı (Pass Network)",
            "🎯 xG Şut Haritası (Shot Map)",
            "🔥 Saha Isı Haritası (Heatmap)"
        ])

        with sub_pres:
            rota_metni = " ➔ ".join(detay["onerilen_hucum_rotasi"])
            st.success(f"**Önerilen Minimum Riskli Hücum Rotası:** {rota_metni}")
            st.info(f"Bu koridordaki toplam rakip pres riski: **{detay['toplam_pres_riski']} pres**")
            st.pyplot(fig_pres)

            st.divider()
            st.subheader(f"🏅 {aktif_takim} Maç İçi Oyuncu Liderleri (vs {secilen_mac['rakip']})")
            o_col1, o_col2 = st.columns(2)
            with o_col1:
                pres_df = pd.DataFrame(list(detay["pres_liderleri"].items()), columns=["Oyuncu", "Pres"])
                fig_op = px.bar(pres_df, x="Pres", y="Oyuncu", orientation="h", template="plotly_dark", title="🔥 En Çok Pres Yapan 5 Oyuncu")
                fig_op.update_traces(marker_color="#ff4b4b")
                fig_op.update_layout(yaxis=dict(autorange="reversed"), paper_bgcolor="#0e1117", plot_bgcolor="#161b22", height=300)
                st.plotly_chart(fig_op, use_container_width=True)
            with o_col2:
                pas_df = pd.DataFrame(list(detay["pas_liderleri"].items()), columns=["Oyuncu", "Pas"])
                fig_opas = px.bar(pas_df, x="Pas", y="Oyuncu", orientation="h", template="plotly_dark", title="🎯 En Çok Pas Yapan 5 Oyuncu")
                fig_opas.update_traces(marker_color="#00d4ff")
                fig_opas.update_layout(yaxis=dict(autorange="reversed"), paper_bgcolor="#0e1117", plot_bgcolor="#161b22", height=300)
                st.plotly_chart(fig_opas, use_container_width=True)

        with sub_pas:
            min_pas = st.slider("Minimum Pas Bağlantısı Filtresi:", min_value=2, max_value=10, value=3)
            fig_pas_goster = euro_pas_fig_olustur(detay, aktif_takim, secilen_mac["rakip"], min_pas=min_pas)
            if fig_pas_goster is not None:
                st.pyplot(fig_pas_goster)
                plt.close(fig_pas_goster)
            else:
                st.warning("Bu maç için pas ağı verisi bulunamadı.")

        with sub_sut:
            if fig_sut is not None:
                s1, s2, s3, s4 = st.columns(4)
                s1.metric("Toplam Şut", toplam_sut)
                s2.metric("Gol", toplam_gol)
                s3.metric("Toplam xG", f"{toplam_xg:.2f}")
                s4.metric("Şut Başına xG", f"{(toplam_xg / toplam_sut):.2f}")
                st.pyplot(fig_sut)
            else:
                st.warning("Bu maç için şut verisi bulunamadı.")

        with sub_isi:
            aksiyon_df = pd.DataFrame(detay["aksiyonlar"])
            if not aksiyon_df.empty:
                oyuncu_listesi = ["Tüm Takım"] + sorted(aksiyon_df["oyuncu"].unique().tolist())
                secilen_oyuncu = st.selectbox("🔥 Isı Haritası İçin Oyuncu veya Takım Seç:", oyuncu_listesi)
                if secilen_oyuncu == "Tüm Takım":
                    filtre_aksiyon = aksiyon_df
                    baslik = f"{aktif_takim} vs {secilen_mac['rakip']} — Takım Aksiyon Isı Haritası"
                else:
                    filtre_aksiyon = aksiyon_df[aksiyon_df["oyuncu"] == secilen_oyuncu]
                    baslik = f"{secilen_oyuncu} ({aktif_takim}) — Saha Aksiyon Isı Haritası"

                fig_hm = euro_isi_haritasi_olustur(filtre_aksiyon, baslik)
                st.pyplot(fig_hm)
                st.download_button(
                    label="📄 Isı Haritasını PDF İndir",
                    data=grafigi_pdf_yap(fig_hm),
                    file_name=f"isi_haritasi_{secilen_oyuncu.replace(' ', '_')}.pdf",
                    mime="application/pdf"
                )
                plt.close(fig_hm)
            else:
                st.warning("Bu maç için aksiyon verisi bulunamadı.")

        plt.close(fig_pres)
        if fig_pas_pdf is not None: plt.close(fig_pas_pdf)
        if fig_sut is not None: plt.close(fig_sut)

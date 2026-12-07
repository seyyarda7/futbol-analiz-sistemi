import io
import math
import streamlit as st
import requests
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from mplsoccer import Pitch
from statsbombpy import sb

st.set_page_config(page_title="Otomatik Futbol Rakip Takip", layout="wide")
st.title("⚽ Otomatik Futbol Rakip Takip & Optimizasyon Sistemi")

# ==========================================
# SABİTLER (LİGLER & SEZONLAR)
# ==========================================
LIGLER = {
    "🇹🇷 Süper Lig": "T1",
    "🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier Lig": "E0",
    "🇪🇸 La Liga": "SP1",
    "🇮🇹 Serie A": "I1",
    "🇩🇪 Bundesliga": "D1",
}

SEZONLAR = {
    "2024-25": "2425",
    "2023-24": "2324",
}

# ==========================================
# YARDIMCI & VERİ ÇEKME FONKSİYONLARI (CACHE)
# ==========================================
def poisson_olasilik(k, lam):
    return (lam ** k) * math.exp(-lam) / math.factorial(k)

def grafigi_pdf_yap(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="pdf", bbox_inches="tight", facecolor=fig.get_facecolor())
    buf.seek(0)
    return buf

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

def elo_hesapla(kronolojik_df: pd.DataFrame, takim_listesi: list):
    elo = {t: 1500.0 for t in takim_listesi}
    gecmis = {t: [1500.0] for t in takim_listesi}
    k_faktor = 25.0
    ev_avantaji = 60.0

    for _, r in kronolojik_df.iterrows():
        ev, dep = r["ev_sahibi"], r["deplasman"]
        eg, dg = r["ev_gol"], r["dep_gol"]

        beklenen_ev = 1.0 / (1.0 + 10.0 ** ((elo[dep] - (elo[ev] + ev_avantaji)) / 400.0))
        if eg > dg:
            skor_ev = 1.0
        elif eg < dg:
            skor_ev = 0.0
        else:
            skor_ev = 0.5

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
def euro2024_optimizasyon_ve_oyuncular(match_id: int, rakip_takim: str):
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

    return {
        "toplam_pres_riski": toplam_risk,
        "onerilen_hucum_rotasi": rota_bolgeleri,
        "optimum_satirlar": optimum_satirlar,
        "pres_matrisi": pres_matrisi.tolist(),
        "pres_liderleri": pres_liderleri,
        "pas_liderleri": pas_liderleri
    }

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
tab_lig, tab_radar, tab_euro = st.tabs([
    f"{secilen_lig_adi} (Puan, Tahmin & Maç)",
    "📈 Elo Güç Sıralaması & Radar Kıyaslama",
    "🇪🇺 Euro 2024 (Saha, Oyuncu & PDF)"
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

        with st.expander(f"🏆 {secilen_lig_adi} Puan Durumu & Son 5 Maç Formu", expanded=True):
            tablo = {t: {"O": 0, "G": 0, "B": 0, "M": 0, "AG": 0, "YG": 0, "P": 0, "Form": []} for t in takim_listesi}
            for _, r in kronolojik.iterrows():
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
            for i in range(6):
                for j in range(6):
                    p = poisson_olasilik(i, beklenen_ev) * poisson_olasilik(j, beklenen_dep)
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

            fig, ax = plt.subplots(figsize=(9, 4.5))
            fig.patch.set_facecolor("#0e1117")
            ax.set_facecolor("#0e1117")
            y = np.arange(len(etiketler))
            h = 0.35
            bar1 = ax.barh(y - h/2, ev_degerler, h, label=s["ev_sahibi"], color="#00d4ff")
            bar2 = ax.barh(y + h/2, dep_degerler, h, label=s["deplasman"], color="#ff4b4b")
            ax.set_yticks(y); ax.set_yticklabels(etiketler, color="white", fontsize=10)
            ax.invert_yaxis(); ax.tick_params(axis="x", colors="white")
            for sp in ["top", "right"]: ax.spines[sp].set_visible(False)
            for sp in ["bottom", "left"]: ax.spines[sp].set_color("#444444")
            ax.bar_label(bar1, padding=4, color="white", fmt="%g", fontsize=9)
            ax.bar_label(bar2, padding=4, color="white", fmt="%g", fontsize=9)
            ax.legend(facecolor="#1e222b", edgecolor="none", labelcolor="white")
            ax.set_title(f"{s['ev_sahibi']} {s['skor']} {s['deplasman']} — Maç Raporu", color="white", fontsize=12, pad=10)
            st.pyplot(fig)

            st.download_button(
                label="📄 Bu Maçın Raporunu PDF İndir",
                data=grafigi_pdf_yap(fig),
                file_name=f"mac_raporu_{s['ev_sahibi']}_{s['deplasman']}.pdf",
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
            st.dataframe(elo_df, use_container_width=True, height=380)
        with e_col2:
            varsayilan_takimlar = elo_df["Takım"].head(4).tolist()
            trend_takimlar = st.multiselect(
                "Sezon İçi Elo Trendini Karşılaştır:",
                takim_listesi,
                default=varsayilan_takimlar
            )
            if trend_takimlar:
                max_mac = max(len(elo_gecmis[t]) for t in trend_takimlar)
                trend_data = {}
                for t in trend_takimlar:
                    seri = elo_gecmis[t]
                    trend_data[t] = seri + [None] * (max_mac - len(seri))
                trend_df = pd.DataFrame(trend_data)
                trend_df.index.name = "Maç Sayısı"
                st.line_chart(trend_df, height=310)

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
            with t_col:
                st.markdown("**Maç Başına Ortalama Değerler**")
                kiyas_df = ozet_df.loc[[r_t1, r_t2]].T.round(2)
                st.dataframe(kiyas_df, use_container_width=True)
        else:
            st.info("Kıyaslama için iki farklı takım seç.")

# --- SEKME 3: EURO 2024 ---
with tab_euro:
    st.markdown("Euro 2024 verileriyle rakip analiz, minimum riskli hücum koridoru ve oyuncu liderleri.")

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
        st.subheader("🎯 Maç Bazlı Saha Haritası & Oyuncu Liderleri")
        secilen_mac_etiketi = st.selectbox("Analiz etmek istediğin maçı seç:", df["mac_etiketi"].tolist(), index=len(df) - 1)
        secilen_mac = df[df["mac_etiketi"] == secilen_mac_etiketi].iloc[0]

        with st.spinner(f"{secilen_mac['rakip']} maçı için saha ve oyuncu verileri hesaplanıyor..."):
            detay = euro2024_optimizasyon_ve_oyuncular(int(secilen_mac["match_id"]), aktif_takim)

        rota_metni = " ➔ ".join(detay["onerilen_hucum_rotasi"])
        st.success(f"**Önerilen Minimum Riskli Hücum Rotası:** {rota_metni}")
        st.info(f"Bu koridordaki toplam rakip pres riski: **{detay['toplam_pres_riski']} pres**")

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
        ax.set_title(f"{aktif_takim} vs {secilen_mac['rakip']} — Pres & Optimum Rota (Risk: {detay['toplam_pres_riski']})", color="white", fontsize=12, pad=12)
        st.pyplot(fig)

        st.download_button(
            label="📄 Saha Scout Raporunu PDF İndir",
            data=grafigi_pdf_yap(fig),
            file_name=f"scout_{aktif_takim}_vs_{secilen_mac['rakip']}.pdf",
            mime="application/pdf"
        )

        st.divider()
        st.subheader(f"🏅 {aktif_takim} Maç İçi Oyuncu Liderleri (vs {secilen_mac['rakip']})")
        o_col1, o_col2 = st.columns(2)
        with o_col1:
            st.markdown("**🔥 En Çok Pres Yapan 5 Oyuncu**")
            pres_df = pd.DataFrame(list(detay["pres_liderleri"].items()), columns=["Oyuncu", "Pres"])
            st.bar_chart(pres_df.set_index("Oyuncu"), color="#ff4b4b")
        with o_col2:
            st.markdown("**🎯 En Çok Pas Yapan 5 Oyuncu**")
            pas_df = pd.DataFrame(list(detay["pas_liderleri"].items()), columns=["Oyuncu", "Pas"])
            st.bar_chart(pas_df.set_index("Oyuncu"), color="#00d4ff")
        with o_col2:
            st.markdown("**🎯 En Çok Pas Yapan 5 Oyuncu**")
            pas_df = pd.DataFrame(list(detay["pas_liderleri"].items()), columns=["Oyuncu", "Pas"])
            st.bar_chart(pas_df.set_index("Oyuncu"), color="#00d4ff")

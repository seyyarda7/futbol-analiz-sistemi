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

# --- GÜVENLİ API ANAHTARI OKUMA ---
try:
    API_FOOTBALL_KEY = st.secrets["API_FOOTBALL_KEY"]
except Exception:
    API_FOOTBALL_KEY = ""
API_FOOTBALL_HEADERS = {"x-apisports-key": API_FOOTBALL_KEY}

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

@st.cache_data(ttl=3600)
def superlig_maclari_getir():
    if not API_FOOTBALL_KEY:
        return {"hata": "API_FOOTBALL_KEY bulunamadı! Streamlit Secrets ayarını kontrol et."}
    url = "https://v3.football.api-sports.io/fixtures"
    params = {"league": 203, "season": 2024}
    cevap = requests.get(url, headers=API_FOOTBALL_HEADERS, params=params).json()
    if cevap.get("errors"):
        return {"hata": str(cevap["errors"])}

    maclar = []
    for m in cevap.get("response", []):
        if m["fixture"]["status"]["short"] == "FT":
            maclar.append({
                "fixture_id": m["fixture"]["id"],
                "tarih": m["fixture"]["date"][:10],
                "ev_sahibi": m["teams"]["home"]["name"],
                "deplasman": m["teams"]["away"]["name"],
                "ev_gol": m["goals"]["home"],
                "dep_gol": m["goals"]["away"],
                "skor": f"{m['goals']['home']} - {m['goals']['away']}",
                "durum": m["fixture"]["status"]["short"]
            })
    maclar.sort(key=lambda x: x["tarih"], reverse=True)
    return {"maclar": maclar}

@st.cache_data(ttl=3600)
def superlig_mac_istatistik_getir(fixture_id: int):
    url = "https://v3.football.api-sports.io/fixtures/statistics"
    params = {"fixture": fixture_id}
    cevap = requests.get(url, headers=API_FOOTBALL_HEADERS, params=params).json()
    if cevap.get("errors"):
        return {"hata": str(cevap["errors"])}

    sonuc = []
    for takim_veri in cevap.get("response", []):
        takim_adi = takim_veri["team"]["name"]
        istatistikler = {item["type"]: item["value"] for item in takim_veri["statistics"]}
        sonuc.append({"takim": takim_adi, "istatistikler": istatistikler})
    return {"detay": sonuc}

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

    # 5x6 Pres Matrisi
    pres_events = t_ev[t_ev["type"] == "Pressure"].dropna(subset=["location"])
    pres_matrisi = np.zeros((5, 6), dtype=int)
    for loc in pres_events["location"]:
        x, y = loc[0], loc[1]
        c = min(5, max(0, int(x // 20)))
        r = min(4, max(0, int(y // 16)))
        pres_matrisi[r, c] += 1

    # Dinamik Programlama ile Minimum Riskli Hücum Rotası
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
# ARAYÜZ SEKMELERİ
# ==========================================
tab_sl, tab_euro = st.tabs(["🇹🇷 Süper Lig (Puan Durumu, Tahmin & Maç Analizi)", "🇪🇺 Euro 2024 (Saha, Oyuncu & PDF)"])

# --- SEKME 1: SÜPER LİG ---
with tab_sl:
    st.markdown("Süper Lig 2024-25 sezonu canlı puan durumu, Poisson skor tahmini ve maç istatistikleri.")

    if st.button("🔄 Süper Lig Verilerini Yükle / Yenile", type="primary"):
        with st.spinner("Süper Lig sezon verileri çekiliyor..."):
            sl_cevap = superlig_maclari_getir()
            if "hata" in sl_cevap:
                st.error(f"API Hatası: {sl_cevap['hata']}")
            else:
                st.session_state["sl_maclar"] = sl_cevap["maclar"]

    if "sl_maclar" in st.session_state and len(st.session_state["sl_maclar"]) > 0:
        tum_maclar_df = pd.DataFrame(st.session_state["sl_maclar"])
        takim_listesi = sorted(list(set(tum_maclar_df["ev_sahibi"]).union(set(tum_maclar_df["deplasman"]))))

        with st.expander("🏆 Süper Lig Puan Durumu & Son 5 Maç Formu", expanded=True):
            kronolojik = tum_maclar_df.sort_values("tarih")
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
            secilen_satir = sl_df[sl_df["etiket"] == secilen_sl_etiket].iloc[0]
            with st.spinner("Maç istatistikleri çekiliyor..."):
                detay_cevap = superlig_mac_istatistik_getir(int(secilen_satir["fixture_id"]))

            if "hata" in detay_cevap:
                st.error(detay_cevap["hata"])
            elif len(detay_cevap.get("detay", [])) == 2:
                ev, dep = detay_cevap["detay"][0], detay_cevap["detay"][1]
                ev_ist, dep_ist = ev["istatistikler"], dep["istatistikler"]

                st.subheader(f"⚔️ {ev['takim']}  {secilen_satir['skor']}  {dep['takim']}")
                k1, k2, k3, k4 = st.columns(4)
                k1.metric("Topla Oynama", f"{ev_ist.get('Ball Possession', '-')} / {dep_ist.get('Ball Possession', '-')}")
                k2.metric("Toplam Şut", f"{ev_ist.get('Total Shots', 0)} - {dep_ist.get('Total Shots', 0)}")
                k3.metric("İsabetli Şut", f"{ev_ist.get('Shots on Goal', 0)} - {dep_ist.get('Shots on Goal', 0)}")
                k4.metric("Pas İsabeti", f"{ev_ist.get('Passes %', '-')} / {dep_ist.get('Passes %', '-')}")

                def sayi_yap(val):
                    return 0 if val is None else float(str(val).replace("%", "").strip())

                grafik_metrikleri = [
                    ("Total Shots", "Toplam Şut"), ("Shots on Goal", "İsabetli Şut"),
                    ("Shots insidebox", "Ceza Sahası İçi Şut"), ("Corner Kicks", "Korner"),
                    ("Fouls", "Faul"), ("Goalkeeper Saves", "Kaleci Kurtarışı")
                ]
                etiketler = [tr for _, tr in grafik_metrikleri]
                ev_degerler = [sayi_yap(ev_ist.get(en, 0)) for en, _ in grafik_metrikleri]
                dep_degerler = [sayi_yap(dep_ist.get(en, 0)) for en, _ in grafik_metrikleri]

                fig, ax = plt.subplots(figsize=(9, 4.5))
                fig.patch.set_facecolor("#0e1117")
                ax.set_facecolor("#0e1117")
                y = np.arange(len(etiketler))
                h = 0.35
                bar1 = ax.barh(y - h/2, ev_degerler, h, label=ev["takim"], color="#00d4ff")
                bar2 = ax.barh(y + h/2, dep_degerler, h, label=dep["takim"], color="#ff4b4b")
                ax.set_yticks(y); ax.set_yticklabels(etiketler, color="white", fontsize=10)
                ax.invert_yaxis(); ax.tick_params(axis="x", colors="white")
                for s in ["top", "right"]: ax.spines[s].set_visible(False)
                for s in ["bottom", "left"]: ax.spines[s].set_color("#444444")
                ax.bar_label(bar1, padding=4, color="white", fmt="%g", fontsize=9)
                ax.bar_label(bar2, padding=4, color="white", fmt="%g", fontsize=9)
                ax.legend(facecolor="#1e222b", edgecolor="none", labelcolor="white")
                ax.set_title(f"{ev['takim']} {secilen_satir['skor']} {dep['takim']} — Maç Raporu", color="white", fontsize=12, pad=10)
                st.pyplot(fig)

                st.download_button(
                    label="📄 Bu Maçın Raporunu PDF İndir",
                    data=grafigi_pdf_yap(fig),
                    file_name=f"superlig_{ev['takim']}_{dep['takim']}.pdf",
                    mime="application/pdf"
                )
            else:
                st.warning("Bu maç için henüz detaylı istatistik verisi girilmemiş.")

# --- SEKME 2: EURO 2024 ---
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
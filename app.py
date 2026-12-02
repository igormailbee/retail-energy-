import io
import json
import urllib.request
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
from engine import load_profile_from_file, calculate_all, simulate_bess_scenarios, simulate_gpu_scenarios

st.set_page_config(
    page_title="ЭнергоКалькулятор — Челябинская область",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Мягкий скандинавский финтех-стиль без резких контрастов
st.markdown("""
<style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header[data-testid="stHeader"] {background: transparent;}

    /* Основной спокойный фон страницы */
    .stApp {
        background-color: #F6F7F9;
        color: #1E293B;
    }

    /* Боковая панель в мягком серо-жемчужном тоне */
    section[data-testid="stSidebar"] {
        background-color: #EEF1F5;
        border-right: 1px solid #E2E8F0;
    }

    .block-container {
        padding-top: 1.4rem;
        padding-bottom: 2.5rem;
        max-width: 1280px;
    }

    /* Спокойная матовая шапка без кричащих градиентов */
    .hero-box {
        background: linear-gradient(135deg, #E8EEF3 0%, #DFE7EE 100%);
        border: 1px solid #D0DCE5;
        padding: 1.4rem 1.8rem;
        border-radius: 14px;
        margin-bottom: 1.4rem;
    }
    .hero-title {
        font-size: 1.55rem;
        font-weight: 700;
        color: #1E293B;
        margin: 0 0 0.3rem 0;
        letter-spacing: -0.015em;
    }
    .hero-sub {
        font-size: 0.92rem;
        color: #475569;
        margin: 0;
    }

    /* Карточки ключевых показателей (KPI) */
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        padding: 0.95rem 1.15rem;
        border-radius: 12px;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.03);
    }
    div[data-testid="stMetricLabel"] {
        font-size: 0.82rem;
        color: #64748B;
        font-weight: 500;
    }
    div[data-testid="stMetricValue"] {
        font-size: 1.45rem;
        color: #1E293B;
        font-weight: 600;
    }

    /* Вкладки в виде аккуратных пилюль */
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        background-color: #ECEFF3;
        padding: 5px;
        border-radius: 10px;
        border: 1px solid #E2E8F0;
    }
    .stTabs [data-baseweb="tab"] {
        height: 38px;
        border-radius: 7px;
        padding: 0 16px;
        color: #475569;
        font-weight: 500;
        background-color: transparent;
        border: none;
    }
    .stTabs [aria-selected="true"] {
        background-color: #FFFFFF !important;
        color: #1E293B !important;
        font-weight: 600;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.06);
    }

    /* Мягкие плашки уведомлений */
    div[data-testid="stAlert"] {
        background-color: #EDF4F2;
        color: #2C4A42;
        border: 1px solid #CFE0DB;
        border-radius: 10px;
    }

    /* Плашка расчётного эффекта внутри карточки СНЭЭ */
    .bess-badge {
        background-color: #F1F5F9;
        border: 1px solid #E2E8F0;
        color: #334155;
        padding: 0.45rem 0.75rem;
        border-radius: 8px;
        font-size: 0.86rem;
        margin-bottom: 0.75rem;
    }

    /* Кнопки в спокойном серо-синем цвете */
    .stDownloadButton > button, .stButton > button {
        background-color: #4A6B82;
        color: #FFFFFF;
        border-radius: 8px;
        padding: 0.5rem 1.15rem;
        font-weight: 500;
        border: none;
        transition: background-color 0.2s ease;
    }
    .stDownloadButton > button:hover, .stButton > button:hover {
        background-color: #3B5669;
        color: #FFFFFF;
    }
</style>
""", unsafe_allow_html=True)

st.markdown("""
<div class="hero-box">
    <div class="hero-title">⚡ Калькулятор стоимости электроэнергии и СНЭЭ</div>
    <div class="hero-sub">Челябинская область (ООО «Уралэнергосбыт») • Расчёт по ПП РФ № 442 (без НДС) • Октябрь 2026 г.</div>
</div>
""", unsafe_allow_html=True)

with st.sidebar:
    st.markdown("#### ⚙️ Параметры объекта")
    voltage = st.selectbox("Уровень напряжения", ["ВН", "СН1", "СН2", "НН"], index=2)
    power_label = st.selectbox(
        "Диапазон максимальной мощности",
        ["Менее 670 кВт (доступны 1–4 ЦК)", "От 670 кВт до 10 МВт (3–4 ЦК)", "Не менее 10 МВт (3–4 ЦК)"],
        index=1
    )
    power_map = {
        "Менее 670 кВт (доступны 1–4 ЦК)": "less_670",
        "От 670 кВт до 10 МВт (3–4 ЦК)": "670_10mw",
        "Не менее 10 МВт (3–4 ЦК)": "more_10mw"
    }
    power_group = power_map[power_label]

    if power_group == "less_670" and voltage != "ВН":
        ck_options = ["Авто (оптимальная)", "1 ЦК", "2 ЦК (3 зоны)", "2 ЦК (2 зоны)", "3 ЦК", "4 ЦК"]
    else:
        ck_options = ["Авто (оптимальная)", "3 ЦК", "4 ЦК"]
    selected_ck = st.selectbox("Ценовая категория (ЦК)", ck_options, index=0)

    peak_mode = st.radio(
        "Методика мощности для 3 ЦК:",
        ["Фактический час пика СО ЕЭС (ПП 442)", "Максимум в часы 8–21 ч. (сверка с КП)"],
        index=0
    )

    st.divider()
    st.markdown("#### 📂 Почасовой профиль")
    uploaded = st.file_uploader("Excel (.xlsx) или XML-макет 80020", type=["xlsx", "xls", "xml"])
    use_demo = st.checkbox("Тестовый профиль (Октябрь 2026)", value=(uploaded is None))


prof_kwh = None
if uploaded is not None:
    prof_kwh = load_profile_from_file(uploaded, uploaded.name)
elif use_demo:
    prof_kwh = load_profile_from_file("tariffs/почасовки_октябрь 2026_профиль noname.xlsx", "demo.xlsx")

if prof_kwh is not None:
    data = calculate_all(prof_kwh, voltage, power_group)

    if peak_mode.startswith("Максимум"):
        p_alt_kw = round(data["p_net_kw"])
        delta_kw = p_alt_kw - data["p_opt_kw"]
        cap_rate_kw = 1214.72528
        for item in data["results"]:
            if item["category"].startswith("3 ЦК"):
                item["cost_no_vat"] += delta_kw * cap_rate_kw
                item["price_kwh_no_vat"] = item["cost_no_vat"] / data["total_kwh"]
                item["note"] = f"Мощность по макс. 8–21 ч. ({p_alt_kw} кВт)"

    if power_group == "less_670" and data["max_hour_kw"] > 670:
        st.warning(f"⚠️ Пиковая нагрузка в файле ({data['max_hour_kw']:,.1f} кВт) выше 670 кВт. По правилам рынка доступны только 3–6 ЦК.")
    if power_group == "less_670" and voltage == "ВН":
        st.info("ℹ️ На уровне напряжения ВН выбор 1-й и 2-й ценовых категорий не допускается.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Объём за месяц", f"{data['total_kwh']:,.0f} кВт·ч")
    c2.metric("Пиковый час", f"{data['max_hour_kw']:,.1f} кВт")
    c3.metric("Оптовая мощность (СО ЕЭС)", f"{data['p_opt_kw']:,.2f} кВт")
    c4.metric("Сетевая мощность (8–21 ч.)", f"{data['p_net_kw']:,.2f} кВт")

    st.write("")
    tab1, tab2, tab_gpu, tab3, tab4 = st.tabs([
        "📊 Сводка и расчёт ЦК",
        "🔋 Симулятор СНЭЭ (Накопители)",
        "🔥 Симулятор ГПУ (Генерация)",
        "📈 Графики и пики нагрузки",
        "🤖 ИИ-аналитик"
    ])

    df_res = pd.DataFrame(data["results"])
    min_cost = df_res["cost_no_vat"].min()
    max_cost = df_res["cost_no_vat"].max()
    best_name = df_res.loc[df_res["cost_no_vat"].idxmin(), "category"]

    base_ref_cost = max_cost
    if selected_ck != "Авто (оптимальная)":
        matched = df_res[df_res["category"].str.startswith(selected_ck)]
        if not matched.empty:
            base_ref_cost = float(matched.iloc[0]["cost_no_vat"])

    df_res["Экономия к базе, ₽"] = base_ref_cost - df_res["cost_no_vat"]
    df_res["Снижение счёта, %"] = (df_res["Экономия к базе, ₽"] / base_ref_cost * 100.0) if base_ref_cost > 0 else 0.0

    with tab1:
        st.success(f"💡 **Оптимальный выбор:** {best_name} — снижение затрат до **{(max_cost - min_cost):,.2f} ₽/мес.** (**{(max_cost - min_cost)*12:,.0f} ₽/год** без НДС).")

        base_col_label = f"Снижение от {selected_ck}, %" if selected_ck != "Авто (оптимальная)" else "Снижение от макс. счёта, %"
        df_display = pd.DataFrame({
            "Ценовая категория": df_res["category"],
            "Особенности расчёта": df_res["note"],
            "Цена 1 кВт·ч (без НДС)": df_res["price_kwh_no_vat"].map(lambda x: f"{x:.5f} ₽"),
            "Итого без НДС": df_res["cost_no_vat"].map(lambda x: f"{x:,.2f} ₽"),
            "Разница с базой, ₽": df_res["Экономия к базе, ₽"].map(lambda x: "0,00 ₽" if abs(x) < 0.01 else f"{x:+,.2f} ₽"),
            base_col_label: df_res["Снижение счёта, %"].map(lambda x: "0,00%" if abs(x) < 0.01 else f"{x:+.2f}%")
        })
        st.dataframe(df_display, use_container_width=True, hide_index=True)

        excel_buf = io.BytesIO()
        with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
            df_export = pd.DataFrame({
                "Ценовая категория": df_res["category"],
                "Примечание": df_res["note"],
                "Цена 1 кВт*ч без НДС, руб.": df_res["price_kwh_no_vat"].round(5),
                "Итого без НДС, руб.": df_res["cost_no_vat"].round(2),
                "Экономия к базе без НДС, руб.": df_res["Экономия к базе, ₽"].round(2),
                base_col_label: df_res["Снижение счёта, %"].round(2)
            })
            df_export.to_excel(writer, sheet_name="Сравнение ЦК", index=False)

        st.download_button(
            label="📥 Скачать смету расчёта в Excel (.xlsx)",
            data=excel_buf.getvalue(),
            file_name=f"Raschet_EE_{voltage}_Oct2026.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    with tab2:
        st.markdown(f"Расчёт сценариев СНЭЭ выполняется для выбранной категории: **{selected_ck}** (ночной дозаряд с КПД цикла **90%**).")

        hours_opts = list((1, 2, 3, 4))
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            with st.container(border=True):
                st.markdown("##### Вариант 1 (Разряд 2 часа)")
                e1 = st.number_input("Полный заряд (ёмкость) СНЭЭ, кВт·ч", min_value=50, max_value=20000, value=300, step=50, key="e1")
                d1 = st.selectbox("Длительность разряда, ч", hours_opts, index=1, key="d1")
                p1 = e1 / d1
                st.markdown(f"<div class='bess-badge'>Почасовой эффект разгрузки: <b>{p1:.0f} кВт</b> каждый час</div>", unsafe_allow_html=True)
                h1 = st.slider("Попадание в пики СО ЕЭС, %", min_value=0, max_value=100, value=70, step=5, key="h1")

        with col_s2:
            with st.container(border=True):
                st.markdown("##### Вариант 2 (Разряд 3 часа)")
                e2 = st.number_input("Полный заряд (ёмкость) СНЭЭ, кВт·ч", min_value=50, max_value=20000, value=300, step=50, key="e2")
                d2 = st.selectbox("Длительность разряда, ч", hours_opts, index=2, key="d2")
                p2 = e2 / d2
                st.markdown(f"<div class='bess-badge'>Почасовой эффект разгрузки: <b>{p2:.0f} кВт</b> каждый час</div>", unsafe_allow_html=True)
                h2 = st.slider("Попадание в пики СО ЕЭС, %", min_value=0, max_value=100, value=70, step=5, key="h2")

        scenarios_cfg = list((
            {"name": f"Вариант 1 ({int(e1)} кВт·ч / {d1} ч. = {p1:.0f} кВт)", "p_kw": p1, "e_kwh": e1, "hit_pct": h1},
            {"name": f"Вариант 2 ({int(e2)} кВт·ч / {d2} ч. = {p2:.0f} кВт)", "p_kw": p2, "e_kwh": e2, "hit_pct": h2}
        ))

        df_bess = simulate_bess_scenarios(prof_kwh, voltage, power_group, scenarios_cfg, selected_ck=selected_ck, efficiency=0.90)

        st.markdown("#### 📋 Сравнение: База (без СНЭЭ) vs 2 варианта накопителей")
        df_bess_show = pd.DataFrame({
            "Сценарий": df_bess["Сценарий"],
            "Пик СО": df_bess["Попадание в пик СО"],
            "ЦК": df_bess["Расчётная ЦК"],
            "Опт. мощн., кВт": df_bess["Оптовая мощн., кВт"].map(lambda x: f"{x:,.1f}"),
            "Сет. мощн., кВт": df_bess["Сетевая мощн., кВт"].map(lambda x: f"{x:,.1f}"),
            "Счёт (без НДС)": df_bess["Итого без НДС, ₽"].map(lambda x: f"{x:,.0f} ₽"),
            "Экономия / мес.": df_bess["Экономия в мес., ₽"].map(lambda x: "0 ₽" if x == 0 else f"+{x:,.0f} ₽"),
            "Снижение": df_bess["Снижение счёта, %"].map(lambda x: "0,00%" if x == 0 else f"-{x:.2f}%")
        })
        st.dataframe(df_bess_show, use_container_width=True, hide_index=True)

        st.write("")
        st.markdown("#### 💰 Оценка инвестиций (CAPEX) и срока окупаемости СНЭЭ")
        capex_per_kwh = st.number_input(
            "Удельная стоимость СНЭЭ «под ключ» (без НДС), ₽ за 1 кВт·ч",
            min_value=10000,
            max_value=150000,
            value=40000,
            step=1000,
            key="capex_per_kwh",
            help="Среднерыночный ориентир (40 000 ₽/кВт·ч без НДС) включает LFP-ячейки, инвертор, шкаф/контейнер, EMS и пусконаладку."
        )

        roi_rows = list()
        for idx_sc, sc in enumerate(scenarios_cfg):
            bess_row = df_bess.iloc[idx_sc + 1]
            e_val = float(sc["e_kwh"])
            p_val = float(sc["p_kw"])
            capex_total = e_val * float(capex_per_kwh)
            save_m = float(bess_row["Экономия в мес., ₽"])
            save_y = float(bess_row["Экономия в год, ₽"])

            if save_y > 0:
                payback_years = capex_total / save_y
                payback_months = int(round(capex_total / save_m))
                roi_pct = (save_y / capex_total) * 100.0
                payback_str = f"{payback_years:.1f} лет ({payback_months} мес.)"
            else:
                payback_years = None
                payback_months = None
                roi_pct = 0.0
                payback_str = "Не окупается (экономия ≤ 0)"

            roi_rows.append(dict(
                sc_name=sc["name"],
                cfg_str=f"{int(p_val)} кВт / {int(e_val)} кВт·ч",
                capex=round(capex_total, 2),
                save_y=round(save_y, 2),
                roi_pct=round(roi_pct, 1),
                payback_str=payback_str
            ))

        df_roi_raw = pd.DataFrame(roi_rows)
        df_roi_show = pd.DataFrame({
            "Сценарий": df_roi_raw["sc_name"],
            "Эффект в час": df_roi_raw["cfg_str"].map(lambda x: x.split(" / ")[0]),
            "CAPEX (без НДС)": df_roi_raw["capex"].map(lambda x: f"{x:,.0f} ₽"),
            "Экономия / год": df_roi_raw["save_y"].map(lambda x: f"{x:,.0f} ₽"),
            "Доходность (ROI)": df_roi_raw["roi_pct"].map(lambda x: f"{x:.1f}%"),
            "Срок окупаемости": df_roi_raw["payback_str"]
        })
        st.dataframe(df_roi_show, use_container_width=True, hide_index=True)

        bess_buf = io.BytesIO()
        with pd.ExcelWriter(bess_buf, engine="openpyxl") as writer:
            df_bess.to_excel(writer, sheet_name="Сравнение СНЭЭ", index=False)
            df_roi_export = df_roi_raw.rename(columns={
                "sc_name": "Сценарий",
                "cfg_str": "Конфигурация СНЭЭ",
                "capex": "CAPEX без НДС, руб.",
                "save_y": "Годовая экономия без НДС, руб.",
                "roi_pct": "Доходность ROI, % годовых",
                "payback_str": "Простой срок окупаемости"
            })
            df_roi_export.to_excel(writer, sheet_name="Окупаемость (CAPEX)", index=False)

        st.download_button(
            label="📥 Скачать сравнение и окупаемость СНЭЭ в Excel (.xlsx)",
            data=bess_buf.getvalue(),
            file_name=f"Sravnenie_SNEE_{voltage}_Oct2026.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    with tab_gpu:
        st.markdown(f"Моделирование собственной газопоршневой генерации для категории: **{selected_ck}** (работа параллельно с сетью без выдачи излишков во внешнюю сеть).")

        col_op1, col_op2 = st.columns(2)
        with col_op1:
            gas_price = st.number_input("Цена природного газа (без НДС), ₽ за 1 000 м³", min_value=3000, max_value=20000, value=7500, step=250, key="gas_price")
        with col_op2:
            service_cost = st.number_input("Сервис, масло и капремонт ГПУ, ₽ за 1 кВт·ч", min_value=0.20, max_value=3.00, value=0.85, step=0.05, key="service_cost")

        col_g_v1, col_g_v2 = st.columns(2)
        with col_g_v1:
            with st.container(border=True):
                st.markdown("##### Вариант 1 (Базовая ГПУ 300 кВт)")
                gp1 = st.number_input("Электрическая мощность ГПУ, кВт", min_value=50, max_value=10000, value=300, step=50, key="gp1")
                gm1 = st.selectbox("Режим работы", ["24/7 (круглосуточно)", "08:00–21:00 (дневная смена)"], index=0, key="gm1")
                ga1 = st.slider("Коэффициент готовности (учёт ТО и пиков), %", min_value=50, max_value=100, value=90, step=5, key="ga1")

        with col_g_v2:
            with st.container(border=True):
                st.markdown("##### Вариант 2 (Мощная ГПУ 500 кВт)")
                gp2 = st.number_input("Электрическая мощность ГПУ, кВт", min_value=50, max_value=10000, value=500, step=50, key="gp2")
                gm2 = st.selectbox("Режим работы", ["24/7 (круглосуточно)", "08:00–21:00 (дневная смена)"], index=0, key="gm2")
                ga2 = st.slider("Коэффициент готовности (учёт ТО и пиков), %", min_value=50, max_value=100, value=90, step=5, key="ga2")

        gpu_scenarios = list((
            {"name": f"Вариант 1 ({int(gp1)} кВт, {'24/7' if gm1.startswith('24') else '8-21 ч.'})", "p_kw": gp1, "mode": "24/7" if gm1.startswith("24") else "day", "avail_pct": ga1},
            {"name": f"Вариант 2 ({int(gp2)} кВт, {'24/7' if gm2.startswith('24') else '8-21 ч.'})", "p_kw": gp2, "mode": "24/7" if gm2.startswith("24") else "day", "avail_pct": ga2}
        ))

        df_gpu = simulate_gpu_scenarios(
            prof_kwh, voltage, power_group, gpu_scenarios,
            selected_ck=selected_ck, gas_price_1000m3=float(gas_price), service_rub_kwh=float(service_cost)
        )
        opex_unit = float(df_gpu.iloc[1]["opex_per_kwh"])
        st.markdown(f"<div class='bess-badge'>Расчётная себестоимость выработки 1 кВт·ч на ГПУ (при КПД 40%): <b>{opex_unit:.2f} ₽/кВт·ч</b> (без НДС)</div>", unsafe_allow_html=True)

        st.markdown("#### 📋 Сравнение: База (100% сеть) vs 2 варианта ГПУ")
        df_gpu_show = pd.DataFrame({
            "Сценарий": df_gpu["Сценарий"],
            "Выработка ГПУ": df_gpu["Выработка ГПУ, кВт·ч"].map(lambda x: "—" if x == 0 else f"{x:,.0f} кВт·ч"),
            "Из сети": df_gpu["Покупка из сети, кВт·ч"].map(lambda x: f"{x:,.0f} кВт·ч"),
            "ЦК": df_gpu["ЦК"],
            "Счёт сети": df_gpu["Счёт за сеть, ₽"].map(lambda x: f"{x:,.0f} ₽"),
            "Газ + ТО": df_gpu["Газ + ТО ГПУ, ₽"].map(lambda x: "0 ₽" if x == 0 else f"{x:,.0f} ₽"),
            "Общие затраты": df_gpu["Итого затраты, ₽"].map(lambda x: f"{x:,.0f} ₽"),
            "Экономия / мес.": df_gpu["Экономия в мес., ₽"].map(lambda x: "0 ₽" if x == 0 else f"+{x:,.0f} ₽"),
            "Снижение": df_gpu["Снижение затрат, %"].map(lambda x: "0,00%" if x == 0 else f"-{x:.2f}%")
        })
        st.dataframe(df_gpu_show, use_container_width=True, hide_index=True)

        st.write("")
        st.markdown("#### 💰 Оценка инвестиций (CAPEX) и срока окупаемости ГПУ")
        gpu_capex_kw = st.number_input(
            "Удельная стоимость ГПУ «под ключ» (без НДС), ₽ за 1 кВт электрической мощности",
            min_value=40000,
            max_value=250000,
            value=95000,
            step=5000,
            key="gpu_capex_kw",
            help="Среднерыночный ориентир (95 000 ₽/кВт без НДС) включает контейнерную ГПУ, газовый узел, автоматику синхронизации с сетью и ПНР."
        )

        gpu_roi_rows = list()
        for idx_g, sc in enumerate(gpu_scenarios):
            g_row = df_gpu.iloc[idx_g + 1]
            p_val = float(sc["p_kw"])
            capex_g = p_val * float(gpu_capex_kw)
            save_m = float(g_row["Экономия в мес., ₽"])
            save_y = float(g_row["Экономия в год, ₽"])

            if save_y > 0:
                pb_years = capex_g / save_y
                pb_months = int(round(capex_g / save_m))
                roi_g = (save_y / capex_g) * 100.0
                pb_str = f"{pb_years:.1f} лет ({pb_months} мес.)"
            else:
                roi_g = 0.0
                pb_str = "Не окупается (экономия ≤ 0)"

            gpu_roi_rows.append(dict(
                sc_name=sc["name"],
                power_str=f"{int(p_val)} кВт",
                capex=round(capex_g, 2),
                save_y=round(save_y, 2),
                roi_pct=round(roi_g, 1),
                pb_str=pb_str
            ))

        df_gpu_roi_raw = pd.DataFrame(gpu_roi_rows)
        df_gpu_roi_show = pd.DataFrame({
            "Сценарий": df_gpu_roi_raw["sc_name"],
            "Мощность ГПУ": df_gpu_roi_raw["power_str"],
            "CAPEX (без НДС)": df_gpu_roi_raw["capex"].map(lambda x: f"{x:,.0f} ₽"),
            "Экономия / год": df_gpu_roi_raw["save_y"].map(lambda x: f"{x:,.0f} ₽"),
            "Доходность (ROI)": df_gpu_roi_raw["roi_pct"].map(lambda x: f"{x:.1f}%"),
            "Срок окупаемости": df_gpu_roi_raw["pb_str"]
        })
        st.dataframe(df_gpu_roi_show, use_container_width=True, hide_index=True)

        gpu_buf = io.BytesIO()
        with pd.ExcelWriter(gpu_buf, engine="openpyxl") as writer:
            df_gpu.drop(columns=["p_kw", "opex_per_kwh"]).to_excel(writer, sheet_name="Сравнение ГПУ", index=False)
            df_gpu_roi_raw.rename(columns={
                "sc_name": "Сценарий",
                "power_str": "Мощность ГПУ",
                "capex": "CAPEX без НДС, руб.",
                "save_y": "Годовая экономия без НДС, руб.",
                "roi_pct": "Доходность ROI, % годовых",
                "pb_str": "Простой срок окупаемости"
            }).to_excel(writer, sheet_name="Окупаемость ГПУ", index=False)

        st.download_button(
            label="📥 Скачать расчёт и окупаемость ГПУ в Excel (.xlsx)",
            data=gpu_buf.getvalue(),
            file_name=f"Raschet_GPU_{voltage}_Oct2026.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    with tab3:
        col_g1, col_g2 = st.columns([3, 2])
        with col_g1:
            with st.container(border=True):
                st.markdown("**Тепловая карта нагрузки и часы пика СО ЕЭС**")
                fig = go.Figure(data=go.Heatmap(
                    z=prof_kwh,
                    x=[f"{h}:00" for h in range(24)],
                    y=[f"{d+1:02d}.10" for d in range(31)],
                    colorscale=[[0, "#F1F5F9"], [0.5, "#94B0C7"], [1, "#3B5B75"]],
                    colorbar=dict(title="кВт·ч")
                ))
                fig.add_trace(go.Scatter(
                    x=[f"{h}:00" for _, h in data["peaks"]],
                    y=[f"{d+1:02d}.10" for d, _ in data["peaks"]],
                    mode="markers",
                    marker=dict(color="#D97757", size=8, line=dict(width=1, color="#FFFFFF")),
                    name="Пик СО ЕЭС"
                ))
                fig.update_layout(
                    height=520,
                    yaxis=dict(autorange="reversed"),
                    margin=dict(l=10, r=10, t=15, b=15),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)"
                )
                st.plotly_chart(fig, use_container_width=True)

        with col_g2:
            with st.container(border=True):
                st.markdown("**Среднесуточный профиль по часам суток**")
                avg_hourly = np.mean(prof_kwh, axis=0)
                fig_bar = go.Figure(data=go.Bar(
                    x=[f"{h}:00" for h in range(24)],
                    y=avg_hourly,
                    marker_color=["#5C7A99" if 7 <= h <= 20 else "#CBD5E1" for h in range(24)]
                ))
                fig_bar.update_layout(
                    height=520,
                    xaxis_title="Час суток (выделены часы пика 8–21 ч.)",
                    yaxis_title="Средняя нагрузка, кВт",
                    margin=dict(l=10, r=10, t=15, b=15),
                    paper_bgcolor="rgba(0,0,0,0)",
                    plot_bgcolor="rgba(0,0,0,0)"
                )
                st.plotly_chart(fig_bar, use_container_width=True)

    with tab4:
        # Автоматический аналитический движок на основе параметров профиля
        avg_hourly = np.mean(prof_kwh, axis=0)
        night_avg = float(np.mean(avg_hourly[0:7]))
        day_avg = float(np.mean(avg_hourly[7:21]))
        load_factor = float(np.mean(prof_kwh)) / data["max_hour_kw"] if data["max_hour_kw"] > 0 else 0.0
        best_price_kwh = float(df_res["price_kwh_no_vat"].min())
        best_month_cost = float(df_res["cost_no_vat"].min())

        # Оценка параметров для ГПУ (базовая нагрузка ~85% от ночного минимума или полупик ~50% от дневной)
        gpu_base_kw = max(100, int(round((night_avg * 0.85) / 50.0) * 50))
        gpu_gen_kwh_month = gpu_base_kw * 720 * 0.92  # с учетом КИУМ 92%
        gpu_gen_kwh_month = min(gpu_gen_kwh_month, data["total_kwh"] * 0.85)
        gpu_cost_per_kwh = 3.20  # ориентир себестоимости выработки ГПУ (газ + масло + сервис), руб/кВт*ч
        gpu_net_save_month = gpu_gen_kwh_month * max(0.0, best_price_kwh - gpu_cost_per_kwh)
        gpu_capex_est = gpu_base_kw * 95000  # ориентир ~95 тыс. руб/кВт под ключ

        # Оценка параметров для СНЭЭ (срез 150 кВт в пик СО ЕЭС)
        bess_kw_ref = 150
        bess_save_month_est = bess_kw_ref * 1214.73 * 0.80  # при 80% попадании в пик СО ЕЭС

        with st.container(border=True):
            st.markdown("### 🧠 Аналитическое заключение: оптимизация затрат (СНЭЭ против ГПУ)")
            st.caption(f"Сформировано автоматически на основе профиля ({data['total_kwh']:,.0f} кВт·ч/мес., уровень {voltage}, оптимальная базовая категория: {best_name}).")

            st.markdown(f"""
#### 1. Диагностика графика нагрузки предприятия
* **Характер потребления:** среднесуточная нагрузка днём (`08:00–21:00`) составляет **{day_avg:,.0f} кВт**, ночью (`00:00–07:00`) опускается до **{night_avg:,.0f} кВт** (перепад день/ночь в **{day_avg/max(1, night_avg):.1f} раза**).
* **Коэффициент заполнения графика:** **{load_factor:.2f}** (при пике **{data['max_hour_kw']:,.0f} кВт**). Дневная нагрузка держится широкой горизонтальной «полкой» на протяжении 9–10 часов подряд, а текущая лучшая цена из сети составляет **{best_price_kwh:.2f} ₽/кВт·ч** (без НДС).
            """)

            col_a1, col_a2 = st.columns(2)
            with col_a1:
                with st.container(border=True):
                    st.markdown("#### 🔋 Как задачу решает батарейка (СНЭЭ)")
                    st.markdown(f"""
**Принцип работы:** накопитель не вырабатывает новые кВт·ч (а теряет ~10% на КПД цикла), но переносит потребление с дорогих пиковых часов на дешёвую ночь.

* **Где даёт максимум денег:** прицельный срез **оптового пика СО ЕЭС в 3-й ЦК**. Например, СНЭЭ мощностью **{bess_kw_ref} кВт** (ёмкостью {bess_kw_ref*2} кВт·ч) при 80% попадании в пики экономит около **{bess_save_month_est:,.0f} ₽/мес.** (**{bess_save_month_est*12:,.0f} ₽/год**).
* **Главное ограничение на этом графике:** из-за широкой дневной полки (`{day_avg:,.0f} кВт` в течение 9 часов) батарея на 2–3 часа не способна удержать низкий потолок весь день. Поэтому для снижения сетевой мощности в **4-й ЦК** потребуется слишком дорогая батарея ёмкостью от 1 000 кВт·ч.
* **Плюсы:** не нужен газ, монтаж за 1–2 месяца, нет шума и выбросов, работает как ИБП при авариях сети.
                    """)

            with col_a2:
                with st.container(border=True):
                    st.markdown("#### 🔥 Как задачу решает ГПУ (газовая генерация)")
                    st.markdown(f"""
**Принцип работы:** собственная мини-ТЭЦ на природном газе физически замещает покупку дорогой сетевой электроэнергии и мощности по себестоимости выработки **~{gpu_cost_per_kwh:.2f} ₽/кВт·ч**.

* **Где даёт максимум денег:** работа в базовом или полупиковом режиме. Установка мощностью **{gpu_base_kw} кВт** закроет до **{gpu_gen_kwh_month:,.0f} кВт·ч/мес.** и принесёт чистую экономию около **{gpu_net_save_month:,.0f} ₽/мес.** (**{gpu_net_save_month*12:,.0f} ₽/год**).
* **Синергия с 4-й ЦК:** в отличие от батарейки, ГПУ работает всю дневную смену без ограничения по часам, одновременно срезая и оптовый пик СО ЕЭС, и сетевую мощность `8–21 ч.` (плюс утилизация тепла на отопление/ГВС).
* **Главные риски:** нужны свободные лимиты газа, согласование с Ростехнадзором, регулярное ТО. Если ГПУ встанет на сервис в рабочий день, предприятие «словит» пик из сети и заплатит за мощность по полной ставке.
                    """)

            st.markdown("#### 📊 Сводное сравнение технологий для вашего объекта")
            df_compare_tech = pd.DataFrame({
                "Критерий выбора": [
                    "Главная задача",
                    "Влияние на объём покупки кВт·ч",
                    "Оптимальная ценовая категория",
                    "Ориентир CAPEX (без НДС)",
                    "Ключевое условие внедрения",
                    "Главный эксплуатационный риск"
                ],
                "🔋 Накопитель энергии (СНЭЭ)": [
                    "Срез 1–2 пиковых часов (Peak Shaving)",
                    "Не снижает (рост на ~10% за счёт КПД)",
                    "3 ЦК (прицельный срез пика СО ЕЭС)",
                    "~40 000 ₽ за 1 кВт·ч ёмкости",
                    "Наличие свободного места и 380/6–10 кВ",
                    "Промах мимо часа пика СО ЕЭС (снижает эффект)"
                ],
                "🔥 Газопоршневая установка (ГПУ)": [
                    "Замещение базовой и дневной нагрузки",
                    "Снижает на 50–85% от базового графика",
                    "4 ЦК (максимальный эффект по сетям и энергии)",
                    f"~95 000 ₽ за 1 кВт (около {gpu_capex_est/1e6:.1f} млн ₽ за {gpu_base_kw} кВт)",
                    "Наличие газопровода и лимитов газа",
                    "Внеплановый останов в пиковый час (штрафной пик из сети)"
                ]
            })
            st.dataframe(df_compare_tech, use_container_width=True, hide_index=True)

            st.info(
                f"🎯 **Итоговый вывод аналитика:** Если на площадке **нет газа** или нужен быстрый эффект без согласований — оптимально ставить **СНЭЭ на 150–250 кВт (2 часа)** и оставаться на **3-й ЦК**. "
                f"Если на предприятии **есть доступный природный газ** и горизонт планирования от 3–4 лет — **ГПУ мощностью {gpu_base_kw}–{gpu_base_kw+150} кВт** с переходом на **4-ю ЦК** обеспечит в 3–5 раз большую годовую экономию за счёт дешёвого собственного киловатт-часа."
            )


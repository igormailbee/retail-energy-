import io, calendar
import streamlit as st
import pandas as pd
import numpy as np
import plotly.graph_objects as go
import importlib, engine
importlib.reload(engine)
from engine import (
    load_multi_period_profiles, load_profile_from_file, detect_power_group,
    calculate_all, calculate_multi_period_summary, simulate_bess_scenarios,
    simulate_gpu_scenarios, build_detailed_report, optimize_year_equipment, SO_PLANNED_HOURS_2026
)

st.set_page_config(page_title="Стоимость электроэнергии и мощности", page_icon="⚡", layout="wide", initial_sidebar_state="auto")

st.markdown("""
<style>
    #MainMenu, footer, div[data-testid="stToolbar"], .stDeployButton {visibility: hidden !important; display: none !important;}
    header[data-testid="stHeader"] {background: transparent;}
    .stApp {background-color: #F6F7F9; color: #1E293B;}
    section[data-testid="stSidebar"] {
        background-color: #EEF1F5;
        border-right: 1px solid #E2E8F0;
        
    }
    section[data-testid="stSidebar"] .block-container {
        padding-top: 1rem !important;
        padding-left: 0.9rem !important;
        padding-right: 0.9rem !important;
    }
    .block-container {
        padding-top: 1rem !important;
        padding-bottom: 2rem !important;
        padding-left: 1.3rem !important;
        padding-right: 1.3rem !important;
        max-width: 100% !important;
    }
    .hero-box {background: linear-gradient(135deg, #E8EEF3 0%, #DFE7EE 100%); border: 1px solid #D0DCE5; padding: 1.1rem 1.6rem; border-radius: 14px; margin-bottom: 1.05rem;}
    .hero-title {font-size: 1.5rem; font-weight: 700; color: #1E293B; margin: 0 0 0.25rem 0;}
    .hero-sub {font-size: 0.9rem; color: #475569; margin: 0;}
    div[data-testid="stMetric"] {background-color: #FFFFFF; border: 1px solid #E2E8F0; padding: 0.6rem 0.9rem; border-radius: 10px;}
    div[data-testid="stMetricLabel"] {font-size: 0.76rem; color: #64748B; font-weight: 500;}
    div[data-testid="stMetricValue"] {font-size: 1.15rem; color: #1E293B; font-weight: 600;}
    .stTabs [data-baseweb="tab-list"] {gap: 10px; background-color: #E2E8F0; padding: 7px; border-radius: 12px; border: 1px solid #CBD5E1;}
    .stTabs [data-baseweb="tab"] {height: 44px; border-radius: 9px; padding: 0 14px; color: #334155; font-size: 0.95rem; font-weight: 600; background-color: #F8FAFC; border: 1px solid #CBD5E1;}
    .stTabs [data-baseweb="tab"]:nth-child(3), .stTabs [data-baseweb="tab"]:nth-child(4) {background-color: #EFF6FF; border: 1.5px solid #93C5FD; color: #1E3A8A; font-size: 1.0rem; font-weight: 700;}
    .stTabs [aria-selected="true"] {background-color: #1E3A5F !important; color: #FFFFFF !important; border-color: #1E3A5F !important; font-weight: 700;}
    .bess-badge {background-color: #F1F5F9; border: 1px solid #E2E8F0; color: #334155; padding: 0.45rem 0.75rem; border-radius: 8px; font-size: 0.86rem; margin-bottom: 0.75rem;}
    .stDownloadButton > button, .stButton > button {background-color: #4A6B82; color: #FFFFFF; border-radius: 8px; padding: 0.5rem 1.15rem; font-weight: 500; border: none;}

    /* Русификация загрузчика файлов */
    [data-testid="stFileUploaderDropzoneInstructions"] > div > span {display: none !important;}
    [data-testid="stFileUploaderDropzoneInstructions"] > div::before {
        content: "Перетащите файл сюда";
        font-size: 0.88rem;
        font-weight: 500;
        color: #334155;
        display: block;
    }
    [data-testid="stFileUploaderDropzoneInstructions"] > div > small {display: none !important;}
    [data-testid="stFileUploaderDropzoneInstructions"] > div::after {
        content: "Excel (.xlsx, .xls) или макет XML 80020";
        font-size: 0.75rem;
        color: #64748B;
        display: block;
    }
    [data-testid="stFileUploaderDropzone"] button {
        color: transparent !important;
        position: relative;
        min-width: 130px;
    }
    [data-testid="stFileUploaderDropzone"] button::after {
        content: "Выбрать файл";
        color: #1E293B;
        position: absolute;
        left: 50%;
        top: 50%;
        transform: translate(-50%, -50%);
        font-size: 0.84rem;
        font-weight: 500;
        white-space: nowrap;
    }
@media (min-width: 769px) { section[data-testid="stSidebar"] { min-width: 315px !important; max-width: 315px !important; } }
@media (max-width: 768px) { .block-container { padding: 0.7rem 0.65rem !important; } .hero-title { font-size: 1.15rem !important; } .stTabs [data-baseweb="tab-list"] { overflow-x: auto !important; flex-wrap: nowrap !important; } .stTabs [data-baseweb="tab"] { height: 38px !important; padding: 0 12px !important; font-size: 0.86rem !important; white-space: nowrap !important; flex-shrink: 0 !important; } }
@media (min-width: 769px) { section[data-testid="stSidebar"] { min-width: 315px !important; max-width: 315px !important; } }
@media (max-width: 768px) { .block-container { padding: 0.7rem 0.65rem !important; } .hero-title { font-size: 1.15rem !important; } .stTabs [data-baseweb="tab-list"] { overflow-x: auto !important; flex-wrap: nowrap !important; } .stTabs [data-baseweb="tab"] { height: 38px !important; padding: 0 12px !important; font-size: 0.86rem !important; white-space: nowrap !important; flex-shrink: 0 !important; } }
</style>
""", unsafe_allow_html=True)

MONTH_NAMES = {1: "Январь", 2: "Февраль", 3: "Март", 4: "Апрель", 5: "Май", 6: "Июнь", 7: "Июль", 8: "Август", 9: "Сентябрь", 10: "Октябрь", 11: "Ноябрь", 12: "Декабрь"}
REGION_GP_MAP = {
    "Челябинская область (1 ЦЗ)": ["ООО «Уралэнергосбыт»", "АО «ЭК «Восток»", "ООО «Магнитогорская энергетическая компания»"],
    "Свердловская область (1 ЦЗ)": ["АО «ЭнергосбыТ Плюс»", "АО «Екатеринбургэнергосбыт»", "ООО «РУСЭНЕРГОСБЫТ»"],
    "Москва и Московская область (1 ЦЗ)": ["АО «Мосэнергосбыт»", "ООО «Русэнергосбыт»"],
    "Республика Башкортостан (1 ЦЗ)": ["ООО «ЭСКБ» (Башэлектросбыт)"],
    "Тюменская область, ХМАО, ЯНАО (1 ЦЗ)": ["АО «Газпром энергосбыт Тюмень»", "АО «ЭК «Восток»"],
    "Красноярский край / Сибирь (2 ЦЗ)": ["ПАО «Красноярскэнергосбыт»", "АО «Новосибирскэнергосбыт»"],
}
TSO_LIST = [
    "Котловой тариф региона (все ТСО)",
    "Филиал ПАО «Россети Урал» — «Челябэнерго»",
    "АО «Горэлектросеть»",
    "ООО «ТМК Энергоресурс»",
    "ООО «ЭК Маяк»",
    "ПАО «ММК» (сетевые услуги)",
    "Южно-Уральская дирекция по энергообеспечению (РЖД)"
]

with st.sidebar:
    st.markdown("#### ⚙️ Выбор параметров")
    col_y, col_m = st.columns([1.05, 1.65])
    with col_y: calc_year = st.selectbox("Год", [2026, 2025], index=0)
    with col_m: calc_month = st.selectbox("Расчётный месяц", list(MONTH_NAMES.keys()), format_func=lambda m: MONTH_NAMES[m], index=9)
    region = st.selectbox("Регион РФ", list(REGION_GP_MAP.keys()), index=0)
    gp_name = st.selectbox("Гарантирующий поставщик", REGION_GP_MAP[region], index=0)
    tso_name = st.selectbox("Сетевая организация (ТСО)", TSO_LIST, index=0)
    contract_type = st.radio("Вид договора:", ["ДЭС (энергоснабжение)", "ДКП (купля-продажа без передачи)"], index=0)
    contract_short = "ДЭС" if contract_type.startswith("ДЭС") else "ДКП"
    voltage = st.selectbox("Уровень напряжения", ["ВН", "СН1", "СН2", "НН"], index=2)
    power_label = st.selectbox("Диапазон максимальной мощности", ["Менее 670 кВт (доступны 1–6 ЦК)", "От 670 кВт до 10 МВт (доступны 3–6 ЦК)", "Не менее 10 МВт (доступны 3–6 ЦК)"], index=1)
    power_group = {"Менее 670 кВт (доступны 1–6 ЦК)": "less_670", "От 670 кВт до 10 МВт (доступны 3–6 ЦК)": "670_10mw", "Не менее 10 МВт (доступны 3–6 ЦК)": "more_10mw"}[power_label]
    month_title = f"{MONTH_NAMES[calc_month]} {calc_year} г."

_, days_in_m = calendar.monthrange(calc_year, calc_month)
buckets, prof_kwh, plan_kwh = {}, None, None

with st.sidebar:
    st.divider()
    st.markdown("#### 📂 Загрузка почасовых данных")
    uploaded_month = st.file_uploader("1. Факт за расчётный месяц (Excel / XML 80020)", type=["xlsx", "xls", "xml"], key="upload_month")
    uploaded_period = st.file_uploader("2. Почасовки за год или любой период (Excel)", type=["xlsx", "xls"], key="upload_period")
    uploaded_plan = st.file_uploader("3. Плановый график для 5–6 ЦК (необязательно)", type=["xlsx", "xls", "xml"], key="upload_plan")
    use_demo = st.checkbox("Тестовый профиль (Октябрь 2026)", value=(uploaded_month is None and uploaded_period is None))

if uploaded_month is not None:
    buckets = load_multi_period_profiles(uploaded_month, uploaded_month.name, default_year=calc_year, default_month=calc_month)
elif uploaded_period is not None:
    buckets = load_multi_period_profiles(uploaded_period, uploaded_period.name, default_year=calc_year, default_month=calc_month)
elif use_demo:
    prof_kwh = load_profile_from_file("tariffs/почасовки_октябрь 2026_профиль noname.xlsx", "demo.xlsx", days_in_month=days_in_m)
    buckets = {(calc_year, calc_month): prof_kwh}

if buckets:
    prof_kwh = buckets[(calc_year, calc_month)] if (calc_year, calc_month) in buckets else buckets[sorted(buckets.keys())[0]]
if uploaded_plan is not None:
    plan_kwh = load_profile_from_file(uploaded_plan, uploaded_plan.name, days_in_month=prof_kwh.shape[0] if prof_kwh is not None else days_in_m)


if "atp_kw" not in locals():
    atp_kw = st.sidebar.number_input("Мощность по договору / АТП, кВт (0 = авто)", 0, 200000, 0, 50, key="atp_kw_fix")
if "power_mode" not in locals():
    power_mode = "Авто (по пику из файла / АТП)"

file_peak_kw = float(np.max(prof_kwh)) if prof_kwh is not None else 0.0
ref_power_kw = float(atp_kw) if atp_kw > 0 else file_peak_kw
auto_pg = detect_power_group(ref_power_kw)
pg_labels = {"less_670": "Менее 670 кВт", "670_10mw": "От 670 кВт до 10 МВт", "more_10mw": "Не менее 10 МВт"}
power_group = auto_pg if power_mode.startswith("Авто") else {"Менее 670 кВт (доступны 1–6 ЦК)": "less_670", "От 670 кВт до 10 МВт (доступны 3–6 ЦК)": "670_10mw", "Не менее 10 МВт (доступны 3–6 ЦК)": "more_10mw"}[power_mode]

with st.sidebar:
    st.caption(f"Активная группа мощности: **{pg_labels[power_group]}** (пик: {ref_power_kw:,.1f} кВт)")
    if power_group == "less_670" and voltage != "ВН" and ref_power_kw < 670.0:
        ck_options = ["Авто (оптимальная)", "1 ЦК (одноставочная)", "2 ЦК (3 зоны суток)", "2 ЦК (2 зоны суток)", "3 ЦК (почасовая + 1-ст. передача)", "4 ЦК (почасовая + 2-ст. передача)", "5 ЦК (план + 1-ст. передача)", "6 ЦК (план + 2-ст. передача)"]
    else:
        ck_options = ["Авто (оптимальная)", "3 ЦК (почасовая + 1-ст. передача)", "4 ЦК (почасовая + 2-ст. передача)", "5 ЦК (план + 1-ст. передача)", "6 ЦК (план + 2-ст. передача)"]
    selected_ck = st.selectbox("Ценовая категория (1–6 ЦК)", ck_options, index=0)
    mape_pct = st.slider("Точность планирования для 5–6 ЦК (ошибка ±%)", min_value=0, max_value=25, value=5, step=1)
    peak_mode = st.radio("Методика мощности для 3 ЦК:", ["Фактический час пика СО ЕЭС (ПП 442)", "Максимум в план. часы пика (сверка с КП)"], index=0)

month_title = f"{MONTH_NAMES[calc_month]} {calc_year} г."
st.markdown(f'<div class="hero-box"><div class="hero-title">⚡ Стоимость электроэнергии и мощности</div><div class="hero-sub">{region} • {gp_name} • Группа: {pg_labels[power_group]} • Договор: {contract_short} • {month_title}</div></div>', unsafe_allow_html=True)

if prof_kwh is not None:
    if power_group == "less_670" and ref_power_kw >= 670.0:
        st.warning(f"⚠️ Пиковая мощность ({ref_power_kw:,.1f} кВт) ≥ 670 кВт. По ПП РФ № 442 применение 1 и 2 ЦК запрещено — расчёт выполнен для 3–6 ЦК.")
        power_group = detect_power_group(ref_power_kw)

    data = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_short, year=calc_year, month=calc_month, plan_kwh=plan_kwh, mape_pct=float(mape_pct))
    if peak_mode.startswith("Максимум"):
        p_alt_kw = round(data["p_net_kw"])
        delta_kw = p_alt_kw - data["p_opt_kw"]
        for item in data["results"]:
            if item["category"].startswith("3 ЦК"):
                item["cost_no_vat"] += delta_kw * data["tariffs"]["cap_opt"]
                item["price_kwh_no_vat"] = item["cost_no_vat"] / data["total_kwh"]
                item["note"] = f"Мощность по макс. план. пика ({p_alt_kw} кВт)"

    planned_hrs = SO_PLANNED_HOURS_2026.get(calc_month, list(range(7, 21)))
    net_hrs_str = f"{planned_hrs[0]}–{planned_hrs[-1]+1} ч."
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Объём за месяц", f"{data['total_kwh']:,.0f} кВт·ч")
    c2.metric("Пиковый час", f"{data['max_hour_kw']:,.1f} кВт")
    c3.metric("Оптовая мощность (СО ЕЭС)", f"{data['p_opt_kw']:,.2f} кВт")
    c4.metric(f"Сетевая мощность ({net_hrs_str})", f"{data['p_net_kw']:,.2f} кВт")

    st.write("")
    tab1, tab_rep, tab2, tab_gpu, tab3, tab4 = st.tabs(["📊 Сводка 1–6 ЦК", "🧾 Справка-расчёт", "🔋 СНЭЭ", "🔥 ГПУ", "📈 Графики", "📋 Справка: ГПУ и АКБ"])

    df_res = pd.DataFrame(data["results"])
    min_cost, max_cost = df_res["cost_no_vat"].min(), df_res["cost_no_vat"].max()
    best_name = df_res.loc[df_res["cost_no_vat"].idxmin(), "category"]
    base_ref_cost = max_cost
    if selected_ck != "Авто (оптимальная)":
        matched = df_res[df_res["category"].str.startswith(selected_ck.split(" (")[0])]
        if not matched.empty: base_ref_cost = float(matched.iloc[0]["cost_no_vat"])
    df_res["Экономия к базе, ₽"] = base_ref_cost - df_res["cost_no_vat"]
    df_res["Снижение, %"] = (df_res["Экономия к базе, ₽"] / base_ref_cost * 100.0) if base_ref_cost > 0 else 0.0

    with tab1:
        st.success(f"💡 **Оптимальный выбор:** {best_name} — снижение затрат до **{(max_cost - min_cost):,.2f} ₽/мес.** (**{(max_cost - min_cost)*12:,.0f} ₽/год** без НДС).")
        base_col_label = "Снижение, %" if selected_ck != "Авто (оптимальная)" else "Снижение, %"
        df_display = pd.DataFrame({
            "Ценовая категория": df_res["category"], "Особенности расчёта": df_res["note"],
            "Цена, ₽/кВт·ч": df_res["price_kwh_no_vat"].map(lambda x: f"{x:.5f} ₽"),
            "Итого, ₽": df_res["cost_no_vat"].map(lambda x: f"{x:,.2f} ₽"),
            "Экономия, ₽": df_res["Экономия к базе, ₽"].map(lambda x: "0,00 ₽" if abs(x) < 0.01 else f"{x:+,.2f} ₽"),
            base_col_label: df_res["Снижение, %"].map(lambda x: "0,00%" if abs(x) < 0.01 else f"{x:+.2f}%")
        })
        st.dataframe(df_display, width="stretch", hide_index=True)
        if len(buckets) > 1:
            st.markdown(f"#### 📅 Сводка по многопериодному файлу ({len(buckets)} мес.)")
            df_multi = calculate_multi_period_summary(buckets, voltage, power_group, contract_type=contract_short, mape_pct=float(mape_pct), alt_3ck_mode=peak_mode.startswith("Максимум"))
            st.dataframe(df_multi, width="stretch", hide_index=True)
        excel_buf = io.BytesIO()
        with pd.ExcelWriter(excel_buf, engine="openpyxl") as writer:
            df_res.to_excel(writer, sheet_name="Сравнение ЦК", index=False)
            if len(buckets) > 1: df_multi.to_excel(writer, sheet_name="Помесячная сводка", index=False)
        st.download_button("📥 Скачать смету расчёта в Excel (.xlsx)", data=excel_buf.getvalue(), file_name=f"Raschet_EE_{voltage}_{calc_month:02d}_{calc_year}.xlsx")

    with tab_rep:
        rep = build_detailed_report(prof_kwh, voltage, power_group, selected_ck=selected_ck, alt_3ck_mode=peak_mode.startswith("Максимум"), contract_type=contract_short, year=calc_year, month=calc_month, plan_kwh=plan_kwh, mape_pct=float(mape_pct))
        with st.container(border=True):
            st.markdown(f"### 🧾 Справка-расчёт: {rep['active_ck']}")
            st.caption(f"{region} • {gp_name} • ТСО: {tso_name} • Период: {month_title} • Уровень: **{voltage}** ({contract_short}, без НДС)")
            sec_df = rep["df_sectors"]
            sc1, sc2, sc3, sc4 = st.columns(4)
            for i, col in enumerate([sc1, sc2, sc3, sc4]):
                col.metric(f"{sec_df.iloc[i]['Сектор затрат']} ({sec_df.iloc[i]['Доля, %']:.1f}%)", f"{sec_df.iloc[i]['Сумма без НДС, ₽']:,.0f} ₽")
            st.dataframe(rep["df_items"], width="stretch", hide_index=True)
        with st.expander(f"📅 Посуточная ведомость ({prof_kwh.shape[0]} дн.)"):
            st.dataframe(rep["df_daily"], width="stretch", hide_index=True, height=400)

    with tab2:
        st.markdown(f"Расчёт сценариев СНЭЭ для категории: **{selected_ck}** (ночной дозаряд с КПД цикла **90%**).")
        col_s1, col_s2 = st.columns(2)
        with col_s1:
            with st.container(border=True):
                st.markdown("##### Вариант 1 (Разряд 2 часа)")
                e1 = st.number_input("Ёмкость СНЭЭ 1, кВт·ч", 50, 20000, 300, 50, key="e1")
                d1 = st.selectbox("Разряд 1, ч", [1, 2, 3, 4], index=1, key="d1")
                p1 = e1 / d1
                st.markdown(f"<div class='bess-badge'>Почасовой эффект разгрузки: <b>{p1:.0f} кВт</b> каждый час</div>", unsafe_allow_html=True)
                h1 = st.slider("Попадание в пики СО 1, %", 0, 100, 70, 5, key="h1")
        with col_s2:
            with st.container(border=True):
                st.markdown("##### Вариант 2 (Разряд 3 часа)")
                e2 = st.number_input("Ёмкость СНЭЭ 2, кВт·ч", 50, 20000, 300, 50, key="e2")
                d2 = st.selectbox("Разряд 2, ч", [1, 2, 3, 4], index=2, key="d2")
                p2 = e2 / d2
                st.markdown(f"<div class='bess-badge'>Почасовой эффект разгрузки: <b>{p2:.0f} кВт</b> каждый час</div>", unsafe_allow_html=True)
                h2 = st.slider("Попадание в пики СО 2, %", 0, 100, 70, 5, key="h2")
        sc_bess = [{"name": f"Вариант 1 ({int(e1)} кВт·ч / {d1} ч. = {p1:.0f} кВт)", "p_kw": p1, "e_kwh": e1, "hit_pct": h1}, {"name": f"Вариант 2 ({int(e2)} кВт·ч / {d2} ч. = {p2:.0f} кВт)", "p_kw": p2, "e_kwh": e2, "hit_pct": h2}]
        df_bess = simulate_bess_scenarios(prof_kwh, voltage, power_group, sc_bess, selected_ck=selected_ck, contract_type=contract_short, year=calc_year, month=calc_month)
        st.dataframe(df_bess.rename(columns={"Попадание в пик СО": "Пик СО", "Расчётная ЦК": "ЦК", "Оптовая мощн., кВт": "Опт. кВт", "Сетевая мощн., кВт": "Сет. кВт", "Итого без НДС, ₽": "Итого, ₽", "Экономия в мес., ₽": "Экон./мес.", "Экономия в год, ₽": "Экон./год", "Снижение счёта, %": "Сниж., %"}), width="stretch", hide_index=True)
        st.markdown("#### 💰 Оценка капитальных вложений и срока окупаемости СНЭЭ")
        capex_per_kwh = st.number_input("Удельная стоимость СНЭЭ «под ключ» (без НДС), ₽ за 1 кВт·ч", 10000, 150000, 40000, 1000, key="capex_bess")
        roi_rows = []
        for idx_sc, sc in enumerate(sc_bess):
            br = df_bess.iloc[idx_sc + 1]
            capex_tot = float(sc["e_kwh"]) * float(capex_per_kwh)
            save_m, save_y = float(br["Экономия в мес., ₽"]), float(br["Экономия в год, ₽"])
            pb_str = f"{capex_tot / save_y:.1f} лет ({int(round(capex_tot / save_m))} мес.)" if save_y > 0 else "Не окупается"
            roi_pct = (save_y / capex_tot * 100.0) if (save_y > 0 and capex_tot > 0) else 0.0
            roi_rows.append({"Сценарий": sc["name"], "Капвложения (без НДС)": f"{capex_tot:,.0f} ₽", "Экономия / год": f"{save_y:,.0f} ₽", "Годовая доходность": f"{roi_pct:.1f}%", "Срок окупаемости": pb_str})
        st.dataframe(pd.DataFrame(roi_rows), width="stretch", hide_index=True)

    with tab_gpu:
        st.markdown(f"Моделирование собственной газопоршневой генерации для категории: **{selected_ck}**.")
        col_op1, col_op2 = st.columns(2)
        with col_op1: gas_price = st.number_input("Цена природного газа (без НДС), ₽ / 1000 м³", 3000, 20000, 7500, 250, key="gp_pr")
        with col_op2: service_cost = st.number_input("Сервис, масло и капремонт ГПУ, ₽ / кВт·ч", 0.20, 3.00, 0.85, 0.05, key="sv_pr")
        col_g1, col_g2 = st.columns(2)
        with col_g1:
            with st.container(border=True):
                st.markdown("##### Вариант 1 (Базовая ГПУ 300 кВт)")
                gp1 = st.number_input("Мощность ГПУ 1, кВт", 50, 10000, 300, 50, key="gp1")
                gm1 = st.selectbox("Режим ГПУ 1", ["24/7 (круглосуточно)", "08:00–21:00 (дневная смена)"], index=0, key="gm1")
                ga1 = st.slider("Готовность ГПУ 1, %", 50, 100, 90, 5, key="ga1")
        with col_g2:
            with st.container(border=True):
                st.markdown("##### Вариант 2 (Мощная ГПУ 500 кВт)")
                gp2 = st.number_input("Мощность ГПУ 2, кВт", 50, 10000, 500, 50, key="gp2")
                gm2 = st.selectbox("Режим ГПУ 2", ["24/7 (круглосуточно)", "08:00–21:00 (дневная смена)"], index=0, key="gm2")
                ga2 = st.slider("Готовность ГПУ 2, %", 50, 100, 90, 5, key="ga2")
        sc_gpu = [{"name": f"Вариант 1 ({int(gp1)} кВт, {'24/7' if gm1.startswith('24') else '8-21 ч.'})", "p_kw": gp1, "mode": "24/7" if gm1.startswith("24") else "day", "avail_pct": ga1}, {"name": f"Вариант 2 ({int(gp2)} кВт, {'24/7' if gm2.startswith('24') else '8-21 ч.'})", "p_kw": gp2, "mode": "24/7" if gm2.startswith("24") else "day", "avail_pct": ga2}]
        df_g = simulate_gpu_scenarios(prof_kwh, voltage, power_group, sc_gpu, selected_ck=selected_ck, gas_price_1000m3=float(gas_price), service_rub_kwh=float(service_cost), contract_type=contract_short, year=calc_year, month=calc_month)
        opex_unit = float(df_g.iloc[1]["opex_per_kwh"])
        st.markdown(f"<div class='bess-badge'>Расчётная себестоимость выработки 1 кВт·ч на ГПУ (при КПД 40%): <b>{opex_unit:.2f} ₽/кВт·ч</b> (без НДС)</div>", unsafe_allow_html=True)
        st.dataframe(df_g.drop(columns=["p_kw", "opex_per_kwh"]).rename(columns={"Выработка ГПУ, кВт·ч": "ГПУ, кВт·ч", "Покупка из сети, кВт·ч": "Сеть, кВт·ч", "Счёт за сеть, ₽": "Сеть, ₽", "Газ + ТО ГПУ, ₽": "Газ+ТО, ₽", "Итого затраты, ₽": "Итого, ₽", "Экономия в мес., ₽": "Экон./мес.", "Экономия в год, ₽": "Экон./год", "Снижение затрат, %": "Сниж., %"}), width="stretch", hide_index=True)
        st.markdown("#### 💰 Оценка капитальных вложений и срока окупаемости ГПУ")
        gpu_capex_kw = st.number_input("Удельная стоимость ГПУ «под ключ» (без НДС), ₽ за 1 кВт мощности", 40000, 250000, 95000, 5000, key="capex_gpu")
        gpu_roi_rows = []
        for idx_g, sc in enumerate(sc_gpu):
            gr = df_g.iloc[idx_g + 1]
            capex_g = float(sc["p_kw"]) * float(gpu_capex_kw)
            save_m, save_y = float(gr["Экономия в мес., ₽"]), float(gr["Экономия в год, ₽"])
            pb_str = f"{capex_g / save_y:.1f} лет ({int(round(capex_g / save_m))} мес.)" if save_y > 0 else "Не окупается"
            roi_g = (save_y / capex_g * 100.0) if (save_y > 0 and capex_g > 0) else 0.0
            gpu_roi_rows.append({"Сценарий": sc["name"], "Капвложения (без НДС)": f"{capex_g:,.0f} ₽", "Экономия / год": f"{save_y:,.0f} ₽", "Годовая доходность": f"{roi_g:.1f}%", "Срок окупаемости": pb_str})
        st.dataframe(pd.DataFrame(gpu_roi_rows), width="stretch", hide_index=True)

    with tab3:
        col_g1, col_g2 = st.columns([3, 2])
        with col_g1:
            fig = go.Figure(data=go.Heatmap(z=prof_kwh, x=[f"{h}:00" for h in range(24)], y=[f"{d+1:02d}.{calc_month:02d}" for d in range(prof_kwh.shape[0])], colorscale=[[0, "#F1F5F9"], [0.5, "#94B0C7"], [1, "#3B5B75"]], colorbar=dict(title="кВт·ч")))
            fig.add_trace(go.Scatter(x=[f"{h}:00" for d, h in data["peaks"] if d < prof_kwh.shape[0]], y=[f"{d+1:02d}.{calc_month:02d}" for d, _ in data["peaks"] if d < prof_kwh.shape[0]], mode="markers", marker=dict(color="#D97757", size=8, line=dict(width=1, color="#FFFFFF")), name="Пик СО ЕЭС"))
            fig.update_layout(title="Тепловая карта нагрузки и пики СО ЕЭС", height=500, yaxis=dict(autorange="reversed"), margin=dict(l=10, r=10, t=35, b=15))
            st.plotly_chart(fig, config={"displayModeBar": False})
        with col_g2:
            avg_hourly = np.mean(prof_kwh, axis=0)
            fig_bar = go.Figure(data=go.Bar(x=[f"{h}:00" for h in range(24)], y=avg_hourly, marker_color=["#5C7A99" if h in planned_hrs else "#CBD5E1" for h in range(24)]))
            fig_bar.update_layout(title="Среднесуточный профиль нагрузки", height=500, xaxis_title="Час суток", yaxis_title="кВт", margin=dict(l=10, r=10, t=35, b=15))
            st.plotly_chart(fig_bar, config={"displayModeBar": False})

    with tab4:
        st.markdown("### 📋 Инженерно-экономическая справка по оптимальному выбору мощности ГПУ и АКБ (СНЭЭ)")
        if len(buckets) < 12:
            st.info(f"ℹ️ Загружено месяцев в профиле: **{len(buckets)} из 12**. Годовые показатели автоматически приведены к 12 месяцам. Для максимально точного сезонного подбора загрузите файл с почасовками за весь год (8 760 часов) в блок «2. Почасовки за год или любой период» слева.")
        else:
            st.success("✅ Расчёт выполнен по полному годовому почасовому профилю предприятия (12 месяцев, 8 760 часов).")

        opt = optimize_year_equipment(
            buckets,
            voltage,
            power_group,
            contract_type=contract_short,
            gas_price_1000m3=float(gas_price),
            service_rub_kwh=float(service_cost),
            gpu_capex_kw=float(gpu_capex_kw),
            bess_capex_kwh=float(capex_per_kwh),
            bess_hit_pct=float(h1)
        )

        bg = opt["best_gpu"]
        bb = opt["best_bess"]

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Оптимальная мощность ГПУ", f"{int(bg['Мощность ГПУ, кВт'])} кВт")
        k2.metric("Экономия от ГПУ / год", f"{bg['Экономия в год, ₽']:,.0f} ₽")
        k3.metric("Оптимальная АКБ (СНЭЭ)", f"{int(bb['Мощность АКБ, кВт'])} кВт / {int(bb['Ёмкость АКБ (2 ч.), кВт·ч'])} кВт·ч")
        k4.metric("Экономия от АКБ / год", f"{bb['Экономия в год, ₽']:,.0f} ₽")

        st.write("")
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            with st.container(border=True):
                st.markdown(f"#### 🔥 Рекомендуемая ГПУ: **{int(bg['Мощность ГПУ, кВт'])} кВт**")
                st.markdown(
                    f"* **Годовая выработка:** {bg['Выработка в год, кВт·ч']:,.0f} кВт·ч (коэффициент загрузки КИУМ: **{bg['КИУМ, %']}%**)\n"
                    f"* **Капитальные вложения:** {bg['Капвложения, ₽']:,.0f} ₽ (без НДС)\n"
                    f"* **Чистая годовая экономия:** **{bg['Экономия в год, ₽']:,.0f} ₽/год**\n"
                    f"* **Простой срок окупаемости:** **{bg['Окупаемость, лет']} лет** (доходность **{bg['Доходность, %/год']}%** годовых)"
                )
        with col_r2:
            with st.container(border=True):
                st.markdown(f"#### 🔋 Рекомендуемая АКБ (СНЭЭ): **{int(bb['Мощность АКБ, кВт'])} кВт / {int(bb['Ёмкость АКБ (2 ч.), кВт·ч'])} кВт·ч**")
                st.markdown(
                    f"* **Режим работы:** ночной дозаряд 01:00–06:00 и разряд 2 часа в пик СО ЕЭС\n"
                    f"* **Капитальные вложения:** {bb['Капвложения, ₽']:,.0f} ₽ (без НДС)\n"
                    f"* **Чистая годовая экономия:** **{bb['Экономия в год, ₽']:,.0f} ₽/год**\n"
                    f"* **Простой срок окупаемости:** **{bb['Окупаемость, лет']} лет** (доходность **{bb['Доходность, %/год']}%** годовых)"
                )

        st.markdown("#### 📊 Матрица подбора оптимальной мощности ГПУ по годовому графику")
        st.dataframe(opt["df_gpu_opt"], width="stretch", hide_index=True)

        st.markdown("#### 📊 Матрица подбора оптимальной мощности АКБ (СНЭЭ) по годовому графику")
        st.dataframe(opt["df_bess_opt"], width="stretch", hide_index=True)

        with st.container(border=True):
            st.markdown("#### 🧾 Итоговое заключение для принятия инвестиционного решения")
            load_factor = opt["avg_load_kw"] / opt["max_peak_kw"] if opt["max_peak_kw"] > 0 else 0.0
            st.markdown(
                f"1. **Характеристика потребителя:** годовой объём электропотребления составляет **{opt['total_kwh_year']:,.0f} кВт·ч/год**, "
                f"базовые годовые затраты на покупку из сети — **{opt['base_cost_year']:,.0f} ₽/год** (без НДС). "
                f"Пиковая нагрузка достигает **{opt['max_peak_kw']:,.1f} кВт**, средняя нагрузка днём — **{opt['day_avg_kw']:,.0f} кВт**, ночью — **{opt['night_avg_kw']:,.0f} кВт** (коэффициент заполнения графика **{load_factor:.2f}**).\n"
                f"2. **Выбор газопоршневой генерации (ГПУ):** при наличии доступных лимитов природного газа оптимальным типоразмером является установка мощностью **{int(bg['Мощность ГПУ, кВт'])} кВт**. "
                f"Она работает с высоким коэффициентом загрузки (**{bg['КИУМ, %']}%**), не уходит в холостой ход в ночные провалы и окупается за **{bg['Окупаемость, лет']} лет**.\n"
                f"3. **Выбор накопителя энергии (АКБ / СНЭЭ):** при отсутствии газа или необходимости быстрого ввода без согласований оптимальна система **{int(bb['Мощность АКБ, кВт'])} кВт / {int(bb['Ёмкость АКБ (2 ч.), кВт·ч'])} кВт·ч** для прицельного среза пиковых часов СО ЕЭС (экономия **{bb['Экономия в год, ₽']:,.0f} ₽/год**, окупаемость **{bb['Окупаемость, лет']} лет**)."
            )

        spr_buf = io.BytesIO()
        with pd.ExcelWriter(spr_buf, engine="openpyxl") as writer:
            opt["df_gpu_opt"].to_excel(writer, sheet_name="Подбор мощности ГПУ", index=False)
            opt["df_bess_opt"].to_excel(writer, sheet_name="Подбор мощности АКБ", index=False)
        st.download_button(
            "📥 Скачать полную справку и матрицы подбора ГПУ и АКБ в Excel (.xlsx)",
            data=spr_buf.getvalue(),
            file_name=f"Spravka_Vybor_GPU_AKB_{voltage}_{calc_year}.xlsx"
        )

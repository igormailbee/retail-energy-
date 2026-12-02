import xml.etree.ElementTree as ET
import pandas as pd
import numpy as np

# Интервальные тарифные зоны для Челябинской области (приказ ФАС РФ)
# Часы 1..24 (индексы 0..23):
# Ночь: 23:00-07:00 -> индексы 23, 0, 1, 2, 3, 4, 5, 6
# Пик:  07:00-10:00 и 17:00-21:00 -> индексы 7, 8, 9, 17, 18, 19, 20
# Полупик: остальные часы (10:00-17:00 и 21:00-23:00)
NIGHT_HOURS = list((23, 0, 1, 2, 3, 4, 5, 6))
PEAK_HOURS = list((7, 8, 9, 17, 18, 19, 20))
HALF_PEAK_HOURS = [h for h in range(24) if h not in NIGHT_HOURS and h not in PEAK_HOURS]

def norm_v(s):
    if pd.isna(s):
        return ""
    txt = str(s).replace("\xa0", "").replace(" ", "").strip("*").strip().upper()
    txt = txt.replace("\u0042", "\u0412").replace("\u0048", "\u041d").replace("\u0043", "\u0421")
    return txt

def load_profile_from_file(uploaded_file, filename: str):
    """Загружает профиль (31 x 24) в кВт*ч из Excel или XML-макета 80020."""
    fname = filename.lower()
    if fname.endswith(".xml"):
        tree = ET.parse(uploaded_file)
        root = tree.getroot()
        # Матрица 31 день x 24 часа в кВт*ч
        prof_kwh = np.zeros((31, 24), dtype=float)
        # Определяем единицы измерения в файле (если kWh или MWh)
        for mp in root.findall(".//measuringpoint"):
            for ch in mp.findall(".//measuringchannel"):
                code = ch.attrib.get("code", "")
                # Берем каналы активного приема (01 или пусто, если один канал)
                if code and code not in ("01", "1"):
                    continue
                periods = ch.findall(".//period")
                step_per_hour = 2 if len(periods) >= 48 else 1
                for p in periods:
                    start_attr = p.attrib.get("start", "")
                    val_el = p.find("value")
                    if val_el is not None and val_el.text and len(start_attr) >= 4:
                        hh = int(start_attr[:2])
                        # Ищем дату в родительском теге area или datetime
                        day_el = root.find(".//datetime/day")
                        day_idx = 0
                        if day_el is not None and day_el.text and len(day_el.text) >= 8:
                            day_idx = int(day_el.text[6:8]) - 1
                        if 0 <= day_idx < 31 and 0 <= hh < 24:
                            prof_kwh[day_idx, hh] += float(val_el.text.replace(",", "."))
        return prof_kwh

    # Чтение Excel-таблицы (формат 31 день x 24 часа)
    df = pd.read_excel(uploaded_file, header=None)
    # Ищем строку с датой 01.10.2026 или числом 1 в первом столбце
    start_row = 4
    for r in range(min(15, len(df))):
        val = str(df.iat[r, 0]).strip()
        if val.startswith("01.") or val in ("1", "1.0"):
            start_row = r
            break
    prof_kwh = df.iloc[slice(start_row, start_row + 31), slice(1, 25)].apply(pd.to_numeric, errors='coerce').fillna(0.0).to_numpy()
    return prof_kwh

def load_so_peaks(peak_path: str):
    """Загружает фактические часы пика СО ЕЭС."""
    df_pik = pd.read_excel(peak_path, header=None)
    peaks = list()
    for r in range(8, len(df_pik)):
        d_val = df_pik.iat[r, 0]
        h_val = df_pik.iat[r, 1]
        if pd.isna(d_val) or pd.isna(h_val):
            continue
        d_str = d_val.strftime("%d.%m.%Y") if hasattr(d_val, "strftime") else str(d_val).strip()
        if len(d_str) >= 10 and d_str.count(".") == 2:
            day_idx = int(d_str[:2]) - 1
            hour_idx = int(float(h_val)) - 1
            peaks.append((day_idx, hour_idx))
    return peaks

def parse_ck12(xl):
    """Парсит 1 ЦК и 2 ЦК (2 и 3 зоны суток) из файла 'менее 670 кВт'."""
    df = xl.parse("1-2 ЦК ДЭС", header=None)
    rows, cols = df.shape
    voltage_map = {"ВН": "ВН", "СН1": "СН1", "СНI": "СН1", "СН2": "СН2", "СНII": "СН2", "НН": "НН"}

    def read_voltage_row(val_row, header_row):
        res = dict()
        for c in range(cols):
            cv = norm_v(df.iat[header_row, c])
            if cv in voltage_map:
                val = pd.to_numeric(df.iat[val_row, c], errors='coerce')
                if pd.notna(val):
                    res[voltage_map[cv]] = float(val)
        return res

    ck1 = dict()
    ck2_3z = {"ночь": dict(), "полупик": dict(), "пик": dict()}
    ck2_2z = {"ночь": dict(), "день": dict()}

    for r in range(rows):
        row_str = " ".join(str(df.iat[r, c]) for c in range(cols) if pd.notna(df.iat[r, c]))
        if "без НДС" in row_str and r < 20 and not ck1:
            ck1 = read_voltage_row(r, r - 1)
        elif "ночная (3)" in row_str and r + 2 < rows:
            ck2_3z["ночь"] = read_voltage_row(r, r - 1)
            ck2_3z["полупик"] = read_voltage_row(r + 1, r - 1)
            ck2_3z["пик"] = read_voltage_row(r + 2, r - 1)
        elif "ночная (2)" in row_str and r + 1 < rows:
            ck2_2z["ночь"] = read_voltage_row(r, r - 1)
            ck2_2z["день"] = read_voltage_row(r + 1, r - 1)

    return ck1, ck2_3z, ck2_2z

def parse_ck34(xl, sheet_name: str):
    """Парсит почасовые ставки и ставки за мощность для 3 ЦК и 4 ЦК."""
    df = xl.parse(sheet_name, header=None)
    rows, cols = df.shape
    voltage_map = {"ВН": "ВН", "СН1": "СН1", "СНI": "СН1", "СН2": "СН2", "СНII": "СН2", "НН": "НН"}
    hourly_rates = dict()
    r_cap_opt = 0.0
    r_cap_net = dict()

    for r in range(rows):
        row_texts = {c: str(df.iat[r, c]).strip() for c in range(cols) if pd.notna(df.iat[r, c])}
        full_row_str = " ".join(row_texts.values())

        if any(txt.startswith("0:00") for txt in row_texts.values()) and r + 31 < rows:
            v_key = None
            for rr in range(max(0, r - 4), r):
                for c in range(cols):
                    cv = norm_v(df.iat[rr, c])
                    if cv in voltage_map:
                        v_key = voltage_map[cv]
                        break
                if v_key:
                    break

            hour_cols = list()
            for h in range(24):
                prefix = f"{h}:00"
                for c in range(cols):
                    if c in row_texts and row_texts[c].startswith(prefix):
                        hour_cols.append(c)
                        break

            if len(hour_cols) == 24:
                mat = df.iloc[slice(r + 1, r + 32), hour_cols].apply(pd.to_numeric, errors='coerce').fillna(0.0).to_numpy()
                if v_key:
                    hourly_rates[v_key] = mat
                elif not hourly_rates:
                    for vk in ("ВН", "СН1", "СН2", "НН"):
                        hourly_rates[vk] = mat

        if "Ставка за мощность, приобретаемую потребителем" in full_row_str and r + 1 < rows:
            for c in range(cols):
                val = pd.to_numeric(df.iat[r + 1, c], errors='coerce')
                if pd.notna(val) and val > 10000:
                    r_cap_opt = float(val)
                    break

        if "Уровень напряжения" in full_row_str:
            for rr in range(r + 1, min(r + 4, rows)):
                for cc in range(cols):
                    cv = norm_v(df.iat[rr, cc])
                    if cv in voltage_map:
                        v_k = voltage_map[cv]
                        for off in (1, 2, 3):
                            if rr + off < rows:
                                val = pd.to_numeric(df.iat[rr + off, cc], errors='coerce')
                                if pd.notna(val) and val > 10000:
                                    r_cap_net[v_k] = float(val)
                                    break

    if len(hourly_rates) == 1 and "ВН" in hourly_rates:
        for vk in ("СН1", "СН2", "НН"):
            hourly_rates[vk] = hourly_rates["ВН"]

    return hourly_rates, r_cap_opt, r_cap_net

def calculate_all(prof_kwh: np.ndarray, voltage: str, power_group: str):
    """Основной расчет всех доступных ценовых категорий."""
    file_map = {
        "less_670": "tariffs/1. Октябрь 2026 (менее 670 кВт)..xls",
        "670_10mw": "tariffs/2. Октябрь 2026 (от 670 кВт до 10 МВт)..xls",
        "more_10mw": "tariffs/3. Октябрь 2026 (не менее 10 МВт)..xls"
    }
    xl = pd.ExcelFile(file_map[power_group])
    peaks = load_so_peaks("tariffs/202610_FORTUNEW_75_calcfacthour.xlsx")

    prof_mw = prof_kwh / 1000.0
    total_kwh = float(np.nansum(prof_kwh))
    total_mwh = total_kwh / 1000.0
    max_hour_kw = float(np.nanmax(prof_kwh))

    opt_peak_vals = [float(prof_mw[d, h]) for d, h in peaks]
    net_peak_vals = [float(np.nanmax(prof_mw[d, slice(7, 21)])) for d, _ in peaks]

    p_opt_mw = float(np.mean(opt_peak_vals))
    p_net_mw = float(np.mean(net_peak_vals))

    results = list()

    # Расчет 1 ЦК и 2 ЦК (только для группы < 670 кВт и напряжений СН1, СН2, НН)
    if power_group == "less_670" and voltage != "ВН":
        ck1, ck2_3z, ck2_2z = parse_ck12(xl)
        if voltage in ck1:
            c1 = total_mwh * ck1[voltage]
            results.append({"category": "1 ЦК (одноставочная)", "cost_no_vat": c1, "available": True, "note": "Без учета почасовки"})

        if voltage in ck2_3z["ночь"]:
            mwh_night = float(np.nansum(prof_mw[:, NIGHT_HOURS]))
            mwh_half = float(np.nansum(prof_mw[:, HALF_PEAK_HOURS]))
            mwh_peak = float(np.nansum(prof_mw[:, PEAK_HOURS]))
            c2_3 = (mwh_night * ck2_3z["ночь"][voltage] +
                    mwh_half * ck2_3z["полупик"][voltage] +
                    mwh_peak * ck2_3z["пик"][voltage])
            results.append({"category": "2 ЦК (3 зоны суток)", "cost_no_vat": c2_3, "available": True, "note": "Ночь / Полупик / Пик"})

        if voltage in ck2_2z["ночь"]:
            mwh_night = float(np.nansum(prof_mw[:, NIGHT_HOURS]))
            mwh_day = total_mwh - mwh_night
            c2_2 = mwh_night * ck2_2z["ночь"][voltage] + mwh_day * ck2_2z["день"][voltage]
            results.append({"category": "2 ЦК (2 зоны суток)", "cost_no_vat": c2_2, "available": True, "note": "День / Ночь"})

    # Расчет 3 ЦК и 4 ЦК
    rates_3, cap_opt_3, _ = parse_ck34(xl, "3 ЦК ДЭС")
    rates_4, cap_opt_4, cap_net_4 = parse_ck34(xl, "4 ЦК ДЭС")

    c3 = float(np.nansum(prof_mw * rates_3[voltage])) + p_opt_mw * cap_opt_3
    results.append({"category": "3 ЦК (почасовая + 1-ст. передача)", "cost_no_vat": c3, "available": True, "note": "Оптовая мощность по пику СО ЕЭС"})

    c4 = float(np.nansum(prof_mw * rates_4[voltage])) + p_opt_mw * cap_opt_4 + p_net_mw * cap_net_4[voltage]
    results.append({"category": "4 ЦК (почасовая + 2-ст. передача)", "cost_no_vat": c4, "available": True, "note": "Оптовая + сетевая мощность (8-21 ч.)"})

    for item in results:
        item["cost_with_vat"] = item["cost_no_vat"] * 1.22
        item["price_kwh_no_vat"] = item["cost_no_vat"] / total_kwh if total_kwh > 0 else 0.0

    return {
        "total_kwh": total_kwh,
        "max_hour_kw": max_hour_kw,
        "p_opt_kw": p_opt_mw * 1000.0,
        "p_net_kw": p_net_mw * 1000.0,
        "peaks": peaks,
        "results": results
    }

def shave_daily_curve(day_hours_kw: np.ndarray, p_bess_kw: float, e_bess_kwh: float):
    """Находит минимальный потолок мощности в часах 8-21 (индексы 7..20) при заданных кВт и кВт*ч СНЭЭ."""
    if p_bess_kw <= 0 or e_bess_kwh <= 0:
        return float(np.max(day_hours_kw)), 0.0
    orig_max = float(np.max(day_hours_kw))
    low = max(0.0, orig_max - p_bess_kw)
    high = orig_max
    for _ in range(35):
        mid = (low + high) / 2.0
        req_energy = float(np.sum(np.maximum(0.0, day_hours_kw - mid)))
        if req_energy <= e_bess_kwh:
            high = mid
        else:
            low = mid
    discharged = float(np.sum(np.maximum(0.0, day_hours_kw - high)))
    return high, discharged

def simulate_bess_scenarios(prof_kwh: np.ndarray, voltage: str, power_group: str, scenarios: list, selected_ck: str = "Авто (оптимальная)", efficiency: float = 0.90):
    """Считает базовый сценарий (без СНЭЭ) и 3 пользовательских варианта СНЭЭ по выбранной ЦК."""
    file_map = {
        "less_670": "tariffs/1. Октябрь 2026 (менее 670 кВт)..xls",
        "670_10mw": "tariffs/2. Октябрь 2026 (от 670 кВт до 10 МВт)..xls",
        "more_10mw": "tariffs/3. Октябрь 2026 (не менее 10 МВт)..xls"
    }
    xl = pd.ExcelFile(file_map[power_group])
    peaks = load_so_peaks("tariffs/202610_FORTUNEW_75_calcfacthour.xlsx")
    rates_3, cap_opt_3, _ = parse_ck34(xl, "3 ЦК ДЭС")
    rates_4, cap_opt_4, cap_net_4 = parse_ck34(xl, "4 ЦК ДЭС")

    ck1, ck2_3z, ck2_2z = (dict(), dict(), dict())
    if power_group == "less_670" and voltage != "ВН":
        ck1, ck2_3z, ck2_2z = parse_ck12(xl)

    all_configs = [
        {"name": "Базовый сценарий (без СНЭЭ)", "p_kw": 0, "e_kwh": 0, "hit_pct": 0}
    ] + list(scenarios)

    rows_out = []
    base_cost = None

    for idx, sc in enumerate(all_configs):
        p_kw = float(sc["p_kw"])
        e_kwh = float(sc["e_kwh"])
        hit_rate = float(sc["hit_pct"]) / 100.0

        mod_prof_kwh = prof_kwh.copy()
        opt_peaks_kw = []
        net_peaks_kw = []

        for d, h_so in peaks:
            day_8_21 = mod_prof_kwh[d, 7:21]
            new_net_max, discharged_kwh = shave_daily_curve(day_8_21, p_kw, e_kwh)
            net_peaks_kw.append(new_net_max)

            if discharged_kwh > 0:
                excess = np.maximum(0.0, day_8_21 - new_net_max)
                mod_prof_kwh[d, 7:21] -= excess
                charge_per_hour = (discharged_kwh / efficiency) / 7.0
                mod_prof_kwh[d, 0:7] += charge_per_hour

            orig_so_kw = float(prof_kwh[d, h_so])
            max_shave_so = min(p_kw, e_kwh, orig_so_kw)
            eff_so_kw = orig_so_kw - hit_rate * max_shave_so
            opt_peaks_kw.append(eff_so_kw)

            if discharged_kwh == 0 and hit_rate > 0 and max_shave_so > 0:
                shaved_e = hit_rate * max_shave_so
                mod_prof_kwh[d, h_so] -= shaved_e
                mod_prof_kwh[d, 0:7] += (shaved_e / efficiency) / 7.0

        p_opt_mw = float(np.mean(opt_peaks_kw)) / 1000.0
        p_net_mw = float(np.mean(net_peaks_kw)) / 1000.0
        mod_prof_mw = mod_prof_kwh / 1000.0
        total_mwh = float(np.nansum(mod_prof_mw))

        cat_costs = {}
        if power_group == "less_670" and voltage != "ВН":
            if voltage in ck1:
                cat_costs["1 ЦК"] = total_mwh * ck1[voltage]
            if voltage in ck2_3z.get("ночь", {}):
                mwh_n = float(np.nansum(mod_prof_mw[:, NIGHT_HOURS]))
                mwh_h = float(np.nansum(mod_prof_mw[:, HALF_PEAK_HOURS]))
                mwh_p = float(np.nansum(mod_prof_mw[:, PEAK_HOURS]))
                cat_costs["2 ЦК (3 зоны)"] = (
                    mwh_n * ck2_3z["ночь"][voltage] +
                    mwh_h * ck2_3z["полупик"][voltage] +
                    mwh_p * ck2_3z["пик"][voltage]
                )
            if voltage in ck2_2z.get("ночь", {}):
                mwh_n = float(np.nansum(mod_prof_mw[:, NIGHT_HOURS]))
                mwh_d = total_mwh - mwh_n
                cat_costs["2 ЦК (2 зоны)"] = mwh_n * ck2_2z["ночь"][voltage] + mwh_d * ck2_2z["день"][voltage]

        cat_costs["3 ЦК"] = float(np.nansum(mod_prof_mw * rates_3[voltage])) + p_opt_mw * cap_opt_3
        cat_costs["4 ЦК"] = float(np.nansum(mod_prof_mw * rates_4[voltage])) + p_opt_mw * cap_opt_4 + p_net_mw * cap_net_4[voltage]

        if selected_ck != "Авто (оптимальная)" and selected_ck in cat_costs:
            active_ck = selected_ck
            active_cost = cat_costs[selected_ck]
        else:
            active_ck = min(cat_costs, key=cat_costs.get)
            active_cost = cat_costs[active_ck]

        if idx == 0:
            base_cost = active_cost

        save_month = base_cost - active_cost
        reduction_pct = (save_month / base_cost * 100.0) if base_cost > 0 else 0.0

        rows_out.append({
            "Сценарий": sc["name"],
            "СНЭЭ (кВт / кВт·ч)": "—" if p_kw == 0 else f"{int(p_kw)} кВт / {int(e_kwh)} кВт·ч",
            "Попадание в пик СО": "—" if p_kw == 0 else f"{int(sc['hit_pct'])}%",
            "Расчётная ЦК": active_ck,
            "Оптовая мощн., кВт": round(p_opt_mw * 1000.0, 2),
            "Сетевая мощн., кВт": round(p_net_mw * 1000.0, 2),
            "Итого без НДС, ₽": round(active_cost, 2),
            "Экономия в мес., ₽": 0.0 if idx == 0 else round(save_month, 2),
            "Экономия в год, ₽": 0.0 if idx == 0 else round(save_month * 12.0, 2),
            "Снижение счёта, %": 0.0 if idx == 0 else round(reduction_pct, 2)
        })

    return pd.DataFrame(rows_out)

def simulate_gpu_scenarios(
    prof_kwh: np.ndarray,
    voltage: str,
    power_group: str,
    scenarios: list,
    selected_ck: str = "Авто (оптимальная)",
    gas_price_1000m3: float = 7500.0,
    service_rub_kwh: float = 0.85,
    elec_efficiency: float = 0.40
):
    """Считает базовый сценарий (без ГПУ) и 2 варианта газопоршневой генерации."""
    file_map = {
        "less_670": "tariffs/1. Октябрь 2026 (менее 670 кВт)..xls",
        "670_10mw": "tariffs/2. Октябрь 2026 (от 670 кВт до 10 МВт)..xls",
        "more_10mw": "tariffs/3. Октябрь 2026 (не менее 10 МВт)..xls"
    }
    xl = pd.ExcelFile(file_map[power_group])
    peaks = load_so_peaks("tariffs/202610_FORTUNEW_75_calcfacthour.xlsx")
    rates_3, cap_opt_3, _ = parse_ck34(xl, "3 ЦК ДЭС")
    rates_4, cap_opt_4, cap_net_4 = parse_ck34(xl, "4 ЦК ДЭС")

    ck1, ck2_3z, ck2_2z = (dict(), dict(), dict())
    if power_group == "less_670" and voltage != "ВН":
        ck1, ck2_3z, ck2_2z = parse_ck12(xl)

    # Удельный расход газа при КПД 40% и теплотворной способности ~9.4 кВт*ч/м3 -> ~0.266 м3/кВт*ч
    gas_specific_m3 = 1.0 / (9.4 * elec_efficiency)
    gpu_opex_per_kwh = (gas_price_1000m3 / 1000.0) * gas_specific_m3 + service_rub_kwh

    all_configs = [
        {"name": "Базовый сценарий (без ГПУ)", "p_kw": 0, "mode": "24/7", "avail_pct": 0}
    ] + list(scenarios)

    rows_out = []
    base_total_cost = None

    for idx, sc in enumerate(all_configs):
        p_gpu = float(sc["p_kw"])
        mode = sc["mode"]
        avail = float(sc["avail_pct"]) / 100.0

        grid_prof_kwh = prof_kwh.copy()
        gen_prof_kwh = np.zeros_like(prof_kwh)

        if p_gpu > 0:
            hour_mask = np.ones(24, dtype=bool) if mode == "24/7" else np.array([(7 <= h <= 20) for h in range(24)])
            for d in range(31):
                for h in range(24):
                    if hour_mask[h]:
                        # Работа в параллель с сетью без выдачи во внешнюю сеть, с учетом КИУМ/готовности
                        gen_val = min(float(prof_kwh[d, h]), p_gpu) * avail
                        gen_prof_kwh[d, h] = gen_val
                        grid_prof_kwh[d, h] = max(0.0, float(prof_kwh[d, h]) - gen_val)

        opt_peaks_kw = []
        net_peaks_kw = []
        for d, h_so in peaks:
            opt_peaks_kw.append(float(grid_prof_kwh[d, h_so]))
            net_peaks_kw.append(float(np.max(grid_prof_kwh[d, 7:21])))

        p_opt_mw = float(np.mean(opt_peaks_kw)) / 1000.0
        p_net_mw = float(np.mean(net_peaks_kw)) / 1000.0
        grid_prof_mw = grid_prof_kwh / 1000.0
        grid_mwh = float(np.nansum(grid_prof_mw))
        gen_kwh_total = float(np.nansum(gen_prof_kwh))

        cat_costs = {}
        if power_group == "less_670" and voltage != "ВН":
            if voltage in ck1:
                cat_costs["1 ЦК"] = grid_mwh * ck1[voltage]
            if voltage in ck2_3z.get("ночь", {}):
                mwh_n = float(np.nansum(grid_prof_mw[:, NIGHT_HOURS]))
                mwh_h = float(np.nansum(grid_prof_mw[:, HALF_PEAK_HOURS]))
                mwh_p = float(np.nansum(grid_prof_mw[:, PEAK_HOURS]))
                cat_costs["2 ЦК (3 зоны)"] = (
                    mwh_n * ck2_3z["ночь"][voltage] +
                    mwh_h * ck2_3z["полупик"][voltage] +
                    mwh_p * ck2_3z["пик"][voltage]
                )
            if voltage in ck2_2z.get("ночь", {}):
                mwh_n = float(np.nansum(grid_prof_mw[:, NIGHT_HOURS]))
                mwh_d = grid_mwh - mwh_n
                cat_costs["2 ЦК (2 зоны)"] = mwh_n * ck2_2z["ночь"][voltage] + mwh_d * ck2_2z["день"][voltage]

        cat_costs["3 ЦК"] = float(np.nansum(grid_prof_mw * rates_3[voltage])) + p_opt_mw * cap_opt_3
        cat_costs["4 ЦК"] = float(np.nansum(grid_prof_mw * rates_4[voltage])) + p_opt_mw * cap_opt_4 + p_net_mw * cap_net_4[voltage]

        if selected_ck != "Авто (оптимальная)" and selected_ck in cat_costs:
            active_ck = selected_ck
            grid_cost = cat_costs[selected_ck]
        else:
            active_ck = min(cat_costs, key=cat_costs.get)
            grid_cost = cat_costs[active_ck]

        gpu_opex_cost = gen_kwh_total * gpu_opex_per_kwh
        total_energy_cost = grid_cost + gpu_opex_cost

        if idx == 0:
            base_total_cost = total_energy_cost

        save_month = base_total_cost - total_energy_cost
        reduction_pct = (save_month / base_total_cost * 100.0) if base_total_cost > 0 else 0.0

        rows_out.append({
            "Сценарий": sc["name"],
            "p_kw": p_gpu,
            "Выработка ГПУ, кВт·ч": round(gen_kwh_total, 0),
            "Покупка из сети, кВт·ч": round(grid_mwh * 1000.0, 0),
            "ЦК": active_ck,
            "Счёт за сеть, ₽": round(grid_cost, 2),
            "Газ + ТО ГПУ, ₽": round(gpu_opex_cost, 2),
            "Итого затраты, ₽": round(total_energy_cost, 2),
            "Экономия в мес., ₽": 0.0 if idx == 0 else round(save_month, 2),
            "Экономия в год, ₽": 0.0 if idx == 0 else round(save_month * 12.0, 2),
            "Снижение затрат, %": 0.0 if idx == 0 else round(reduction_pct, 2),
            "opex_per_kwh": round(gpu_opex_per_kwh, 2)
        })

    return pd.DataFrame(rows_out)

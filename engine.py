import os, re, glob, calendar
import xml.etree.ElementTree as ET
import numpy as np
import pandas as pd

VOLTAGE_MAP = {"ВН": 0, "СН1": 1, "СН2": 2, "НН": 3}
SO_PLANNED_HOURS_2026 = {
    1: list(range(7, 21)), 2: list(range(7, 13)) + list(range(16, 21)), 3: list(range(7, 21)),
    4: list(range(7, 15)) + list(range(17, 21)), 5: list(range(7, 15)) + list(range(19, 21)),
    6: list(range(7, 16)) + list(range(19, 21)), 7: list(range(7, 17)) + list(range(19, 21)),
    8: list(range(7, 21)), 9: list(range(7, 15)) + list(range(17, 21)), 10: list(range(7, 21)),
    11: list(range(7, 11)) + list(range(15, 21)), 12: list(range(7, 12)) + list(range(14, 21)),
}
NIGHT_HOURS = [23, 0, 1, 2, 3, 4, 5, 6]
PEAK_HOURS = [7, 8, 9, 17, 18, 19, 20]

def detect_power_group(max_kw):
    if max_kw < 670.0:
        return "less_670"
    elif max_kw < 10000.0:
        return "670_10mw"
    return "more_10mw"

def _to_float(val):
    if pd.isna(val): return None
    if isinstance(val, (int, float, np.number)): return float(val)
    s = re.sub(r"[^0-9.\-]", "", str(val).strip().replace("\xa0", "").replace(" ", "").replace(",", "."))
    return None if s in ("", "-", ".") else float(s)

def _parse_full_date(val, default_year=2026, default_month=10):
    if pd.isna(val): return None
    if hasattr(val, "year") and hasattr(val, "month") and hasattr(val, "day"):
        return (int(val.year), int(val.month), int(val.day))
    s = str(val).strip()
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})", s)
    if m:
        y = int(m.group(3))
        if y < 100: y += 2000
        return (y, int(m.group(2)), int(m.group(1)))
    m2 = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m2:
        return (int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
    if s.isdigit() and 1 <= int(s) <= 31:
        return (default_year, default_month, int(s))
    return None

def _parse_date_to_day(val):
    dt = _parse_full_date(val)
    return dt[2] if dt else None

def get_so_peaks(year=2026, month=10):
    files = glob.glob("tariffs/*calcfacthour*.xls*")
    peaks = {}
    if files:
        try:
            df = pd.read_excel(files[0], header=None)
            for r in range(len(df)):
                c0 = str(df.iat[r, 0]).strip() if pd.notna(df.iat[r, 0]) else ""
                m = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})$", c0)
                if m and pd.notna(df.iat[r, 1]) and int(m.group(2)) == month and int(m.group(3)) == year:
                    peaks[int(m.group(1)) - 1] = int(float(df.iat[r, 1])) - 1
        except Exception: pass
    if peaks: return peaks
    _, days_in_m = calendar.monthrange(year, month)
    ph = SO_PLANNED_HOURS_2026.get(month, list(range(7, 21)))
    for d in range(days_in_m):
        if calendar.weekday(year, month, d + 1) < 5:
            peaks[d] = ph[min(len(ph) - 1, (d * 3) % len(ph))]
    return peaks

def load_multi_period_profiles(file_obj, filename, default_year=2026, default_month=10):
    """Возвращает словарь {(year, month): np.ndarray(days, 24)} для любого Excel/XML файла."""
    ext = os.path.splitext(filename.lower())[1]
    if ext == ".xml":
        raw = file_obj.read() if hasattr(file_obj, "read") else open(file_obj, "rb").read()
        root = ET.fromstring(raw)
        day_str = next((el.text.strip() for el in root.iter() if el.tag.split("}")[-1] == "day" and el.text), None)
        y, m, d = default_year, default_month, 1
        if day_str and len(day_str) == 8 and day_str.isdigit():
            y, m, d = int(day_str[:4]), int(day_str[4:6]), int(day_str[6:8])
        _, dim = calendar.monthrange(y, m)
        prof = np.zeros((dim, 24), dtype=float)
        hourly = np.zeros(24, dtype=float)
        for mc in root.iter():
            if mc.tag.split("}")[-1] == "measuringchannel" and mc.attrib.get("code", "") in ("01", "1", "1.0"):
                for per in mc:
                    if per.tag.split("}")[-1] == "period":
                        st_s = per.attrib.get("start", "")
                        if len(st_s) >= 2 and st_s[:2].isdigit() and 0 <= int(st_s[:2]) < 24:
                            for v in per:
                                if v.tag.split("}")[-1] == "value" and v.text:
                                    hourly[int(st_s[:2])] += float(v.text.replace(",", "."))
        prof[max(0, min(dim - 1, d - 1)), :] = hourly
        return {(y, m): prof}

    df = pd.read_excel(file_obj, header=None)
    rows, cols = df.shape
    buckets = {}

    # 1. Табличный формат (Дата | 0:00..23:00)
    found_wide = 0
    for r in range(rows):
        dt = _parse_full_date(df.iat[r, 0], default_year=default_year, default_month=default_month)
        if dt is not None:
            y, m, d = dt
            if 1 <= m <= 12 and 1 <= d <= 31:
                vals = [v for v in (_to_float(df.iat[r, c]) for c in range(1, cols)) if v is not None]
                if len(vals) >= 24:
                    if (y, m) not in buckets:
                        _, dim = calendar.monthrange(y, m)
                        buckets[(y, m)] = np.zeros((dim, 24), dtype=float)
                    dim = buckets[(y, m)].shape[0]
                    if d <= dim:
                        buckets[(y, m)][d - 1, :] = vals[:24]
                        found_wide += 1
    if found_wide >= 1:
        return buckets

    # 2. Плоский формат (Дата | Час | кВт*ч)
    for r in range(rows):
        dt = _parse_full_date(df.iat[r, 0], default_year=default_year, default_month=default_month)
        if dt is not None and cols >= 3:
            y, m, d = dt
            hr, kwh = _to_float(df.iat[r, 1]), _to_float(df.iat[r, 2])
            if hr is not None and kwh is not None and 1 <= m <= 12:
                h_idx = int(hr) - 1 if 1 <= int(hr) <= 24 else int(hr)
                if 0 <= h_idx < 24:
                    if (y, m) not in buckets:
                        _, dim = calendar.monthrange(y, m)
                        buckets[(y, m)] = np.zeros((dim, 24), dtype=float)
                    if d <= buckets[(y, m)].shape[0]:
                        buckets[(y, m)][d - 1, h_idx] = kwh

    if not buckets:
        _, dim = calendar.monthrange(default_year, default_month)
        buckets[(default_year, default_month)] = np.zeros((dim, 24), dtype=float)
    return buckets

def load_profile_from_file(file_obj, filename, days_in_month=31):
    buckets = load_multi_period_profiles(file_obj, filename)
    first_key = sorted(buckets.keys())[0]
    arr = buckets[first_key]
    if arr.shape[0] == days_in_month:
        return arr
    out = np.zeros((days_in_month, 24), dtype=float)
    m_days = min(days_in_month, arr.shape[0])
    out[:m_days, :] = arr[:m_days, :]
    return out

def _find_punc_file(power_group):
    pats = {"less_670": ["tariffs/*менее 670*.xls*"], "670_10mw": ["tariffs/*от 670*.xls*"], "more_10mw": ["tariffs/*не менее 10*.xls*"]}
    for pat in pats.get(power_group, pats["670_10mw"]):
        m = glob.glob(pat)
        if m: return m[0]
    return next((f for f in glob.glob("tariffs/*.xls*") if "calcfacthour" not in f and "почасовки" not in f), None)

def _parse_hourly_block(df, start_row, days_in_month=31):
    rows, cols = df.shape
    hour_cols, data_start = [], start_row
    for r in range(start_row, min(start_row + 8, rows)):
        hc = [c for c in range(cols) if pd.notna(df.iat[r, c]) and re.search(r"\d{1,2}:00\s*-\s*\d{1,2}:00", str(df.iat[r, c]))]
        if len(hc) >= 24:
            hour_cols, data_start = hc[:24], r + 1
            break
    if len(hour_cols) < 24: return None
    mat = np.zeros((days_in_month, 24), dtype=float)
    cnt = 0
    for r in range(data_start, min(data_start + 40, rows)):
        d = _parse_date_to_day(df.iat[r, 0])
        if d is not None and 1 <= d <= days_in_month:
            for hi, c in enumerate(hour_cols):
                v = _to_float(df.iat[r, c])
                if v is not None: mat[d - 1, hi] = v / 1000.0
            cnt += 1
        elif cnt > 0: break
    return mat if cnt > 0 else None

def parse_tariff_workbook(power_group, contract_type="ДЭС", days_in_month=31):
    xl = pd.ExcelFile(_find_punc_file(power_group))
    is_dkp = (contract_type == "ДКП")
    res = {
        "ck1": [5.23342]*4, "ck2_3z": {"ночь": [2.78124]*4, "полупик": [4.98786]*4, "пик": [13.88055]*4},
        "ck2_2z": {"ночь": [2.78124]*4, "день": [7.84541]*4},
        "ck3_energy": {v: np.full((days_in_month, 24), 5.8) for v in range(4)},
        "ck4_energy": {v: np.full((days_in_month, 24), 3.3) for v in range(4)},
        "ck5_energy": {v: np.full((days_in_month, 24), 5.8) for v in range(4)},
        "ck6_energy": {v: np.full((days_in_month, 24), 3.3) for v in range(4)},
        "cap_opt": 1214.72528, "cap_net": [1234.59966, 1795.52063, 2616.46567, 2990.00710],
        "plan_rate": -0.00187, "abs_diff_rate": 0.41163,
        "dev_up": np.zeros((days_in_month, 24)), "dev_dn": np.zeros((days_in_month, 24)),
    }
    for sheet in xl.sheet_names:
        df = xl.parse(sheet, header=None)
        rows, cols = df.shape
        ht = " ".join(str(df.iat[r, c]) for r in range(min(15, rows)) for c in range(min(30, cols)) if pd.notna(df.iat[r, c])).lower()
        if (("купли-продажи" in ht) and ("энергоснабжения" not in ht)) != is_dkp: continue
        if "первая ценовая категория" in ht or "1-2" in sheet:
            for r in range(rows):
                rs = " ".join(str(df.iat[r, c]) for c in range(cols) if pd.notna(df.iat[r, c])).lower()
                if "предельный уровень нерегулируемых цен, рублей/мвт" in rs and r < 25:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 100]
                    if len(nums) >= 4: res["ck1"] = nums[:4]
                elif "ночная (3)" in rs:
                    for off, k in [(0, "ночь"), (1, "полупик"), (2, "пик")]:
                        if r + off < rows:
                            nums = [x / 1000.0 for x in (_to_float(df.iat[r + off, c]) for c in range(cols)) if x is not None and x > 100]
                            if len(nums) >= 4: res["ck2_3z"][k] = nums[:4]
                elif "ночная (2)" in rs:
                    for off, k in [(0, "ночь"), (1, "день")]:
                        if r + off < rows:
                            nums = [x / 1000.0 for x in (_to_float(df.iat[r + off, c]) for c in range(cols)) if x is not None and x > 100]
                            if len(nums) >= 4: res["ck2_2z"][k] = nums[:4]
        ck_num = 3 if "третья ценовая" in ht else 4 if "четвертая ценовая" in ht else 5 if "пятая ценовая" in ht else 6 if "шестая ценовая" in ht else None
        if ck_num:
            for r in range(rows):
                row_s = " ".join(str(df.iat[r, c]) for c in range(cols) if pd.notna(df.iat[r, c]))
                low_s = row_s.lower()
                if "отпущенных на уровне напряжения" in low_s:
                    vi = 0 if re.search(r"\b(ВН|BH)\b", row_s) else 2 if re.search(r"(СН\s*II|CH\s*II|СН2)", row_s) else 1 if re.search(r"(СН\s*I|CH\s*I|СН1)", row_s) else 3 if re.search(r"\b(НН|HH)\b", row_s) else None
                    if vi is not None:
                        mat = _parse_hourly_block(df, r + 1, days_in_month)
                        if mat is not None: res[f"ck{ck_num}_energy"][vi] = mat
                elif "превышения фактического почасового объема" in low_s:
                    m_up = _parse_hourly_block(df, r + 1, days_in_month)
                    if m_up is not None: res["dev_up"] = m_up
                elif "превышения планового почасового объема" in low_s:
                    m_dn = _parse_hourly_block(df, r + 1, days_in_month)
                    if m_dn is not None: res["dev_dn"] = m_dn
                elif "ставка для суммы плановых почасовых объемов" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and abs(x) < 500]
                    if nums: res["plan_rate"] = nums[-1]
                elif "ставка для суммы абсолютных значений разностей" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 0]
                    if nums: res["abs_diff_rate"] = nums[-1]
                elif "ставка за мощность, приобретаемую потребителем" in low_s and r + 1 < rows:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r + 1, c]) for c in range(cols)) if x is not None and x > 100000]
                    if nums: res["cap_opt"] = nums[0]
                elif "ставка тарифа на услуги по передаче электрической энергии за содержание" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 100000]
                    if len(nums) >= 4: res["cap_net"] = nums[:4]
    return res

def build_plan_profile(prof_kwh, plan_kwh=None, mape_pct=5.0):
    if plan_kwh is not None and np.sum(plan_kwh) > 0: return plan_kwh
    if mape_pct <= 0.001: return prof_kwh.copy()
    rng = np.random.default_rng(42)
    return np.maximum(0.0, prof_kwh * (1.0 + rng.choice([-1.0, 1.0], size=prof_kwh.shape) * (mape_pct / 100.0)))

def _calc_56_dev_cost(fact_kwh, plan_kwh, tariffs):
    diff = fact_kwh - plan_kwh
    return float(np.sum(plan_kwh)) * tariffs["plan_rate"] + float(np.sum(np.abs(diff))) * tariffs["abs_diff_rate"] + float(np.sum(np.maximum(0.0, diff) * tariffs["dev_up"])) + float(np.sum(np.maximum(0.0, -diff) * tariffs["dev_dn"]))

def calculate_all(prof_kwh, voltage, power_group, contract_type="ДЭС", year=2026, month=10, plan_kwh=None, mape_pct=5.0):
    days_in_month = prof_kwh.shape[0]
    v_idx = VOLTAGE_MAP[voltage]
    tariffs = parse_tariff_workbook(power_group, contract_type=contract_type, days_in_month=days_in_month)
    so_peaks = get_so_peaks(year=year, month=month)
    planned_net_hours = SO_PLANNED_HOURS_2026.get(month, list(range(7, 21)))
    total_kwh, max_hour_kw = float(np.sum(prof_kwh)), float(np.max(prof_kwh))
    peak_vals = [prof_kwh[d, h] for d, h in so_peaks.items() if d < days_in_month]
    p_opt_kw = float(np.mean(peak_vals)) if peak_vals else 0.0
    work_days = [d for d in range(days_in_month) if calendar.weekday(year, month, d + 1) < 5]
    p_net_kw = float(np.mean([float(np.max(prof_kwh[d, planned_net_hours])) for d in work_days])) if work_days else 0.0
    cap_opt_cost, cap_net_cost = p_opt_kw * tariffs["cap_opt"], p_net_kw * tariffs["cap_net"][v_idx]
    results = []
    if power_group == "less_670" and voltage != "ВН":
        c1 = total_kwh * tariffs["ck1"][v_idx]
        results.append({"category": "1 ЦК (одноставочная)", "note": "Учёт в целом за расчётный период", "cost_no_vat": c1, "price_kwh_no_vat": c1 / total_kwh if total_kwh > 0 else 0.0})
        nk = float(np.sum(prof_kwh[:, NIGHT_HOURS]))
        pk = float(np.sum(prof_kwh[:, PEAK_HOURS]))
        hk = float(np.sum(prof_kwh[:, [h for h in range(24) if h not in NIGHT_HOURS and h not in PEAK_HOURS]]))
        c2_3 = nk * tariffs["ck2_3z"]["ночь"][v_idx] + hk * tariffs["ck2_3z"]["полупик"][v_idx] + pk * tariffs["ck2_3z"]["пик"][v_idx]
        results.append({"category": "2 ЦК (3 зоны суток)", "note": "Пик / полупик / ночь (Приказ ФАС)", "cost_no_vat": c2_3, "price_kwh_no_vat": c2_3 / total_kwh if total_kwh > 0 else 0.0})
        dk = float(np.sum(prof_kwh[:, [h for h in range(24) if h not in NIGHT_HOURS]]))
        c2_2 = nk * tariffs["ck2_2z"]["ночь"][v_idx] + dk * tariffs["ck2_2z"]["день"][v_idx]
        results.append({"category": "2 ЦК (2 зоны суток)", "note": "День (07:00–23:00) / ночь (23:00–07:00)", "cost_no_vat": c2_2, "price_kwh_no_vat": c2_2 / total_kwh if total_kwh > 0 else 0.0})
    c3 = float(np.sum(prof_kwh * tariffs["ck3_energy"][v_idx])) + cap_opt_cost
    results.append({"category": "3 ЦК (почасовая + 1-ст. передача)", "note": "Оптовая мощность по пику СО ЕЭС", "cost_no_vat": c3, "price_kwh_no_vat": c3 / total_kwh if total_kwh > 0 else 0.0})
    c4 = float(np.sum(prof_kwh * tariffs["ck4_energy"][v_idx])) + cap_opt_cost + cap_net_cost
    results.append({"category": "4 ЦК (почасовая + 2-ст. передача)", "note": "Оптовая + сетевая мощность (план. пик)", "cost_no_vat": c4, "price_kwh_no_vat": c4 / total_kwh if total_kwh > 0 else 0.0})
    active_plan = build_plan_profile(prof_kwh, plan_kwh=plan_kwh, mape_pct=mape_pct)
    dev_cost = _calc_56_dev_cost(prof_kwh, active_plan, tariffs)
    plan_lbl = "по загруженному плану" if (plan_kwh is not None and np.sum(plan_kwh) > 0) else f"ошибка плана ±{mape_pct:.0f}%"
    c5 = float(np.sum(prof_kwh * tariffs["ck5_energy"][v_idx])) + cap_opt_cost + dev_cost
    results.append({"category": "5 ЦК (план + 1-ст. передача)", "note": f"Оптовая мощн. + отклонения ({plan_lbl})", "cost_no_vat": c5, "price_kwh_no_vat": c5 / total_kwh if total_kwh > 0 else 0.0})
    c6 = float(np.sum(prof_kwh * tariffs["ck6_energy"][v_idx])) + cap_opt_cost + cap_net_cost + dev_cost
    results.append({"category": "6 ЦК (план + 2-ст. передача)", "note": f"Опт. + сет. мощн. + откл. ({plan_lbl})", "cost_no_vat": c6, "price_kwh_no_vat": c6 / total_kwh if total_kwh > 0 else 0.0})
    return {"total_kwh": total_kwh, "max_hour_kw": max_hour_kw, "p_opt_kw": p_opt_kw, "p_net_kw": p_net_kw, "peaks": list(so_peaks.items()), "results": results, "tariffs": tariffs}

def calculate_multi_period_summary(buckets, voltage, power_group, contract_type="ДЭС", mape_pct=5.0, alt_3ck_mode=False):
    month_names = {1: "Янв", 2: "Фев", 3: "Мар", 4: "Апр", 5: "Май", 6: "Июн", 7: "Июл", 8: "Авг", 9: "Сен", 10: "Окт", 11: "Ноя", 12: "Дек"}
    rows = []
    for (y, m) in sorted(buckets.keys()):
        prof = buckets[(y, m)]
        c = calculate_all(prof, voltage, power_group, contract_type=contract_type, year=y, month=m, mape_pct=mape_pct)
        if alt_3ck_mode:
            dk = round(c["p_net_kw"]) - c["p_opt_kw"]
            for it in c["results"]:
                if it["category"].startswith("3 ЦК"):
                    it["cost_no_vat"] += dk * c["tariffs"]["cap_opt"]
        row = {"Период": f"{month_names[m]} {y}", "year": y, "month": m, "Объём, кВт·ч": c["total_kwh"], "Пик, кВт": c["max_hour_kw"], "Опт. мощн., кВт": c["p_opt_kw"], "Сет. мощн., кВт": c["p_net_kw"]}
        for it in c["results"]:
            short_ck = it["category"].split(" (")[0]
            if it["category"].startswith("2 ЦК"):
                short_ck = it["category"].replace(" суток)", ")")
            row[short_ck] = it["cost_no_vat"]
        rows.append(row)
    return pd.DataFrame(rows)

def _pick_active_ck_row(df_res, selected_ck):
    if selected_ck != "Авто (оптимальная)":
        m = df_res[df_res["category"].str.startswith(selected_ck.split(" (")[0])]
        if not m.empty: return m.iloc[0]
    return df_res.loc[df_res["cost_no_vat"].idxmin()]

def build_detailed_report(prof_kwh, voltage, power_group, selected_ck="Авто (оптимальная)", alt_3ck_mode=False, contract_type="ДЭС", year=2026, month=10, plan_kwh=None, mape_pct=5.0):
    days_in_month = prof_kwh.shape[0]
    v_idx = VOLTAGE_MAP[voltage]
    calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month, plan_kwh=plan_kwh, mape_pct=mape_pct)
    tariffs, so_peaks = calc["tariffs"], dict(calc["peaks"])
    planned_net_hours = SO_PLANNED_HOURS_2026.get(month, list(range(7, 21)))
    if alt_3ck_mode:
        delta_kw = round(calc["p_net_kw"]) - calc["p_opt_kw"]
        for item in calc["results"]:
            if item["category"].startswith("3 ЦК"):
                item["cost_no_vat"] += delta_kw * tariffs["cap_opt"]
                item["price_kwh_no_vat"] = item["cost_no_vat"] / calc["total_kwh"]
    active_row = _pick_active_ck_row(pd.DataFrame(calc["results"]), selected_ck)
    active_ck_name, total_bill, total_kwh = active_row["category"], float(active_row["cost_no_vat"]), calc["total_kwh"]
    kotel_1st = [2.67482, 3.87364, 5.26432, 5.98914][v_idx]
    kotel_loss = [0.74572, 0.72844, 0.79206, 0.93113][v_idx]
    is_two_part_net = any(active_ck_name.startswith(p) for p in ("4 ЦК", "6 ЦК"))
    is_hourly = any(active_ck_name.startswith(p) for p in ("3 ЦК", "4 ЦК", "5 ЦК", "6 ЦК"))
    net_cost = 0.0 if contract_type == "ДКП" else (total_kwh * kotel_loss + calc["p_net_kw"] * tariffs["cap_net"][v_idx] if is_two_part_net else total_kwh * kotel_1st)
    sbyt_cost = total_kwh * {"less_670": 0.42, "670_10mw": 0.28, "more_10mw": 0.19}.get(power_group, 0.28)
    infra_cost = total_kwh * 0.00850
    opt_cost = max(0.0, total_bill - net_cost - sbyt_cost - infra_cost)
    items = [
        {"№": 1, "Сектор / составляющая": "Оптовый рынок электроэнергии и мощности (РСВ + БР + ОРМ)", "Показатель объёма": "Почасовой объём + оптовый пик СО ЕЭС", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": opt_cost / total_kwh, "Стоимость без НДС, ₽": opt_cost, "Доля в счёте, %": opt_cost / total_bill * 100},
        {"№": 2, "Сектор / составляющая": "Услуги по передаче электроэнергии (котловой тариф ТСО)", "Показатель объёма": "2-ставочный (содерж. + потери)" if is_two_part_net else "1-ставочный котловой тариф", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": net_cost / total_kwh, "Стоимость без НДС, ₽": net_cost, "Доля в счёте, %": net_cost / total_bill * 100},
        {"№": 3, "Сектор / составляющая": "Сбытовая надбавка Гарантирующего поставщика", "Показатель объёма": "Отпуск из сети", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": sbyt_cost / total_kwh, "Стоимость без НДС, ₽": sbyt_cost, "Доля в счёте, %": sbyt_cost / total_bill * 100},
        {"№": 4, "Сектор / составляющая": "Инфраструктурные платежи (АО «АТС», АО «ЦФР», СО ЕЭС)", "Показатель объёма": "Отпуск из сети", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": 0.00850, "Стоимость без НДС, ₽": infra_cost, "Доля в счёте, %": infra_cost / total_bill * 100},
    ]
    sectors = [
        {"Сектор затрат": "Оптовый рынок (э/э + мощность)", "Сумма без НДС, ₽": opt_cost, "Доля, %": opt_cost / total_bill * 100},
        {"Сектор затрат": "Передача электроэнергии (сети)", "Сумма без НДС, ₽": net_cost, "Доля, %": net_cost / total_bill * 100},
        {"Сектор затрат": "Сбытовая надбавка ГП", "Сумма без НДС, ₽": sbyt_cost, "Доля, %": sbyt_cost / total_bill * 100},
        {"Сектор затрат": "Инфраструктура ОРЭМ", "Сумма без НДС, ₽": infra_cost, "Доля, %": infra_cost / total_bill * 100},
    ]
    e_mat = tariffs["ck4_energy"][v_idx] if is_two_part_net else tariffs["ck3_energy"][v_idx]
    daily_rows = []
    for d in range(days_in_month):
        is_work = calendar.weekday(year, month, d + 1) < 5
        d_kwh = float(np.sum(prof_kwh[d, :]))
        d_cost = float(np.sum(prof_kwh[d, :] * e_mat[d, :])) if is_hourly else d_kwh * (total_bill / total_kwh)
        so_h = so_peaks.get(d, None)
        daily_rows.append({"Дата": f"{d+1:02d}.{month:02d}.{year}", "Тип дня": "Рабочий" if is_work else "Выходной", "Объём, кВт·ч": d_kwh, "Макс. в пик 8–21 ч., кВт": float(np.max(prof_kwh[d, planned_net_hours])) if is_work else np.nan, "Час пика СО ЕЭС": f"{so_h}:00–{so_h+1}:00" if so_h is not None else "—", "Нагрузка в пик СО, кВт": float(prof_kwh[d, so_h]) if so_h is not None else np.nan, "Цена э/э за сутки, ₽/кВт·ч": d_cost / d_kwh if d_kwh > 0 else 0.0, "Стоимость э/э (без мощн.), ₽": d_cost})
    return {"active_ck": active_ck_name, "total_bill": total_bill, "total_kwh": total_kwh, "final_avg_price": total_bill / total_kwh, "df_items": pd.DataFrame(items), "df_sectors": pd.DataFrame(sectors), "df_daily": pd.DataFrame(daily_rows)}

def simulate_bess_scenarios(prof_kwh, voltage, power_group, scenarios_cfg, selected_ck="Авто (оптимальная)", efficiency=0.90, contract_type="ДЭС", year=2026, month=10):
    base_calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month)
    base_row = _pick_active_ck_row(pd.DataFrame(base_calc["results"]), selected_ck)
    base_cost = float(base_row["cost_no_vat"])
    rows = [{"Сценарий": "Базовый профиль (без СНЭЭ)", "Попадание в пик СО": "—", "Расчётная ЦК": base_row["category"].split(" (")[0], "Оптовая мощн., кВт": base_calc["p_opt_kw"], "Сетевая мощн., кВт": base_calc["p_net_kw"], "Итого без НДС, ₽": base_cost, "Экономия в мес., ₽": 0.0, "Экономия в год, ₽": 0.0, "Снижение счёта, %": 0.0}]
    so_peaks, rng = dict(base_calc["peaks"]), np.random.default_rng(101)
    for sc in scenarios_cfg:
        p_kw, e_kwh, hit_prob = float(sc["p_kw"]), float(sc["e_kwh"]), float(sc["hit_pct"]) / 100.0
        sim_prof = prof_kwh.copy()
        for d in range(prof_kwh.shape[0]):
            for h in range(1, 6): sim_prof[d, h] += (e_kwh / efficiency) / 5.0
            peak_h = so_peaks.get(d, None)
            if peak_h is not None and rng.random() <= hit_prob:
                for off in range(max(1, int(round(e_kwh / max(1.0, p_kw))))):
                    th = min(22, peak_h + off)
                    sim_prof[d, th] = max(0.0, sim_prof[d, th] - p_kw)
        sc_calc = calculate_all(sim_prof, voltage, power_group, contract_type=contract_type, year=year, month=month)
        sc_row = _pick_active_ck_row(pd.DataFrame(sc_calc["results"]), selected_ck)
        sc_cost = float(sc_row["cost_no_vat"])
        save_m = base_cost - sc_cost
        rows.append({"Сценарий": sc["name"], "Попадание в пик СО": f"{int(sc['hit_pct'])}%", "Расчётная ЦК": sc_row["category"].split(" (")[0], "Оптовая мощн., кВт": sc_calc["p_opt_kw"], "Сетевая мощн., кВт": sc_calc["p_net_kw"], "Итого без НДС, ₽": sc_cost, "Экономия в мес., ₽": save_m, "Экономия в год, ₽": save_m * 12.0, "Снижение счёта, %": (save_m / base_cost * 100.0) if base_cost > 0 else 0.0})
    return pd.DataFrame(rows)

def simulate_gpu_scenarios(prof_kwh, voltage, power_group, gpu_scenarios, selected_ck="Авто (оптимальная)", gas_price_1000m3=7500.0, service_rub_kwh=0.85, contract_type="ДЭС", year=2026, month=10):
    base_calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month)
    base_row = _pick_active_ck_row(pd.DataFrame(base_calc["results"]), selected_ck)
    base_cost = float(base_row["cost_no_vat"])
    opex_per_kwh = (gas_price_1000m3 / 1000.0) * 0.2688 + service_rub_kwh
    rows = [{"Сценарий": "База (100% покупка из сети)", "p_kw": 0.0, "opex_per_kwh": opex_per_kwh, "Выработка ГПУ, кВт·ч": 0.0, "Покупка из сети, кВт·ч": base_calc["total_kwh"], "ЦК": base_row["category"].split(" (")[0], "Счёт за сеть, ₽": base_cost, "Газ + ТО ГПУ, ₽": 0.0, "Итого затраты, ₽": base_cost, "Экономия в мес., ₽": 0.0, "Экономия в год, ₽": 0.0, "Снижение затрат, %": 0.0}]
    for sc in gpu_scenarios:
        p_kw, eff_p, is_24 = float(sc["p_kw"]), float(sc["p_kw"]) * (float(sc["avail_pct"]) / 100.0), (sc["mode"] == "24/7")
        gen = np.zeros_like(prof_kwh)
        for d in range(prof_kwh.shape[0]):
            for h in range(24):
                if is_24 or (7 <= h <= 20): gen[d, h] = min(prof_kwh[d, h], eff_p)
        grid_prof = np.maximum(0.0, prof_kwh - gen)
        gen_kwh, grid_kwh = float(np.sum(gen)), float(np.sum(grid_prof))
        sc_calc = calculate_all(grid_prof, voltage, power_group, contract_type=contract_type, year=year, month=month)
        sc_row = _pick_active_ck_row(pd.DataFrame(sc_calc["results"]), selected_ck)
        grid_cost, gpu_opex = float(sc_row["cost_no_vat"]), gen_kwh * opex_per_kwh
        tot_cost = grid_cost + gpu_opex
        save_m = base_cost - tot_cost
        rows.append({"Сценарий": sc["name"], "p_kw": p_kw, "opex_per_kwh": opex_per_kwh, "Выработка ГПУ, кВт·ч": gen_kwh, "Покупка из сети, кВт·ч": grid_kwh, "ЦК": sc_row["category"].split(" (")[0], "Счёт за сеть, ₽": grid_cost, "Газ + ТО ГПУ, ₽": gpu_opex, "Итого затраты, ₽": tot_cost, "Экономия в мес., ₽": save_m, "Экономия в год, ₽": save_m * 12.0, "Снижение затрат, %": (save_m / base_cost * 100.0) if base_cost > 0 else 0.0})
    return pd.DataFrame(rows)

def _find_punc_file(power_group):
    pats = {"less_670": ["tariffs/*менее 670*.xls*"], "670_10mw": ["tariffs/*от 670*.xls*"], "more_10mw": ["tariffs/*не менее 10*.xls*"]}
    for pat in pats.get(power_group, pats["670_10mw"]):
        m = glob.glob(pat)
        if m: return m[0]
    return next((f for f in glob.glob("tariffs/*.xls*") if "calcfacthour" not in f and "почасовки" not in f), None)

def _parse_hourly_block(df, start_row, days_in_month=31):
    rows, cols = df.shape
    hour_cols, data_start = [], start_row
    for r in range(start_row, min(start_row + 8, rows)):
        hc = [c for c in range(cols) if pd.notna(df.iat[r, c]) and re.search(r"\d{1,2}:00\s*-\s*\d{1,2}:00", str(df.iat[r, c]))]
        if len(hc) >= 24:
            hour_cols, data_start = hc[:24], r + 1
            break
    if len(hour_cols) < 24: return None
    mat, cnt = np.zeros((days_in_month, 24), dtype=float), 0
    for r in range(data_start, min(data_start + 40, rows)):
        d = _parse_date_to_day(df.iat[r, 0])
        if d is not None and 1 <= d <= days_in_month:
            for hi, c in enumerate(hour_cols):
                v = _to_float(df.iat[r, c])
                if v is not None: mat[d - 1, hi] = v / 1000.0
            cnt += 1
        elif cnt > 0: break
    return mat if cnt > 0 else None

def parse_tariff_workbook(power_group, contract_type="ДЭС", days_in_month=31):
    xl = pd.ExcelFile(_find_punc_file(power_group))
    is_dkp = (contract_type == "ДКП")
    res = {
        "ck1": [5.23342]*4, "ck2_3z": {"ночь": [2.78124]*4, "полупик": [4.98786]*4, "пик": [13.88055]*4},
        "ck2_2z": {"ночь": [2.78124]*4, "день": [7.84541]*4},
        "ck3_energy": {v: np.full((days_in_month, 24), 5.8) for v in range(4)},
        "ck4_energy": {v: np.full((days_in_month, 24), 3.3) for v in range(4)},
        "ck5_energy": {v: np.full((days_in_month, 24), 5.8) for v in range(4)},
        "ck6_energy": {v: np.full((days_in_month, 24), 3.3) for v in range(4)},
        "cap_opt": 1214.72528, "cap_net": [1234.59966, 1795.52063, 2616.46567, 2990.00710],
        "plan_rate": -0.00187, "abs_diff_rate": 0.41163,
        "dev_up": np.zeros((days_in_month, 24)), "dev_dn": np.zeros((days_in_month, 24)),
    }
    for sheet in xl.sheet_names:
        df = xl.parse(sheet, header=None)
        rows, cols = df.shape
        ht = " ".join(str(df.iat[r, c]) for r in range(min(15, rows)) for c in range(min(30, cols)) if pd.notna(df.iat[r, c])).lower()
        if (("купли-продажи" in ht) and ("энергоснабжения" not in ht)) != is_dkp: continue
        if "первая ценовая категория" in ht or "1-2" in sheet:
            for r in range(rows):
                rs = " ".join(str(df.iat[r, c]) for c in range(cols) if pd.notna(df.iat[r, c])).lower()
                if "предельный уровень нерегулируемых цен, рублей/мвт" in rs and r < 25:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 100]
                    if len(nums) >= 4: res["ck1"] = nums[:4]
                elif "ночная (3)" in rs:
                    for off, k in [(0, "ночь"), (1, "полупик"), (2, "пик")]:
                        if r + off < rows:
                            nums = [x / 1000.0 for x in (_to_float(df.iat[r + off, c]) for c in range(cols)) if x is not None and x > 100]
                            if len(nums) >= 4: res["ck2_3z"][k] = nums[:4]
                elif "ночная (2)" in rs:
                    for off, k in [(0, "ночь"), (1, "день")]:
                        if r + off < rows:
                            nums = [x / 1000.0 for x in (_to_float(df.iat[r + off, c]) for c in range(cols)) if x is not None and x > 100]
                            if len(nums) >= 4: res["ck2_2z"][k] = nums[:4]
        ck_num = 3 if "третья ценовая" in ht else 4 if "четвертая ценовая" in ht else 5 if "пятая ценовая" in ht else 6 if "шестая ценовая" in ht else None
        if ck_num:
            for r in range(rows):
                row_s = " ".join(str(df.iat[r, c]) for c in range(cols) if pd.notna(df.iat[r, c]))
                low_s = row_s.lower()
                if "отпущенных на уровне напряжения" in low_s:
                    vi = 0 if re.search(r"\b(ВН|BH)\b", row_s) else 2 if re.search(r"(СН\s*II|CH\s*II|СН2)", row_s) else 1 if re.search(r"(СН\s*I|CH\s*I|СН1)", row_s) else 3 if re.search(r"\b(НН|HH)\b", row_s) else None
                    if vi is not None:
                        mat = _parse_hourly_block(df, r + 1, days_in_month)
                        if mat is not None: res[f"ck{ck_num}_energy"][vi] = mat
                elif "превышения фактического почасового объема" in low_s:
                    m_up = _parse_hourly_block(df, r + 1, days_in_month)
                    if m_up is not None: res["dev_up"] = m_up
                elif "превышения планового почасового объема" in low_s:
                    m_dn = _parse_hourly_block(df, r + 1, days_in_month)
                    if m_dn is not None: res["dev_dn"] = m_dn
                elif "ставка для суммы плановых почасовых объемов" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and abs(x) < 500]
                    if nums: res["plan_rate"] = nums[-1]
                elif "ставка для суммы абсолютных значений разностей" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 0]
                    if nums: res["abs_diff_rate"] = nums[-1]
                elif "ставка за мощность, приобретаемую потребителем" in low_s and r + 1 < rows:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r + 1, c]) for c in range(cols)) if x is not None and x > 100000]
                    if nums: res["cap_opt"] = nums[0]
                elif "ставка тарифа на услуги по передаче электрической энергии за содержание" in low_s:
                    nums = [x / 1000.0 for x in (_to_float(df.iat[r, c]) for c in range(cols)) if x is not None and x > 100000]
                    if len(nums) >= 4: res["cap_net"] = nums[:4]
    return res

def build_plan_profile(prof_kwh, plan_kwh=None, mape_pct=5.0):
    if plan_kwh is not None and np.sum(plan_kwh) > 0: return plan_kwh
    if mape_pct <= 0.001: return prof_kwh.copy()
    rng = np.random.default_rng(42)
    return np.maximum(0.0, prof_kwh * (1.0 + rng.choice([-1.0, 1.0], size=prof_kwh.shape) * (mape_pct / 100.0)))

def _calc_56_dev_cost(fact_kwh, plan_kwh, tariffs):
    diff = fact_kwh - plan_kwh
    return float(np.sum(plan_kwh)) * tariffs["plan_rate"] + float(np.sum(np.abs(diff))) * tariffs["abs_diff_rate"] + float(np.sum(np.maximum(0.0, diff) * tariffs["dev_up"])) + float(np.sum(np.maximum(0.0, -diff) * tariffs["dev_dn"]))

def calculate_all(prof_kwh, voltage, power_group, contract_type="ДЭС", year=2026, month=10, plan_kwh=None, mape_pct=5.0):
    days_in_month = prof_kwh.shape[0]
    v_idx = VOLTAGE_MAP[voltage]
    tariffs = parse_tariff_workbook(power_group, contract_type=contract_type, days_in_month=days_in_month)
    so_peaks = get_so_peaks(year=year, month=month)
    planned_net_hours = SO_PLANNED_HOURS_2026.get(month, list(range(7, 21)))
    total_kwh, max_hour_kw = float(np.sum(prof_kwh)), float(np.max(prof_kwh))
    peak_vals = [prof_kwh[d, h] for d, h in so_peaks.items() if d < days_in_month]
    p_opt_kw = float(np.mean(peak_vals)) if peak_vals else 0.0
    work_days = [d for d in range(days_in_month) if calendar.weekday(year, month, d + 1) < 5]
    p_net_kw = float(np.mean([float(np.max(prof_kwh[d, planned_net_hours])) for d in work_days])) if work_days else 0.0
    cap_opt_cost, cap_net_cost = p_opt_kw * tariffs["cap_opt"], p_net_kw * tariffs["cap_net"][v_idx]
    results = []
    if power_group == "less_670" and voltage != "ВН":
        c1 = total_kwh * tariffs["ck1"][v_idx]
        results.append({"category": "1 ЦК (одноставочная)", "note": "Учёт в целом за расчётный период", "cost_no_vat": c1, "price_kwh_no_vat": c1 / total_kwh if total_kwh > 0 else 0.0})
        nk = float(np.sum(prof_kwh[:, NIGHT_HOURS]))
        pk = float(np.sum(prof_kwh[:, PEAK_HOURS]))
        hk = float(np.sum(prof_kwh[:, [h for h in range(24) if h not in NIGHT_HOURS and h not in PEAK_HOURS]]))
        c2_3 = nk * tariffs["ck2_3z"]["ночь"][v_idx] + hk * tariffs["ck2_3z"]["полупик"][v_idx] + pk * tariffs["ck2_3z"]["пик"][v_idx]
        results.append({"category": "2 ЦК (3 зоны суток)", "note": "Пик / полупик / ночь (Приказ ФАС)", "cost_no_vat": c2_3, "price_kwh_no_vat": c2_3 / total_kwh if total_kwh > 0 else 0.0})
        dk = float(np.sum(prof_kwh[:, [h for h in range(24) if h not in NIGHT_HOURS]]))
        c2_2 = nk * tariffs["ck2_2z"]["ночь"][v_idx] + dk * tariffs["ck2_2z"]["день"][v_idx]
        results.append({"category": "2 ЦК (2 зоны суток)", "note": "День (07:00–23:00) / ночь (23:00–07:00)", "cost_no_vat": c2_2, "price_kwh_no_vat": c2_2 / total_kwh if total_kwh > 0 else 0.0})
    c3 = float(np.sum(prof_kwh * tariffs["ck3_energy"][v_idx])) + cap_opt_cost
    results.append({"category": "3 ЦК (почасовая + 1-ст. передача)", "note": "Оптовая мощность по пику СО ЕЭС", "cost_no_vat": c3, "price_kwh_no_vat": c3 / total_kwh if total_kwh > 0 else 0.0})
    c4 = float(np.sum(prof_kwh * tariffs["ck4_energy"][v_idx])) + cap_opt_cost + cap_net_cost
    results.append({"category": "4 ЦК (почасовая + 2-ст. передача)", "note": "Оптовая + сетевая мощность (план. пик)", "cost_no_vat": c4, "price_kwh_no_vat": c4 / total_kwh if total_kwh > 0 else 0.0})
    active_plan = build_plan_profile(prof_kwh, plan_kwh=plan_kwh, mape_pct=mape_pct)
    dev_cost = _calc_56_dev_cost(prof_kwh, active_plan, tariffs)
    plan_lbl = "по загруженному плану" if (plan_kwh is not None and np.sum(plan_kwh) > 0) else f"ошибка плана ±{mape_pct:.0f}%"
    c5 = float(np.sum(prof_kwh * tariffs["ck5_energy"][v_idx])) + cap_opt_cost + dev_cost
    results.append({"category": "5 ЦК (план + 1-ст. передача)", "note": f"Оптовая мощн. + отклонения ({plan_lbl})", "cost_no_vat": c5, "price_kwh_no_vat": c5 / total_kwh if total_kwh > 0 else 0.0})
    c6 = float(np.sum(prof_kwh * tariffs["ck6_energy"][v_idx])) + cap_opt_cost + cap_net_cost + dev_cost
    results.append({"category": "6 ЦК (план + 2-ст. передача)", "note": f"Опт. + сет. мощн. + откл. ({plan_lbl})", "cost_no_vat": c6, "price_kwh_no_vat": c6 / total_kwh if total_kwh > 0 else 0.0})
    return {"total_kwh": total_kwh, "max_hour_kw": max_hour_kw, "p_opt_kw": p_opt_kw, "p_net_kw": p_net_kw, "peaks": list(so_peaks.items()), "results": results, "tariffs": tariffs}

def calculate_multi_period_summary(buckets, voltage, power_group, contract_type="ДЭС", mape_pct=5.0, alt_3ck_mode=False):
    mnames = {1: "Янв", 2: "Фев", 3: "Мар", 4: "Апр", 5: "Май", 6: "Июн", 7: "Июл", 8: "Авг", 9: "Сен", 10: "Окт", 11: "Ноя", 12: "Дек"}
    rows = []
    for (y, m) in sorted(buckets.keys()):
        c = calculate_all(buckets[(y, m)], voltage, power_group, contract_type=contract_type, year=y, month=m, mape_pct=mape_pct)
        if alt_3ck_mode:
            dk = round(c["p_net_kw"]) - c["p_opt_kw"]
            for it in c["results"]:
                if it["category"].startswith("3 ЦК"): it["cost_no_vat"] += dk * c["tariffs"]["cap_opt"]
        row = {"Период": f"{mnames[m]} {y}", "Объём, кВт·ч": round(c["total_kwh"], 1), "Пик, кВт": round(c["max_hour_kw"], 1), "Опт. мощн., кВт": round(c["p_opt_kw"], 2), "Сет. мощн., кВт": round(c["p_net_kw"], 2)}
        for it in c["results"]:
            row[it["category"].split(" (")[0]] = round(it["cost_no_vat"], 2)
        rows.append(row)
    return pd.DataFrame(rows)

def _pick_active_ck_row(df_res, selected_ck):
    if selected_ck != "Авто (оптимальная)":
        m = df_res[df_res["category"].str.startswith(selected_ck.split(" (")[0])]
        if not m.empty: return m.iloc[0]
    return df_res.loc[df_res["cost_no_vat"].idxmin()]

def build_detailed_report(prof_kwh, voltage, power_group, selected_ck="Авто (оптимальная)", alt_3ck_mode=False, contract_type="ДЭС", year=2026, month=10, plan_kwh=None, mape_pct=5.0):
    days_in_month, v_idx = prof_kwh.shape[0], VOLTAGE_MAP[voltage]
    calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month, plan_kwh=plan_kwh, mape_pct=mape_pct)
    tariffs, so_peaks = calc["tariffs"], dict(calc["peaks"])
    planned_net_hours = SO_PLANNED_HOURS_2026.get(month, list(range(7, 21)))
    if alt_3ck_mode:
        delta_kw = round(calc["p_net_kw"]) - calc["p_opt_kw"]
        for item in calc["results"]:
            if item["category"].startswith("3 ЦК"):
                item["cost_no_vat"] += delta_kw * tariffs["cap_opt"]
                item["price_kwh_no_vat"] = item["cost_no_vat"] / calc["total_kwh"]
    active_row = _pick_active_ck_row(pd.DataFrame(calc["results"]), selected_ck)
    active_ck_name, total_bill, total_kwh = active_row["category"], float(active_row["cost_no_vat"]), calc["total_kwh"]
    kotel_1st = [2.67482, 3.87364, 5.26432, 5.98914][v_idx]
    kotel_loss = [0.74572, 0.72844, 0.79206, 0.93113][v_idx]
    is_two_part_net = any(active_ck_name.startswith(p) for p in ("4 ЦК", "6 ЦК"))
    is_hourly = any(active_ck_name.startswith(p) for p in ("3 ЦК", "4 ЦК", "5 ЦК", "6 ЦК"))
    net_cost = 0.0 if contract_type == "ДКП" else (total_kwh * kotel_loss + calc["p_net_kw"] * tariffs["cap_net"][v_idx] if is_two_part_net else total_kwh * kotel_1st)
    sbyt_cost = total_kwh * {"less_670": 0.42, "670_10mw": 0.28, "more_10mw": 0.19}.get(power_group, 0.28)
    infra_cost = total_kwh * 0.00850
    opt_cost = max(0.0, total_bill - net_cost - sbyt_cost - infra_cost)
    items = [
        {"№": 1, "Сектор / составляющая": "Оптовый рынок электроэнергии и мощности (РСВ + БР + ОРМ)", "Показатель объёма": "Почасовой объём + оптовый пик СО ЕЭС", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": opt_cost / total_kwh, "Стоимость без НДС, ₽": opt_cost, "Доля в счёте, %": opt_cost / total_bill * 100},
        {"№": 2, "Сектор / составляющая": "Услуги по передаче электроэнергии (котловой тариф ТСО)", "Показатель объёма": "2-ставочный (содерж. + потери)" if is_two_part_net else "1-ставочный котловой тариф", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": net_cost / total_kwh, "Стоимость без НДС, ₽": net_cost, "Доля в счёте, %": net_cost / total_bill * 100},
        {"№": 3, "Сектор / составляющая": "Сбытовая надбавка Гарантирующего поставщика", "Показатель объёма": "Отпуск из сети", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": sbyt_cost / total_kwh, "Стоимость без НДС, ₽": sbyt_cost, "Доля в счёте, %": sbyt_cost / total_bill * 100},
        {"№": 4, "Сектор / составляющая": "Инфраструктурные платежи (АО «АТС», АО «ЦФР», СО ЕЭС)", "Показатель объёма": "Отпуск из сети", "Ед. изм.": "кВт·ч", "Объём": total_kwh, "Тариф / цена, ₽": 0.00850, "Стоимость без НДС, ₽": infra_cost, "Доля в счёте, %": infra_cost / total_bill * 100},
    ]
    sectors = [
        {"Сектор затрат": "Оптовый рынок (э/э + мощность)", "Сумма без НДС, ₽": opt_cost, "Доля, %": opt_cost / total_bill * 100},
        {"Сектор затрат": "Передача электроэнергии (сети)", "Сумма без НДС, ₽": net_cost, "Доля, %": net_cost / total_bill * 100},
        {"Сектор затрат": "Сбытовая надбавка ГП", "Сумма без НДС, ₽": sbyt_cost, "Доля, %": sbyt_cost / total_bill * 100},
        {"Сектор затрат": "Инфраструктура ОРЭМ", "Сумма без НДС, ₽": infra_cost, "Доля, %": infra_cost / total_bill * 100},
    ]
    e_mat = tariffs["ck4_energy"][v_idx] if is_two_part_net else tariffs["ck3_energy"][v_idx]
    daily_rows = []
    for d in range(days_in_month):
        is_work = calendar.weekday(year, month, d + 1) < 5
        d_kwh = float(np.sum(prof_kwh[d, :]))
        d_cost = float(np.sum(prof_kwh[d, :] * e_mat[d, :])) if is_hourly else d_kwh * (total_bill / total_kwh)
        so_h = so_peaks.get(d, None)
        daily_rows.append({"Дата": f"{d+1:02d}.{month:02d}.{year}", "Тип дня": "Рабочий" if is_work else "Выходной", "Объём, кВт·ч": d_kwh, "Макс. в пик 8–21 ч., кВт": float(np.max(prof_kwh[d, planned_net_hours])) if is_work else np.nan, "Час пика СО ЕЭС": f"{so_h}:00–{so_h+1}:00" if so_h is not None else "—", "Нагрузка в пик СО, кВт": float(prof_kwh[d, so_h]) if so_h is not None else np.nan, "Цена э/э за сутки, ₽/кВт·ч": d_cost / d_kwh if d_kwh > 0 else 0.0, "Стоимость э/э (без мощн.), ₽": d_cost})
    return {"active_ck": active_ck_name, "total_bill": total_bill, "total_kwh": total_kwh, "final_avg_price": total_bill / total_kwh, "df_items": pd.DataFrame(items), "df_sectors": pd.DataFrame(sectors), "df_daily": pd.DataFrame(daily_rows)}

def simulate_bess_scenarios(prof_kwh, voltage, power_group, scenarios_cfg, selected_ck="Авто (оптимальная)", efficiency=0.90, contract_type="ДЭС", year=2026, month=10):
    base_calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month)
    base_row = _pick_active_ck_row(pd.DataFrame(base_calc["results"]), selected_ck)
    base_cost = float(base_row["cost_no_vat"])
    rows = [{"Сценарий": "Базовый профиль (без СНЭЭ)", "Попадание в пик СО": "—", "Расчётная ЦК": base_row["category"].split(" (")[0], "Оптовая мощн., кВт": base_calc["p_opt_kw"], "Сетевая мощн., кВт": base_calc["p_net_kw"], "Итого без НДС, ₽": base_cost, "Экономия в мес., ₽": 0.0, "Экономия в год, ₽": 0.0, "Снижение счёта, %": 0.0}]
    so_peaks, rng = dict(base_calc["peaks"]), np.random.default_rng(101)
    for sc in scenarios_cfg:
        p_kw, e_kwh, hit_prob = float(sc["p_kw"]), float(sc["e_kwh"]), float(sc["hit_pct"]) / 100.0
        sim_prof = prof_kwh.copy()
        for d in range(prof_kwh.shape[0]):
            for h in range(1, 6): sim_prof[d, h] += (e_kwh / efficiency) / 5.0
            peak_h = so_peaks.get(d, None)
            if peak_h is not None and rng.random() <= hit_prob:
                for off in range(max(1, int(round(e_kwh / max(1.0, p_kw))))):
                    th = min(22, peak_h + off)
                    sim_prof[d, th] = max(0.0, sim_prof[d, th] - p_kw)
        sc_calc = calculate_all(sim_prof, voltage, power_group, contract_type=contract_type, year=year, month=month)
        sc_row = _pick_active_ck_row(pd.DataFrame(sc_calc["results"]), selected_ck)
        sc_cost = float(sc_row["cost_no_vat"])
        save_m = base_cost - sc_cost
        rows.append({"Сценарий": sc["name"], "Попадание в пик СО": f"{int(sc['hit_pct'])}%", "Расчётная ЦК": sc_row["category"].split(" (")[0], "Оптовая мощн., кВт": sc_calc["p_opt_kw"], "Сетевая мощн., кВт": sc_calc["p_net_kw"], "Итого без НДС, ₽": sc_cost, "Экономия в мес., ₽": save_m, "Экономия в год, ₽": save_m * 12.0, "Снижение счёта, %": (save_m / base_cost * 100.0) if base_cost > 0 else 0.0})
    return pd.DataFrame(rows)

def simulate_gpu_scenarios(prof_kwh, voltage, power_group, gpu_scenarios, selected_ck="Авто (оптимальная)", gas_price_1000m3=7500.0, service_rub_kwh=0.85, contract_type="ДЭС", year=2026, month=10):
    base_calc = calculate_all(prof_kwh, voltage, power_group, contract_type=contract_type, year=year, month=month)
    base_row = _pick_active_ck_row(pd.DataFrame(base_calc["results"]), selected_ck)
    base_cost = float(base_row["cost_no_vat"])
    opex_per_kwh = (gas_price_1000m3 / 1000.0) * 0.2688 + service_rub_kwh
    rows = [{"Сценарий": "База (100% покупка из сети)", "p_kw": 0.0, "opex_per_kwh": opex_per_kwh, "Выработка ГПУ, кВт·ч": 0.0, "Покупка из сети, кВт·ч": base_calc["total_kwh"], "ЦК": base_row["category"].split(" (")[0], "Счёт за сеть, ₽": base_cost, "Газ + ТО ГПУ, ₽": 0.0, "Итого затраты, ₽": base_cost, "Экономия в мес., ₽": 0.0, "Экономия в год, ₽": 0.0, "Снижение затрат, %": 0.0}]
    for sc in gpu_scenarios:
        p_kw, eff_p, is_24 = float(sc["p_kw"]), float(sc["p_kw"]) * (float(sc["avail_pct"]) / 100.0), (sc["mode"] == "24/7")
        gen = np.zeros_like(prof_kwh)
        for d in range(prof_kwh.shape[0]):
            for h in range(24):
                if is_24 or (7 <= h <= 20): gen[d, h] = min(prof_kwh[d, h], eff_p)
        grid_prof = np.maximum(0.0, prof_kwh - gen)
        gen_kwh, grid_kwh = float(np.sum(gen)), float(np.sum(grid_prof))
        sc_calc = calculate_all(grid_prof, voltage, power_group, contract_type=contract_type, year=year, month=month)
        sc_row = _pick_active_ck_row(pd.DataFrame(sc_calc["results"]), selected_ck)
        grid_cost, gpu_opex = float(sc_row["cost_no_vat"]), gen_kwh * opex_per_kwh
        tot_cost = grid_cost + gpu_opex
        save_m = base_cost - tot_cost
        rows.append({"Сценарий": sc["name"], "p_kw": p_kw, "opex_per_kwh": opex_per_kwh, "Выработка ГПУ, кВт·ч": gen_kwh, "Покупка из сети, кВт·ч": grid_kwh, "ЦК": sc_row["category"].split(" (")[0], "Счёт за сеть, ₽": grid_cost, "Газ + ТО ГПУ, ₽": gpu_opex, "Итого затраты, ₽": tot_cost, "Экономия в мес., ₽": save_m, "Экономия в год, ₽": save_m * 12.0, "Снижение затрат, %": (save_m / base_cost * 100.0) if base_cost > 0 else 0.0})
    return pd.DataFrame(rows)

def optimize_year_equipment(
    buckets,
    voltage,
    power_group,
    contract_type="ДЭС",
    gas_price_1000m3=7500.0,
    service_rub_kwh=0.85,
    gpu_capex_kw=95000.0,
    bess_capex_kwh=40000.0,
    bess_hit_pct=85.0
):
    """Инженерно-экономический подбор ГПУ и АКБ (1C для пиков СО ЕЭС) по точке максимальной эффективности."""
    keys = sorted(buckets.keys())
    months_count = len(keys)
    scale_to_year = 12.0 / max(1, months_count)

    all_profs = np.vstack([buckets[k] for k in keys])
    max_peak_kw = float(np.max(all_profs))
    avg_load_kw = float(np.mean(all_profs))
    night_avg_kw = float(np.mean(all_profs[:, 0:7]))
    day_avg_kw = float(np.mean(all_profs[:, 7:21]))
    total_kwh_year = float(np.sum(all_profs)) * scale_to_year

    base_cost_period = 0.0
    for (y, m) in keys:
        c = calculate_all(buckets[(y, m)], voltage, power_group, contract_type=contract_type, year=y, month=m)
        base_cost_period += min(it["cost_no_vat"] for it in c["results"])
    base_cost_year = base_cost_period * scale_to_year

    # 1. Сетка ГПУ (от 20% до 85% пика)
    gpu_grid = sorted(list(set(
        max(50, int(round(v / 50.0) * 50))
        for v in np.linspace(max(100.0, max_peak_kw * 0.18), max(150.0, max_peak_kw * 0.85), 8)
    )))

    opex_per_kwh = (gas_price_1000m3 / 1000.0) * 0.2688 + service_rub_kwh
    gpu_rows = []
    for p_kw in gpu_grid:
        eff_p = p_kw * 0.90
        period_total_cost, period_gen_kwh = 0.0, 0.0
        for (y, m) in keys:
            prof = buckets[(y, m)]
            gen = np.minimum(prof, eff_p)
            grid_prof = np.maximum(0.0, prof - gen)
            period_gen_kwh += float(np.sum(gen))
            c = calculate_all(grid_prof, voltage, power_group, contract_type=contract_type, year=y, month=m)
            period_total_cost += min(it["cost_no_vat"] for it in c["results"]) + float(np.sum(gen)) * opex_per_kwh

        year_cost = period_total_cost * scale_to_year
        year_gen = period_gen_kwh * scale_to_year
        save_year = base_cost_year - year_cost
        capex = p_kw * gpu_capex_kw
        payback = (capex / save_year) if save_year > 0 else 99.0
        kium = (year_gen / (p_kw * 8760.0) * 100.0) if p_kw > 0 else 0.0
        roi = (save_year / capex * 100.0) if capex > 0 else 0.0
        gpu_rows.append({
            "Мощность ГПУ, кВт": int(p_kw),
            "Выработка в год, кВт·ч": round(year_gen, 0),
            "КИУМ, %": round(kium, 1),
            "Капвложения, ₽": round(capex, 0),
            "Экономия в год, ₽": round(save_year, 0),
            "Доходность, %/год": round(roi, 1),
            "Окупаемость, лет": round(payback, 2) if payback < 50 else np.nan,
        })
    df_gpu_opt = pd.DataFrame(gpu_rows)

    # 2. Сетка АКБ (0.5C: 2 часа разряда в пик СО ЕЭС)
    bess_grid = sorted(list(set(
        max(50, int(round(v / 25.0) * 25))
        for v in np.linspace(max(50.0, max_peak_kw * 0.08), max(100.0, max_peak_kw * 0.35), 8)
    )))
    bess_rows = []
    rng = np.random.default_rng(77)
    hit_prob = bess_hit_pct / 100.0
    for p_kw in bess_grid:
        e_kwh = p_kw * 2.0  # 2 часа разряда (0.5C)
        period_cost = 0.0
        for (y, m) in keys:
            prof = buckets[(y, m)].copy()
            so_peaks = get_so_peaks(year=y, month=m)
            for d in range(prof.shape[0]):
                for h in range(1, 6):
                    prof[d, h] += (e_kwh / 0.90) / 5.0
                ph = so_peaks.get(d, None)
                if ph is not None and rng.random() <= hit_prob:
                    for off in range(2):
                        th = min(22, ph + off)
                        prof[d, th] = max(0.0, prof[d, th] - p_kw)
            c = calculate_all(prof, voltage, power_group, contract_type=contract_type, year=y, month=m)
            period_cost += min(it["cost_no_vat"] for it in c["results"])

        year_cost = period_cost * scale_to_year
        save_year = base_cost_year - year_cost
        capex = e_kwh * bess_capex_kwh
        payback = (capex / save_year) if save_year > 0 else 99.0
        bess_rows.append({
            "Мощность АКБ, кВт": int(p_kw),
            "Ёмкость АКБ (2 ч.), кВт·ч": int(round(e_kwh)),
            "Капвложения, ₽": round(capex, 0),
            "Экономия в год, ₽": round(save_year, 0),
            "Доходность, %/год": round((save_year / capex * 100.0) if capex > 0 else 0.0, 1),
            "Окупаемость, лет": round(payback, 2) if payback < 50 else np.nan,
        })
    df_bess_opt = pd.DataFrame(bess_rows)

    # Оптимум ГПУ: максимальный баланс между высокой доходностью (ROI), КИУМ >= 80% и масштабом экономии
    valid_gpu = df_gpu_opt[df_gpu_opt["Экономия в год, ₽"] > 0].copy()
    if not valid_gpu.empty:
        high_eff = valid_gpu[valid_gpu["КИУМ, %"] >= 80.0]
        pool = high_eff if not high_eff.empty else valid_gpu
        # Выбираем самую мощную установку в зоне высокой эффективности (КИУМ >= 80%)
        best_gpu = pool.sort_values(by=["Мощность ГПУ, кВт"], ascending=False).iloc[0].to_dict()
    else:
        best_gpu = df_gpu_opt.iloc[0].to_dict()

    # Оптимум АКБ: максимальный ROI при максимальном срезе пиков
    valid_bess = df_bess_opt[df_bess_opt["Экономия в год, ₽"] > 0].copy()
    if not valid_bess.empty:
        max_roi = valid_bess["Доходность, %/год"].max()
        top_bess = valid_bess[valid_bess["Доходность, %/год"] >= max_roi * 0.90]
        best_bess = top_bess.sort_values(by=["Мощность АКБ, кВт"], ascending=False).iloc[0].to_dict()
    else:
        best_bess = df_bess_opt.iloc[0].to_dict()

    return {
        "months_loaded": months_count,
        "is_scaled": months_count < 12,
        "total_kwh_year": total_kwh_year,
        "base_cost_year": base_cost_year,
        "max_peak_kw": max_peak_kw,
        "avg_load_kw": avg_load_kw,
        "night_avg_kw": night_avg_kw,
        "day_avg_kw": day_avg_kw,
        "df_gpu_opt": df_gpu_opt,
        "df_bess_opt": df_bess_opt,
        "best_gpu": best_gpu,
        "best_bess": best_bess,
    }

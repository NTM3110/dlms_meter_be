import os
import csv
import datetime
import logging
from sqlalchemy.orm import Session
from app.models import MeterConfig, SerialSetting
from service.dlms_service import read_profile_data, read_instantaneous_data

logger = logging.getLogger(__name__)

DATA_DIR = "data"
if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)

def get_csv_filename(target_date: datetime.date, outstation: str):
    # format: ddmm{y}{outstation}.csv
    # where y is year - 2020
    day = target_date.strftime("%d")
    month = target_date.strftime("%m")
    year_diff = target_date.year - 2020
    filename = f"{day}{month}{year_diff}{outstation}.csv"
    return os.path.join(DATA_DIR, filename)

import re

def parse_meter_datetime(dt_str):
    if not isinstance(dt_str, str):
        return None
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{1,2}):(\d{1,2})", dt_str)
    if m:
        return datetime.datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                 int(m.group(4)), int(m.group(5)), int(m.group(6)))
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})[ T](\d{1,2}):(\d{1,2}):(\d{1,2})", dt_str)
    if m:
        return datetime.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)),
                                 int(m.group(4)), int(m.group(5)), int(m.group(6)))
    return None

def get_interval_index(dt: datetime.datetime):
    return dt.hour * 2 + (dt.minute // 30)

def format_profile_data(headers: list, data: list, target_date: datetime.date):
    col_mapping = {
        "1.1.2.8.0.255": "kwhgiao",
        "1.1.1.8.0.255": "kwhnhan",
        "1.1.4.8.0.255": "kvarhgiao",
        "1.1.3.8.0.255": "kvarhnhan"
    }
    
    target_date_str = target_date.strftime("%d-%m-%y") if target_date else "00-00-00"
    
    series = {
        "kwhgiao": ["" for _ in range(48)],
        "kwhnhan": ["" for _ in range(48)],
        "kvarhgiao": ["" for _ in range(48)],
        "kvarhnhan": ["" for _ in range(48)]
    }
    
    col_indices = {}
    for idx, h in enumerate(headers):
        ln = h.get("logical_name")
        if ln in col_mapping:
            col_indices[ln] = idx
            
    max_interval_idx_read = -1
    seen_intervals = set()
    for row in data:
        if not row: continue
        dt = parse_meter_datetime(row[0])
        if not dt or dt.date() != target_date:
            continue
            
        idx = get_interval_index(dt)
        if 0 <= idx < 48:
            if idx > max_interval_idx_read:
                max_interval_idx_read = idx
            if idx in seen_intervals:
                logger.debug(f"Duplicate interval at index {idx} ({dt}), overwriting with latest value.")
            seen_intervals.add(idx)
            for ln, key in col_mapping.items():
                if ln in col_indices:
                    col_idx = col_indices[ln]
                    val = row[col_idx] if col_idx < len(row) else ""
                    if val is not None and str(val).strip() != "":
                        series[key][idx] = val
                        
    # For any intervals up to the latest one we successfully read,
    # if they are still "", it means the meter physically had no data (e.g., power outage).
    # We mark them as "NaN" so the `is_csv_complete` logic doesn't mistake them for 
    # intervals we simply haven't tried to fetch yet.
    if max_interval_idx_read >= 0:
        for key in series:
            for i in range(max_interval_idx_read + 1):
                if series[key][i] == "":
                    series[key][i] = "NaN"
                
    formatted_rows = []
    for key in ["kwhgiao", "kwhnhan", "kvarhgiao", "kvarhnhan"]:
        formatted_rows.append([target_date_str, key] + series[key])
        
    return formatted_rows

def merge_profile_data(csv_rows, new_rows):
    if not csv_rows:
        return new_rows
    
    csv_dict = {row[1]: row for row in csv_rows if len(row) >= 50}
    merged_rows = []
    
    for nrow in new_rows:
        if len(nrow) < 50:
            merged_rows.append(nrow)
            continue
            
        key = nrow[1]
        orow = csv_dict.get(key)
        if not orow:
            merged_rows.append(nrow)
            continue
            
        merged = [nrow[0], key]
        for i in range(48):
            v_new = nrow[2+i]
            v_old = orow[2+i]
            # Only overwrite if v_new is a real measured value (not empty and not NaN placeholder)
            if str(v_new).strip() not in ("", "NaN"):
                merged.append(v_new)
            else:
                merged.append(v_old)
        merged_rows.append(merged)
        
    return merged_rows

def is_csv_complete(csv_rows, target_date: datetime.date):
    if not csv_rows or len(csv_rows) < 4:
        return False
        
    now = datetime.datetime.now()
    if target_date < now.date():
        expected_intervals = 48
    else:
        # +1: the interval that STARTED at the current half-hour mark already has meter data.
        # Without +1, at exactly 14:00 the code would only check slots 0-27 and miss index 28.
        current_slot = now.hour * 2 + (now.minute // 30)
        expected_intervals = min(current_slot + 1, 49)

    if expected_intervals <= 0:
        return True
        
    expected_keys = {"kwhgiao", "kwhnhan", "kvarhgiao", "kvarhnhan"}
    complete_keys = set()
    
    for row in csv_rows:
        if len(row) >= min(expected_intervals, 48) + 2 and row[1] in expected_keys:
            # Check up to `expected_intervals` out of the 48 data columns (index 2 to 49)
            is_row_complete = True
            for i in range(min(expected_intervals, 48)):
                val = str(row[2+i]).strip()
                # Treat 'NaN' (or similar markers) as deliberately read but empty, rather than just "".
                # If it's literally "", it means we never populated that column at all.
                if val == "":
                    is_row_complete = False
                    logger.info(f"Row {row[1]} is not complete at interval {i}")
                    break
            
            if is_row_complete:
                complete_keys.add(row[1])
            
    # The file is only complete if all 4 parameters have their expected intervals filled
    return len(complete_keys) == 4

def save_profile_to_csv(filepath: str, formatted_rows: list):
    with open(filepath, mode="w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        for row in formatted_rows:
            writer.writerow(row)

def read_profile_from_csv(filepath: str):
    if not os.path.exists(filepath):
        return None
    rows = []
    with open(filepath, mode="r", encoding="utf-8") as file:
        reader = csv.reader(file)
        for row in reader:
            rows.append(row)
    return rows if rows else None

def get_periodic_profile_data(db: Session, target_date: datetime.date, outstation: str):
    meter = db.query(MeterConfig).filter(MeterConfig.outstation == outstation).first()
    print("Meter:", meter.outstation if meter else None)
    if not meter:
        raise Exception(f"Meter with outstation '{outstation}' not found.")
        
    serial = db.query(SerialSetting).filter(SerialSetting.id == meter.serial_id).first()
    if not serial:
        raise Exception("SerialSetting not configured.")

    filepath = get_csv_filename(target_date, outstation)
    csv_rows = read_profile_from_csv(filepath)
    
    need_update = not is_csv_complete(csv_rows, target_date)
    
    if need_update:
        meter_data = read_profile_data(serial, meter, target_date)
        if "headers" in meter_data and "data" in meter_data:
            formatted_rows = format_profile_data(meter_data["headers"], meter_data["data"], target_date)
            final_rows = merge_profile_data(csv_rows, formatted_rows)
            save_profile_to_csv(filepath, final_rows)
            return {"source": "meter_merged", "data": {"data": final_rows}}
            
    if csv_rows is not None:
        return {"source": "csv", "data": {"data": csv_rows}}
        
    return {"source": "none", "data": {"data": []}}

def get_instantaneous_data(db: Session, outstation: str):
    meter = db.query(MeterConfig).filter(MeterConfig.outstation == outstation).first()
    if not meter:
        raise Exception(f"Meter with outstation '{outstation}' not found.")
        
    serial = db.query(SerialSetting).filter(SerialSetting.id == meter.serial_id).first()
    if not serial:
        raise Exception("SerialSetting not configured.")
        
    data = read_instantaneous_data(serial, meter)
    return data

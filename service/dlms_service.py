import sys
import os
import datetime
import traceback

def map_unit_and_scaler(unit_name, scaler, logical_name):
    unit_map = {
        "ACTIVE_ENERGY": "Wh",
        "REACTIVE_ENERGY": "varh",
        "AMBIENT_ENERGY":"VAh",
        "VOLTAGE": "V",
        "CURRENT": "A"
    }
    
    if unit_name in ["ACTIVE_ENERGY", "REACTIVE_ENERGY"]:
        scaler = scaler * 100
        
    mapped_unit = unit_map.get(unit_name, unit_name)
    
    if not mapped_unit or mapped_unit == "NO_UNIT":
        if "96.240.12" in logical_name:
            mapped_unit = "hex"
        else:
            mapped_unit = ""
            
    return scaler, mapped_unit

from gurux_dlms.enums import ObjectType
from gurux_dlms.objects.GXDLMSObjectCollection import GXDLMSObjectCollection
from gurux_dlms.objects.GXDLMSRegister import GXDLMSRegister
from gurux_dlms.objects.GXDLMSExtendedRegister import GXDLMSExtendedRegister
from gurux_dlms.objects.GXDLMSDemandRegister import GXDLMSDemandRegister
from driver.GXSettings import GXSettings
from driver.GXDLMSReader import GXDLMSReader
from app.models import MeterConfig, SerialSetting

# Cache directory inside the new app
CACHE_FILE = os.path.join(os.path.dirname(__file__), "..", "driver", "meter_cache.xml")

def setup_settings_and_reader(serial_setting: SerialSetting, meter_config: MeterConfig):
    settings = GXSettings()
    
    # Map SerialSetting parity
    parity_map = {
        "None": "None",
        "Even": "Even",
        "Odd": "Odd",
        "Mark": "Mark",
        "Space": "Space"
    }
    parity_str = parity_map.get(serial_setting.parity, "None")
    
    # Construct args matching legacy scripts
    # e.g.: ["", "-S", f"COM6:{baud}:8{parity}1", "-c", "16", "-s", "9938", "-l", "1", "-r", "sn", "-f", "248"]
    port_str = f"{serial_setting.port}:{serial_setting.baud_rate}:{serial_setting.data_bits}{parity_str}{serial_setting.stop_bits}"

    print("Port string:", port_str, ", Meter config:", meter_config.client_address, ", ",meter_config.meter_hdlc_id, ", ", meter_config.logical_server_address, ", ", meter_config.sn_referencing)
    args = [
        "",
        "-S", port_str,
        "-c", str(meter_config.client_address),
        "-s", str(meter_config.meter_hdlc_id),
        "-l", str(meter_config.logical_server_address),
        "-r", meter_config.sn_referencing,
        "-f", str(getattr(meter_config, 'hdlc_frame_size', 248)),
        "-o", CACHE_FILE
    ]
    
    settings.getParameters(args)
    if os.path.exists(CACHE_FILE):
        settings.client.objects.extend(GXDLMSObjectCollection.load(CACHE_FILE))
        
    reader = GXDLMSReader(settings.client, settings.media, settings.trace, settings.invocationCounter)
    return settings, reader


def read_instantaneous_data(serial_setting: SerialSetting, meter_config: MeterConfig):
    settings, reader = setup_settings_and_reader(serial_setting, meter_config)
    results = []
    
    try:
        settings.media.open()
        reader.initializeConnection()
        
        reference_codes = [
            "0-0:42.0.0", "0-0:97.97.0", "0-0:1.0.0", "1-0:0.0.0",
            "1-0:0.0.1", "1-0:0.0.2", "1-0:0.0.3", "0-0:96.1.0",
            "0-0:96.1.1", "1-1:2.8.0", "1-1:3.8.0", "1-1:4.8.0",
            "1-1:1.8.0", "1-1:9.8.0", "1-1:1.8.1", "1-1:1.8.2",
            "1-1:1.8.3", "1-1:2.8.1", "1-1:2.8.2", "1-1:2.8.3",
            "1-1:1.9.0", "1-1:9.9.0", "1-1:2.5.0", "1-1:3.5.0",
            "1-1:4.5.0", "1-1:1.5.0", "1-1:9.5.0", "1-1:1.6.0",
            "1-1:2.6.0", "1-1:1.6.1", "1-1:2.6.1", "1-1:1.6.2",
            "1-1:2.6.2", "1-1:1.6.3", "1-1:2.6.3", "1-1:1.6.4",
            "1-1:2.6.4", "1-1:1.2.0", "1-1:2.2.0", "1-1:1.2.1",
            "1-1:2.2.1", "1-1:1.2.2", "1-1:2.2.2", "1-1:1.2.3",
            "1-1:2.2.3", "1-1:1.2.4", "1-1:2.2.4", "1-1:32.7.0",
            "1-1:52.7.0", "1-1:72.7.0", "1-4:32.7.0", "1-4:52.7.0",
            "1-4:72.7.0", "1-1:31.7.0", "1-1:51.7.0", "1-1:71.7.0",
            "1-4:31.7.0", "1-4:51.7.0", "1-4:71.7.0", "1-1:91.7.0",
            "1-1:14.7.0", "1-4:16.7.0", "1-4:36.7.0", "1-4:56.7.0",
            "1-4:76.7.0", "1-4:131.7.0", "1-4:151.7.0", "1-4:171.7.0",
            "1-4:191.7.0", "1-1:13.7.0", "1-1:33.7.0", "1-1:53.7.0",
            "1-1:73.7.0", "1-1:81.7.0", "1-1:81.7.1", "1-1:81.7.2",
            "1-1:81.7.4", "1-1:81.7.5", "1-1:81.7.6", "0-0:96.7.1",
            "0-0:96.7.2", "0-0:96.7.3", "1-0:0.1.0", "1-0:0.1.2",
            "0-0:96.8.0", "0-0:96.2.0", "0-0:96.2.1", "0-1:96.2.5",
            "0-0:96.2.2", "0-0:96.2.7", "0-0:96.3.1", "0-0:96.3.2",
            "0-0:96.4.0", "0-0:96.5.0", "0-0:96.6.0", "0-0:96.6.3",
            "1-0:0.2.0", "1-0:0.2.1", "1-0:0.2.2", "1-0:0.2.7",
            "0-0:96.90", "1-0:0.2.4", "0-0:96.99.8", "0-0:96.90.2",
            "0-0:96.90.1", "1-1:0.3.0", "1-1:0.3.1", "1-1:0.4.0",
            "1-1:0.4.1", "1-1:0.4.2", "1-1:0.4.3"
        ]

        for obis in reference_codes:
            standard_obis = obis.replace('-', '.').replace(':', '.')
            if standard_obis.count('.') == 4:
                 standard_obis += '.255'
            
            obj = settings.client.objects.findByLN(ObjectType.NONE, standard_obis)
            if obj is not None:
                is_register = isinstance(obj, (GXDLMSRegister, GXDLMSExtendedRegister, GXDLMSDemandRegister))
                if is_register:
                    try: reader.read(obj, 3)
                    except Exception: pass
                
                attr_index = 3 if isinstance(obj, GXDLMSDemandRegister) and "last average" in (obj.description.lower() if obj.description else "") else 2
                try:
                    val = reader.read(obj, attr_index)
                    if isinstance(val, (bytes, bytearray)):
                        val = val.hex().upper()
                    if hasattr(val, 'value'):
                        val = str(val.value)
                    
                    unit_str = ""
                    if is_register:
                        scaler_val = getattr(obj, 'scaler', 1.0) or 1.0
                        raw_unit = obj.unit.name if (hasattr(obj, 'unit') and obj.unit and obj.unit.value != 0) else ""
                        scaler_val, unit_str = map_unit_and_scaler(raw_unit, scaler_val, standard_obis)
                        
                        try:
                            if val is not None and str(val).replace('.','',1).replace('-','',1).isdigit():
                                val = float(val) * scaler_val
                                if val == int(val): val = str(int(val))
                                else: val = f"{val:.2f}".rstrip('0').rstrip('.')
                        except Exception: pass
                    else:
                        if hasattr(obj, 'unit') and obj.unit and obj.unit.value != 0:
                            unit_str = obj.unit.name
                        _, unit_str = map_unit_and_scaler(unit_str, 1.0, standard_obis)
                            
                    results.append({
                        "obis": standard_obis,
                        "description": obj.description if obj.description else "Unknown",
                        "value": val,
                        "unit": unit_str
                    })
                except Exception as e:
                    results.append({"obis": standard_obis, "error": str(e)})
    except Exception as e:
        raise Exception(f"Communication error: {e}")
    finally:
        try: reader.close()
        except: pass
        
    return results


def read_profile_data(serial_setting: SerialSetting, meter_config: MeterConfig, target_date: datetime.date):
    settings, reader = setup_settings_and_reader(serial_setting, meter_config)
    results = {"headers": [], "data": []}
    
    try:
        settings.media.open()
        reader.initializeConnection()

        # 1.0.99.1.0.255 = Load Profile 1
        obis_code = "1.0.99.1.0.255" 
        profile = settings.client.objects.findByLN(ObjectType.PROFILE_GENERIC, obis_code)
        
        if profile is None:
            raise Exception("Could not find Profile Generic in cache!")
            
        # Target full day 00:00:00 to 23:59:59
        start_time = datetime.datetime.combine(target_date, datetime.time(0, 0, 0))
        end_time = datetime.datetime.combine(target_date, datetime.time(23, 59, 59))

        print(f"Reading {profile.name} from {start_time} to {end_time}...")
        
        print(f"Profile capture objects: {profile.captureObjects}")
        reader.read(profile, 3)
        
        col_scalers = []
        for i, capture_object in enumerate(profile.captureObjects):
            dlms_obj = capture_object[0]
            is_register = isinstance(dlms_obj, (GXDLMSRegister, GXDLMSExtendedRegister, GXDLMSDemandRegister))
            if is_register:
                try: reader.read(dlms_obj, 3)
                except: pass
                    
            scaler = getattr(dlms_obj, 'scaler', 1.0) or 1.0
            raw_unit = dlms_obj.unit.name if (hasattr(dlms_obj, 'unit') and dlms_obj.unit and dlms_obj.unit.value != 0) else ""
            scaler, unit_str = map_unit_and_scaler(raw_unit, scaler, dlms_obj.logicalName)
            
            col_scalers.append((scaler, unit_str))
            
            results["headers"].append({
                "index": i,
                "logical_name": dlms_obj.logicalName,
                "unit": unit_str,
                "description": dlms_obj.description if dlms_obj.description else "Unknown object"
            })
            
        rows = reader.readRowsByRange(profile, start_time, end_time)
        print(f"Received {len(rows)} rows.")
        for row in rows:
            formatted_row = []
            for col_idx, cell in enumerate(row):
                if col_idx == 0 and hasattr(cell, 'value'): # Usually datetime string
                    formatted_row.append(str(cell.value))
                elif col_idx < len(col_scalers):
                    scaler, unit_str = col_scalers[col_idx]
                    if cell is not None and str(cell).replace('.','',1).replace('-','',1).isdigit():
                        try:
                            scaled_val = float(cell) * scaler
                            if scaled_val == int(scaled_val): str_val = str(int(scaled_val))
                            else: str_val = f"{scaled_val:.2f}".rstrip('0').rstrip('.')
                            # Omit adding unit string to the value itself here to keep clean JSON, 
                            # the headers document the units.
                            formatted_row.append(float(str_val) if '.' in str_val else int(str_val))
                        except: formatted_row.append(str(cell))
                    else:
                        formatted_row.append(str(cell))
                else:
                    formatted_row.append(str(cell))
            results["data"].append(formatted_row)
            
    except Exception as e:
        raise Exception(f"Profile error: {e}")
    finally:
        try: reader.close()
        except: pass

    return results

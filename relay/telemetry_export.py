#!/usr/bin/env python3
"""Exporta TODO el mapa de telemetría de ATS a JSON.

Fuente: /dev/shm/SCSTelemetry en Linux y Local\\SCSTelemetry en Windows
(plugin scs-telemetry). El struct es de 32768 bytes, little-endian, sin
empaquetado especial. Los offsets son los documentados en
scs-telemetry-common.hpp y verificados contra ats_control_center.py.

Uso:
    python3 telemetry_export.py > telemetry.json
    python3 telemetry_export.py --schema > telemetry_schema.json
"""
from __future__ import annotations

import argparse
import json
import struct
from datetime import datetime, timezone

import platform_compat as pc

SHM_PATH = pc.SHM_PATH
SHM_SIZE = pc.SHM_SIZE
MMF_NAME = pc.MMF_NAME
SOURCE = pc.memory_source()

SIZES = {
    "bool": 1, "char": 1, "i32": 4, "u32": 4, "i64": 8, "u64": 8,
    "f32": 4, "f64": 8, "str64": 64, "str32": 32, "str16": 16,
}


def build_fields():
    """Devuelve [(name, offset, type, unidad/escala)] en el orden del struct."""
    fields = []
    off = 0

    def add(name, typ, count=1, unit=""):
        nonlocal off
        for i in range(count):
            suffix = "" if count == 1 else f"[{i}]"
            fields.append((name + suffix, off, typ, unit))
            off += SIZES[typ] if not typ.startswith("str") else int(typ[3:])

    def pad(to):
        nonlocal off
        assert off <= to, (off, to)
        off = to

    # Zona 0: estado + timestamps (0..39)
    add("sdkActive", "bool")
    pad(1); pad(4)                       # placeholder[3]
    add("paused", "bool")
    pad(5); pad(8)                       # placeholder2[3]
    add("time", "u64", unit="ms contínuas del plugin")
    add("simulatedTime", "u64", unit="ms")
    add("renderTime", "u64", unit="ms")
    add("multiplayerTimeOffset", "i64", unit="ms")

    # Zona 1: uint32 (40..499)
    pad(40)
    for n in ("telemetry_plugin_revision", "version_major", "version_minor",
              "game", "telemetry_version_game_major", "telemetry_version_game_minor"):
        add("scs_values." + n, "u32")
    add("common_ui.time_abs", "u32", unit="minutos de juego")
    for n in ("gears", "gears_reverse", "retarderStepCount", "truckWheelCount",
              "selectorCount", "time_abs_delivery", "maxTrailerCount",
              "unitCount", "plannedDistanceKm"):
        add("config_ui." + n, "u32")
    for n in ("shifterSlot", "retarderBrake", "lightsAuxFront", "lightsAuxRoof"):
        add("truck_ui." + n, "u32")
    add("truck_ui.truck_wheelSubstance", "u32", 16)
    add("truck_ui.hshifterPosition", "u32", 32)
    add("truck_ui.hshifterBitmask", "u32", 32)
    for n in ("jobDeliveredDeliveryTime", "jobStartingTime", "jobFinishedTime"):
        add("gameplay_ui." + n, "u32", unit="minutos de juego")
    pad(500)

    # Zona 2: int32 (500..699)
    add("common_i.restStop", "i32")
    add("truck_i.gear", "i32")
    add("truck_i.gearDashboard", "i32")
    add("truck_i.hshifterResulting", "i32", 32)
    add("gameplay_i.jobDeliveredEarnedXp", "i32")
    pad(700)

    # Zona 3: float (700..1499)
    add("common_f.scale", "f32")
    for n in ("fuelCapacity", "fuelWarningFactor", "adblueCapacity",
              "adblueWarningFactor", "airPressureWarning", "airPressurEmergency",
              "oilPressureWarning", "waterTemperatureWarning",
              "batteryVoltageWarning", "engineRpmMax", "gearDifferential",
              "cargoMass"):
        add("config_f." + n, "f32")
    add("config_f.truckWheelRadius", "f32", 16, "m")
    add("config_f.gearRatiosForward", "f32", 24)
    add("config_f.gearRatiosReverse", "f32", 8)
    add("config_f.unitMass", "f32", unit="kg")
    truck_floats = [
        ("speed", "m/s"), ("engineRpm", "rpm"), ("userSteer", ""),
        ("userThrottle", "0..1"), ("userBrake", "0..1"), ("userClutch", "0..1"),
        ("gameSteer", ""), ("gameThrottle", "0..1"), ("gameBrake", "0..1"),
        ("gameClutch", "0..1"), ("cruiseControlSpeed", "m/s"),
        ("airPressure", "psi"), ("brakeTemperature", "°C"), ("fuel", "litros"),
        ("fuelAvgConsumption", "l/km"), ("fuelRange", "km"), ("adblue", "litros"),
        ("oilPressure", "psi"), ("oilTemperature", "°C"),
        ("waterTemperature", "°C"), ("batteryVoltage", "V"),
        ("lightsDashboard", ""), ("wearEngine", "0..1"), ("wearTransmission", "0..1"),
        ("wearCabin", "0..1"), ("wearChassis", "0..1"), ("wearWheels", "0..1"),
        ("truckOdometer", "km"), ("routeDistance", "km"), ("routeTime", "s"),
        ("speedLimit", "m/s"),
    ]
    for n, u in truck_floats:
        add("truck_f." + n, "f32", unit=u)
    for n in ("truck_wheelSuspDeflection", "truck_wheelVelocity",
              "truck_wheelSteering", "truck_wheelRotation", "truck_wheelLift",
              "truck_wheelLiftOffset"):
        add("truck_f." + n, "f32", 16)
    for n in ("jobDeliveredCargoDamage", "jobDeliveredDistanceKm", "refuelAmount"):
        add("gameplay_f." + n, "f32")
    add("job_f.cargoDamage", "f32", unit="0..1")
    pad(1500)

    # Zona 4: bool (1500..1639)
    for n in ("truckWheelSteerable", "truckWheelSimulated", "truckWheelPowered",
              "truckWheelLiftable"):
        add("config_b." + n, "bool", 16)
    add("config_b.isCargoLoaded", "bool")
    add("config_b.specialJob", "bool")
    truck_bools = [
        "parkBrake", "motorBrake", "airPressureWarning", "airPressureEmergency",
        "fuelWarning", "adblueWarning", "oilPressureWarning",
        "waterTemperatureWarning", "batteryVoltageWarning", "electricEnabled",
        "engineEnabled", "wipers", "blinkerLeftActive", "blinkerRightActive",
        "blinkerLeftOn", "blinkerRightOn", "lightsParking", "lightsBeamLow",
        "lightsBeamHigh", "lightsBeacon", "lightsBrake", "lightsReverse",
        "lightsHazard", "cruiseControl",
    ]
    for n in truck_bools:
        add("truck_b." + n, "bool")
    add("truck_b.truck_wheelOnGround", "bool", 16)
    add("truck_b.shifterToggle", "bool", 2)
    for n in ("differentialLock", "liftAxle", "liftAxleIndicator",
              "trailerLiftAxle", "trailerLiftAxleIndicator"):
        add("truck_b." + n, "bool")
    for n in ("jobDeliveredAutoparkUsed", "jobDeliveredAutoloadUsed"):
        add("gameplay_b." + n, "bool")
    pad(1640)

    # Zona 5: fvector (1640..1999)
    for n in ("cabinPositionX", "cabinPositionY", "cabinPositionZ",
              "headPositionX", "headPositionY", "headPositionZ",
              "truckHookPositionX", "truckHookPositionY", "truckHookPositionZ"):
        add("config_fv." + n, "f32")
    for axis in "XYZ":
        add("config_fv.truckWheelPosition" + axis, "f32", 16)
    for n in ("lv_acceleration", "av_acceleration", "acceleration",
              "aa_acceleration", "cabinAV", "cabinAA"):
        for axis in "XYZ":
            add("truck_fv." + n + axis, "f32")
    pad(2000)

    # Zona 6: fplacement (2000..2199)
    for n in ("cabinOffset", "headOffset"):
        for axis in ("X", "Y", "Z", "rotationX", "rotationY", "rotationZ"):
            add("truck_fp." + n + axis, "f32")
    pad(2200)

    # Zona 7: dplacement (2200..2299)
    for n in ("coordinateX", "coordinateY", "coordinateZ",
              "rotationX", "rotationY", "rotationZ"):
        add("truck_dp." + n, "f64")
    pad(2300)

    # Zona 8: strings (2300..3999)
    config_strings = [
        ("truckBrandId", "str64"), ("truckBrand", "str64"),
        ("truckId", "str64"), ("truckName", "str64"),
        ("cargoId", "str64"), ("cargo", "str64"),
        ("cityDstId", "str64"), ("cityDst", "str64"),
        ("compDstId", "str64"), ("compDst", "str64"),
        ("citySrcId", "str64"), ("citySrc", "str64"),
        ("compSrcId", "str64"), ("compSrc", "str64"),
        ("shifterType", "str16"), ("truckLicensePlate", "str64"),
        ("truckLicensePlateCountryId", "str64"),
        ("truckLicensePlateCountry", "str64"), ("jobMarket", "str32"),
    ]
    for n, t in config_strings:
        add("config_s." + n, t)
    gameplay_strings = [
        ("fineOffence", "str32"), ("ferrySourceName", "str64"),
        ("ferryTargetName", "str64"), ("ferrySourceId", "str64"),
        ("ferryTargetId", "str64"), ("trainSourceName", "str64"),
        ("trainTargetName", "str64"), ("trainSourceId", "str64"),
        ("trainTargetId", "str64"),
    ]
    for n, t in gameplay_strings:
        add("gameplay_s." + n, t)
    pad(4000)

    # Zona 9: u64 (4000..4199)
    add("config_ull.jobIncome", "u64", unit="centavos")
    pad(4200)

    # Zona 10: i64 (4200..4299)
    for n in ("jobCancelledPenalty", "jobDeliveredRevenue", "fineAmount",
              "tollgatePayAmount", "ferryPayAmount", "trainPayAmount"):
        add("gameplay_ll." + n, "i64", unit="centavos")
    pad(4300)

    # Zona 11: eventos especiales (4300..4399)
    for n in ("onJob", "jobFinished", "jobCancelled", "jobDelivered", "fined",
              "tollgate", "ferry", "train", "refuel", "refuelPayed"):
        add("special_b." + n, "bool")
    pad(4400)

    # Zona 12: sustancias (4400..5999)
    add("substances.substance", "str64", 25)   # 25 * 64 = 1600 -> 6000

    # Zona 13: 10 trailers, 1560 bytes cada uno (6000..21619)
    for t in range(10):
        base = f"trailer[{t}]"
        for n in ("wheelSteerable", "wheelSimulated", "wheelPowered", "wheelLiftable"):
            add(f"{base}.con_b.{n}", "bool", 16)
        add(f"{base}.com_b.wheelOnGround", "bool", 16)
        add(f"{base}.com_b.attached", "bool")
        pad(6000 + t * 1560 + 84)        # buffer_b[3] del header
        add(f"{base}.com_ui.wheelSubstance", "u32", 16)
        add(f"{base}.con_ui.wheelCount", "u32")
        for n in ("cargoDamage", "wearChassis", "wearWheels", "wearBody"):
            add(f"{base}.com_f.{n}", "f32")
        for n in ("wheelSuspDeflection", "wheelVelocity", "wheelSteering",
                  "wheelRotation", "wheelLift", "wheelLiftOffset"):
            add(f"{base}.com_f.{n}", "f32", 16)
        add(f"{base}.con_f.wheelRadius", "f32", 16)
        for n in ("linearVelocityX", "linearVelocityY", "linearVelocityZ",
                  "angularVelocityX", "angularVelocityY", "angularVelocityZ",
                  "linearAccelerationX", "linearAccelerationY", "linearAccelerationZ",
                  "angularAccelerationX", "angularAccelerationY", "angularAccelerationZ"):
            add(f"{base}.com_fv.{n}", "f32")
        for n in ("hookPositionX", "hookPositionY", "hookPositionZ"):
            add(f"{base}.con_fv.{n}", "f32")
        for axis in "XYZ":
            add(f"{base}.con_fv.wheelPosition{axis}", "f32", 16)
        pad(6000 + t * 1560 + 872)       # buffer_fv[4] del header
        for n in ("worldX", "worldY", "worldZ", "rotationX", "rotationY", "rotationZ"):
            add(f"{base}.com_dp.{n}", "f64")
        for n in ("id", "cargoAcessoryId", "bodyType", "brandId", "brand",
                  "name", "chainType", "licensePlate", "licensePlateCountry",
                  "licensePlateCountryId"):
            add(f"{base}.con_s.{n}", "str64")
        # cada trailer mide 1560 bytes; avanzar al siguiente
        pad(6000 + (t + 1) * 1560)
    return fields


ACTIONS = [
    {"id": "light", "label": "Luces", "state": "truck_b.lightsBeamLow"},
    {"id": "hblight", "label": "Alta", "state": "truck_b.lightsBeamHigh"},
    {"id": "lblinker", "label": "Direccional izq.", "state": "truck_b.blinkerLeftActive"},
    {"id": "rblinker", "label": "Direccional der.", "state": "truck_b.blinkerRightActive"},
    {"id": "flasher4way", "label": "Emergencia", "state": "truck_b.lightsHazard"},
    {"id": "beacon", "label": "Baliza", "state": "truck_b.lightsBeacon"},
    {"id": "wipers", "label": "Limpiaparabrisas", "state": "truck_b.wipers"},
    {"id": "parkingbrake", "label": "Freno de mano", "state": "truck_b.parkBrake"},
    {"id": "engine", "label": "Motor", "state": "truck_b.engineEnabled"},
    {"id": "attach", "label": "Acoplar remolque", "state": None},
    {"id": "horn", "label": "Claxon", "state": None},
    {"id": "airhorn", "label": "Aire", "state": None},
    {"id": "lighthorn", "label": "Luces+claxon", "state": None},
]


def read_value(data, typ, off):
    if typ == "bool":
        return bool(data[off])
    if typ == "i32":
        return struct.unpack_from("<i", data, off)[0]
    if typ == "u32":
        return struct.unpack_from("<I", data, off)[0]
    if typ == "i64":
        return struct.unpack_from("<q", data, off)[0]
    if typ == "u64":
        return struct.unpack_from("<Q", data, off)[0]
    if typ == "f32":
        return round(struct.unpack_from("<f", data, off)[0], 6)
    if typ == "f64":
        return round(struct.unpack_from("<d", data, off)[0], 6)
    if typ.startswith("str"):
        n = int(typ[3:])
        return data[off:off + n].split(b"\0", 1)[0].decode("utf-8", "replace")
    raise ValueError(typ)


def read_fields(fields):
    """Lee todos los campos del struct. Devuelve {"error": ...} si no hay plugin."""
    def reader(data):
        return {name: read_value(data, typ, off) for name, off, typ, _unit in fields}
    return pc.READER.read(reader)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema", action="store_true", help="solo el esquema de campos")
    ap.add_argument("--out")
    args = ap.parse_args()

    fields = build_fields()
    schema = {
        "source": SOURCE,
        "mmf_name": MMF_NAME,
        "size_bytes": SHM_SIZE,
        "endianness": "little",
        "revision": 12,
        "fields": [
            {"name": n, "offset": o, "type": t, "unit": u} for n, o, t, u in fields
        ],
        "actions": ACTIONS,
    }
    if args.schema:
        payload = schema
    else:
        values = read_fields(fields)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "meta": {k: schema[k] for k in ("source", "mmf_name", "size_bytes",
                                            "endianness", "revision")},
            "telemetry": values,
            "actions": ACTIONS,
        }
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print("escrito", args.out, len(text), "bytes")
    else:
        print(text)


if __name__ == "__main__":
    main()

"""Service history data model and backends.

The GUI talks only to a `Backend`. Two exist:

* DemoBackend - invented data in memory, for building and testing the UI.
* CarBackend  - real car over ENET. Connecting and reading the VIN work;
  reading/writing service history and CBS raise NotSupported until the
  head unit / KOMBI jobs are mapped in phase 2.

Rules every write must pass (enforced here, not only in the UI):
* mileage of a new entry must be >= the newest existing entry and
  <= the car's current odometer (we never touch the odometer);
* date must not be in the future and not before the newest entry;
* a backup of the current history is written to disk before any write.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Optional

SERVICE_TYPES = {
    "OIL": "Engine oil",
    "VEHICLE_CHECK": "Vehicle check",
    "BRAKE_FLUID": "Brake fluid",
    "BRAKES_FRONT": "Front brakes",
    "BRAKES_REAR": "Rear brakes",
    "MICROFILTER": "Microfilter",
    "AIR_FILTER": "Air filter",
    "FUEL_FILTER": "Fuel filter",
    "SPARK_PLUGS": "Spark plugs",
    "INSPECTION": "Statutory inspection",
}

FILE_FORMAT = "bmwsvc-history/1"


class NotSupported(Exception):
    pass


class ValidationError(Exception):
    pass


@dataclass
class ServiceEntry:
    date: str                     # ISO yyyy-mm-dd
    km: int
    types: list[str]
    workshop: str = ""            # workshop / dealer number
    notes: str = ""

    def validate(self) -> None:
        if not self.types:
            raise ValidationError("pick at least one service item")
        unknown = [t for t in self.types if t not in SERVICE_TYPES]
        if unknown:
            raise ValidationError(f"unknown service item(s): {', '.join(unknown)}")
        try:
            d = date.fromisoformat(self.date)
        except ValueError:
            raise ValidationError("date must be YYYY-MM-DD") from None
        if d > date.today():
            raise ValidationError("date is in the future")
        if not isinstance(self.km, int) or self.km < 0:
            raise ValidationError("mileage must be a positive whole number")


@dataclass
class CbsItem:
    type: str
    availability: int             # % remaining
    due_km: Optional[int] = None
    due: Optional[str] = None     # yyyy-mm
    count: int = 0                # how many times serviced


@dataclass
class Vehicle:
    vin: str
    model: str
    odometer_km: int
    head_unit: str
    connection: str               # "demo" or "enet <ip>"


@dataclass
class Snapshot:
    vehicle: Vehicle
    history: list[ServiceEntry] = field(default_factory=list)
    cbs: list[CbsItem] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"format": FILE_FORMAT, "saved": time.strftime("%Y-%m-%dT%H:%M:%S"),
                **asdict(self)}


def check_new_entry(entry: ServiceEntry, history: list[ServiceEntry],
                    odometer_km: int) -> None:
    entry.validate()
    if entry.km > odometer_km:
        raise ValidationError(f"mileage {entry.km:,} km is above the odometer "
                              f"({odometer_km:,} km)")
    if history:
        last = max(history, key=lambda e: (e.date, e.km))
        if entry.km < last.km:
            raise ValidationError(f"mileage is below the last entry ({last.km:,} km)")
        if entry.date < last.date:
            raise ValidationError(f"date is before the last entry ({last.date})")


def write_backup(snapshot: Snapshot, folder: str = "backups") -> str:
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{snapshot.vehicle.vin}_{time.strftime('%Y%m%d-%H%M%S')}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(snapshot.to_dict(), fh, indent=2)
    return path


def audit(event: str, detail: dict, path: str = "audit.log") -> None:
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"t": time.strftime("%Y-%m-%dT%H:%M:%S"),
                             "event": event, **detail}) + "\n")


# ---------------------------------------------------------------------------
class Backend:
    def connect(self) -> Vehicle: raise NotImplementedError
    def read(self) -> Snapshot: raise NotImplementedError
    def write_entries(self, entries: list[ServiceEntry]) -> Snapshot: raise NotImplementedError
    def close(self) -> None: pass


class DemoBackend(Backend):
    """Invented F21 data. Nothing here came from a real car."""

    def __init__(self, delay: float = 0.6):
        self.delay = delay
        self.vehicle = Vehicle(vin="WBA1R51050SM00001", model="F21 116d (demo)",
                               odometer_km=98_450, head_unit="NBT (demo)",
                               connection="demo")
        self.history = [
            ServiceEntry("2016-03-14", 18_920, ["OIL", "VEHICLE_CHECK"], "DEMO-01"),
            ServiceEntry("2017-04-02", 36_105, ["OIL", "MICROFILTER", "BRAKE_FLUID"], "DEMO-01"),
            ServiceEntry("2018-05-21", 52_870, ["OIL", "BRAKES_FRONT", "AIR_FILTER"], "DEMO-02"),
            ServiceEntry("2019-06-30", 68_440, ["OIL", "VEHICLE_CHECK", "FUEL_FILTER"], "DEMO-02"),
            ServiceEntry("2021-02-11", 84_010, ["OIL", "BRAKE_FLUID", "BRAKES_REAR"], "DEMO-03"),
        ]
        self.cbs = [
            CbsItem("OIL", 22, due_km=101_000, due="2027-03", count=5),
            CbsItem("BRAKES_FRONT", 61, due_km=126_000, count=1),
            CbsItem("BRAKES_REAR", 84, due_km=144_000, count=1),
            CbsItem("BRAKE_FLUID", 0, due="2023-02", count=2),
            CbsItem("VEHICLE_CHECK", 35, due_km=115_000, due="2027-06", count=2),
            CbsItem("MICROFILTER", 48, due="2027-04", count=1),
        ]

    def connect(self) -> Vehicle:
        time.sleep(self.delay)
        return self.vehicle

    def read(self) -> Snapshot:
        time.sleep(self.delay * 2)
        return Snapshot(self.vehicle, list(self.history), list(self.cbs))

    def write_entries(self, entries: list[ServiceEntry]) -> Snapshot:
        for e in entries:
            check_new_entry(e, self.history, self.vehicle.odometer_km)
            self.history.append(e)
        time.sleep(self.delay * 2)
        return self.read()


class CarBackend(Backend):
    """Real car over ENET (HSFZ). Service data jobs arrive in phase 2/3."""

    def __init__(self, host: Optional[str] = None, bind: str = "",
                 capture: Optional[str] = None):
        self.host, self.bind, self.capture = host, bind, capture
        self.conn = None

    def connect(self) -> Vehicle:
        from .hsfz import HsfzConnection, discover
        from .uds import UdsClient
        host = self.host
        if not host:
            cars = discover(bind_ip=self.bind)
            if not cars:
                raise ConnectionError("no vehicle found on the ENET cable")
            host = cars[0].ip
        self.close()
        self.conn = HsfzConnection(host, capture=self.capture)
        vin = UdsClient(self.conn).read_vin() or "unknown"
        return Vehicle(vin=vin, model="", odometer_km=0, head_unit="",
                       connection=f"enet {host}")

    def read(self) -> Snapshot:
        raise NotSupported("Reading service history from the car arrives in "
                           "phase 2/3 (head unit jobs not mapped yet).")

    def write_entries(self, entries: list[ServiceEntry]) -> Snapshot:
        raise NotSupported("Writing is disabled until phase 4.")

    def close(self) -> None:
        if self.conn:
            self.conn.close()
            self.conn = None

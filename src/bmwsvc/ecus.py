"""Diagnostic addresses commonly seen on F20/F21 (1 Series, 2011-2019).

These are EXPECTED addresses only. The real list for a given car comes from
`bmwsvc scan` (or the SVT in E-Sys) and the module names in its ISTA/EDIABAS
data. Treat anything here as a label, never as proof an ECU exists.
"""

F2X_EXPECTED = {
    0x01: "ACSM (airbag)",
    0x10: "ZGW (central gateway, in FEM) - VIN source",
    0x12: "DDE (diesel engine)",
    0x17: "seen on test F21 (name unconfirmed)",
    0x18: "EGS (gearbox)",
    0x1C: "seen on test F21 (name unconfirmed)",
    0x29: "DSC",
    0x30: "EPS (steering)",
    0x40: "FEM_BODY (front electronics, vehicle order master)",
    0x56: "FZD (roof)",
    0x60: "KOMBI (instrument cluster, CBS master)",
    0x61: "seen on test F21 (name unconfirmed)",
    0x63: "Head unit NBT (service history; VIN not coded on test car)",
    0x67: "seen on test F21 (name unconfirmed)",
    0x72: "seen on test F21 (name unconfirmed)",
    0x78: "IHKA (climate)",
}

# Modules that answered ISTA's identification on the test F21 116d (2014),
# research/captures/01_connect.pcapng.
F21_TEST_CAR = (0x01, 0x10, 0x12, 0x17, 0x1C, 0x29, 0x30, 0x40, 0x56,
                0x60, 0x61, 0x63, 0x67, 0x72, 0x78)

# Where the data lives (from public documentation, see docs/RESEARCH.md):
# - Service history entries: head unit (NBT / NBT EVO). Commercial tools
#   (BlackBOX SH Manager, Abrites) write there over ENET + EDIABAS.
# - CBS (oil, brakes, ...): instrument cluster KOMBI; jobs CBS_DATEN_LESEN
#   / CBS_RESET in the KOMBI SGBD. The vehicle key also carries a copy.
SERVICE_HISTORY_MODULES = (0x63,)   # VERIFY on the F21 in phase 2
CBS_MODULES = (0x60,)               # VERIFY on the F21 in phase 2


def label(address: int) -> str:
    return F2X_EXPECTED.get(address, "unknown")

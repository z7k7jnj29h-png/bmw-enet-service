"""Diagnostic addresses commonly seen on F20/F21 (1 Series, 2011-2019).

These are EXPECTED addresses only. The real list for a given car comes from
`bmwsvc scan` (or the SVT in E-Sys) and the module names in its ISTA/EDIABAS
data. Treat anything here as a label, never as proof an ECU exists.
"""

F2X_EXPECTED = {
    0x01: "ACSM (airbag)",
    0x10: "ZGW (central gateway, in FEM)",
    0x12: "DME/DDE (engine)",
    0x18: "EGS (gearbox)",
    0x29: "DSC",
    0x30: "EPS (steering)",
    0x40: "FEM_BODY (front electronics, service history / CBS)",
    0x56: "FZD (roof)",
    0x60: "KOMBI (instrument cluster, CBS display)",
    0x63: "Head unit (CIC/NBT)",
    0x78: "IHKA (climate)",
}

# Modules that matter for this project.
SERVICE_HISTORY_MODULES = (0x40,)   # VERIFY with phase 2 captures
CBS_MODULES = (0x40, 0x60)          # VERIFY with phase 2 captures


def label(address: int) -> str:
    return F2X_EXPECTED.get(address, "unknown")

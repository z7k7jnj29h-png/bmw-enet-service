# Research notes: where service data lives and how other tools write it

Collected 2026-12-01 from public sources. Nothing here has been checked on
the F21 yet; phase 2 does that.

## Service history -> head unit (NBT / NBT EVO)

On F/G-series cars the electronic service history shown in iDrive is held
by the **head unit**, not the FEM/BDC.

- Abrites announced "service history access and correction in NBT EVO" for
  F and G series (make new entries, edit old ones).
  https://abrites.com/news/coming-for-bmw-f-and-g-series-vehicles-service-history-access-and-correction-in-nbt-evo
- BlackBOX "BMW Service History Manager" is described as viewing, editing
  and writing maintenance records to the iDrive unit over **ENET + EDIABAS**.
  (Source is a low-quality page; treat as indicative only.)
- BimmerPost F48 thread (user reports, unverified): manual entries may stop
  the car pulling service history from BMW's cloud, and manually entered
  entries cannot be edited individually afterwards. Some users report
  BlackBOX wiping records on EntryNav2 units.
  https://f48.bimmerpost.com/forums/showthread.php?p=31065913
- Delphi: dealers/independents update iDrive service history online via
  BMW AOS + J2534 (the online route; out of scope here).
  https://www.delphiautoparts.com/en-gb/mom/how-to/article/resetting-service-history-on-a-bmw-idrive

**Consequences for this tool**
- The service-history module is the head unit (expected address 0x63).
- The F21 2014 test car is **most likely NBT** (owner, to be confirmed); which unit
  decides the SGBD/jobs. Check in E-Sys/ISTA (SVT) or with `bmwsvc scan`.
- Writes must append only, and take a full backup first (already enforced).
- The exact head-unit jobs (names, DIDs, record format) are **not public**.
  Phase 2: list the jobs in the head unit SGBD on the K-Tech laptop
  (`C:\EDIABAS\Ecu\` - e.g. with Tool32's job list) and capture ISTA
  reading the service history with Wireshark.

## CBS -> instrument cluster (KOMBI)

Public SGBD documentation for a KOMBI variant (KOMBSP18):
https://emdzej.github.io/ediabasx-docs-sgbd/sgbd/KOMBSP18

- `CBS_INFO` - CBS version.
- `CBS_DATEN_LESEN` - UDS $22, argument `CBS_K` (CBS id filter). Results
  include `ANZ_CBS`, `ID_FN_CBS_MESS_TEXT`, `RMMI_CBS_WERT` (remaining
  distance), `AVAI_CBS_WERT` (availability %), `COU_RSTG_CBS_MESS_WERT`
  (service counter), `ZIEL_MM_WERT`/`ZIEL_YY_WERT` (due month/year).
- `CBS_RESET` - UDS $2E; arguments `CBS_KENNUNG`, `CBS_VERFUEGBARKEIT`,
  `CBS_ANZAHL_SERVICE`, `CBS_ZIEL_MONAT`, `CBS_ZIEL_JAHR`, ...; vehicle
  must be in a listed state (e.g. Pruefen_Analyse_Diagnose).
- `CBS_RESET_DETAIL_LESEN` - why a reset is blocked (`CBS_RUECK_GRUND`).
- The KOMBI SGBD notes the FEM/BDC is the master for the vehicle order, and
  CBS data is also mirrored to the key (BMW training material).

The F21's own KOMBI SGBD may differ (CBS version 5 vs 6); confirm with
`CBS_INFO` on the car.

## Plan impact

| Data | Module | Read | Write |
|---|---|---|---|
| Service history | Head unit (CIC/NBT) 0x63 | job TBD (phase 2) | job TBD (phase 4) |
| CBS | KOMBI 0x60 | CBS_DATEN_LESEN | CBS_RESET |

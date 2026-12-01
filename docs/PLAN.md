# Plan

| Phase | Goal | Car access |
|---|---|---|
| 1 | HSFZ transport, discovery, ECU scan, read-only UDS, simulator, capture log | read |
| 2 | Map service-history and CBS DIDs from ISTA/E-Sys captures (Wireshark) and EDIABAS module descriptions on the K-Tech laptop | read |
| 3 | Read and decode service history + CBS, export JSON/CSV, raw byte backups | read |
| 4 | Add service entries / reset CBS: forced backup, dry-run, read-back verify, audit log; test on a bench FEM first | write |
| 5 | Desktop UI; DoIP transport for later G-series | - |

## Out of scope

- Mileage/odometer changes of any kind.
- Entries for work that was not carried out.
- Online BMW systems.

## To verify on the F21 (phase 1 exit criteria)

- [ ] `discover` finds the car and parses VIN/MAC from the ident answer.
- [ ] Gateway ack (control 0x0002) is received and skipped.
- [ ] Alive check (0x0012) handling: confirm the reply format from a capture.
- [ ] Functional scan via 0xDF lists the ECUs; compare with `--probe` and the E-Sys SVT.
- [ ] VIN readable via DID F190 at 0x10 and/or 0x40.
- [ ] `ecus.py` addresses corrected from the real scan.

## Phase 2 inputs needed from the K-Tech laptop

- Wireshark capture (ENET adapter) while ISTA reads service history on the F21.
- Same while ISTA reads CBS data.
- EDIABAS module description names for FEM and KOMBI (from `C:\EDIABAS\Ecu`).
  These BMW files stay on the laptop; the tool loads them, the repo does not
  include them.

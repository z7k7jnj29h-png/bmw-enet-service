# Plan

| Phase | Goal | Car access |
|---|---|---|
| 1 | HSFZ transport, discovery, ECU scan, read-only UDS, simulator, capture log | read |
| GUI | Desktop app (pywebview window, built to a single exe by CI): read, entry form, pending list, write with confirm + backup + verify, save/open/CSV. Demo backend done; car backend waits on phase 2-4 | - |
| 2 | Map service-history (head unit) and CBS (KOMBI) jobs from ISTA/E-Sys captures (Wireshark) and EDIABAS module descriptions on the K-Tech laptop | read |
| 3 | Read and decode service history + CBS, export JSON/CSV, raw byte backups | read |
| 4 | Add service entries / reset CBS: forced backup, dry-run, read-back verify, audit log; test on a bench FEM first | write |
| 5 | Desktop UI; DoIP transport for later G-series | - |

## Out of scope

- Mileage/odometer changes of any kind.
- Entries for work that was not carried out.
- Online BMW systems.

## To verify on the F21 (phase 1 exit criteria)

- [x] Ident answer format matches `discover` (from ISTA capture; run `discover` itself on the car).
- [x] Gateway ack (control 0x0002) echoes the request; skipped.
- [ ] Alive check (0x0012): none seen in a full ISTA session; reply format still unconfirmed.
- [x] ISTA uses functional 0xDF; 15 modules on the test car (see research notes).
- [x] VIN via F190 at 0x10 (head unit returns zeros).
- [x] `ecus.py` updated from the real module list.

## Phase 2 inputs needed from the K-Tech laptop

Findings so far: [research/F21-capture-notes.md](../research/F21-capture-notes.md).


- Wireshark capture (ENET adapter) while ISTA reads service history on the F21.
- Same while ISTA reads CBS data.
- Which head unit the F21 has (CIC or NBT) - from the SVT in E-Sys.
- The head unit and KOMBI SGBD job lists (Tool32) from `C:\EDIABAS\Ecu`.
  These BMW files stay on the laptop; the tool loads them, the repo does not
  include them.

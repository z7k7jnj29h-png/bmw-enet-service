# F21 116d (2014) - capture notes

Captures: `research/captures/`. Decode with `bmwsvc decode <file>`
(add `--ecu 63` for one module's exchange log).

## 01_connect.pcapng - ISTA "Complete identification"

**Transport (confirms phase 1 assumptions)**
- Car `169.254.97.21`, laptop `169.254.73.83`, both link-local.
- HSFZ on TCP 6801, tester address `F4`. No DoIP: ISTA probed UDP 13400, nothing answered.
- UDP 6811 identification answer: `DIAGADR10 BMWMAC<12 hex> BMWVIN<17>`, parsed as-is by `discover`.
- Gateway echoes each request with control `0x0002` (ack), then the module's answer arrives as `0x0001`. Our client skips the ack.
- No alive-check (`0x0012`) during the whole session.
- ISTA uses functional address `DF` (all modules), e.g. `22 F1 01`, `3E 80`.

**Modules answering:** `01 10 12 17 1C 29 30 40 56 60 61 63 67 72 78`

**VIN:** from `10` (ZGW) via `22 F1 90`. The head unit `63` returns **all zeros** for
F190 (so does `30`): the NBT has no VIN coded. Typical of a swapped/retrofitted head
unit; may matter for service history (BMW ties it to the VIN).

**Mileage candidates** (to confirm against the dash):
- FEM `40` DID `1700` -> 243,029
- KOMBI `60` DID `D10D` -> 243,051 (two equal 4-byte values)

**Not service history**
- FEM `40` DIDs `DC5D/DC5E/DC5F`: 5 records each with mileage + 32-bit time stamp,
  several records seconds apart at the same mileage (234,923 / 215,906 km). Looks like
  event/fault logs, not services.
- `2000..20xx` on every module: fault-memory environment data.

**State-changing requests ISTA sent during identification**
- `60` (KOMBI) `2E D1 20 14 00` WriteDID - unknown purpose; ISTA sends it on identification.
- RoutineControl on `10`, `30`, `40`, `63` (`63`: `31 01 0F 1F 0E` / `0F 1F 04`, in session `10 03` then `10 42`).
- `12` DynamicallyDefineDID (live data setup).

The service manager does **not** need any of these.

## 02_service_history_ista.pcapng

Only two reads, both from the engine `12` (`22 40 2B`, `22 40 23`). ISTA's
service-history screen did **not** read anything from the head unit or KOMBI, so what
it shows is not coming from the car during that screen.

## Tool32 + nbt.prg (head unit)

Setup that made Tool32 work over ENET: `C:\EDIABAS\Bin\EDIABAS.ini`
`[XEthernet] RemoteHost` = car IP (was 192.168.68.1), and the SGBD copied from
ISTA's `...\ISTA\Ecu\nbt.prg` into EDIABAS `EcuPath` (`C:\EDIABAS\Ecu`).

- NBT SGBD is `nbt.prg` (`nbtevo.prg` for NBT EVO, `hu_mgu.prg` for G-series).
- `STATUS_LESEN` argument table (SG_Funktionen) has **no service history entry**.
- `SERVICE_PARTNER_DATEN` = DID `D0D5` on `63`; answers NRC 0x78 first, then the
  dealer contact card: "No valid Service Partner assigned." + "BMW"
  (`03_tool32_nbt_service_partner.pcapng`). Not history.

## Next

1. Confirm the dash odometer (expected ~243,0xx km) -> wire `1700`/`D10D` into Car mode.
2. Service history read from the car: rest of the NBT job list; FEM SGBD
   `status_lesen` arguments; or capture BlackBOX reading it.
3. CBS: KOMBI `6210` (93 bytes) is a candidate; compare against ISTA's CBS screen.

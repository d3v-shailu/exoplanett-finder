# Phase 2 Step 6B - Controlled Recovery Plan (No Execution)

**Recommendation: GO WITH SEPARATE APPROVAL**

## Verified inventory

- Approved KICs: **120**
- Approved TCEs: **199**
- Existing valid arrays: **127**
- Missing arrays: **72**
- Valid raw caches: **76**
- Existing array/cache/backup hashes: **all match baseline**
- Recovery process active: **no**

## Proposed execution

- Process exactly the 72 listed sample IDs; skip all 127 existing valid outputs.
- Missing-output valid-cache TCEs: **0** across **0** KICs.
- Missing-cache TCEs: **72** across **44** KICs.
- Each missing-cache attempt: 2 retries, 90-second timeout, 2-second delay, fresh isolated Lightkurve directory, Astropy FITS validation, atomic project-cache publication.
- No valid output may be overwritten.

## KIC 1724961

Its existing global Lightkurve FITS is corrupt. It must not be reused or modified; the corrected runner uses a fresh isolated download directory and rejects invalid FITS before publishing a project cache.

## Missing TCE inventory

| Sample ID | KIC | Split | Original | Binary | Cache | Expected output |
|---|---:|---|---|---:|---|---|
| `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1` | `1724961` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__1724961__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2708885:1` | `2708885` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__2708885__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:1` | `2853280` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:2` | `2853280` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:3` | `2853280` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__2853280__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5023948:1` | `5023948` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5023948__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5038443:1` | `5038443` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5038443__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5106292:1` | `5106292` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__5106292__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:1` | `5219234` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:2` | `5219234` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:3` | `5219234` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:4` | `5219234` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5219234__4.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5450428:2` | `5450428` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__5450428__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:1` | `5471068` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5471068__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:2` | `5471068` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5471068__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5565261:1` | `5565261` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5565261__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:5817566:1` | `5817566` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__5817566__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:1` | `6587002` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:2` | `6587002` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:3` | `6587002` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__6587002__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:1` | `6937131` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__6937131__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:2` | `6937131` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__6937131__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7101828:1` | `7101828` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7101828__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7174351:1` | `7174351` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7174351__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:1` | `7177892` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:2` | `7177892` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:3` | `7177892` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:4` | `7177892` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__7177892__4.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:1` | `7296877` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:2` | `7296877` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:3` | `7296877` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:4` | `7296877` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7296877__4.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7542813:1` | `7542813` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7542813__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:1` | `7672453` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7672453__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:2` | `7672453` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7672453__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:1` | `7700880` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:2` | `7700880` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:3` | `7700880` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7700880__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:7977198:4` | `7977198` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__7977198__4.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8099138:1` | `8099138` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8099138__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:1` | `8192637` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8192637__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:2` | `8192637` | train | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8192637__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8332986:1` | `8332986` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8332986__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:1` | `8518426` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8518426__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:2` | `8518426` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8518426__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8589731:1` | `8589731` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8589731__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8616873:1` | `8616873` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8616873__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8618728:1` | `8618728` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8618728__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8631160:1` | `8631160` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8631160__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8652999:1` | `8652999` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8652999__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8757910:1` | `8757910` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8757910__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8766222:1` | `8766222` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8766222__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:1` | `8842025` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8842025__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:2` | `8842025` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__8842025__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:1` | `9117390` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:2` | `9117390` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:3` | `9117390` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:4` | `9117390` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9117390__4.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:1` | `9222516` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__9222516__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:2` | `9222516` | test | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/test/q1_q17_dr24_tce__q1_q17_dr24_tce__9222516__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9278553:1` | `9278553` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9278553__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9304561:1` | `9304561` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9304561__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:1` | `9395222` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9395222__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:3` | `9395222` | validation | NTP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/validation/q1_q17_dr24_tce__q1_q17_dr24_tce__9395222__3.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:1` | `9517393` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9517393__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:2` | `9517393` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9517393__2.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9535080:1` | `9535080` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9535080__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9640907:1` | `9640907` | train | AFP | 0 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9640907__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9836959:1` | `9836959` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9836959__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9893318:1` | `9893318` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9893318__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:1` | `9896558` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9896558__1.npz` |
| `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:2` | `9896558` | train | PC | 1 | missing | `data/processed/lightcurves_tce/validation_pilot/train/q1_q17_dr24_tce__q1_q17_dr24_tce__9896558__2.npz` |

## Abort conditions

- Any baseline hash/size mismatch
- Any invalid existing array or cache
- Selection/manifest count or split leakage mismatch
- Duplicate sample IDs or output paths
- Unexpected KIC/sample outside approved manifest
- Invalid FITS after all bounded attempts
- Timeout after all bounded attempts
- Any attempt to overwrite a valid existing output

No retrieval, network access, deletion, rename, quarantine, overwrite, or regeneration was performed.

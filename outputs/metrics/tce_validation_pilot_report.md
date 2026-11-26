# TCE Validation Pilot Report

- Approved KICs: **120**
- Approved TCEs: **199**
- Cache reuse: **12**
- New downloads: **64**
- Successful TCE folds: **127**
- Failed TCE folds: **72**

## Retrieval and processing counts

- KIC outcomes: `{"cache_hit": 72, "download_success": 4, "retrieval_failure": 44}`
- TCE outcomes: `{"kic_retrieval_failure": 72, "success": 127}`
- Results by split: `{"test": {"success": 14}, "train": {"success": 101}, "validation": {"success": 12}}`
- Results by original label: `{"AFP": {"success": 63}, "NTP": {"success": 22}, "PC": {"success": 42}}`
- Results by KIC multiplicity: `{"multi": {"success": 87}, "single": {"success": 40}}`

## Diagnostic quality flags

Flags are diagnostic only; no sample was automatically excluded.
`{"maximum_local_empty_fraction": 7, "maximum_robust_noise_mad_scaled": 6, "minimum_local_populated_bins": 7, "minimum_near_transit_observations": 1, "minimum_time_baseline_days": 9, "minimum_transit_center_coverage": 1, "minimum_valid_observations": 10}`

Near-transit counts are cadence counts, not independent transit-event counts. Transit contrast and SNR values are diagnostic proxies, not formal Kepler MES and do not establish confirmed detections.

## Failed outcomes

- `q1_q17_dr24_tce:q1_q17_dr24_tce:1724961:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 1724961: Error in reading Data product C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr001724961_lc_Q111111111111111111\kplr001724961-2011177032512_llc.fits of type KeplerLightCurve .
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:2708885:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 2853280: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr002853280_lc_Q111111111111111111\kplr002853280-2010174085026_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:2`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 2853280: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr002853280_lc_Q111111111111111111\kplr002853280-2010174085026_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:2853280:3`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 2853280: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr002853280_lc_Q111111111111111111\kplr002853280-2010174085026_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5023948:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5023948: Error in reading Data product C:\Users\rootd\.cache\lightkurve\mastDownload\HLSP\hlsp_iris_kepler_kepler_kplr005023948-stitched_kepler_v1.0_lc\hlsp_iris_kepler_kepler_kplr005023948-stitched_kepler_v1.0_lc.fits of type generic .
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5038443:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5106292:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5219234:4`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5450428:2`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5450428: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr005450428_lc_Q111111111111111111\kplr005450428-2010355172524_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5471068: Error in reading Data product C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr005471068_lc_Q011111111111111111\kplr005471068-2011271113734_llc.fits of type KeplerLightCurve .
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5471068:2`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5471068: Error in reading Data product C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr005471068_lc_Q011111111111111111\kplr005471068-2011271113734_llc.fits of type KeplerLightCurve .
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5565261:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5565261: Error in reading Data product C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr005565261_lc_Q011111111111111111\kplr005565261-2012277125453_llc.fits of type KeplerLightCurve .
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:5817566:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 5817566: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr005817566_lc_Q111111111111111111\kplr005817566-2012277125453_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 6587002: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr006587002_lc_Q011110111011101110\kplr006587002-2013098041711_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:2`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 6587002: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr006587002_lc_Q011110111011101110\kplr006587002-2013098041711_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:6587002:3`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 6587002: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr006587002_lc_Q011110111011101110\kplr006587002-2013098041711_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:1`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 6937131: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr006937131_lc_Q111111111111111111\kplr006937131-2013131215648_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:6937131:2`: attempt 1: Failed to retrieve Kepler long-cadence data for KIC 6937131: Not recognized as a supported data product:
C:\Users\rootd\.cache\lightkurve\mastDownload\Kepler\kplr006937131_lc_Q111111111111111111\kplr006937131-2013131215648_llc.fits
This file may be corrupt due to an interrupted download. Please remove it from your disk and try again.
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7101828:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7174351:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7177892:4`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7296877:4`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7542813:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7672453:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7700880:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:7977198:4`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8099138:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8192637:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8332986:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8518426:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8589731:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8616873:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8618728:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8631160:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8652999:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8757910:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8766222:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:8842025:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9117390:4`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9222516:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9278553:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9304561:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9395222:3`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9517393:2`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9535080:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9640907:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9836959:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9893318:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:1`: attempt 1: Retrieval timed out after 45.0 seconds
- `q1_q17_dr24_tce:q1_q17_dr24_tce:9896558:2`: attempt 1: Retrieval timed out after 45.0 seconds

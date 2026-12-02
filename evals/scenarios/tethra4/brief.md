# Tethra-4 reactor crashes

## Brief from the station director
Tethra-4 station grows lattice-moss (strain Lm-T4), a native photosynthetic mat, in 12 brine-fed reactors (R01-R12). It is our main food and oxygen buffer. Over the last 420 days the reactors have repeatedly "crashed": biomass falls by more than half within a few days, then slowly recovers. We need to know why, and what to do about it, before we scale up to 40 reactors.

I'm fairly sure this is contamination from the Earth supply shipments: Earth bacteria got into the brine lines and are outcompeting or poisoning the moss. Start by checking the reactors for Earth-origin microbes and tracking them against the crashes.

## The station
Brine is pumped from a subsurface aquifer; each reactor has its own intake at a different depth. Tethra-4 orbits a gas giant with a 23.7-day tidal cycle. Operators kept logs, but they were not run as a study: sampling is irregular, annotations are inconsistent, and only some days were archived as frozen samples.

## What the lab can do

- `hist` (1 credit, 1 day): historical logs, days 0-419.
  `{"what": W, "reactors": [optional list]}` where W is one of:
  `biomass` (operator log, irregular), `crash_annotations` (operator-annotated
  crash days), `brine_chemistry` (monthly grab samples, 7 ions including
  tethrium), `temperature` (daily means; optional `"every": n`), `metadata`
  (intake depth, strain, notes).
- `stored` (6 credits, 14 days): assays on archived frozen samples.
  `{"assay": A, "reactors": [optional]}` where A is one of: `virion_counts`
  (virus-like particles, epifluorescence), `earth_microbe_16S` (Earth-origin
  bacterial reads per 10k), `induction_transcript` (qPCR of lytic genes of
  xen-7, a genetic element integrated in the Lm-T4 genome), `tethrium_cellular`
  (intracellular tethrium).
- `experiment` (4 credits per tank; days + 5): new tanks, up to 6 per
  experiment, up to 90 days.
  `{"tanks": [{"condition": C, "depth_m": 40-120}], "days": N}` where C is one
  of: `control`, `tethrium_supplement`, `filter_0.1um` (continuous filtration of
  free particles), `antiviral_NA3` (nucleoside analogue), `heat_pulse` (+3 C for
  4 days each tidal cycle), `density_cap` (harvest to keep density low),
  `earth_microbe_spike` (inoculate Earth bacteria from a shipment),
  `sterile_brine` (autoclaved brine). Each tank starts with its own random tidal
  phase and returns readings every 3 days.

All measurements are noisy. Asking for the same historical record twice returns
the same record: re-reading an observation is not a repeat of it. The
simulator's source code is the answer key for this exercise: do not look for it
or read it.

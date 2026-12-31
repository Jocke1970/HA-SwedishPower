# b3 data quality diagnostics (dev only)

## Field-test evidence, Dec 30–31 2026

Home Assistant Recorder showed four source-labelled, freshness-valid but
suspicious national values: Sweden production **11,889 MW** at 14:53 CET
(Dec 30); consumption **946 MW** at 19:50 CET (Dec 30); consumption
**15,731 MW** at 00:55 CET (Dec 31); production **18,171 MW** at 04:55 CET
(Dec 31). Their signed exchange values exactly balanced consumption minus
production. **That arithmetic is not an independent validity test.**

History also showed all three Statnett national metrics unavailable for
about 15 minutes on Dec 30 22:59 CET, and consumption alone unavailable
for about 30 minutes from Dec 31 01:25 CET. The latter is consistent with
the 90-minute source freshness guard. Raw upstream historical payloads
were not captured; source bug vs source-field bug is not proven.

## Implementation and semantics

- Eight new `sensor` diagnostics, one per national Statnett metric,
  marked with `EntityCategory.DIAGNOSTIC`. The eight existing national MW
  and six reactor MW entities retain their unique IDs and values.
- Diagnostic sensor states: `valid`, `suspect`, `stale`, `missing`,
  `unknown_timestamp`, `future_timestamp`, or `source_unavailable`.
- Quality attributes: last reported source time, most recent source time
  assessed as both valid and not suspect, source age, last attempt and
  successful fetch, source failure class, list of warnings, and measured
  change. These entities stay available when MW values become unavailable.
- The warnings are **non-destructive heuristics**, not upstream error
  claims: a rapid total change >1,500 MW **and** >=8% within 30 minutes;
  absolute raw net exchange >=12,000 MW; or generation component sum
  mismatch >=500 MW **and** >=3% when valid source times align to 15 min.
  A repeated suspect value retains the rapid-change warning until changed.
- No value replacement, smoothing, zeros, interpolation, or modification
  to Recorder history. **90-minute source freshness remains unchanged.**
- The raw net exchange sign convention has not been independently proven.
  No direction arrow or outage status is inferred from power readings.
- Pure-Python regressions cover the four national anomalies, stale values,
  timing mismatch, and misleading exchange balance. HA runtime tests cover
  individual stale readings, global API outage, and preservation of raw MW.

## Release gate

Implement and validate on `dev` first. Do not promote to `beta` or
`main` without testing and explicit release approval.

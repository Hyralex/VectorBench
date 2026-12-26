# VectorBench • Guided flight

**Feature proposal | Desktop | Draft for review**

[Try the control layout](flight-deck.html) in a browser. The standalone sketch uses a local range plot and synthetic motion. It has no connection to the running app, LocalTC or MSFS.

## The flight we want to make easy

Load Cruise at 3,500 ft, heading 270°, 110 kt. Select **330°, 5,500 ft, 130 kt and +800 ft/min**. Press Run. The aircraft rolls right into a curved path, accelerates and climbs at the same time. It rolls out on 330° and levels at 5,500 ft without another input. LocalTC sees the aircraft fly through intermediate values. Now issue a descent while the aircraft is turning back through north.

Build this as an optional free-flight mode alongside the existing direct editor and scripted KPAE exercises. Keep the regression and traffic milestone in SPECIFICATION.md intact until scheduling is agreed.

## Flight deck

Keep the map on the left. Use the existing right column for **Flight | Setup** tabs. Target a 390–420 px deck at the current 1120 × 760 window size. Keep Run/Hold, time scale, Reset, active motion mode and live radios visible across tabs. Retain map placement, Follow, range rings and diagnostics. At smaller sizes collapse hints before shrinking instruments. Test Windows display scaling at 100% and 125%.

- **Left edge** — vertical airspeed slider labelled IAS in kt. A moving white pointer shows actual speed beside the cyan target thumb.
- **Centre** — bank pointer and horizon above a rotating heading scale. Show current heading under a fixed index and a cyan bug for the selection. Keep an off-scale arrow toward the bug. Show current altitude prominently in feet MSL with selected altitude above. Keep pitch fixed and label the horizon BANK ONLY. A climb is visible on the VS indication.
- **Right edge** — vertical speed in ft/min, climb up, descent down, zero detent in the middle. Show actual and selected values separately, including signs.
- **Below** — heading and altitude knobs with numeric windows. Show the altitude increment directly on the control. Include a **Level** button and a status line for lateral and vertical modes, e.g. TURN R · CLIMB → ALT CAP → ALT HOLD.
- Use white for actual values and cyan for targets, reinforced by ACT and SEL labels and different marker shapes. Keep selected values visible even after capture. Draw a thin dashed selected-heading ray and a short fading trail on both map views. The ray indicates direction only.

### Input contract

| Control | Normal input | Precision and shortcuts |
|---|---|---|
| IAS slider | 40–300 kt, 5 kt drag detents | Wheel or arrows 1 kt |
| HDG knob | 1° per wheel detent or 4 px vertical drag, wraps 359 ↔ 000 | Shift for 10°, accept 360 as 000 |
| ALT knob | 100 ft per detent, upward drag increases | Right-click toggles 100 / 1,000 ft without changing target. Clicking the step badge or pressing Space on the knob does the same |
| VS slider | −3,000 to +3,000 ft/min in 100 steps | Wheel or arrows 100, centre selects Level |

Double-click a selected number to enter an exact in-range value. Enter commits and Escape cancels. Invalid input leaves the previous command intact with a reason. Knobs also accept arrow keys. Wheel events stay inside the hovered control. Keep map zoom and map right-click independent. Apply selections immediately, with no Apply button. While held, show new targets and keep all actual values frozen.

## What the aircraft does

**Guidance is explicit.** Opening a tab never changes motion. Start in Direct as today. Engaging Guided copies actual heading, IAS and altitude without jumping. If already climbing or descending, start in VS with the current rate and altitude capture unarmed, shown as ALT —. Start level flight in ALT HOLD. Disengaging returns to Direct at current speed, heading and VS with bank cleared. Indicate clearly that Direct continues at that VS.

**Altitude first by default.** Dialling a different altitude arms capture and sets the direction automatically. Use the last nonzero rate magnitude, initially 700 ft/min. If the target changes sides, smoothly reverse VS. A selection equal to current altitude requests Level. Bound altitude to field elevation through 60,000 ft. The first knob step from an unaligned actual altitude goes to the next grid line in the requested direction.

**VS override.** A nonzero slider command toward an armed altitude changes the rate and retains capture. A command away from it, or a nonzero command from ALT HOLD, enters unrestricted VS and clears the old target. Show **VS ONLY · NO ALT TARGET** in amber. Selecting an altitude re-arms capture. During a continuous slider drag, preview the value and commit on release so crossing zero does not accidentally cancel capture.

**Level** cancels capture and ramps VS to zero, then holds the altitude reached. Do not teleport back to button-press altitude. **Hold** freezes the whole simulation. These actions are distinct.

### Synthetic response model

Use one generic profile stored as named constants. These are tuning choices for ATC testing, unrelated to real aircraft performance limits. Retain flat terrain, still air, IAS = groundspeed and magnetic = true heading.

| Quantity | Initial tuning |
|---|---|
| Acceleration / deceleration | +2 / −3 kt per simulated second, stop at selection |
| Bank / roll | ±25° maximum, 8°/s roll in and out |
| Turn | Shortest signed error, right on a 180° tie. Command bank = clamp(2 × error, ±25°). Turn rate in deg/s = degrees(9.81 × tan(bank) / (IAS × 0.514444)), capped at ±3°/s |
| VS response | Slew by 300 ft/min per second, including reversals |
| Altitude capture | Limit commanded VS magnitude to sqrt(120 × 300 × remaining feet) ft/min, capped by selected magnitude. Show ALT CAP while limited |

Use positive right bank. Reduce bank early for rollout, using predicted heading change during roll to zero. Within 0.15° with less than 0.5° bank, or on final crossing, settle exactly at selected heading with wings level. Never snap to a newly selected heading behind the aircraft during a reversal. Integrate altitude using average VS over the step. Clamp crossings toward an armed target to exact altitude and zero VS. At terrain or ceiling stop outward vertical motion. At terrain revert to Direct, wings level, preserve horizontal speed and announce ground contact. No automatic braking.

Guided requires airborne state, engine running and speed and VS within the panel envelope. Explain unavailable selections and leave Direct usable for all existing inputs. Ground manoeuvres, stalls, energy coupling, wind, LNAV, runway guidance and full pitch dynamics are outside this release.

## Integration boundaries

1. Add a pure guidance controller separate from Aircraft. Store targets, active modes, bank and remembered rate there. Keep Aircraft as the single actual state consumed by telemetry, UI and map. Leave the headless default and direct advance path unchanged.
2. Use MotionClock as the only free-flight time source. Advance to the event timestamp before applying a command. Subdivide guided elapsed time into steps ≤ 0.05 simulated seconds at all rates. Use midpoint speed and heading for the existing spherical position calculation. Redraw independently at about 20 Hz. Clear elapsed debt on reset.
3. Flight and Setup share one state. Keep radio and configuration edits independent of stale motion fields. Require Hold and explicit Direct selection to apply position or motion fields through Setup. Map relocation preserves guidance and clears the trail. Reset and preset load enter held Direct and clear targets, bank and trail.
4. Scripted exercises own motion exclusively. Disable guidance and clear its state on exercise start. Return to held Direct on exit. Preserve existing radio and transponder handling throughout. No new SimConnect control writes required. Check support and units separately before exposing synthetic bank to clients.
5. Build the panel with ttk and Canvas using the current theme. No new runtime dependency. Start with response tests, then controls and map overlays, then bridge and desktop checks.

## Acceptance checklist

- [ ] Cruise example above reaches 130 kt in 10 simulated seconds, turns right along a curve and settles at 330°, 5,500 ft, zero bank and zero VS. No target overshoot on this nominal run.
- [ ] 359 → 001 takes the short right turn. Reverse a turn mid-roll and change a climb to a descent. Bank and VS change progressively. An exact 180° command turns right.
- [ ] Descend from 5,500 to 3,500 at −1,000. Capture without oscillation. Repeat with Level at −1,000 and expect about 28 ft further descent. Verify VS-only warning and re-arm.
- [ ] Toggle altitude steps twice without moving the aircraft or target. Check knob wrap, keyboard input, slider zero crossing, focus, map zoom isolation and readable layout at both DPI settings.
- [ ] Run identical timed commands at 1×, 2× and 4×. At equal simulated times compare position within 0.01 NM, heading within 0.1°, altitude within 1 ft and speed within 0.1 kt. Hold for 60 seconds with fresh telemetry and no drift.
- [ ] Exercise reset, ground contact, ceiling, map relocation, preset changes, scripted exercise entry/exit and a radio change mid-turn. Confirm no stale targets or motion jumps.
- [ ] Run the existing unit suite and extend the isolated LocalTC bridge check to observe intermediate actual values and final capture. Record manual desktop and full LocalTC session results separately.

## Alternatives worth deciding

**Simpler vertical controls.** Use an unsigned rate slider and always fly toward selected altitude. This removes wrong-way commands but prevents open-ended climbs and descents. Prefer signed VS for testing ATC interventions.

**Map direction command.** Add “Fly heading toward here” to the existing context menu after the knobs work. Compute a bearing once, with no waypoint tracking. This is the first extra feature I would prioritise for vectoring.

**Aircraft profiles.** Start with one generic response. Add separate trainer and jet tuning only if the same clearances feel too slow or too fast in practice.


# Phase 3 verification — MuJoCo physics

Date: 2026-11-15 JST. Status: accepted bounded MVP; all seven Phase 3 gates passed.

Astra reviewed the model, controllers, execution gate, persistence contract and negative tests. Sol implemented the backend and dashboard. The coordinator independently exercised the real local HTTP service. This milestone made **zero LLM requests**.

## Automated and API evidence

The coordinator's final **`./check.sh` passed with 50 tests**: the previous 36 plus 14 physical-simulation/API cases. They use real MuJoCo 4.0.1 and disposable real Relate stores, with disabled/offline language adapters. Coverage includes three successful tasks, actual wall contact, ineffective actuation, zero payload, unsupported physical ranges, missing/unknown engine, old Run deserialization, current-graph execution snapshots, wall-time failure and busy-slot rejection/recovery. Ruff, dependency checks, Vue/TypeScript checks and the Vite production build also passed.

The coordinator also reran `./setup.sh`: locked dependency installation, editable package installation and frontend production build succeeded; the subsequent dependency check passed. This verifies the documented setup path on the development Mac, not a clean-machine matrix across operating systems.

The coordinator ran `scripts/verify_physics.py` against the live local service. It uses structured planning only, executes the same plans with both engines, checks returned physical states, verifies reads, and writes ignored local evidence to `artifacts/phase3-api-verification.json`. Astra independently inspected that artifact.

| Task / engine | Result | Final base x | Physics steps / time | Evidence |
| --- | --- | --- | --- | --- |
| Shelf / discrete | succeeded | 4.0000 m | n/a | 10 replay frames; predicted camera height 1.56 m |
| Shelf / MuJoCo | succeeded | 4.0351 m | 284 / 1.420 s | 16 frames; actual lift extension 0.85 m and camera height 1.56 m, satisfying the requested 1.50 m |
| Carry / discrete | succeeded | 3.0000 m | n/a | 8 frames; pickup and release state transitions |
| Carry / MuJoCo | succeeded | 3.0166 m | 986 / 4.930 s | 53 frames; 3 kg dynamic box raised, released, resting at x=2.8764, y=0.3000, z=0.0800 m; final weld inactive |
| Passage / discrete | succeeded | 5.0000 m | n/a | 11 frames; 0.59 m assembled height |
| Passage / MuJoCo | succeeded | 5.0112 m | 309 / 1.545 s | 17 frames; actual 0.59 m envelope clears the 0.70 m passage without obstacle contact |
| Blocked passage / MuJoCo | failed | 1.7000 m | 601 / 3.005 s | Actual wall contacts; peak normal contact force 1,877.4425 N; goal and obstacle-clear predicates false |

The budget-infeasible carrying plan was rejected by `/api/execute` with HTTP 409 before physics. All returned Runs in this HTTP exercise could be read back identically. Engine absence returns 503, invalid enum/model-range inputs return 422, and no simulator fallback is silently substituted.

These results are from the stated synthetic controller/model, not accuracy measurements against a real robot. Discrete and physical time/energy values differ because their motion laws and timesteps differ. Matching task outcomes is the comparison criterion; matching frame counts or energy consumption is not.

## Browser, restart and render evidence

The coordinator verified the live browser manually through agent UI control; this was not an automated Playwright/E2E suite. MuJoCo was selected by default. Carry frame 25 showed the box at z≈0.28 m with weld active; the final frame showed z≈0.08 m and weld inactive. Shelf playback showed camera elevation from 0.71 to 1.56 m, with 0.85 m lift travel. A separate blocked carrying run failed around x=1.67 m, with obstacle contact and a 2,398.38 N peak; it uses a different mass/configuration from the blocked-passage API result above. Switching engines cleared the old result, and the discrete carrying baseline completed in eight frames.

Local screenshots: `artifacts/phase3-carry-mid.png`, `phase3-carry-complete.png`, `phase3-blocked.png`, and `phase3-shelf-complete.png`. Astra also inspected the completed-carry screenshot for consistency with the returned state. After a service restart, all seven API-exercise Runs were read back unchanged; the previous Phase 2 Run remained readable with `engine=discrete`. The coordinator recorded this in `artifacts/phase3-persistence.json`, independently inspected by Astra.

An optional native MuJoCo render was produced at 640×480 after independently stepping the saved shelf execution snapshot for 284 steps: `artifacts/phase3-native-mujoco.png` and `phase3-native-render.json`. Astra inspected the image and accompanying state record. The native primitive render omits decorative lift mast geometry; the camera's vertical joint still has actual dynamics. An initial oversized render exceeded the default framebuffer and was retried at the supported size; production physics execution does not use this renderer. Generated artifacts and databases are ignored and are not committed.

## Review findings resolved

- Moved the object/ideal gripper to a side lane so the base does not push the box away before acquisition. Only the ideal gripper marker is non-colliding; box/environment contacts remain enabled.
- Added force-based gravity feedforward to the camera and gripper controllers. No repeated state assignment manufactures movement.
- Gate weld activation by measured proximity and speed. Release is followed by free fall and settling; final x/y/z and speed determine delivery.
- Synchronize post-step derived state before sampling; compute final envelope from the current model, not a stale replay frame.
- Reject unsupported dimensions and extreme clearance/payload values before native compilation; stepping/non-finite errors are explicit service failures.
- Release the Relate lock before simulation, bound concurrency and resources, and persist the actual execution-time configuration snapshot/model revision.
- Preserve old Runs as discrete and prevent stale UI results from being relabeled after engine/scenario changes.

## Limits

The model uses a guided base, lumped primitive geometry, an ideal non-colliding weld-assisted gripper and synthetic force controllers. It does not model wheels, finger mechanics, camera perception, flexible structures or real control electronics. Contact force magnitude is a simulator output, not a calibrated hardware load prediction. Energy is rated module power integrated over simulated time.

The browser shows a 2D projection of server-produced 3D engine states. Optional native rendered imagery is separate evidence. Automated physics/API tests do not constitute browser E2E automation. A bounded wall-clock guard cannot isolate a native call that itself hangs. Physical feasibility in this simplified model is not a safety certificate for real hardware.

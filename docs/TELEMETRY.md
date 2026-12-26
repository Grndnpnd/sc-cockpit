# Telemetry notes

What we saw in LIVE 5.0.205. The service is `sc.game.telemetry.v1.GameTelemetryService` on `127.0.0.1:2942`, with
`TelemetryStream`, `ListTriggerableActions` and `TriggerGameAction`.

## Setup

- Off by default. Turn it on in Options, or in `LIVE\user.cfg`:

  ```
  grpc.client.server.enabled = 1
  grpc.client.server.port = 2942
  server.game.telemetry.enabled = 1
  server.game.telemetry.trigger.actions.enabled = 1
  ```

- Calls need `authorization: Bearer <passphrase>`. The game writes the passphrase to
  `LIVE\user\client\0\Profiles\default\attributes.xml`. `$SC_TELEMETRY_PASSPHRASE` overrides it.
- `game.debug` (FPS, ping) has its own switch: `server.game.telemetry.debug.displayinfo`.
- The schema is read from the game by `tools\update_proto.py`. The bridge reports fields the schema lacks.

## Stream

- About 19 full snapshots a second. A missing section means it does not apply now.
- A tracked contract's title and steps come only when its `revision` changes.
- Out of a seat there is no ship data.
- In space `radar_altitude` is 3.4e38 and `altitude` is missing.
- Shield faces: front, back, left, right. The total reads 1.0 even when faces stop at 0.8 for lack of power.
- `misl` is steady red for a lock, flashing for a missile. `hit` flashes about a second per hit.
- `DOWNED` is not sent. `health.current` goes to 0, then rises on a revive, or `DEAD` follows.
- `intoxication_level` is a whole number, not the percentage.
- The Hull series never sends `transformation`.
- A turret seat has the crew role CREW and a `turret` part. Remote turrets are not reported.

Not sent: helmet, target, missiles left, power levels, cargo, pitch and roll, scan and mining values, contract completion and
payout, self-destruct, jump points.

## From Game.log

- Helmet on or off.
- Contracts accepted, completed, failed or dropped, and small awards. A payout is the rise in balance at that moment.
- A wreck and its cause. The panel times a self-destruct from it.

## Actions

- 191 actions in 17 groups. None fires guns, launches missiles, drops countermeasures or opens a jump point.
- `v_ifcs_vector_decoupling_on` couples the ship and `_off` decouples it.
- `v_set_flight_mode` does nothing in SCM. Use `v_set_guns_mode`.
- Missile mode has no action of its own: step with `v_operator_mode_cycle_forward`.
- `v_flightready` folds VTOL in. The bridge puts it back out if it was out.
- Weapon settings are refused in scan mode. Scan actions work only in scan mode. VTOL needs the engines on.
- `v_atc_request` and `v_atc_loading_area_request` both reach ATC. There is no action for the Cargo contact.
- `mobiglas` opens the mobiGlas. There is no action for its Contracts app.
- Door lock actions answer OK, but `lock_state` stays UNLOCKED.
- `emote_dance` answers OK, but we saw no dance.

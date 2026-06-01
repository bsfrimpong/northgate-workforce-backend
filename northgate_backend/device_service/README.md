# Device Service

This package now contains the first migrated production websocket service from the proven prototype.

## Current Files

- `xml_protocol.py`
  - forgiving vendor XML parsing
  - register/login/keepalive response helpers
  - event time parsing and user-name decoding
- `server.py`
  - websocket listener
  - register/login/token flow
  - keepalive handling
  - attendance/admin event persistence
  - queued command dispatch
  - device user refresh flow

## Important Production Rule

Unlike the prototype, the new product should **not** auto-create unknown devices when they connect.

That means:

- company must already exist
- location must already exist
- device must already be onboarded in the platform
- company must be active before the device is accepted

If an unknown or inactive-company device tries to register, the service returns:

- `FailNotRegistered`

This matches the business requirement that companies should not be able to connect devices freely before approval.

## Next Migration Steps

- move richer command orchestration into dedicated service helpers
- connect attendance events to higher-level attendance state interpretation
- add systemd startup instructions for continuous VM runtime
- expose operational health endpoints and background metrics

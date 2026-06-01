# Backend Workspace

This folder will hold the production Django backend and websocket device service.

Target responsibilities:

- company, location, device, staff, attendance, payroll, and appraisal models
- REST/JSON APIs for the frontend
- websocket service for terminal communication
- device command orchestration
- production configuration for VM deployment

Planned modules:

- `core`
- `companies`
- `locations`
- `devices`
- `staff`
- `attendance`
- `payroll`
- `appraisals`
- `reports`

The proven prototype logic should be migrated here deliberately, not copied blindly.

## Production Layout

- `northgate_backend/config`
  - Django settings and URL configuration
- `northgate_backend/modules`
  - domain modules such as companies, devices, staff, and attendance
- `northgate_backend/device_service`
  - websocket terminal communication service
- `deploy/systemd`
  - VM service definitions for always-on runtime
- `deploy/nginx`
  - reverse proxy template for `api.yourdomain.com`
- `deploy/gunicorn.conf.py`
  - backend application server configuration

## Final Runtime Plan

On the VM, the final deployment should run:

- `northgate-backend.service`
- `northgate-device-service.service`
- `nginx`

That means the backend and websocket service will restart automatically after reboot and should not rely on open SSH tabs.

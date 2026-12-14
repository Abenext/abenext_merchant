# Worker installation and verification

Run as the bench owner from the app directory:

    python3 scripts/install_whatsapp_worker.py --bench ~/frappe-bench --site SITE --install
    python3 scripts/install_whatsapp_worker.py --bench ~/frappe-bench --site SITE --status

The installer replaces only its tagged job. The wrapper runs once per minute with a nonblocking process lock, and atomically stores only start/completion times and exit status under the existing private merchant-whatsapp directory. It does not change site flags. An ok heartbeat means the Bench command returned zero, not that provider delivery, task creation, or calling succeeded. A missing heartbeat means no run has been observed. Stale means no recent completion; inspect the server and cron daemon. No raw command output or secrets are retained. A manual tick does not establish cron health. No migration required.

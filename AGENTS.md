# OSDuo Calibration

## Bench and tests

- Develop and integration-test on `develop`; install from `version-15` or `version-16` to match the site. GitHub defaults to `version-16`. Keep local development notes in the ignored `docs/internal/`.
- Run Bench commands from the Bench root. The GitHub repo is `osduo-calibration`, but Bench expects `apps/osduo_calibration` and app ID `osduo_calibration`. See the [VM guide](docs/test-vm-installation.md) for editable install and `sites/apps.txt` registration. After DocType schema changes, run `bench --site "$SITE" migrate`.
- Use an isolated, fully set up ERPNext site, not standalone pytest or bare Frappe. Fixtures create sales/accounting data but require setup masters such as the `Services` item group. Tested v15 baseline: Frappe `15.129.0` / ERPNext `15.128.0`.
- Before tests run `bench --site "$SITE" set-config allow_tests true`; set it back to `false` afterward, even on failure. On v15 run `bench --site "$SITE" run-tests --app osduo_calibration --skip-test-records`; append `--test test_invoice_cancellation_is_transactional` for one case. Omit `--skip-test-records` on v16: it exits without running tests.

## Change points and invariants

- `osduo_calibration/hooks.py` calls `install.setup_calibration` after install and migrate. `ensure_workflow` leaves the active app workflow intact and rejects a competing one. Editing its definition alone won't update existing sites; see `patches/enable_master_traceability.py` for an in-place transition update.
- Pending Approval is still `docstatus=0`. Use POST `frappe.model.workflow.apply_workflow` for transitions; the app override binds the action to the document and the controller rejects direct `.submit()`. Integration tests use the Desk dispatch path, not a direct call to Frappe's workflow function.
- `device_catalog.py` supplies Model axis setup to Desk and server validation. `calculations.py` owns stored calculations; the certificate form also previews them in JS. Keep length inputs (mm/in) distinct from displayed errors (µm/µin) and preserve legacy input conventions when reprinting.
- The certificate snapshots Model nominal sizes. For new readings, `nominal_sources.py` resolves direct sizes or stacks from assigned Masters; preserve per-component revision checks at both approval steps. Certificates without a nominal plan and with saved legacy readings still use the old Master-driven path.
- The repeatability snapshot is separate from nominal axis results. `repeatability.py` enforces one method across the Model; the PDF reports only the snapshotted method (old snapshots default to R = 2s). Refreshing Expanded Uncertainty must not replace the method or fixed RMPE.
- `sales.py` cancels issued certificates in the ERPNext `on_cancel` transaction, before the backlink check. Preserve row locks and exception propagation; don't commit separately, enqueue cancellation, or modify ERPNext core.
- `api.download_pdf` checks read and print permissions and serves only issued documents. It selects the built-in ReportLab PDF or the Company's current custom Print Format; both must use captured certificate data, not live catalog/customer values. Preserve `/calibration-verification?token=…`: existing tokens must still resolve after migration and cancellation, and verification responses must not be cached.
- Keep both sections in `osduo_calibration/patches.txt` even if one is empty. Patches that need new DocType columns belong under `[post_model_sync]`; fresh installs don't run historical backfills.

# Production release and site sign-off

Use this checklist with the [installation guide](test-vm-installation.md),
[end-user manual](end-user-manual.md), and [requirements](OSDuo-Calibration-SRS.md).
The warehouse, lab, finance, and site administrator should sign off on the
parts of the checklist they own. Passing repository checks alone is not site
acceptance.

## Select and stage the build

- Use `version-15` on Frappe/ERPNext v15 or `version-16` on v16; do not install
  from `develop` in production. Record the **commit SHA** as well as the app
  version because maintenance updates can share a version number.
- To deploy an exact GitHub release from an existing checkout, fetch its tags
  with `git fetch origin --tags`. Check out the matching release tag (for
  example, `git switch --detach v16.1.0-hotfix.3` for ERPNext v16). Use
  `v15.1.0-hotfix.3` on v15. If you deploy by branch instead, fast-forward the
  matching release branch and confirm its SHA before migrating.
- Verify the branch and versions on an isolated, fully configured staging
  site. Use a scrubbed restore if testing an upgrade. Follow the VM guide's
  Bench commands from the Bench root, including the `allow_tests` toggle;
  leave tests disabled on production.
- Run the ERPNext integration suite and the Desk and printing checks below
  before accepting the build. Do not run the suite against a live company.
- Before migrating production, back up the database and files with
  `bench --site "$SITE" backup --with-files`. Retain the prior app commit,
  site configuration, and a tested restore procedure. After deployment run
  `bench --site "$SITE" migrate`. If a schema or data migration must be
  rolled back, restore the matching backup and prior app build together;
  reverting code alone does not reverse a database migration.
- Deploy the same commit to every web and worker instance. For a standard
  Bench deployment, from the Bench root run:

  ```sh
  bench --site "$SITE" migrate
  bench --site "$SITE" clear-cache
  bench --site "$SITE" clear-website-cache
  bench restart
  ```

  For containers or another service manager, restart or replace all app
  processes using that deployment's procedure instead of `bench restart`.
  Reload Desk and scan an existing QR code in a signed-out browser. If only
  the lab, certificate number, and status appear on a record known to contain
  the other fields, or the verifier says details are temporarily unavailable,
  check for a stale web worker, mismatched commit, or cached response before
  editing any issued records. Existing QR links do not need to be regenerated.

## Access and workflow

Manage DocType rights in ERPNext **Role Permission Manager** and scope
records using **User Permissions** or standard sharing. Review existing
custom permissions on staging; migration does not replace them. The roles
below describe the app defaults before site overrides.

| Role | What to verify in Desk |
|---|---|
| Calibration Engineer | Can create drafts, enter measurements, and **Submit for Approval**; cannot approve or issue. Grant only the needed ERPNext read access to customer, address, Company, and related sales records. |
| Calibration Manager | Can maintain catalogs, **Return to Draft**, **Approve & Issue**, and update the invoice link on an issued certificate. Workflow prevents self-approval. |
| System Manager | Can administer records using standard DocType permissions, including cancelling where applicable and deleting unlinked, disposable drafts or catalog entries. This role alone does not confer Engineer or Manager workflow actions. |
| Guest | Anyone with a valid QR link can see the issuing lab, certificate number, ULR if recorded, Issued or Cancelled status, instrument description and OEM serial number, calibration and next due dates, and customer name. The QR link does not give access to addresses, measurements, sales details, PDFs, or record browsing. |

- Keep the active **OSDuo Calibration Certificate** workflow. Review any site
  customizations before migration. Pending Approval is still a draft in
  ERPNext (`docstatus = 0`); standard **Submit** is not an alternative to
  **Approve & Issue**.
- Verify standard **Cancel** for a submittable record with a user who has
  Cancel permission. Issued and cancelled certificates and submitted and
  cancelled procedure revisions cannot be deleted, even with Delete
  permission. This preserves audit history and existing QR links.
- On staging, cancel a test Sales Order or Sales Invoice. Linked issued
  certificates must cancel in the same transaction, and their QR links must
  still resolve as Cancelled. Confirm failed cancellation rolls back the
  whole transaction.
- Test an authorized and unauthorized PDF download. Downloads require read
  and print permission and Issued status. Official downloads and the public
  verifier are marked `Cache-Control: no-store`.

## Desk grids and print acceptance

- Verify a Model with **Measuring Axes** set to `1` and three groups on Axis
  `1`. Give two groups a common nominal value but different Masters and
  repeatability methods. Verify one native readings grid for the physical
  axis, separate results, correct group-specific references and repeatability,
  and `Axis 1` on all corresponding A4 sections. Verify six axes accept 18
  configuration rows and reject a fourth group on any axis.
- Do not renumber existing Models during deployment. Copy or manually remap
  Models for new certificates only; verify saved drafts, amendments, and issued
  PDFs retain the original setup. Review saved custom print formats with a
  multi-group certificate; the updated starter uses the group slot to show the
  combined chart only once.
- **Master Readings**, **Measuring Axis Configuration**, and each Model
  **Nominal Sizes** grid use native **Add Row**, **Download**, and **Upload**
  controls on editable forms. The grid CSV upload replaces the current
  child rows; download a backup first and verify units, unique positions,
  axis numbers, decimal precision, and repeatability settings before saving.
  Grid CSV is separate from ERPNext's top-level Data Import. Use Customize
  Form to control **Allow Bulk Edit** where necessary.
- On a Draft certificate, use native **Add Row** in **Additional Calibration
  Masters**. Model-controlled axes, reference readings, and repeatability
  slots deliberately do not allow arbitrary row creation or upload. In the
  native **Repeatability Readings** grid, confirm one row per trial and the
  measured **Repeatability Result** on the last trial of a completed position.
  Confirm **RMPE Limit** is separate and available through the grid settings.
  Delete a row using its checkbox and restore it with **Add Row**. Save and
  confirm the restored trial is blank and the Model position is unchanged.
  Confirm only one grid appears, uses Desk typography,
  and is read-only outside Draft. If missing after migration, confirm the
  certificate has a saved repeatability study. Check **Naming Series** is the first field in
  app forms that use a series. Exercise each role on a Draft, Pending Approval,
  Issued, and Cancelled example.
- Start with the built-in PDFs (leave both Company calibration Print Format
  selections blank). Use a representative certificate with long names,
  multiple axes, repeatability, and both unit systems. Both PDFs embed
  **Inter Regular and Bold**. The A4 uses a 16 pt title, 9 pt section headings,
  8.5 pt table text, and 8 pt chart labels/captions. The sticker uses an 11 pt
  issuer title, 7 pt table text, and 6.5 pt address; long values may shrink
  or truncate to fit. Page headers and footers retain their placement across
  regular and repeatability pages. The repeatability chart stays on its first
  studied axis's page with the summary and readings.
- Print the sticker at actual size: check a single **87 × 46 mm** label,
  no clipped borders or overlapping text, room at the right of the Calibration
  Date label, and the actual engineer's name from their User profile (not
  Administrator). Scan the QR on both printed
  documents. Check that the A4 customer address, reference details, chart
  labels, and signatures fit and that the sticker points at the same record.
- If using a custom print format, verify it with the PDF generator installed
  on that site and the intended printer. The shipped starters embed Inter;
  migration never overwrites existing saved formats. To adopt the updated
  layout on an existing site, use the built-in format or copy the repository's
  updated starter HTML into a new Print Format and select it in Company.

## Site data cleanup and retention

- The app does not install demo customers, instruments, Masters, sales, or
  certificates. The shipped test suite creates its own fixtures on a test
  site. Keep the required workflow, roles, standard measurement groups,
  migration patches, and print starters; these are not sample data.
- Prefer a fresh production site or an approved business-data restore rather
  than promoting a site containing UAT fixtures. If cleaning a site in place,
  identify the exact DocTypes and IDs using List View or Data Export. Record
  the reason and owner for each candidate, check incoming links, and get
  sign-off before deletion. Names, series prefixes, and creation dates alone
  are not reliable proof that a record is a test fixture.
- Rehearse the approved list on a restore. Use standard ERPNext deletion for
  disposable, unlinked records, deleting dependents before their masters;
  never bypass link checks or bulk-delete rows with SQL. Treat missing parents
  and historical links as data-integrity findings for review, not permission
  to delete. Preserve issued/cancelled audit records, QR tokens, linked sales,
  and every procedure revision used for a calibration.
- Some older DocTypes, child fields, and migration scripts are still needed
  for upgrades and historical reprints. Do not remove them based only on
  whether they appear in the current workspace.

## Sign-off record

Record the target site, app commit, Frappe/ERPNext versions, backup and restore
location, integration-test results, role and print acceptance, approved
cleanup IDs, and the reviewer before enabling production use.

The repository audit rendered both built-in PDFs and HTML starters, verified
embedded Inter fonts, checked page sizes and header alignment, and decoded
all four QR codes from rendered output. The starter smoke test used Chromium;
it does not replace a print test with the site's ERPNext PDF renderer.
No database records were deleted as part of the repository audit.

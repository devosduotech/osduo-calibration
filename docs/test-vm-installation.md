# Install OSDuo Calibration on the test VM

Use a dedicated Frappe/ERPNext v15 Bench. Phase 1 was tested with Frappe
**15.129.0** and ERPNext **15.128.0**. Complete ERPNext site setup and confirm
that you can sign in to Desk before installing the add-on. Run the commands
as the Bench owner from the Bench root. Replace `calibration.test.example`
and its HTTPS URL with the actual test site name and URL.

## Install `develop` on an existing ERPNext site

```sh
SITE=calibration.test.example
bench version
bench --site "$SITE" list-apps
```

Confirm `erpnext` is already listed. If the test site has data you need to
retain, back it up before installing or updating the add-on:

```sh
bench --site "$SITE" backup --with-files
```

If `apps/osduo_calibration` is not already present, install the app from
`develop`:

```sh
git clone --branch develop --single-branch \
  https://github.com/devosduotech/osduo-calibration.git apps/osduo_calibration
bench pip install -e apps/osduo_calibration
grep -qxF osduo_calibration sites/apps.txt || printf '\nosduo_calibration\n' >> sites/apps.txt
bench --site "$SITE" install-app osduo_calibration
bench --site "$SITE" migrate
bench --site "$SITE" set-config host_name https://calibration.test.example
bench --site "$SITE" list-apps
```

Restart the Bench web and worker processes using the VM's process manager.
For a Bench started with `bench start`, stop and start that process instead.
`host_name` sets the base URL used in printed QR codes; it does not configure
DNS or TLS. Make `/calibration-verification` reachable without a login from
the devices that will scan the PDFs or stickers. Keep the rest of the test
site restricted as appropriate.

## Update an existing `develop` checkout

Back up the site, confirm the app checkout is clean and on `develop`, then
run:

```sh
git -C apps/osduo_calibration status --short --branch
git -C apps/osduo_calibration pull --ff-only origin develop
bench pip install -e apps/osduo_calibration
bench --site "$SITE" migrate
```

Restart the Bench processes again. If the app is already installed, do not
run `install-app` again. Review the [existing-site notes](../README.md#moving-an-existing-site-to-phase-1)
before migrating older calibration records.

## Configure and verify

1. Assign **Calibration Engineer** and **Calibration Manager** to separate
   test users. Grant each the ERPNext read access they need for the customer,
   address, Company, and sales documents. Add an active primary address for
   the issuing Company and an active address for the customer. If using a ULR,
   enter its number and validity date on Company.
2. Open the **Calibration** workspace above **Support**. As the engineer,
   save a draft without a Sales Order using an issuing Company, a customer,
   one of its linked addresses, and an eligible **Calibrated By** user. Also
   try selecting a submitted Sales Order and verify it replaces and locks the
   Company, and fills in the customer, address, and Customer PO Number when
   present. Select the Device Under Calibration and a Model and confirm the
   Model fills Measuring Range. Select an ERPNext Brand for the instrument's
   Make and enter a Calibration Range if applicable. Set the number
   of measuring axes and select a Procedure Reference and Reference Standard.
   Choose a group, unit system, and Calibration Master for each numbered axis.
   Open an axis setup row, use **Load Master Readings** on the empty axis, and
   enter the measured series. Verify a second load does not replace readings.
   Save a draft with a missing measured series and confirm it is excluded
   from the results and blocks submission for approval. Confirm the display
   uses four decimals for mm, five for inches, two for µm, and three for µin.
   The signed-in engineer should
   be selected by default. Choose a naming series, then select **Submit for Approval**.
3. As the manager, select **Approve & Issue**. Confirm the certificate number
   follows the series configured in **Document Naming Settings**. Download the
   certificate and sticker. Open the QR URL in a signed-out browser and confirm it shows
   the issuer, certificate number, and **Issued**.
4. Optionally link a submitted Sales Invoice for the same customer, Company,
   and Sales Order. Cancel the invoice through ERPNext and confirm the
   original QR URL now shows **Cancelled**. Use disposable records for this
   check.

To run the automated suite on the isolated v15 test VM:

```sh
bench --site "$SITE" set-config allow_tests true
bench --site "$SITE" run-tests --app osduo_calibration --skip-test-records
bench --site "$SITE" set-config allow_tests false
```

Disable `allow_tests` after the run, even if a test fails. For the measurement
workflow and supported outputs, see [Issue a certificate](../README.md#issue-a-certificate).

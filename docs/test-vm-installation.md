# Install OSDuo Calibration on the test VM

Use a dedicated Frappe/ERPNext v15 Bench. Phase 1 model-controlled axes and master traceability
were tested with Frappe **15.129.0** and ERPNext **15.128.0**. Complete ERPNext site setup and confirm
that you can sign in to Desk before installing the add-on. Run the commands
as the Bench owner from the Bench root. Replace `calibration.test.example`
and its HTTPS URL with the actual test site name and URL.

## Install `version-15` on an existing ERPNext v15 site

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
`version-15`:

```sh
git clone --branch version-15 --single-branch \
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

## Update an existing `version-15` checkout

If the site currently uses `develop`, back it up before switching. On a
clean checkout, fetch and switch to the v15 release branch:

```sh
git -C apps/osduo_calibration fetch origin version-15:refs/remotes/origin/version-15
git -C apps/osduo_calibration switch --track origin/version-15
```

Back up the site, confirm the app checkout is clean and on `version-15`, then
run:

```sh
git -C apps/osduo_calibration status --short --branch
git -C apps/osduo_calibration pull --ff-only origin version-15
bench pip install -e apps/osduo_calibration
bench --site "$SITE" migrate
```

Restart the Bench processes again. If the app is already installed, do not
run `install-app` again. Review the [existing-site notes](../README.md#moving-an-existing-site-to-phase-1)
before migrating older calibration records.

After migrating an existing site, review Device Types, Device Models, Disciplines, Categories,
Calibration Procedures, Reference Standards and Calibration Masters in the
**Calibration** workspace. Check that open certificates got links where the
legacy data was complete, review any model names shared by records with different
specifications, and confirm that a known issued certificate still prints the
original values in the standard layout and resolves at its original QR URL. Migrated name-only masters
need a unit system, traceability details, and manually entered readings before
selecting them can fill an axis. Review duplicate nominal sizes on older
masters; auto-fill rejects them. Older loaded readings without a recorded
master revision must be cleared and reloaded before approval. Existing catalog
IDs and document links should be unchanged.
Confirm **Work & Renewals**, **Instrument Setup**, and **Calibration References**
appear in the workspace. Open **Customer Instruments** and **Calibration Due
Reminders** under Work & Renewals. Older certificates without an instrument
link are left unchanged. Fill missing OEM serial numbers. Review the Procedure
and Standard defaults on Device Types. Where legacy assignments or prior usage
were ambiguous, choose one manually. Enter the approved MPE Constant and optional
Divisor on each Model axis; these are not inferred from old certificates.
Review the approved accreditation and expanded uncertainty for each Device
Type. Old Company ULR values are retained but hidden, and are not copied to
Device Types.

For the letterhead and logo update, pull the updated `version-15` branch into the
installed checkout, run `bench --site "$SITE" migrate` from the Bench root, and
restart the site's web and worker processes using your deployment's normal
procedure. Generate a PDF from a **newly issued** test certificate; downloading
an old PDF or reprinting a certificate issued before the update does not add
new branding.

After updating, review migrated **Calibration Procedures** and submit the
approved rich-text revisions; the migration does not approve them. Set Model
axis **Expanded Uncertainty** on every axis used for certification. Legacy
Device Type uncertainty is hidden and no longer copied.

Set a two-axis Model to Metric with **Height** `4.52` and **Frontal Squareness**
`4.08`. Select its instrument on a new certificate and verify both values in
the grid before first save. A blank Model axis must stay blank in the preview
and block saving. On an existing Draft, use **Save & Refresh Uncertainty** after
correcting the Model. Confirm submitting for approval also refreshes the Draft
without clearing readings, and a later Model edit does not change the pending
certificate.

Migration also installs the editable **OSDuo Calibration A4 Starter** and
**OSDuo Calibration Sticker Starter** Print Formats. Leave the two new Company
fields blank to keep the built-in PDFs. To test an override, follow
[the Print Format instructions](../README.md#customize-the-certificate-or-sticker-in-erpnext);
turn on just the certificate override first and check that the sticker still
uses the built-in layout. Then enable the sticker override, check for one
87 × 46 mm PDF page, and scan both QR codes.

## Configure and verify

For a multi-group acceptance case, use a disposable Model with one physical
axis and three configuration rows, all on Axis `1`. Choose Z Axis, Frontal
Squareness, and a custom Squareness group. Tag each nominal row with its
configured group. Use different reference Masters for the same size in two
groups, and enable R and Range in different groups. On a new certificate,
verify that Desk shows one Axis 1 readings grid, with separate group results
and traceability. The native **Repeatability Readings** grid must show Axis 1
for all three groups, not internal slot numbers, and must calculate the result
for each completed group independently of its RMPE. Verify that a six-axis
Model accepts 18 configuration rows but rejects any fourth row for the same
axis and any duplicated axis/group pair. Reprint an existing single-group
certificate as an upgrade regression check.

1. Assign **Calibration Engineer** and **Calibration Manager** to separate
   test users. Grant each the ERPNext read access they need for the customer,
   address, Company, and sales documents. Add an active primary address for
   the issuing Company and an active address for the customer.
   Configure Company `custom_header_html` and `custom_footer_html` with a
   local PNG/JPEG and plain text. Prepare a second Company setup with a
   blank custom header and a **Default Letter Head** to test the fallback.
2. As the manager, open the **Calibration** workspace above **Support** and
   create or select a Device Type, a Discipline, a Category, a Model, a
   Calibration Procedure, and a Reference Standard. Enter rich-text
   instructions and submit the Procedure before selecting it on the Device
   Type with the Standard. Set ULR Number, Valid Till, and CC Number for an accredited
   test type. Enter the assigned **CC Number** and attach the approved
   black-and-white calibration symbol in **NABL Accreditation Logo**, without
   the CC number already in the artwork. Leave accreditation blank on
   another type. Set the Model's Brand,
   Discipline, Category, and **Measuring Axes** and add the same
   number of **Measuring Axis Configuration** rows, using axis numbers **1**
   and **2** for a two-axis Model. Select an enabled **Measurement Group**
   and **Metric** or **Inches** on each row. Create a custom group in the
   Calibration workspace with a **Length** or **Squareness** method and select
   it on the Model. The Model only accepts a catalog link, not a free-text
   Measurement Group. Enter Measuring
   Range, Least Count, Thermal Expansion Coefficient, MPE Constant and optional
   MPE Divisor in the rows, not in the Model header. Try Metric
   and Inches on different rows and verify a row-count mismatch or duplicate
    axis number is rejected. Enter required points on each axis's **Nominal Sizes**
    table, including Length points that require stacking. Export one axis's
    nominal-size CSV, add points, and import it; verify only that axis's list is
    replaced. Check that newly created catalog records have
   the default series IDs listed in the [README](../README.md#set-up-the-calibration-catalogs).
   Prepare two Calibration Masters with
   appropriate test values, one Metric and one Inches. Add nominal sizes and
   signed self-errors to their Master Readings. Verify the read-only Self Error
   display uses two decimal places in µm or µin while the editable input
   retains its original mm or inch value. Set a certificate number,
   calibration date, and next due date covering both today and the test's
   calibration date. Check **Enabled & Usable for Calibration** with a due date
    of today, a past date, and no date. Verify only direct physical sizes can be
    entered and a duplicate nominal size is rejected.
   Verify a populated master's unit system cannot change while its saved rows remain.
3. As the engineer,
   select a **Customer Instrument** created by the manager for the chosen Model,
   Customer, site, and required serial. Find it once by Model and once by
   serial. Confirm it shows a readable title and fills the customer, site, serial, asset tag,
   and model setup. Save a draft without a Sales Order using an issuing
   Company and an eligible **Calibrated By** user. Also
   try selecting a submitted Sales Order and verify it replaces and locks the
   Company, and fills in the customer, address, and Customer PO Number when
   present. Try linking an order for a different customer and confirm the
   certificate cannot be saved. Select an alternate active **Company Address**
   linked to the issuing Company and reject a customer or another Company's
   address. Confirm the instrument's Model fills the Brand,
   Discipline, Category, read-only axis count, and read-only per-axis specs,
   including the correct MPE settings for each axis.
   Verify **Calibration Range** defaults to each axis's Measuring Range and
   can be edited in the axis row. After entering readings, try changing the
   Customer Instrument and confirm the existing readings are preserved;
   clear them before switching instruments. Verify Procedure Reference,
   Reference Standard, and the corresponding µm or µin Expanded Uncertainty
   fill from the Device Type on each axis and are read-only. Select a
    Calibration Master for each numbered axis. In **Additional Calibration
    Masters**, click the standard **Add Row** button. Confirm the
    Model-controlled results table does not add another axis row. Choose a
    different Master for the same axis and click **Load Readings**. Confirm
    direct matches fill previously unresolved points without changing existing
    sources. On a Length row, use **Select Combination** to pick a suggested
    stack or manually select blocks from both Masters. Try two 50 mm blocks from
    different Masters for a 100 mm point: selecting the suggestion should check
    both distinct blocks. Verify the signed sum, source IDs, and rejection of an
    invalid total or duplicate assignment. Use **Resolve Missing Sizes** for
    several unresolved points: verify a sole suggestion is preselected, a point
    with alternatives needs a choice, and skipped or already resolved rows are
    unchanged. Verify both pickers identify blocks by Master ID, Master serial
    number, and nominal size, with no self-error in the option label. Try
    **Clear Row Master** with and without Series 1. Once all
    affected rows are cleared, remove or replace that Master before saving.
   Verify that a future Calibration Date and an Issue Date before Calibration
   Date are rejected, and that same-day issuance is allowed.
    Verify the Model populates the nominal rows before assigning Masters.
    Confirm expired Masters
   are unavailable and switching a master with existing readings or selecting
   one with mismatched units is rejected. Verify Nominal Size and Self Error
   cannot be edited but measured series can. On both axes, confirm Self Error
    displays two decimals in the appropriate error unit. Save an incomplete
    Draft and verify it cannot enter Pending Approval until all planned points are
    resolved and have Series 1. For a Length axis, enter only
   Series 1, then try with two supplied series; both should be eligible for
   approval, with the average based on the supplied values. For Squareness,
   put different heights and signed corrections on the Master. Load the
   readings and check that the Squareness grid shows **Height** instead of
   **Nominal Size**, while the Length grid keeps **Nominal Size**. On a newly
   created Metric certificate, enter `0` and `0.002` in Series 1 against Master
   Self Errors of `0.0032 mm` and `0.0040 mm`. Verify `−3.20 µm` and `−2.00 µm`,
   respectively. Enter `0x10` or an out-of-range decimal; Desk should not
   preview a reading for it, and the server should reject it on save.
   Check that the Squareness PDF table shows **Nominal Height**,
   **Self Error**, **Series 1–3**, **Average**, and **Deviation**, with the
   Master listed separately in traceability. Confirm nominal and
   average use four decimals for mm or five for inches. Deviations and maximum
   error use two decimals in µm or µin in Desk and the PDF. Verify the
   signed-in engineer is selected by default. Choose a
   naming series before first save. Verify the saved document ID uses that
   series. On a desktop-width form, confirm **Customer and Sales** has three
   columns, **Instrument** has four, and **Calibration and Environment
   Details** has three. Confirm **Calibration Notes** is last and ULR
   Number, Calibration ULR Valid Till, and CC Number are hidden. Verify
    that neither axis grid nor its expanded rows show archived fields.
    On a separate Model, configure repeatability for two positions on a Metric
    axis and one on an Inches axis; verify four positions on one axis, fewer
    than three trials, and a missing RMPE are rejected. Use three trials for
    the exercise, such as `50`, `50`, `50.003 mm` at one position. Check that
     Desk shows one native **Repeatability Readings** grid with one row per
     trial. Check the last row at the completed position shows **R (2s):
     3.46 µm**, not its RMPE limit. On a Model using Range, the same trials show
     **Range: 3.00 µm**. Open the standard column settings to show or hide
     **RMPE Limit**. Select a trial with its checkbox and delete it. Confirm
     the result clears, then use **Add Row** to restore that empty slot. Also
     check that Save restores missing slots empty. Refill them before approval. For a Length
    position of `50 mm` with a saved signed self-error of `−0.001 mm`,
    check Desk, the PDF readings table and summary, and the chart legend all
    show `49.999 mm` as the position. Try a stack and verify the sum of its
    signed errors is used. A Squareness position should keep its original
    height. Verify
    unfilled trials block both approval steps. After saving, change the Model
    RMPE and confirm the existing Draft retains its original study limit.
   Older readings should still display Self Error and Deviation in the
   standard columns. When the
   Company custom header is blank, confirm the default **Letter Head**
   appears under **Approval** and can be overridden. Verify **Draft** on the saved form and list. Select **Submit
   for Approval** and verify both show **Pending Approval**, not Draft.
4. To test renewal, change a disposable master's certificate number or
   calibration date after sending a certificate with loaded readings for
   approval. Confirm issuance is blocked. As the manager, use **Return to
   Draft**, then have the engineer clear the affected axis and reselect the
   master before completing the readings and sending again.
5. As the manager, select **Approve & Issue**. Confirm the status shows
   **Issued**, not Submitted. Check that an expired Device Type ULR blocks
   approval. Confirm a newly created
   certificate's printed number matches its saved series ID. Download the
   certificate and sticker. Confirm the A4 PDF shows the saved Company header
   and footer on every page (or the fallbacks when blank), the right-aligned
   certificate number, the customer address in up to three lines, and the
   saved NABL symbol with its CC Number centered below it in the top right,
   issued master details, Device Type accreditation, and saved per-axis
    references, uncertainty, specs, and MPE. Confirm each studied axis starts a
     separate repeatability page with the same column layout and longer
      studies wrap reading columns. Verify the first studied axis's page shows
      the heading, measurement summary, one combined chart, and readings, in
      that order. Later studied axes must not repeat the chart. Check the
      distinct axis colors, position line styles, and axis/group/position
      legend. Confirm the plotted readings are centered at each
     position's mean, mixed axes share a µm chart scale, and unconfigured
      certificates have no study pages or chart. With **Use Range** unchecked,
      the example prints R **3.46 µm** and no Range result. Check **Use Range**
      at all enabled Model positions, set the RMPE for Range, and issue a
      new certificate: it should print Range **3.00 µm** and no R (2s) result.
      Verify mixed Model settings are rejected, neither field can be overridden
      on the certificate, and changing the Model does not switch the method or
      RMPE on a saved certificate. Check that unitless numeric
   ranges and least count display `mm` or `in`, already-qualified values do
   not gain a second unit, the **Combination** heading fits on one line, and
   the Model's axis thermal expansion value and unit print on the same line.
   If the Model stores only a number, the PDF must not infer a unit. The plot
    labels its deviation unit separately. Confirm both PDFs use Inter.
    Verify the A4 centers axis specifications and reading values and leaves
    space above both names in each signature table. Verify the sticker is
    exactly one 87 × 46 mm page, with its issuer title and address centered
    and QR and text inside the border, even with long names and IDs.
   If an issuer address line ends with a comma, verify the sticker joins it
   with `·` without extra punctuation. Change the Company header and footer
   and Device Type logo after issue and verify the issued PDF still shows the
   original branding.
   Check the sticker's Calibration Date has space before its cell border and
   Calibrated By shows the engineer's actual User profile name. An
   Administrator account is not a valid calibrator.
   Open the QR URL in a signed-out browser and confirm it shows the issuing lab,
   certificate number, ULR when recorded, **Issued**, instrument description and
   OEM serial number, calibration and next due dates, and customer name.
   Confirm no addresses, sales details, measurements, or PDF are exposed.
   Confirm **Certificate PDF** uses the boxed layout with page totals and no
   preview watermark. The sticker remains a separate download.
6. Optionally link a submitted Sales Invoice for the same customer, Company,
   and Sales Order. Cancel the invoice through ERPNext and confirm the
   original QR URL now shows **Cancelled** with the same recorded identity and dates.
   Use disposable records for this
   check.
7. In **Calibration Due Reminders**, verify a new instrument with an initial
   due date appears before its first issuance, even with the default onboarding
   lock checked. On a second instrument, uncheck **Initial Calibration Locked**
   before first save and verify the baseline is editable until issuance.
   After issue, confirm the certificate becomes its renewal source and the
   baseline can no longer be edited. Cancel the latest certificate and check **Needs Review**, then issue
   an amendment and check the replacement. Verify Retired assets are excluded
   and **Out for Calibration** assets show their status. On **Calibration
   History**, sort by Calibration Date and Status, open an issued or cancelled
   certificate from its link, and verify a Customer transfer leaves earlier
   issued details intact.

To run the automated suite on the isolated v15 test VM, make sure the site's
web process is running and its configured `host_name` is reachable from the
Bench environment. The Print Format test uses wkhtmltopdf and loads ERPNext's
print stylesheet from the site.

```sh
bench --site "$SITE" set-config allow_tests true
bench --site "$SITE" run-tests --app osduo_calibration --skip-test-records
bench --site "$SITE" set-config allow_tests false
```

Disable `allow_tests` after the run, even if a test fails. For the measurement
workflow and supported outputs, see [Issue a certificate](../README.md#issue-a-certificate)
and the [SRS acceptance checklist](OSDuo-Calibration-SRS.md#6-acceptance-checklist).

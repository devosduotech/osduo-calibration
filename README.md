# OSDuo Calibration

A custom app for ERPNext v15 that records measurements, approves calibration
certificates, and prints a certificate and sticker from the same submitted
record. ERPNext owns customers, addresses, sales orders, and sales invoices.

The Bench app identifier is `osduo_calibration`. Use **`develop`** for
integration and development testing. For installation, select the branch
that matches your Frappe/ERPNext major version: **`version-15`** for v15 or
**`version-16`** for v16. The repeatability update is app version **15.1.0**
or **16.1.0**, respectively. GitHub defaults to `version-16`.

## Installation and testing

New to the app? Start with the [end-user manual](docs/end-user-manual.md) for
the setup order, a first-certificate walkthrough, and a UAT sign-off checklist.

Follow the [test VM guide](docs/test-vm-installation.md) to install or update
the app on an ERPNext v15 Bench, configure QR verification and roles, and run
the smoke checks. See the [Software Requirements Specification](docs/OSDuo-Calibration-SRS.md)
for the current Phase 1 requirements, calculation examples, and acceptance criteria.
Use the [production release checklist](docs/production-release.md) for site
permissions, data cleanup, print acceptance, backups, and rollout sign-off.

## Set up the calibration catalogs

A **Calibration Manager** or **System Manager** can maintain these records from
the **Calibration** workspace. Engineers select existing records on
certificates. **System Manager** has standard administrative
permissions on the app's standalone DocTypes; certificate workflow transitions
still require their assigned Calibration Engineer or Calibration Manager role.

| Catalog | Use |
|---|---|
| **Device Types** | Store the submitted Procedure, Reference Standard, and optional accreditation details (ULR, validity date, CC Number, and an approved NABL logo image). |
| **Device Models** | Store model identity, Brand, Discipline, Category, physical axis count, and each measurement group's **Expanded Uncertainty**, **MPE Constant** and optional **MPE Divisor**. |
| **Calibration Disciplines / Device Categories** | Maintain the selectable discipline and category used by Device Models. |
| **Measurement Groups** | Choose a site-specific label, a Length or Squareness method, and whether an MPE Constant is required. Select up to three different enabled groups per Model axis. |
| **Calibration Procedures** | Write the full procedure in the rich-text editor, save as Draft, and submit when approved. Select the submitted revision on the Device Type. To revise it, cancel and amend, then submit and select the replacement. Existing issued certificates keep the original revision. |
| **Reference Standards** | Maintain standards for selection on Device Types. The standard is displayed on each certificate axis and is separate from its Calibration Master. |
| **Calibration Masters** | Use one or more per axis and measurement group. Each stores the unit system, nominal sizes and signed self-errors, serial number, certificate number, calibration date, next due date, and **Calibrated By**. |

New catalog records use these default series followed by a five-digit counter:
`CAL-DVT-` (Device Type), `CAL-MDL-` (Model), `CAL-DIS-` (Discipline),
`CAL-CAT-` (Category), `CAL-PRC-` (Procedure), `CAL-STD-` (Reference Standard),
and `CAL-MST-` (Calibration Master). Configure them in **Document Naming
Settings** if needed. Existing IDs, links, and certificate numbering are unchanged.

On a new **Device Model**, set **Measuring Axes** to the number of physical
axes (1–6). Add one to three rows per physical axis in **Measuring Axis
Configuration**, reusing **Axis No.** for different Measurement Groups. For
example, Z Axis, Rotational Squareness, and Frontal Squareness can all use
Axis No. `1`. Six physical axes can have up to 18 configuration rows.
Enter the measurement group and range, select **Metric** or **Inches**, and
record least count and thermal expansion coefficient where applicable. Enter the
approved **Expanded Uncertainty** and **MPE Constant** for each group in its
error unit (µm or µin). Enter a saved uncertainty for every group used for
certification. The app does not use Device Type uncertainty.
Leave **MPE Divisor**
blank for a fixed limit, or set it for `constant + L / divisor`, where `L`
is the nominal position in mm or in. For example, enter `2` and `300`
for `2 + L / 300`, or `8` and a blank divisor for a fixed limit. Height and
Frontal Squareness require a constant before approval. A Model
needs a Brand and one to six configured axes to be selected on a new certificate.
List each required point in the physical axis's **Nominal Sizes** table. If
that axis has multiple groups, select **Measurement Group** on each nominal
row and enter the point in that group's unit. A group may use the same
nominal value as another group on that axis. Uploading the grid CSV replaces
the list for the whole physical axis, including all groups.
Each configuration row needs **Metric** or **Inches** and an enabled
**Measurement Group**. The supplied groups are **Height**, **Frontal Squareness**,
**X Axis**, and **Z Axis**. To use a custom label such as Rotational Squareness,
create it in **Measurement Groups** and select its calculation method. Use
**Length** for one to three length readings or **Squareness** for one reading
in the axis length unit. If selection fails, check the Model linked on
the Customer Instrument rather than the Customer master.
Selecting it fills the instrument's Brand, Device Type, Discipline, Category,
and read-only Measuring Axes count. Per-axis specifications appear only in the
axis setup and A4 axis sections, not in the Instrument header.

Existing Models and certificate snapshots are not renumbered. To consolidate
previously separated axes, copy the Model or edit its configuration and tag its
nominal points manually for future certificates. In Desk, each physical axis
keeps one native readings grid with a **Measurement Group** column; the A4
shows separate group results under the same physical axis number.

On a **Calibration Master**, **Enabled & Usable for Calibration** is read-only
and checked when **Next Due Date** is today or later. A past or missing due
date makes the master unavailable for certificates. Enter only the physical
Master's nominal sizes and signed self-errors in mm or in; the calculated
display shows µm or µin. Each nominal size must be unique within the Master.
Select combinations on the certificate, not in the Master catalog.

## Issue a certificate

1. Assign **Calibration Engineer** to staff who prepare drafts and
   **Calibration Manager** to staff who issue them and update invoice links.
   Grant the appropriate ERPNext read permissions for Customer, Address,
   Company, and the sales documents they need to work with. Set up an active
   address linked to the issuing Company. For an accredited device, configure
   **Calibration ULR Number**, **Calibration ULR Valid Till**, and **CC Number**
   as applicable on the **Device Type**, not Company. When a ULR is configured,
   its validity date is required and must cover the certificate's issue date.
2. Register the physical asset in **Customer Instruments** first. On the new
   **Calibration Certificate**, select that instrument to fill the Customer,
   default site, Model, OEM serial number and asset tag. The Model supplies
   the Brand and axis setup. Choose an active address linked to the Customer
   if the instrument has no default or a different site is needed. A Sales
   Order is optional, but its customer must match the instrument's owner.
   A submitted order supplies the **Customer PO Number**, can supply the
   address when none is selected, and supplies and locks **Issuing Company**;
   without an order the Company is selectable. Select **Company Address** to
   print a particular active address for that Company on both PDFs; a blank
   selection uses the default active Company address. The customer address is
   separate. **Calibrated By** defaults to the signed-in
    Calibration Engineer and can be changed to another enabled engineer. Use
    the engineer's own User account and set their actual full name before
    issuing; the sticker prints that saved name. Select **Naming Series** at
    the top of the form before saving. First save assigns the actual Frappe
   document ID. At approval, new certificates use that same ID as the printed
   Certificate Number. Record the instrument's condition on receipt.
   **Calibration Date** and
   **Issue Date** default to today.
   Calibration Date cannot be in the future, and Issue Date cannot precede it.
   **Next Due On** defaults to the day before the next calibration anniversary
   (for example, 12 December 2026 → 11 December 2027). You can override it
   for the customer's plan.

   In **Customer and Sales**, the three columns group customer and address,
   sales references, and issuing company. **Instrument** uses four columns
   for instrument selection, device and model, serial and asset ID, and
   measurement axes and condition. **Calibration and Environment Details**
   groups classification, calibration location, and environmental readings
   in three columns. Enter any **Calibration Notes** in the last section.
   ULR Number, Calibration ULR Valid Till, and CC Number are not shown on
   the certificate form; they still come from the Device Type for issuance
   and printing. Desk shows only the current Self Error and Deviation
   fields. Archived fields stay hidden without deleting the values needed
   for older certificates.
3. In **Measurement Axes, Reference and Results**, confirm or edit each axis's
   **Calibration Range**. It defaults to the Model's Measuring Range for that
   axis, but records the range actually calibrated. Axis number, measurement
   group, unit system, measuring range, least count and thermal expansion
   coefficient are read-only. Each axis also shows the read-only **Procedure
   Reference**, **Reference Standard**, and **Expanded Uncertainty** copied
   from the configured catalogs. Procedure and Standard come from Device Type;
   Expanded Uncertainty comes only from the corresponding Model axis.
   For example, a Metric Height axis set to `4.52` and a Metric Frontal
   Squareness axis set to `4.08` show `4.52` and `4.08` on a new certificate.
   A missing value stays blank in the preview and blocks saving. Configure
   **µm** for Metric and **µin** for Inches; the app does not
   convert between them. On an existing Draft, use **Save & Refresh Uncertainty**
   after updating the Model. Saving or sending the Draft for approval refreshes
   its configured, same-unit Model values without removing any readings. This
   copies each axis's approved **Expanded Uncertainty** from the Device Model;
   it does not recalculate uncertainty or change the coverage factor, confidence
   level, repeatability plan, or RMPE. A
   Model axis with a mismatched unit blocks saving rather than converting the value. A
   Pending Approval certificate keeps its submitted values; return it to Draft
   to refresh them. Select a primary **Calibration Master** and enter the approved coverage
    factor and confidence level per axis and group. To use more than one Master,
    click **Add Row** in **Additional Calibration Masters**. Set the physical
    axis number and the measurement group on a multi-group Model, select
    another Master, open the row, and click **Load Readings**.
   The app fills unresolved Model points that match a direct size on an assigned Master
   within `0.000001` mm or in; it never overwrites an existing selection. On a
   Length axis, open a reading and click **Select Combination** to override the
   automatic source or resolve a missing size. The picker shows **Master ID –
   (Master Serial No.) – nominal value** for each block. Choose a suggested stack of two
   or three blocks, or manually select the physical blocks used from the assigned
   Masters. The sizes must add up exactly to the Model point. The app adds
   their signed self-errors. Squareness only accepts a direct Master height.
   Use **Resolve Missing Sizes** on a Length grid to review suggested stacks
   for all unresolved points together. Only confirmed selections are applied.
   Use stacks only when the approved procedure permits signed addition.
    Each reading retains its source blocks and revisions; only readings for the
    same physical axis and measurement group contribute to a result summary.
    The issued PDF lists each Master in the traceability
   section. The readings tables do not repeat a Master column; the source
   remains recorded on each loaded reading in Desk.
    The Model supplies the read-only MPE Constant and Divisor for each group.
   Updating the Model does not replace limits already saved on a certificate.
   Switching models replaces the axis setup and resets the calibration
   ranges and axis-specific lab inputs. If readings exist, confirm before
   they are cleared. Cancelling keeps the prior model and readings.
4. Enter measured values in each configured **Axis Readings** table. New certificates
   snapshot the Model's nominal rows. Nominal Size, Self Error, and Combination are
   read-only on the certificate. Desk displays Self Error in µm (Metric) or
   µin (Inches) to two decimals. On the Calibration Master, edit **Self Error**
   in mm or inches; the converted display does not change
   the stored input or the calculation. On new certificates, enter Series 1 in mm for Metric
   or inches for Inches, including Squareness axes. **Series 2** and
   **Series 3** are optional for Length and stay blank for Squareness. In the Master,
   use **Nominal Size** to enter each distinct measurement height with
   its own signed Self Error. The Squareness grid shows **Height** instead of
   Nominal Size; the zero nominal is stated in a note. The PDF uses
   **Nominal Height**, the same Series and Average columns as other axes, and
   no Combination column. Saved readings are never converted automatically.
   Before removing or replacing a Master, clear its readings' measured series,
   then click **Clear Row Master** on affected rows, including stacks that use
   that Master. Change the assignment before saving so the old Master isn't
   matched again. In the Master catalog, clear saved
   Master readings before changing the unit system. Drafts can contain
   unresolved or unmeasured points. Approval requires a source and Series 1
   for every planned point on each axis.
5. Average and deviation update while you enter readings and are recalculated
   on save. Before **Submit for Approval** and again at **Approve & Issue**,
   every assigned Master must have a certificate number, calibration date, and
   next due date. The certificate's **Calibration Date** must fall within
    the master's date range, including both dates. The master must also still
    be usable today. If the master certificate number or calibration date
   changed, or a loaded reading no longer matches the Master, clear and
   reload the readings and re-enter the measured series. A manager can
   use **Return to Draft** if the certificate is already pending. Desk shows
   **Draft → Pending Approval → Issued**. Pending Approval is still unsubmitted
   in Frappe; only the manager's approval submits the certificate. Issuance
   freezes the master's name, serial number if present, certificate number,
   calibration date, and next due date per axis. Use
   **Certificate PDF** and **Sticker PDF** on the submitted form. The A4 PDF
   uses the issuing Company's `custom_header_html` and `custom_footer_html`
   in place of the company-name header and address footer. Each supports
   plain text and one local or embedded PNG/JPEG image; CSS, scripts, and
   remote images are not rendered. Use an uploaded image for styled artwork.
   Issuance saves a copy of the branding so later edits do not change
   issued certificates. When the custom header is blank, the selected or
   Company default **Letter Head** is used. The **Letter Head** field in
   **Approval** lets you override that fallback; when no header or footer is
   configured, the company name or address is used for that section. Print the
   sticker at actual size, **87 × 46 mm**. That size was estimated from the
   label footprint on the supplied landscape Letter PDF. Extra-long values may
   be shortened on the sticker. The compact issuer address uses `·` between
   lines and drops trailing commas at those joins. The certificate retains
   the full address.
6. The **Sales Invoice** link is optional and does not gate ERPNext invoice
   creation. A manager can update it after issuance. A linked invoice must be
   submitted, match the customer and Company, and reference the certificate's
   linked Sales Order on at least one item and no other order on any item. All other
   certificate fields stay fixed.
7. To correct the certificate itself, cancel it and use Frappe's Amend action.
   The amendment gets its own ID under **Document Naming Settings** (normally
   the original number with a suffix), and a new QR link when issued.
   The older QR reports cancelled.
   An amendment cannot reuse a cancelled Sales Order: clear the link or select
   a replacement submitted order. Cancelling a linked Sales Order or Sales Invoice in ERPNext also
   cancels every issued certificate linked to that document. If any cancellation
   fails, the whole transaction fails.

## Repeatability studies

On a Device Model, enable **Repeatability** on up to three nominal positions
per axis. Enter the required number of readings (default **10**, from **3** to
**1,000**) and the fixed permissible repeatability limit (**RMPE**) in µm for
Metric or µin for Inches. Leave **Use Range** unchecked for **R (2s)** or
check it for **Range (Max − Min)**. Use the same setting at every enabled
position across the Model. Each position's RMPE is the limit for that
selected method, separate from normal axis MPE. Certificates copy both
settings and do not allow overrides. Older certificates without a saved
method default to **R (2s)**.

A new certificate copies these settings and displays one native **Repeatability
Readings** grid in Desk, with one row per trial. Enter raw readings in the
listed unit (mm or in). The last trial at each completed position shows the
calculated **Repeatability Result** (R or Range); **RMPE Limit** is a separate
read-only column. Use the standard ERPNext grid settings to choose columns.
Use the standard row checkboxes and **Delete** to remove trials, and **Add
Row** to restore missing Model slots. Saving an incomplete draft also restores
any missing slots empty. Both approval steps require all configured readings.

For Length, **Nominal Position** in the Desk and printed tables and chart shows
the corrected reference only: Model nominal size plus the signed self-error
of the selected Master or stack. For example, `50 mm + (−0.001 mm) = 49.999 mm`.
Squareness shows the nominal height unadjusted. This changes only the
displayed position; the Model point still identifies the study, and the raw
readings, repeatability, range, and RMPE are unchanged.

The A4 PDF uses the same position-by-position layout, starting a separate page
for each studied axis. Longer tables split the reading columns into blocks
and repeat position and RMPE in each block. The heading is followed by a
measurement summary showing only the chosen result against the saved RMPE:
**R = 2 × sample standard deviation** (using `n − 1`) or **Range = Max − Min**.
On the first studied axis's page, the
combined chart follows the summary and precedes the readings. Later axis
pages show the summary and readings without duplicating the chart.
The chart plots readings relative to the mean at each
nominal position. The legend identifies the axis, measurement group, and
position. Colors distinguish axes; line styles distinguish positions on an
axis. The vertical scale uses µm for Metric or mixed studies and µin for
Inches-only studies. The chart does not change the raw values, deviation
calculations, or Expanded Uncertainty, and it shows no pass/fail result.
Existing certificates keep their saved study settings; the migration does not
add studies to them.

## Moving an existing site to Phase 1

- Add nominal sizes to each axis on the Device Model before opening new
  certificates. Draft or Pending Approval certificates with saved legacy
  readings can finish under their original rules, and issued/cancelled
  certificates are unchanged. Previously saved Master combinations are kept
  internally for legacy readings and are no longer offered to new certificates.

- Existing Calibration Procedures remain Draft after migration; their text is
  carried into the rich-text editor without automatic approval. Review and
  submit the linked procedure before sending or issuing certificates. If a
  selected revision is cancelled, update the Device Type to the newly submitted
  revision and clear any draft readings taken against the old revision before
  updating the draft. Issued certificates keep their recorded references.
- Before migrating, review any custom certificate Workflow or Role Permissions.
  Phase 1 installs its own standard Frappe Workflow and does not overwrite a
  different active workflow. Assign the new **Calibration Manager** role
  explicitly; old Calibration Approver assignments are not promoted.
- Legacy issued and cancelled records keep their certificate numbers and QR
  tokens. A migration patch saves the original issuer name/address on those
   records. It does not invent missing sales links or rewrite old certificates
   to satisfy new workflow requirements. To correct an issued legacy record,
   cancel and amend it. If the amendment needs a Sales Order, select a valid
   submitted order.
- Existing certificate IDs are not renamed. Drafts created before the ID
  change keep their original ID and receive a separate printed number at
  issuance, as before. Existing issued PDFs keep their original headers.
- Register existing physical assets with their known initial calibration
  dates. Existing unlinked certificates are not automatically matched or
  rewritten. Unlinked legacy drafts and amendments of unlinked certificates
  can still be processed; new calibrations require a Customer Instrument.
- Older certificates awaiting approval without a linked **Calibrated By** user
  return to Draft on migration. Select the engineer and submit them for approval
  again. Issued and cancelled certificates keep the original printed calibrator.
- This axes and numbering update returns pending certificates to Draft so they
  can be reviewed and resubmitted. It splits existing draft readings by axis
  where their setup rows identify each group. Review any unfinished drafts
  with incomplete groups. Draft numbers entered manually are cleared;
  issued and cancelled numbers and historical PDFs are not changed.
- The Brand update links existing draft or pending makes that match an ERPNext
  Brand. Unmatched pending records return to Draft for Brand selection.
  Earlier readings are interpreted as Metric; archived makes and units are
  unchanged.
- The Reference Standards update returns pending certificates without an axis
  reference to Draft. It converts old draft self errors to mm or inches.
  Issued certificates retain their original reference details and reading units.
- The signed-deviation update recalculates drafts without editing the stored self
  error inputs and returns affected pending certificates to Draft. Check the
  self error sign against the source before resubmitting, especially if the draft
  was converted by the earlier addition-based release.
- The Measurement Group catalog links the four supplied legacy group names.
  For other labels, select an approved catalog group on the Model axis.
  Existing certificates retain their recorded measurement groups and calculations.
- The catalogs update copies old axis references to Calibration Masters and
  converts existing procedure and method text into selectable records. Open
   certificates are linked to those records. Complete missing traceability and
   units on legacy masters, and resolve duplicate nominal sizes before loading
   them. Neither readings nor units are inferred. Archived PDFs
  keep their original labels and precision.
- The device catalog update creates Device Types and Models from existing
  certificate data and links open certificates. Review duplicate model names
  if prior certificates recorded different ranges or specifications. Issued
  and cancelled records retain their original values when reprinted.
- The master traceability update adds **Return to Draft** to the active app
  workflow without replacing existing transitions. It numbers older model
  axis rows from their row positions. Complete missing master traceability
  before approval, and clear/reload previously copied readings that have no
  recorded master revision. Archived certificates are not backfilled.
- The model classification update links older discipline and category text to
  the new catalogs. Open single-axis certificates carry forward recorded
  Calibration Range into the axis row where possible; shared multi-axis
  ranges are not assigned to individual axes automatically. Existing
  certificates retain captured setup until a different model is selected.
- Use the form's workflow actions (or `frappe.model.workflow.apply_workflow`
  via POST). Direct status changes and list-view bulk approval are not
  supported for these certificates.

## Configure certificate numbering

In Desk, open **Document Naming Settings**, select **Calibration Certificate**
under **Update Series**, and set the allowed patterns (default `CAL-.#####`).
An ERPNext-style prefix without a counter, such as `CAL-`, uses five digits.
Series changes apply to new document IDs, not numbers already allocated.
Use **Update Series Counter** if a pattern overlaps existing certificate
numbers. The app rejects an already-used number rather than overwriting it.

## Certificate layout

By default, **Certificate PDF** uses the built-in A4 layout:
boxed cover, traceability and results, and separate pages for each axis. It
prints recorded accreditation details where applicable, includes the verification
QR, and has no preview watermark. The certificate number is right-aligned
on each page. Both the built-in A4 certificate and the 87 × 46 mm sticker use
embedded [**Inter** 4.1](https://github.com/rsms/inter/releases/tag/v4.1) Regular
and Bold. They share the same typography hierarchy; the sticker uses smaller
sizes appropriate to the label.
Axis measurement tables center the values, and each signature box leaves
blank space above the printed name for signing by hand. The A4 customer address
uses up to three lines: street line 1,
street line 2 if present, and the locality, postal code, region and country.
Reprints compact the saved address without pulling newer customer data.

Both PDFs link to the same public verifier. Anyone with the QR URL can see the
issuing lab, certificate number, ULR when recorded, Issued or Cancelled status,
instrument description and OEM serial number, calibration and next due dates,
and customer name. The verifier does not show addresses, sales details,
measurements or the private PDF.

For accredited work, upload the approved black-and-white calibration
symbol as a local PNG or JPEG in **Device Type → NABL Accreditation Logo**
and enter the assigned **CC Number** (for example `CC-4408`). Upload the
symbol artwork without the CC number already in the image. The PDF centers
the saved CC number under the saved symbol, as illustrated in
[NABL 133 §4.2](https://nabl-india.org/wp-content/uploads/2026/08/202409080300-NABL-133-doc-1.pdf).
New certificates with accreditation details but no image show a placeholder
instead of a symbol. Only configure the symbol for work covered by the
lab's accreditation. Reprints use the branding saved at issuance; the
upgrade does not add a symbol to older certificates. The sticker does not print
the symbol.

### Customize the certificate or sticker in ERPNext

1. As a System Manager, open **Print Format** and duplicate **OSDuo Calibration
   A4 Starter** or **OSDuo Calibration Sticker Starter**. Give the copy a
   unique name. Both are editable HTML/Jinja formats for **Calibration
   Certificate**; preserve their `calibration_print_data(...)` call to keep
   issued measurements and the verification link. A simple layout can also
   use the classic Print Format Builder, but it won't automatically include
   the starter's QR code and chart.
2. Preview with an **issued** test certificate. Check the saved branding,
   readings for each axis, signatures, and QR. For stickers, download a
   one-page **87 × 46 mm** PDF and print at actual size.
3. In **Company**, set **Calibration Certificate Print Format** and/or
   **Calibration Sticker Print Format**. The two settings are independent.
   Leave either blank to keep that built-in PDF. The existing **Certificate
   PDF** and **Sticker PDF** buttons use the issuing Company's selections.

Custom downloads use ERPNext's PDF renderer (wkhtmltopdf on the tested v15
stack). The starter layouts are installed by `migrate`; later migrations do
not overwrite them. To add repeatability to an existing custom layout, copy the
repeatability sections and combined chart from the repository's A4 starter template or use the
built-in A4 PDF. Reprints keep the stored certificate data and QR token,
but use the Company's **current** format and template. Archive the issued
PDF separately if an exact copy of the original layout is required.

## Track instruments and renewals

Managers maintain **Customer Instruments** under **Work & Renewals** in the
Calibration workspace. **Instrument Setup** holds device, model, and
classification catalogs; **Calibration References** holds masters, procedures,
and standards. Each physical asset receives a stable `CAL-INS-` ID. Model
and OEM Serial Number are required and identify the asset across customers.
Search the certificate's Instrument picker by either value; the picker
shows the model and serial rather than only the ID. Change the
registered Customer and site together when ownership moves. Issued certificates
continue to show the customer and other details captured at issuance.

For instruments calibrated before onboarding, enter the previous certificate,
lab, Last Calibration Date, and Next Due On where known. **Initial Calibration
Locked** is checked by default and locks the baseline when saved. A manager
can uncheck it before the first save to leave it editable; the first issued
OSDuo certificate locks it permanently in either case. A locked onboarding
date still drives reminders until the first issuance. **Calibration History**
shows issued and cancelled certificates in a sortable, read-only table with
links. The renewal summary above it shows the current due date and its
source, even if that date is beyond the 30-day report window.

Use **Calibration Due Reminders** to see one row per instrument:

| Bucket | Rule |
|---|---|
| Overdue | The renewal date has passed. |
| Due in 0–7 Days | Due today through seven days from today. |
| Due in 8–30 Days | Due eight through 30 days from today. |
| Needs Review | The latest calibration was cancelled without an issued replacement, or the available history cannot establish the renewal date. |
| Unscheduled | No effective due date is recorded. |

An amendment replaces its own calibration event; it does not leapfrog newer
work. Drafts and pending approvals do not affect renewals. Retired assets are
excluded, while **Out for Calibration** assets remain visible with their
status. This report does not send reminders or emails.

After upgrading, add any missing OEM serial numbers before using those
instruments. Review each Device Type's defaults: migration uses a single
unambiguous legacy assignment, or prior certificate usage when there is no
assignment. Where several records match, choose the default manually.
Enter the approved MPE settings on each Model axis; migration does not infer
them from old certificates.
Review each Device Type's accreditation and enter the approved uncertainty
on each Model axis before creating certificates. Old Device Type uncertainty
values are retained for reference but no longer used. The upgrade retains
old Company ULR values for reference
but does not assign them to Device Types.

## Calculation and document scope

- Length deviation is `unrounded mean of entered series − nominal size − signed self error`. A measured zero counts; a blank optional series does not. Nominal Size and Average display to four decimals in mm or five in inches. Desk and the A4 PDF display row Deviation and Maximum Error Measured to two decimals in µm or µin. Raw inputs and stored calculation precision are unchanged by formatting.
- Squareness has a zero nominal. Series 1 is also its average. Subtract the signed Master Self Error from Series 1 in the same length unit, then convert the result to µm or µin. For example, `(0 − 0.0032) mm = −3.20 µm` and `(0.002 − 0.0040) mm = −2.00 µm`. Existing certificates retain their stored inputs, original input units, and issued results; create a new test certificate to use the new input convention.
- The Frontal Squareness **Freedom from Bias** chart plots height on X and
  stored signed deviations on Y. The Y scale is centered on zero and includes
  all readings and any configured MPE limits.
- The axis summary updates in Desk and is recalculated on save. It rounds the
  signed minimum and maximum to two decimals in µm or three in µin.
  **Maximum Error Measured** is the absolute difference between those extrema.
  For a maximum of `4.00 µm` and a minimum of `−4.67 µm`, the maximum error is `8.67 µm`.
- Expanded uncertainties, Model MPE settings, and report notes come from approved lab
  data. Device Type accreditation details and the calibrator's name are captured at
  issuance. PDFs display the approver's name and QR status link. Accreditation
  marks, digital signatures, uncertainty budgets and conformity decisions are
  outside this release.
- Measuring Range, Calibration Range, Least Count, and Thermal Expansion
  Coefficient are descriptive instrument fields. Calibration Range prints
  when provided; it does not impose a numeric reading bound. The app does not
  apply automatic thermal compensation or resolution corrections.
- The A4 PDF adds `mm` or `in` to unitless numeric axis ranges and least count.
  Values that already have units keep them. Enter the complete approved
  **Thermal Expansion Coefficient** and unit on the Model axis. The PDF prints
  that text in one table cell on a single line; a bare value such as `1.2`
  remains unitless. The deviation plot labels its own unit separately.
  The readings table uses a wider **Combination** column for current certificates.
- The XLSX is a report template with external Data Input references and some
  broken references. The app implements the calculations from raw readings.
  Historical records can be entered manually. There is no direct XLSX import.
- Customer, issuer, instrument, procedure, reference standard, and per-axis
  master names and other printed snapshots are stored with each certificate.
  Later edits to catalog or ERPNext records do not change the recorded PDF data.

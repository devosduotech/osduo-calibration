# OSDuo Calibration — End-user manual

| Document control | Details |
|---|---|
| Manual revision | 1.4 |
| Applies to | OSDuo Calibration 15.1.0 on ERPNext v15 and 16.1.0 on ERPNext v16 |
| Checkout | Use the matching branch (`version-15` or `version-16`). |
| Audience | System Managers, Calibration Managers, and Calibration Engineers |

This manual starts **after your ERPNext administrator has installed and migrated
the app**. See the [test VM guide](test-vm-installation.md) on the matching
release branch for deployment and the [production checklist](production-release.md)
for access, print, and cleanup sign-off. The steps below are performed in ERPNext
Desk, not on the server.

**Jump to:** [Start here](#1-start-here) · [New-site setup](#2-set-up-a-new-site) ·
[First certificate](#3-issue-your-first-certificate) · [Print and verify](#4-download-print-and-verify) ·
[Corrections and sales](#5-correct-issued-work-and-link-sales-records) ·
[Renewals](#6-monitor-calibration-renewals) · [Troubleshooting](#7-troubleshooting) ·
[UAT sign-off](#8-first-run-uat-sign-off-record)

## 1. Start here

1. Sign in to the **UAT** site. Open **Calibration** in the Desk sidebar, or use
   the Desk search bar to find **Calibration Certificate**.
2. Confirm who will prepare and who will approve the first certificate. Use
   **two separate named accounts**. An approver cannot approve a certificate they
   created.
3. If the lab already has approved test records, ask for **one Customer Instrument**
   and **one usable Calibration Master**. Skip to [Issue your first certificate](#3-issue-your-first-certificate).
4. If the site is empty, follow [Set up a new site](#2-set-up-a-new-site) in order.
   Start with **one customer, one instrument, one Metric Length axis and one
   Master**. You do not need a Sales Order or Invoice for the first test.
5. The first run is complete when the manager can download **Certificate PDF**
   and **Sticker PDF**, and a signed-out user can scan either QR and see
   **Issued**. Do not send training certificates to customers.

**Where to work**

| Workspace section | Open this for… |
|---|---|
| **Work & Renewals** | **Calibration Certificate**, **Pending Approval**, **Issued Certificates**, **Customer Instruments**, **Calibration Due Reminders** |
| **Instrument Setup** | **Device Types**, **Device Models**, **Calibration Disciplines**, **Device Categories**, **Measurement Groups** |
| **Calibration References** | **Calibration Masters**, **Calibration Procedures**, **Reference Standards** |

**Who does what**

| Role | What to do |
|---|---|
| **System Manager** | Assign roles and ERPNext access, confirm Company setup, and configure optional Print Formats. Standard permissions allow cancellation and deletion where permitted. This role alone does not grant approval authority. Issued or cancelled certificates and submitted or cancelled procedure revisions are retained. |
| **Calibration Manager** | Maintain lab catalogs and instruments, review pending work, and use **Approve & Issue** or **Return to Draft**. Handle corrections, cancellations, and permitted invoice-link updates. |
| **Calibration Engineer** | Create and edit drafts, select references, enter readings, and use **Submit for Approval**. |

## 2. Set up a new site

Do these steps once for the first instrument. Reuse approved records for
subsequent instruments; do not recreate the catalogs for each certificate.

### 2.1 System Manager: prepare the people and ERPNext records

- Assign **Calibration Engineer** and **Calibration Manager** to the two users.
  Give them access to the relevant Company, Customer, Address, and any sales
  documents they will select. Users downloading certificates need both **Read**
  and **Print** permission.
- Confirm the issuing **Company** has its correct legal name and at least one
  **active Address** linked to it. Set a primary address for the default and
  create separate active addresses for additional issuing sites as needed.
- Confirm a **Customer** has an **active Address** linked to it. Create these in
  ERPNext if they do not exist. Confirm a **Brand** exists for the instrument.
- Leave both Company **Print Format** overrides blank for the first run. The
  built-in PDFs need no custom format. Branding and accreditation are optional
  for a non-accredited training certificate.

### 2.2 Calibration Manager: create references, then the Device Type

1. Under **Calibration References**, open **Calibration Procedures → New**.
   Enter a **Procedure Reference** and write the full **Calibration Procedure**
   in the rich-text editor. Save as Draft, review it, then choose **Submit**.
   Create or select one **Reference Standard** from the lab's approved records.
2. Under **Instrument Setup**, create or select a **Calibration Discipline** and
   **Device Category**. Use the supplied **Height** measurement group for this
   exercise; it uses the **Length** calculation method. Other supplied groups
   are **Frontal Squareness**, **X Axis** and **Z Axis**. Use custom groups only
   after the lab approves the label, method and MPE requirement.
3. Open **Device Types → New**. Enter the device type name and select the
   submitted **Calibration Procedure** and **Reference Standard**. Enter
   approved uncertainty values on the Model, not on the Device Type.
4. Save the Device Type. For accredited work, record the applicable ULR
   number, validity date, CC Number, and approved logo on the **Device Type**,
   not on the certificate or Company. Leave them blank for the non-accredited
   exercise.

The **Procedure** is how the lab performs the work. The **Reference Standard**
is the named method or standard printed on the report. The **Calibration
Master** in step 2.4 is the physical reference used to take readings. These are
separate records.

**Revising a procedure:** A submitted procedure cannot be edited. Open the
submitted record, choose **Cancel**, then **Amend**. Edit and submit the new
Draft and select the submitted revision on the affected Device Types.
Cancelling a procedure does not cancel certificates already issued with it;
they keep the original revision. For unfinished work, return pending
certificates to Draft, retain the lab's original measurements in its work
record, and clear old readings before saving the draft against the replacement.
Review any procedures migrated from the earlier Small Text field and submit
them explicitly; the upgrade does not approve them automatically.

### 2.3 Calibration Manager: create the Device Model

1. Open **Device Models → New**. Enter the model and link its Device Type,
   Brand, Discipline and Category.
2. Set **Measuring Axes** to `1`. Under **Measuring Axis Configuration**, add
   axis `1`, select **Height** and **Metric**, and record its Measuring Range
   and approved specifications. Record the least count and thermal expansion
   coefficient with their units where applicable.
3. Open the axis row and enter its approved **Expanded Uncertainty** and
   **MPE Constant** in **µm** for Metric or **µin** for Inches. Two axes can
   have different uncertainties even if both use the same unit system.
   Uncertainty is required on each Model axis used for certification.
   **MPE** means
   maximum permissible error. **Height** and **Frontal Squareness** require a
   constant before approval. Leave **MPE Divisor** blank for a fixed limit, or
   enter the approved divisor for a length-dependent limit.
4. In **Axis 1 Nominal Sizes**, enter `10` for the exercise. In production,
   configure up to three different groups per physical axis. Repeat **Axis No.**
   in the configuration table; do not increase **Measuring Axes** for another
   group on the same axis. For example, select Z Axis, Rotational Squareness
   (create it with the Squareness method if needed), and Frontal Squareness
   on separate rows, all with Axis No. `1`. Enter each group's own unit,
   specifications, and uncertainty. In **Nominal Sizes**, explicitly select
   the group for each point on a multi-group axis.
   For bulk entry, download the CSV from the axis grid, edit the nominal sizes,
   then upload it to replace that grid's list. Save the Model.

Existing Models are not remapped automatically. Copy a Model for new
instruments or update the existing Model if its instruments already have a
locked Model link and the correction applies to all of them. Saved drafts and
issued certificates keep their original layout and readings.

### 2.4 Calibration Manager: create a usable Calibration Master

1. Open **Calibration Masters → New**. Identify the physical reference by
   name and serial number where available. Select **Metric** for the exercise.
2. Enter the reference's **Certificate Number**, **Calibration Date**, and
   **Next Due Date** from its traceability certificate. For UAT, make sure the
   test certificate date falls between those two dates, inclusive, and that the
   Master has not expired today.
3. Under **Master Readings**, enter each distinct physical **Nominal Size** and
   its signed **Self Error**. Both inputs are in **mm** for Metric and
   **inches** for Inches. Use the sign from the approved reference certificate.
   A zero correction is entered as `0`, not left blank. **Calibrated Self Error**
   shows that value in µm or µin.
4. Save. Confirm **Enabled & Usable for Calibration** is checked. This means the
   Master is not overdue; issuance also checks certificate number, calibration
   date, unit system and validity on the certificate's Calibration Date.

For training only, use a nominal of `10.0000 mm` with a self-error of
`+0.0010 mm`. Enter only physical reference sizes here. Choose any combination
used for a measurement on the certificate, not on the Master.

The **Master Readings**, **Measuring Axis Configuration**, and per-axis
**Nominal Sizes** tables use the standard ERPNext grid controls. Use **Add
Row** for individual entries, or download the grid CSV, edit it, and upload it.
Uploading replaces that table's rows: keep a copy of the original and review
the imported rows before saving. The certificate's Model-generated
measurements do not accept CSV or manually added rows.

### 2.5 Calibration Manager: register the Customer Instrument

1. Open **Work & Renewals → Customer Instruments → New**.
2. Select the Customer, active site address if known, and configured Model.
   Enter the **OEM Serial Number** from the physical instrument and the
   customer **Asset Tag / ID** if used. Set the status to **Active**.
3. If there is no prior calibration record, leave the initial calibration
   details blank. If onboarding an existing asset, enter the actual previous
   certificate number, lab, Last Calibration Date, and Next Due On where known.
   **Initial Calibration Locked** is checked by default. If the details still
   need to be verified, uncheck it **before the first save** to keep them editable.
   The first issued OSDuo certificate locks those details permanently.
4. Save the instrument. Give the engineer the asset tag or OEM serial and the
   name of the correct Master. The system does not allow the same Model and
   OEM serial number on two Customer Instrument records.

## 3. Issue your first certificate

### 3.1 Engineer: create and save a draft

1. Open **Calibration → Calibration Certificate → New**. Select the
   **Customer Instrument**. Confirm the customer, site address, device, model,
   OEM serial, asset tag and axis count match the actual instrument.
2. For the first test, leave **Sales Order** and **Sales Invoice** blank. Select
   the **Issuing Company** and confirm the active **Customer Address**. Select
   **Company Address** for the issuing site you want printed on both PDFs,
   or leave it blank to use the Company's default active address. If you
   do use a Sales Order, it must be submitted and match the customer; it supplies
   and locks the Issuing Company and supplies the Customer PO Number.
3. Check **Calibrated By**, which defaults to the signed-in engineer. Use their
   own account, not Administrator, and set their actual full name in their User
   profile. Select **Naming Series** at the top before the first save.
   The first save allocates the document
   ID, and that ID becomes the printed certificate number when a new certificate
   is issued. Do not use real customer numbering for disposable training unless
   your UAT administrator has approved it.
4. Confirm **Calibration Date**, **Issue Date** and **Next Due On**. Calibration
   Date cannot be in the future; Issue Date cannot be earlier than Calibration
   Date; Next Due On must be later than Calibration Date. Its default is one day
   before the next calibration anniversary. Change it if the approved interval
   or customer agreement requires a different date.
5. Record **Calibration Location**, **Instrument Condition on Receipt**,
   **Temperature (°C)** and **Relative Humidity (%)**. Add relevant
   **Calibration Notes** at the end of the form. Save as **Draft** before
   loading readings if you want to reserve the form and return to it later.

### 3.2 Engineer: load the reference and enter measured readings

1. In **Measurement Axes, Reference and Results**, confirm the copied Model
   settings and Device Type defaults. Adjust **Calibration Range** if the
   actual calibrated range differs from the Model's Measuring Range. Enter or
   confirm the approved **Coverage Factor** and **Confidence (%)** for each axis.
   Do not substitute training values or an assumed uncertainty on live work.
   If Expanded Uncertainty still shows an older value, enter it on the
   corresponding Device Model axis first, then use **Save & Refresh Uncertainty**
   on the saved Draft. The action saves the Draft and updates same-unit Model
    values without clearing readings. This copies approved Expanded Uncertainty
    only; it does not calculate uncertainty from the readings or change the
    coverage factor, confidence level, repeatability plan, or RMPE. For example, a Metric Height axis set to
   `4.52` and a Metric Frontal Squareness axis set to `4.08` should show
   those exact values in the new certificate grid. For a certificate in **Pending Approval**,
   ask a manager to **Return to Draft** first. Issued certificates are unchanged.
2. Each **Axis Readings** grid already contains the Model points. Select the
   primary **Calibration Master** on each axis. Desk fills direct matches from
   assigned Masters if their units match and traceability is complete.
3. Once a source is selected, enter **Series 1** for every Model point. On new certificates use **mm** on a Metric
   axis and **inches** on an Inches axis. Enter plain numbers such as `10.003`,
   not `10.003 mm`. Leave an unmeasured optional series blank; a `0` is a
   measurement and is included in the average.
4. Compare the calculated values with the approved worksheet. Save; the server
   recalculates the results from the raw readings. You can save an incomplete Draft.
   Before sending it for approval, complete every point on every configured axis.

| Measurement method | What to enter | How to read the result |
|---|---|---|
| **Length** (for example, Height) | Series 1 required; Series 2 and 3 optional. All entered values are in the axis length unit. | Mean of the entered series minus nominal size minus signed Master Self Error. For the training Master above, Series 1 `10.003 mm` gives `(10.003 − 10.000 − 0.001) mm = +2.00 µm`. |
| **Squareness** | Series 1 only. Leave Series 2 and 3 blank. The **Height** identifies the Master correction to use; it is not the nominal squareness. | Series 1 minus the signed correction at that height; nominal squareness is zero. A Metric Series 1 of `0 mm` and a correction of `+0.0032 mm` give **−3.20 µm**. |

Input remains in **mm/in** even though Desk displays Self Error and Deviation
in **µm/µin**. **Maximum Error Measured** is the span from the signed minimum
to the signed maximum, not the largest absolute deviation. For example, a
minimum of `−4.67 µm` and maximum of `+4.00 µm` give a span of `8.67 µm`.
The app does not decide conformity or calculate uncertainty budgets.

In **Freedom from Bias → Frontal Squareness**, read the horizontal axis as
measurement **height** (mm or in) and the vertical axis as signed **deviation**
(µm or µin). The vertical scale is symmetric about zero and includes all
readings and any dashed limits. A negative result stays below zero.

**Using more than one Master on the same axis:** Use **Add Row** in
**Additional Calibration Masters**. Enter the
existing axis number and select a different Master. Open the row and click
**Load Readings** to fill remaining direct matches. For a missing Length size or
to replace the automatic match, open the reading row and click **Select
Combination**, beside the row's Master source. The options show each Master's
ID, serial number, and nominal value, not its self-error. Pick a suggested stack,
or check the actual physical sizes you
used. For example, choose either `200 + 500` or `300 + 400` for 700 mm. The app
requires the sizes to add up to the Model point, sums signed self-errors, and
records each component's Master and revision. Use stacks only when the
approved procedure permits it. For Squareness, choose one matching height.

**Resolving several Length points:** Click **Resolve Missing Sizes** in the
axis readings grid. A point with one suggested stack is preselected for
review; if several are offered, choose the one you actually used. Clear a
selection to skip that point. Click **Apply Selected Stacks** when ready.
Suggestions cover stacks of two or three blocks and are not exhaustive. Use
**Select Combination** on a row to enter a stack not offered in the review.

**Replacing a Master or correcting preloaded data:** Keep the original
measurements in the approved lab work record. Clear Series 1–3 and click
**Clear Row Master** on each affected reading, including stacks that use the
Master. This keeps the Model nominal row. Change or remove the Master
assignment before saving, or the old Master may match the cleared row again.
Click **Load Exact Matches** on the axis, then resolve any remaining points
and re-enter measurements against the correct references.
Do not change units or switch Models to fix a row; a confirmed Model change
replaces the axis setup and readings on all axes.

### 3.3 Engineer: enter repeatability readings

1. A manager enables **Repeatability** in the Model's nominal-size tables for
   up to three positions per axis and measurement group. Enter the fixed **RMPE** in the
   axis error unit (µm or µin) and the trial count (default 10; minimum 3,
   maximum 1,000 per position). Leave **Use Range** unchecked for **R (2s)**,
   or check it for **Range (Max − Min)**. Use one method per group in a
   multi-group Model. Models with a single group per axis retain one common
   method across their axes. Enter each position's
   RMPE for that method on the Model. Both settings are read-only on the
   certificate.
2. Select the Model on a new certificate. In **Repeatability Study**, enter one
   trial per row in **Raw Reading**, in the listed unit (mm or in). Use both
   **Axis No.** and **Measurement Group** to identify a trial. The
   **Repeatability Result** column shows the calculated R (2s) or Range on the
   last row at each position once all of its trials are filled. **RMPE Limit**
   is the separate Model limit. Open the trial or use ERPNext's grid column
   settings to show the limit. Select rows and use **Delete** to clear trials;
   use **Add Row** to restore the next missing slot, or save to restore all
   missing slots empty. To change the number of trials, configure the Model
   before starting a new certificate.
   On a Length axis, **Nominal Position** shows the Model point plus the saved
   signed self-error of the selected Master reading or stack. For example,
   `50 mm` with `−0.001 mm` self-error shows as `49.999 mm`. Select a Master
   source to see the corrected position. On a Squareness axis, the table
   shows the original height because its self-error is not a height correction.
   Repeat under identical
   conditions at the same nominal position. You may save an incomplete Draft
   but must finish every planned trial before submitting for approval.
3. On the A4 PDF, each studied axis starts a separate page with a heading, a
   measurement summary, and a row-per-position readings table. Longer studies
   wrap the reading columns into blocks. The summary shows only the method
   saved on the certificate and its fixed RMPE. For `50`, `50`, and
   `50.003 mm`, it shows **3.46 µm** with **R (2s)** or **3.00 µm** with
   **Range (Max − Min)**, never both. Earlier certificates without a saved
   method show **R (2s)**. A single **Repeatability Chart – All Studied Axes**
   appears between the summary and readings on the first studied axis's page.
   It compares readings after subtracting each position's mean. The legend
   lists the axis, measurement group, and the position shown in the readings table.
   The correction only changes the displayed position, not the readings,
   R, range, or RMPE. Axes use different
   colors, and positions on the same axis use different line styles. On mixed
   Metric/Inches certificates, the chart uses µm for comparison; the tables
   keep each axis's own units. The PDF does not make a pass/fail decision. If a
   previously installed custom print format does not show the study, use the
   built-in A4 PDF or ask a manager to update the custom layout.

### 3.4 Engineer and Manager: submit, review, and issue

1. **Engineer:** Save and choose **Submit for Approval** from the workflow
   actions. Confirm the form shows **Pending Approval**. It is not issued yet.
2. **Manager:** Sign in separately and open **Calibration → Pending Approval**.
   Open the certificate and verify instrument identity, customer/site,
   dates, method, Master traceability and validity, raw readings and signs,
   recorded limits, uncertainty, and notes against the lab record.
3. If corrections are needed, use **Return to Draft** and tell the engineer what
   to correct. If a Master changed after loading, the engineer must clear and
   reload its affected rows before resubmitting. The app checks this at both
   submission for approval and issuance, even if the Master retained its number
   and calibration date.
4. If correct, choose **Approve & Issue**. Confirm the status is **Issued**,
   the Certificate Number is present, and the PDF buttons are available.
   Issuance records the approved results, reference details, people, and
   branding so later edits to master records do not change those recorded values.

## 4. Download, print, and verify

1. Open an **Issued** certificate. Use **Certificate PDF** for the A4 report
   and **Sticker PDF** for the label. Check the customer, certificate number,
   OEM serial, dates, and Master references before releasing the document.
   On the sticker, check **Calibration Date** fits and **Calibrated By**
   shows the engineer's recorded full name.
2. Print the sticker at **Actual size / 100%**, not **Fit to page**. Select the
   appropriate printer media and check the finished label is **87 × 46 mm**.
3. In a signed-out browser or on a phone, scan the QR on each output. Both
   should resolve to the same verification page. Anyone with the link can see
   the issuing lab, certificate number, ULR if recorded, **Issued** or
   **Cancelled**, instrument description and OEM serial, calibration and next due
   dates, and customer name. **Issued** does not mean the next due date has not
   passed. The page does not show addresses, sales details, readings, or the
   private PDF. Test from the network customers will use.
4. Retain the exact issued PDF in the lab's approved records system if it must
   be reproduced byte-for-byte. Reprints keep the stored values and original
   verification token but use the Company's current Print Format and design.

### 4.1 Optional: branding and Company print layouts

- For the built-in A4 PDF, ask the administrator to configure the Company header
  and footer using approved text and local or embedded PNG/JPEG images. When the
  Company custom header is blank, the Company **Default Letter Head** can be
  overridden with **Letter Head** in the certificate's **Approval** section.
  With no configured branding, the built-in layout uses the issuer name and
  address. Branding is captured at issuance; later changes do not update an
  issued record.
- For accredited work only, use the lab's approved mark and CC Number on the
  Device Type. If using the NABL logo field, upload only approved artwork
  without the CC Number baked into it. The built-in A4 layout prints the saved
  number below the symbol. Verify the ULR validity on the issue date.
- To change the **design**, a System Manager opens **Print Format** and duplicates
  **OSDuo Calibration A4 Starter** or **OSDuo Calibration Sticker Starter**.
  Name the copy and keep its DocType as **Calibration Certificate**. Edit the
  HTML/CSS or ask the format designer for help; keep the
  `calibration_print_data(...)` call and the existing QR and result fields if
  they are required on the printed output.
- Preview on an issued UAT document. In **Company**, set **Calibration
  Certificate Print Format** and/or **Calibration Sticker Print Format**.
  The settings are independent. Download using the certificate buttons to
  check the actual output. Clear either Company setting to restore its built-in
  layout. A disabled or incompatible selected format must be replaced or
  cleared before downloading.

## 5. Correct issued work and link sales records

- **Wrong data in Pending Approval:** Ask a manager to **Return to Draft**.
  Correct it, save, and submit for approval again.
- **Wrong data on an Issued certificate:** Do not edit or overwrite the issued
  record. Follow the lab's cancellation procedure, cancel the certificate,
  then use **Amend**. Verify the amended Draft and repeat approval. Its new
  certificate has a new QR token; the original QR continues to show
  **Cancelled**. Clear a cancelled Sales Order link on the amendment or replace
  it with a valid submitted order.
- **Optional Sales Invoice:** An authorized manager can update the link after
  issuance. Use a submitted invoice for the same Customer and Company. At least
  one invoice item must reference the certificate's Sales Order, and no item may
  reference another order. A standalone certificate without a Sales Order cannot
  link an invoice. ERPNext invoice creation does not depend on this link.
- **Cancelling sales documents:** Cancelling a linked Sales Order or Sales Invoice
  also cancels issued calibration certificates linked to that document. Check
  the downstream impact before cancelling. If a linked cancellation fails, the
  whole transaction fails instead of leaving some records cancelled.

## 6. Monitor calibration renewals

1. Open a **Customer Instrument** and check **Calibration History**. The summary
   shows the effective calibration and due date. Use the certificate links to
   review issued and cancelled records.
2. Open **Calibration Due Reminders** and filter by customer, instrument status,
   or date bucket. Use this report to plan work; **it does not send emails**.

| Bucket | What to do |
|---|---|
| **Overdue** | Review and schedule the work. |
| **Due in 0–7 Days** | Includes today. Confirm the near-term schedule. |
| **Due in 8–30 Days** | Plan the next renewal. Later due dates are available on the instrument, not in this report. |
| **Needs Review** | Check for a cancelled latest calibration with no issued replacement or incomplete accessible history. Do not assume the old date is still valid. |
| **Unscheduled** | Confirm whether the instrument needs an onboarding due date or an initial calibration. |

Drafts and pending approvals do not change renewals. A replacement supersedes
the event it amends, not unrelated later work. **Out for Calibration**
instruments remain visible; **Retired** instruments are excluded. Update the
instrument's Customer and site together when it moves to a new owner. Issued
certificates keep their recorded customer details.

## 7. Troubleshooting

| Symptom | What to check |
|---|---|
| **Calibration** is missing from Desk, or a workflow action is missing | Search for **Calibration Certificate**. Ask your administrator to check your role and permissions, then sign in again. Check the document status and that the manager is not approving their own document. |
| Instrument or Model is not selectable | Check that the instrument is not **Retired**, the customer matches the selected Sales Order, and the Model has a Brand and one to six fully configured axes. Check the OEM serial is recorded. |
| No Primary Master readings load | Confirm the target axis is empty for that Master, the Master has reading rows, units match, traceability is complete, and the Master is usable. Use the **Load Readings** button for an additional Master. |
| Missing Procedure, Standard, uncertainty, or MPE | Check that the Device Type links a submitted Procedure and a Reference Standard. Open and save **Expanded Uncertainty** and MPE from the Model's **Measuring Axis Configuration**. If uncertainty was set after the Draft was opened, use **Save & Refresh Uncertainty**. A blank value or different unit must be corrected on the Model before saving; the Device Type is not used. |
| Master changed, expired, or is not valid for the calibration date | Use an eligible Master. If pending, return the certificate to Draft. Remove and reload the affected reference rows before re-entering measured values. Do not change dates to bypass validity checks. |
| Series 1 is rejected or the result is unexpected | Use a decimal number without a unit suffix. Recheck the axis unit, signed correction, and whether an optional Series is blank or `0`. For Squareness enter Series 1 only. |
| Approval fails with an issuer or address message | Check the Company has a legal name. The selected Company Address must be active and linked to the issuing Company (including the one supplied by a Sales Order). The separate Customer Address must be linked to the customer. |
| PDF buttons are absent or download fails | Confirm **Issued** state and Read/Print permissions. If using a Company format, check it is enabled and intended for **Calibration Certificate**. Clear that override to test the built-in format; report persistent custom rendering errors to your administrator. |
| QR opens an unreachable site or the sticker prints too large | Ask the administrator to check the site's externally reachable verification URL. Test outside the Desk session. Print the sticker at **100%** with the correct media. |

When escalating a problem, record the UAT build, your role, document ID,
workflow state, the steps taken and the exact message. Do not attach a
customer's confidential measurements or records to a public issue.

## 8. First-run UAT sign-off record

Fill this out on the UAT environment before enabling production use. Use
disposable records for cancellation or master-change tests.

| Record | Value |
|---|---|
| UAT site and build tag | |
| Test date | |
| Issuing Company and test Customer Instrument | |
| Master certificate number and units | |
| Engineer / approving Manager | |
| Test Certificate Number | |
| Result / issues / owner for follow-up | |

- [ ] The engineer can create a Draft, load a Master and enter readings.
- [ ] The sample deviation agrees with a hand calculation in the correct units.
- [ ] The manager can return a pending certificate to Draft and approve it after resubmission.
- [ ] The built-in A4 and actual-size sticker show the correct certificate and instrument.
- [ ] A non-default Company Address appears on both PDFs, and a later Address edit does not change the issued reprint.
- [ ] The two axes can print different Expanded Uncertainties even when both are Metric.
- [ ] Cancelling and amending a procedure leaves an earlier issued certificate and its procedure revision intact.
- [ ] Both QR codes resolve as **Issued** without signing in.
- [ ] Each Company Print Format override works independently, if the lab will use it.
- [ ] A changed or expired Master blocks approval.
- [ ] A disposable cancelled certificate still resolves as **Cancelled**; its amendment gets a new QR after issuance.
- [ ] The instrument's history and renewal report reflect the issued or cancelled work correctly.

# OSDuo Calibration

A custom app for ERPNext v15 that records measurements, approves calibration
certificates, and prints a certificate and sticker from the same submitted
record. ERPNext owns customers, addresses, sales orders, and sales invoices.

The Bench app identifier is `osduo_calibration`. Use **`develop`** for the test
VM. **`main`** is reserved for reviewed releases.

## Installation and testing

Follow the [test VM guide](docs/test-vm-installation.md) to install or update
the app on an ERPNext v15 Bench, configure QR verification and roles, and run
the smoke checks.

## Issue a certificate

1. Assign **Calibration Engineer** to staff who prepare drafts and
   **Calibration Manager** to staff who issue them and update invoice links.
   Grant the appropriate ERPNext read permissions for Customer, Address,
   Company, and the sales documents they need to work with. Set an active
   primary address on the issuing Company. If the Company uses a ULR, fill in
   both **Calibration ULR Number** and **Calibration ULR Valid Till** on Company.
   The ULR must be valid on the certificate's issue date.
2. Open **Calibration Certificate** from the **Calibration** workspace. The
   workspace also has shortcuts for pending approvals and issued certificates.
   Choose an **Issuing Company**, Customer, and an active address linked to
   that customer. A Sales Order is optional. Selecting a submitted order
   fills in the customer, issuing Company, customer address (when set on the
   order), and **Customer PO Number**. Select an enabled Calibration Engineer
   in **Calibrated By**. Enter a unique certificate number before
   sending for approval; it is separate from the Frappe record ID. Add the
   instrument, dates, calibration conditions, and traceability. Set the next due
   date according to the customer's plan.
3. Add one results row per measurement group with the approved expanded
   uncertainty, coverage factor and confidence level. Enter the MPE constant
   and an optional divisor for the formula `constant + L / divisor`, where
   `L` is the nominal position in mm. For example, enter `2` and `300` for
   `2 + L / 300`, or `8` and a blank divisor for a fixed limit of 8 µm.
4. Enter Height readings with all three series in mm and the reference self
   error in µm. For Frontal Squareness, enter the measured value in µm in
   **Series 1** and leave **Series 2** and **Series 3** blank. For two-axis
   instruments, enter both X Axis and Z Axis groups using three series in mm.
5. Save the draft to compute deviations. The engineer chooses **Submit for
   Approval**. The manager reviews the pending record and chooses **Approve &
   Issue**. This records the approving account and freezes the customer and
   issuer details. Use
   **Certificate PDF** and **Sticker PDF** on the submitted form. Print the
   sticker at actual size, **87 × 46 mm**. That size was estimated from the
   label footprint on the supplied landscape Letter PDF. Extra-long values may
   be shortened on the sticker. The certificate retains the full values.
6. The **Sales Invoice** link is optional and does not gate ERPNext invoice
   creation. A manager can update it after issuance. A linked invoice must be
   submitted, match the customer and Company, and reference the certificate's
   linked Sales Order on at least one item and no other order on any item. All other
   certificate fields stay fixed.
7. To correct the certificate itself, cancel it and use Frappe's Amend action.
   Enter a new unique number for the amendment. A suffix such as `CAL-1042-R1`
   is allowed. The amendment gets a new QR link and the older QR reports cancelled.
   An amendment cannot reuse a cancelled Sales Order: clear the link or select
   a replacement submitted order. Cancelling a linked Sales Order or Sales Invoice in ERPNext also
   cancels every issued certificate linked to that document. If any cancellation
   fails, the whole transaction fails.

## Moving an existing site to Phase 1

- Before migrating, review any custom certificate Workflow or Role Permissions.
  Phase 1 installs its own standard Frappe Workflow and does not overwrite a
  different active workflow. Assign the new **Calibration Manager** role
  explicitly; old Calibration Approver assignments are not promoted.
- Legacy issued and cancelled records keep their certificate numbers and QR
  tokens. A migration patch saves the original issuer name/address on those
  records. It does not invent missing sales links or rewrite old certificates
   into the new workflow's business requirements. To change legacy records that
   cannot meet the new rules, cancel and amend them against a valid Sales Order.
- Older certificates awaiting approval without a linked **Calibrated By** user
  return to Draft on migration. Select the engineer and submit them for approval
  again. Issued and cancelled certificates keep the original printed calibrator.
- Use the form's workflow actions (or `frappe.model.workflow.apply_workflow`
  via POST). Direct status changes and list-view bulk approval are not
  supported for these certificates.

## Calculation and document scope

- Length deviation in µm is `(mean of three readings − nominal position) × 1000 − reference self error`.
- Squareness deviation in µm is `measured value − master self error`.
- The summary uses the minimum and maximum deviations rounded to two decimals,
  then subtracts the minimum from the maximum to match the supplied reports.
- Expanded uncertainties, MPE and report notes are entered from approved lab
  data. The issuing Company's ULR and the calibrator's name are captured at
  issuance. PDFs display the approver's name and QR status link. Accreditation
  marks, digital signatures, uncertainty budgets and conformity decisions are
  outside this release.
- The XLSX is a report template with external Data Input references and some
  broken references. The app implements the calculations from raw readings.
  Historical records can be entered manually. There is no direct XLSX import.
- Customer, instrument and reference-standard details are stored with each
  certificate so subsequent records cannot change the details on issued PDFs.

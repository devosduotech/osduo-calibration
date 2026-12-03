# OSDuo Calibration

A custom app for ERPNext v15 that records measurements, approves calibration
certificates, and prints a certificate and sticker from the same submitted
record. ERPNext owns customers, addresses, sales orders, and sales invoices.

The Bench app identifier is `osduo_calibration`. A restored-site upgrade with
ERPNext and OSDuo data to v16 has yet to be verified.

## Install on an existing Bench

Start with a Bench site that has ERPNext v15 installed. From the Bench root,
clone the repository, install the Python package, register the app, and install
it on the site.

```sh
git clone https://github.com/devosduotech/frappe-calibration.git apps/osduo_calibration
bench pip install -e apps/osduo_calibration
rg -qx osduo_calibration sites/apps.txt || printf 'osduo_calibration\n' >> sites/apps.txt
bench --site your-site.example install-app osduo_calibration
bench --site your-site.example migrate
bench --site your-site.example set-config host_name https://your-site.example
```

Use the externally reachable HTTPS site URL for `host_name` so printed QR codes
work outside the lab. If the site has restricted access at the proxy, the
`/calibration-verification` route needs to be reachable by the recipients who
scan it. The route shows the certificate number and issued or cancelled status
to holders of the QR link.

## Issue a certificate

1. Assign **Calibration Engineer** to staff who prepare drafts and
   **Calibration Approver** to staff who issue them and update invoice links.
   Also grant the appropriate ERPNext read permissions for Customer, Address,
   and any sales documents they need to link. System Managers can submit.
2. Open **Calibration Certificate** from Desk search. Select the ERPNext
   customer and one of its active addresses. Saving copies the customer name
   and formatted address into the certificate. Enter a unique certificate
   number before submitting. The number is editable in draft and is separate
   from the internal Frappe record ID. Add the instrument, dates, calibration
   conditions, and traceability. Set the next due date according to the
   customer's plan. You can link one Sales Order and one Sales Invoice for
   the selected customer. The customer’s DC/PO reference has its own field.
3. Add one results row per measurement group with the approved expanded
   uncertainty, coverage factor and confidence level. Enter the MPE constant
   and an optional divisor for the formula `constant + L / divisor`, where
   `L` is the nominal position in mm. For example, enter `2` and `300` for
   `2 + L / 300`, or `8` and a blank divisor for a fixed limit of 8 µm.
4. Enter Height readings with all three series in mm and the reference self
   error in µm. For Frontal Squareness, enter the measured value in µm in
   **Series 1** and leave **Series 2** and **Series 3** blank. For two-axis
   instruments, enter both X Axis and Z Axis groups using three series in mm.
5. Save the draft to compute deviations. The approver reviews and submits it.
   Submission records the approving account and its display name. Use
   **Certificate PDF** and **Sticker PDF** on the submitted form. Print the
   sticker at actual size, **87 × 46 mm**. That size was estimated from the
   label footprint on the supplied landscape Letter PDF. Extra-long values may
   be shortened on the sticker. The certificate retains the full values.
6. A Calibration Approver can update the Sales Invoice link after submission.
   The Sales Order, PDF content, certificate number, and QR link stay fixed.
7. To correct the certificate itself, cancel it and use Frappe's Amend action.
   Enter a new unique number for the amendment. A suffix such as `CAL-1042-R1`
   is allowed. The amendment gets a new QR link and the older QR reports cancelled.

## Calculation and document scope

- Length deviation in µm is `(mean of three readings − nominal position) × 1000 − reference self error`.
- Squareness deviation in µm is `measured value − master self error`.
- The summary uses the minimum and maximum deviations rounded to two decimals,
  then subtracts the minimum from the maximum to match the supplied reports.
- Expanded uncertainties, MPE, ULR and report notes are entered from approved
  lab data. PDFs display the approver's name and QR status link. Accreditation
  marks, digital signatures, uncertainty budgets and conformity decisions are
  outside this release.
- The XLSX is a report template with external Data Input references and some
  broken references. The app implements the calculations from raw readings.
  Historical records can be entered manually. There is no direct XLSX import.
- Customer, instrument and reference-standard details are stored with each
  certificate so subsequent records cannot change the details on issued PDFs.

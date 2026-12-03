# OSDuo Calibration

A standalone Frappe Framework app for recording measurements, approving
calibration certificates, and printing a certificate and sticker from the same
submitted record. ERPNext is optional.

The app was tested on Frappe v15 and v16. The v16 checks ran on Frappe
16.62.2 with Python 3.14 and MariaDB 10.11. They covered site installation,
engineer and approver permissions, certificate and sticker PDF generation,
and QR verification after cancellation.

The Bench app identifier is `trimaster_calibration`.

## Install on an existing Bench

Extract the app directory into the Bench’s `apps/` directory. From the Bench
root, install the Python package, register the app, and install it on the site.

```sh
bench pip install -e apps/trimaster_calibration
rg -qx trimaster_calibration sites/apps.txt || printf 'trimaster_calibration\n' >> sites/apps.txt
bench --site your-site.example install-app trimaster_calibration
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
   **Calibration Approver** to staff who issue them. System Managers can also submit.
2. Open **Calibration Certificate** from the Desk search. Create a record and
   enter customer, instrument, dates, calibration conditions and traceability.
   For a historical record, enter the original certificate number. Otherwise
   submission allocates `TMM-YY/YY-HG-####` for single-axis instruments or
   `TMM-YY/YY-2D-####` for two-axis instruments, using the calibration date and
   the April–March financial year. Set the next due date according to the
   customer's plan.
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
6. To correct an issued record, cancel it and use Frappe's Amend action. The
   amendment receives its own number and QR link. The older QR reports cancelled.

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

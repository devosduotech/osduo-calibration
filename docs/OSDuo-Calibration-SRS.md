# OSDuo Calibration — Software Requirements Specification

| Item | Baseline |
|---|---|
| Scope | Current `develop` baseline: instrument registration and renewal reporting, model-controlled calibration, traceability, and certificate issuance |
| Application | OSDuo Calibration, Bench app `osduo_calibration`, version `0.1.0` |
| Repository | [devosduotech/osduo-calibration](https://github.com/devosduotech/osduo-calibration) |
| Platform | Frappe 15.129.0 / ERPNext 15.128.0 is the tested baseline. `develop` is for test-VM acceptance; `main` is for reviewed releases. |
| Document status | As-built requirements for review and test-VM acceptance; not a production release approval |

## 1. Purpose and scope

OSDuo Calibration is a separate ERPNext add-on for recording instrument measurements, approving and issuing calibration certificates, and verifying issued or cancelled certificates by QR code. It uses ERPNext records for Company, Customer, Address, Brand, Sales Order, and Sales Invoice without changing ERPNext core.

The certificate is the main transaction. It owns its recorded axis setup and results, separate readings grids for Axis 1 and Axis 2, and the values printed at issuance. Device Models link to **Calibration Device Type**, **Calibration Discipline**, and **Calibration Device Category**. The certificate links to a **Calibration Procedure** and **Reference Standard**; each axis links to a **Calibration Master** that identifies the reference artifact and can supply nominal sizes and self-errors. Neither a Reference Standard nor a Calibration Master is an ERPNext Item.

## 2. Users and lifecycle

| Actor | Responsibilities |
|---|---|
| Calibration Engineer | Creates and edits drafts, selects catalog entries, loads and enters readings, and sends completed drafts for approval. |
| Calibration Manager | Approves, issues, and can cancel certificates. Maintains the calibration catalogs and Customer Instrument register, reviews renewals, and may update the optional invoice link after issuance. |
| System Manager | Configures the application and naming series, manages access, and can maintain the catalogs. The System Manager role alone does not replace the Calibration Manager approval role. |
| ERPNext sales user | Uses the usual ERPNext Sales Order and Sales Invoice cancellation actions, subject to ERPNext permissions. |
| QR recipient | Verifies the public status of a certificate using its QR link, without signing in. |

| From | Action | To | Frappe status |
|---|---|---|---|
| Draft | **Submit for Approval** — Engineer | Pending Approval | `0` → `0` |
| Pending Approval | **Approve & Issue** — Manager | Issued | `0` → `1` |
| Pending Approval | **Return to Draft** — Manager | Draft | `0` → `0` |
| Issued | Certificate cancellation, or cancellation of a linked sales document | Cancelled | `1` → `2` |
| Cancelled | **Amend** — creates a separate replacement record | Draft | Original stays `2`; replacement starts at `0` |

## 3. Functional requirements

| ID | Requirement |
|---|---|
| FR-01 | The **Calibration** workspace shall appear above **Support** when Support is available. It shall provide shortcuts to the certificate lists and the Device Type, Device Model, Calibration Discipline, Device Category, Calibration Master, Calibration Procedure, and Reference Standard catalogs. The certificate form shall group related fields into two- or three-column sections and keep child grids full width. |
| FR-02 | A certificate shall record the issuing Company, Customer, an active address linked to that customer, the device and model, Make linked to an ERPNext Brand, OEM serial number, instrument condition on receipt, and calibration conditions. Measuring Range, editable Calibration Range, and Least Count are per-axis fields on Calibration Result (FR-22). Calibration Date and Issue Date default to today. **Next Due On** defaults to the day before the next calibration anniversary and is editable. Calibration Date shall not be in the future, Issue Date shall be on or after Calibration Date, and Next Due On shall be after Calibration Date. |
| FR-03 | A Sales Order shall be optional. If selected, it must be submitted and match the instrument's current Customer, or the certificate's Customer for unlinked legacy records. The order supplies the issuing Company on the server and locks it in Desk; without an order the user can select the Company. The order supplies Customer PO Number and can supply a customer address if no address is selected. |
| FR-04 | **Calibrated By** shall list only enabled system users with the Calibration Engineer role. For a new draft, it shall default to the signed-in engineer; another eligible engineer may be selected. The recorded calibrator and approving user shall be separate values on the issued certificate. |
| FR-05 | When the issuing Company uses a ULR, both its **Calibration ULR Number** and **Calibration ULR Valid Till** shall be configured. Issuance shall reject a ULR that is not valid on the issue date. A company without either value may issue without a ULR. |
| FR-06 | Certificates shall support one or two axes. **Measurement Axes, Reference and Results** shall have one model-controlled row per axis. The read-only axis number matches its readings grid. The selected model supplies a supported measurement group (Height, Frontal Squareness, X Axis, or Z Axis) and unit system for each axis. |
| FR-07 | Each axis shall link to one usable **Calibration Master** before submission for approval and at issue. Selecting the master shall populate an empty axis with nominal sizes, signed self-errors, and combination labels if units match and traceability is complete. Those fields are read-only; the engineer enters the measured series. The server rejects changes to the recorded reference values and verifies new rows against a populated master. Clear the readings before switching the selected master. Legacy reference and issued master detail fields shall not be displayed in the axis form. |
| FR-08 | Each configured axis shall have a separate readings grid. Repeat readings at the same nominal size are allowed. Drafts may contain incomplete rows; values supplied must still be valid, and only complete rows contribute to calculations. **Submit for Approval** and **Approve & Issue** both require at least one reading per axis and reject any incomplete reading. |
| FR-09 | Each axis shall support Metric or Inches independently, as supplied by the selected Model. Nominal size, length series, average, self-error and row deviation use mm or in. Frontal Squareness uses µm or µin for Series 1. Summary deviations, MPE, and expanded uncertainty use µm or µin. Switching an axis's Calibration Master requires clearing that axis's readings. Switching the Model follows FR-22; readings are never converted automatically. |
| FR-10 | Average and deviation shall update during Desk entry and be recalculated on the server at save. The calculation and display rules are in §4. MPE, expanded uncertainty, coverage factor, and confidence shall be supplied from approved lab data; the app does not infer uncertainty or make a conformity decision. |
| FR-11 | The system shall enforce the role-based workflow in §2 and block direct submission. Before approval, each axis shall have its reference, valid readings and result inputs. The issuer's Company shall have an active address at issuance. |
| FR-12 | New certificates shall receive their Frappe document ID from the configured **Naming Series** on first save (default `CAL-.#####`). A prefix without an explicit counter uses five digits. The issued Certificate Number shall equal that ID. Amendments follow ERPNext's amendment naming settings and receive a new QR token; the original token remains Cancelled. Existing IDs and printed numbers shall not be renamed; pre-existing drafts retain the earlier separate-number process. |
| FR-13 | The Sales Invoice link shall be optional and shall not gate invoice creation. Linking an invoice requires a linked Sales Order and a submitted invoice for the same customer and Company. At least one invoice item must reference that order, and none may reference another order. Only the Calibration Manager may change the invoice link after issue. |
| FR-14 | On issue, the certificate shall retain the customer name and address, Company name and address, ULR if applicable, recorded device, model, Make and range, procedure and reference names, calibrator, and approver. Each axis shall retain the master name, optional serial number, certificate number, master calibration date, and master next due date. Issued fields and rows shall be immutable except for the permitted invoice link. The A4 PDF shall use the issued master snapshot; historical PDFs shall keep their legacy master-name or traceability display. |
| FR-15 | Issued certificates shall offer an A4 certificate PDF and an 87 × 46 mm sticker PDF, with the same verification URL. Download requires read and print permissions and Issued status. The A4 PDF shall display the axis unit beside numeric-only Measuring Range, Calibration Range, and Least Count values, without adding units to values that already specify them. It shall show the axis-specific readings, results, combinations, and MPE limits where provided. The sticker is intended for actual-size printing; its compact issuer address omits trailing commas before line separators. |
| FR-16 | A guest opening a valid QR URL shall see only the issuer, certificate number, and Issued or Cancelled status, depending on the record. Invalid or unknown tokens shall not match. The page shall not expose customer or sales information and its response shall not be cached. |
| FR-17 | Cancelling a linked Sales Order or Sales Invoice through ERPNext shall cancel its linked issued certificates in the same transaction. If any required cancellation fails, neither the sales cancellation nor the related certificate cancellations shall persist. |
| FR-18 | **Device Under Calibration** can filter the **Model** selector. The selected Model supplies the recorded device type, model name, ERPNext Brand, Discipline, Category, and read-only Measuring Axes count. Discipline and Category are selectable catalogs on the Model. Model identity is on the left, and classification and axis count are on the right, above the axis grid. |
| FR-19 | The certificate shall require a **Procedure Reference** from Calibration Procedure and a **Reference Standard** from Reference Standard. These are certificate-level fields, independent of the per-axis Calibration Master. |
| FR-20 | The Calibration Master form shall arrange its identity and traceability fields in two columns above its readings grid. It shall support a name, unit system, optional Serial Number, Certificate Number, Calibration Date, Next Due Date, Calibrated By, and a grid of nominal sizes and signed calibrated self-errors. A populated master requires a valid unit system and may be referenced only by an axis with matching units. The master unit system must not change while saved readings are retained. |
| FR-21 | A new Device Model shall declare a positive number of Measuring Axes and contain exactly one configuration row per axis, with unique axis numbers from 1 through the declared count. An empty number defaults to the row position. Each row records a measurement group, measuring range, and unit system (Metric or Inches), with least count and thermal expansion coefficient where applicable. Existing models without axis data may remain unconfigured. |
| FR-22 | Selecting a Model in Draft shall replace the axis setup with its read-only axis number, measurement group, unit system, measuring range, least count, and thermal expansion coefficient. Engineers may edit **Calibration Range** only per axis; it defaults to that axis's Measuring Range. When readings exist, Desk shall ask for confirmation: confirming clears readings on both axes and replaces setup; cancelling preserves the prior model, setup, and readings. New certificates shall not accept unconfigured models, unsupported groups, or models above two axes. A saved certificate with the same model retains its recorded setup when the catalog changes. The A4 certificate prints the recorded per-axis specifications, without duplicate header fields. |
| FR-23 | Both approval submission and issuance shall require a master certificate number, calibration date and next due date per axis. The certificate Calibration Date shall be within the master calibration-to-due-date range, inclusive. In addition, **Enabled & Usable for Calibration** shall be checked only when **Next Due Date** is today or later. A past or missing due date shall block selecting or using the master on a new or open certificate, including approval and issuance, without changing existing issued certificates. |
| FR-24 | Loading master readings shall capture the live master certificate number and calibration date with the axis setup. Both approval steps shall reject loaded rows whose captured revision differs from the live master, or whose revision was never recorded. The engineer must clear the readings and reselect the master; if already pending, a manager can return the certificate to Draft. Issued master particulars remain in the A4 PDF without being shown as axis form fields. |
| FR-25 | Each of the seven current catalogs shall use its configured naming series on first save. Default prefixes are `CAL-DVT-`, `CAL-MDL-`, `CAL-DIS-`, `CAL-CAT-`, `CAL-PRC-`, `CAL-STD-`, and `CAL-MST-`. Existing record IDs and links and internal child-row IDs shall not be changed. |
| FR-26 | A Calibration Master reading can be marked **Is Combination**. The user shall select at least two distinct direct nominal sizes from the same master. The server shall sum the nominal sizes and signed self-errors using Decimal arithmetic and store the component labels. Combined rows cannot be selected as components. The final nominal size must be unique among all direct and combined rows of the master. Use signed addition only where permitted by the approved procedure. |
| FR-27 | The A4 certificate shall default to the issuing Company's enabled **Letter Head** and allow a different enabled Letter Head in Draft. Issuance shall snapshot the header as a local uploaded PNG/JPEG or the plain text extracted from the Letter Head's HTML. The PDF shall use only the snapshot, not live Letter Head data. Full HTML styling, scripts, and Letter Head footers are not rendered; absent a snapshot, the company-name header is used. The sticker and historical PDFs retain their previous layout. |
| FR-28 | The **Calibration Instrument** register shall assign a stable `CAL-INS-` series ID to each physical instrument. The instrument shall record its current Customer, optional linked site address, Model and derived Device Type, optional OEM Serial Number and asset tag, and Active, Out for Calibration, or Retired status. When a serial is present, Model plus normalized OEM Serial Number shall be unique across all customers. Ownership and site changes shall not replace the instrument or alter issued snapshots. |
| FR-29 | New certificates shall require an existing, non-retired **Customer Instrument**. Selecting it shall supply Customer, default site, Device Type, Model, OEM Serial Number and asset tag; Brand and axis setup follow FR-18 and FR-22. The Sales Order must match the instrument Customer. Existing unlinked drafts and amendments of unlinked legacy certificates may remain unlinked; an amendment of a linked certificate shall keep its original instrument. A Draft cannot keep old readings when changing its instrument or physical identity. |
| FR-30 | Instrument onboarding shall accept optional previous certificate number, last calibration date, next due date, and lab. Initial Calibration Date cannot be future, and Initial Next Due On must follow it if both are present. The first OSDuo issuance shall permanently lock the baseline in the same transaction. **Calibration History** shall show a calculated renewal summary plus readable issued and cancelled certificates; it shall not duplicate the certificate records. |
| FR-31 | **Calibration Due Reminders** shall list each eligible instrument at most once. It shall compare linked calibration events by original Calibration Date, then Issue Date, creation time, and document ID; an issued amendment replaces its event without reordering later work. The latest unresolved cancellation or incomplete visible history shall be **Needs Review**, without a baseline fallback. Before first issuance, use Initial Next Due On. Report buckets are **Overdue**, **Due in 0–7 Days**, **Due in 8–30 Days**, **Needs Review**, and **Unscheduled**; dates beyond 30 days are outside this report. Retired assets are excluded; Out for Calibration assets remain visible. Reminders do not send email. |

The **Instrument** section uses this three-column layout:

| Left | Middle | Right |
|---|---|---|
| Device Under Calibration | OEM Serial Number | Measuring Axes (read-only) |
| Make (Brand) | Customer Asset Tag / ID | Instrument Condition on Receipt |
| Model | | |

## 4. Calculation rules and acceptance example

- **Length groups:** `average = (Series 1 + Series 2 + Series 3) / 3`. Row deviation is `unrounded average − nominal size − signed self error` in the axis's length unit, with its sign preserved. Convert the unrounded deviation to the error unit for axis results: multiply by 1,000 for mm → µm or 1,000,000 for in → µin.
- **Frontal Squareness:** Series 1 is measured squareness in the axis's error unit; Series 2 and 3 are blank. Subtract the signed self error after converting it from the length unit. There is no three-series average. Show the row deviation in the length unit and the summary in the error unit.
- **Axis summary:** Update the results from complete readings as they are entered or removed and recalculate on save. Find the signed minimum and maximum, use half-up rounding to two decimal places in µm or three in µin, and report `abs(maximum − minimum)` as **Maximum Error Measured**. A fixed MPE has no divisor; otherwise the limit is `constant + L / divisor`, where `L` is the nominal length in the selected axis unit. Height and Frontal Squareness require an MPE constant before approval.
- **Display precision:** Calculated length outputs use four decimal places in mm and five in inches. Axis summary outputs use two in µm and three in µin. Raw reading inputs retain their entered precision; the summary uses unrounded row deviations, not the rounded length values shown on screen. Archived PDFs retain their original display rules.
- **Instrument metadata:** Calibration Range is printed when provided, independently of Measuring Range. The ranges, least count and thermal expansion coefficient do not change calculations or enforce reading bounds in Phase 1.

| Nominal size (mm) | Self error (mm) | Series 1 | Series 2 | Series 3 | Displayed average (mm) | Displayed deviation (mm) |
|---:|---:|---:|---:|---:|---:|---:|
| 300 | -0.0050 | 299.9990 | 299.9990 | 299.9990 | 299.9990 | 0.0040 |
| 300 | 0.0050 | 300.0060 | 300.0060 | 300.0060 | 300.0060 | 0.0010 |
| 300 | 0.0050 | 300.0010 | 300.0010 | 300.0010 | 300.0010 | -0.0040 |
| 300 | 0.0050 | 299.9990 | 300.0010 | 300.0010 | 300.0003 | -0.0047 |

For those rows, the axis summary shall show **−4.67 µm minimum**, **4.00 µm maximum**, and **8.67 µm Maximum Error Measured** (about **0.0087 mm**).

## 5. Operational and migration requirements

- Deploy on a configured ERPNext Bench site using the app, not by editing ERPNext core. Use a reachable HTTPS `host_name` so printed verification URLs are usable on scanning devices. See the [test VM installation guide](test-vm-installation.md) for the exact commands and [`README.md`](../README.md#moving-an-existing-site-to-phase-1) for existing-site considerations.
- Enforce business rules on the server; Desk calculations are previews only. Maintain normal ERPNext read permissions for linked records and grant the calibration roles explicitly. Do not replace an existing competing workflow implicitly.
- Preserve historical issued and cancelled certificate numbers, QR tokens, snapshots, and legacy PDF rendering. Older upgrade steps migrate axis, Brand and reading data where possible. Pending records that still need a calibrator, axis review, Brand, or reference selection may return to Draft for review and resubmission.
- Migrate legacy axis references to name-only Calibration Masters, convert saved procedure and method text into catalog entries, and create Device Types and Models from existing certificate data. Link open records where matching legacy data exists. Do not infer master readings or units, create sales links, or rewrite issued or cancelled records with new catalog links. Review migrated names and any models with the same name but differing saved specifications.
- Number previously saved model axis rows by their original position and add the manager's **Return to Draft** action to the app workflow. Do not populate historical issuance snapshots from live master data. Review open certificates for missing master traceability or older loaded readings that need to be reloaded.
- Link legacy Model discipline and category text to their respective catalogs. Carry recorded Calibration Range and instrument specifications into missing fields on open single-axis results where the mapping is unambiguous. Do not rewrite archived PDFs or silently reassign existing readings to a different model setup.
- Do not infer instrument links from old certificates. Onboard physical instruments from known identity and calibration data, and capture prior due dates in the initial baseline when available.
- An isolated restore to Frappe 16.62.2 / ERPNext 16.62.0 was exercised on an earlier Phase 1 revision. This SRS does not claim v16 acceptance for the current baseline; rerun that verification before targeting v16.

## 6. Acceptance checklist

| Check | Expected result |
|---|---|
| Fresh install and upgrade | Workspace, workflow, roles, Company ULR fields, and all seven catalogs appear. New catalog records receive readable series IDs; existing IDs and links remain unchanged. Issued QR URLs and archived PDF content and formatting remain unchanged. |
| Draft and issuance | Both standalone and Sales Order-linked certificates can be issued. A linked order supplies and locks the Company. Future calibration dates and issue dates before calibration are rejected. First save assigns the selected series ID. The engineer cannot issue directly; a manager issues a completed record with that same printed number. |
| Device setup | A compatible model fills the header metadata and locked axis setup. Calibration Range defaults per axis and remains editable. Cancel and confirm a model switch with readings; verify cancellation preserves the old data and confirmation clears it. The A4 PDF shows the recorded axis specs independently of later catalog edits. |
| Measurements | One- and two-axis cases work, including mixed units. The sample in §4 matches and all four unit formats display correctly. Incomplete rows save only in Draft, stay out of results, and block both approval submission and issuance. |
| Master integrity | Selecting a usable master fills an empty axis automatically, never overwriting existing rows. Reject mismatched units and unavailability due to a past or missing due date. Verify combined nominal and signed self-error sums, and rejection of duplicate nominal sizes and non-direct components. |
| Master traceability | Check missing dates and certificate number, inclusive date boundaries, and a renewal or expiry between approval submission and issuance. A manager can return the certificate to Draft. Verify new PDFs retain the issued master details and historical PDFs retain their legacy layout. |
| Printed and public output | The manager downloads both PDFs. The A4 certificate uses the default or overridden Letter Head saved at issuance; later Letter Head changes do not affect it. The original QR works in a signed-out browser without showing private details. |
| Sales and cancellation | The invoice is optional; an unrelated invoice is rejected. Cancelling a linked document updates the QR to Cancelled. A simulated failure rolls back both records. |
| Instrument register | Reject a duplicate Model and serial under another Customer. Register first, verify certificate autofill and Sales Order matching, and transfer ownership without changing issued snapshots. |
| Renewal report | Verify onboarding dates drive reminders before first issue. Test all bucket boundaries, permanent baseline locking, unresolved cancellation and issued amendment handling, no duplicate instrument rows, and retired/out-for-calibration behavior. |

The current baseline passed **60 automated integration tests** on the stated v15 versions. Test-VM acceptance should also cover the full Desk workflow and actual-size sticker printing with the lab's users and printer.

## 7. Deferred and excluded

- The reference-inspired A4 format is an optional preview for layout review. The current A4 format remains the default. Both use the same issued certificate data, QR link, and download permissions. Final layout selection remains open.
- Selecting a usable Calibration Master fills an empty axis but never replaces existing readings. Model-level assignment of per-axis masters is not implemented.
- Do not require an issued certificate to create an ERPNext invoice in Phase 1.
- Direct XLSX import, accreditation marks, digital signatures, calculated uncertainty budgets, and pass/fail or conformity decisions are outside this baseline.
- Production rollout, browser acceptance on the target VM, concurrency/load acceptance, and verification of this revision on v16 remain separate activities.

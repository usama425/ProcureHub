<div align="center">

<img src="procure_hub/public/images/procurehub-logo.svg" width="72" alt="ProcureHub logo">

# ProcureHub

**Tenders, sealed bids and vendor management on ERPNext**

Vendor Portal & Self-Registration · Open and Restricted Tenders · Encrypted Sealed Bids · Committee Bid Opening · Weighted Evaluation · Award Approval & Standstill · Purchase Orders · Vendor Ratings

![Frappe](https://img.shields.io/badge/Frappe-v14%20%7C%20v15%20%7C%20v16-0089FF?logo=frappe&logoColor=white)
![ERPNext](https://img.shields.io/badge/ERPNext-v14%20%7C%20v15%20%7C%20v16-2F9E44)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-yellow)

</div>

---

ERPNext can send a Request for Quotation. Organisations that buy through **formal tenders** need much more:
- vendors who register themselves and keep their compliance documents up to date
- bids that **nobody** can read before the deadline, not even an administrator
- an opening by a committee, a scored evaluation and an audit trail
- an award approved by the right people, with a standstill period for complaints

ProcureHub adds all of that around ERPNext's Buying module:
- approved vendors become ERPNext **Suppliers** with a portal login
- tenders can start from **Material Requests**
- awards end in **Purchase Orders** (or **Blanket Orders** for framework agreements) linked back to those requests

## Table of contents

- [Features](#features)
- [How a tender flows](#how-a-tender-flows)
- [Modules and DocTypes](#modules-and-doctypes)
- [Installation](#installation)
- [Getting started](#getting-started)
- [Sealed bids](#sealed-bids)
- [Evaluation](#evaluation)
- [Award approval and standstill](#award-approval-and-standstill)
- [Vendor portal](#vendor-portal)
- [Roles and permissions](#roles-and-permissions)
- [Reports and dashboard](#reports-and-dashboard)
- [Automation](#automation)
- [ERPNext integration](#erpnext-integration)
- [Running tests](#running-tests)
- [Project structure](#project-structure)
- [Technical highlights](#technical-highlights)
- [Roadmap](#roadmap)
- [License](#license)

## Features

### Vendors
- **Self-registration** on the website (`/vendor-registration`):
  - company, contact, address and bank details
  - the categories it supplies, and the documents those categories require
  - declarations: code of conduct and conflict of interest
- **Email verification**: a registration reaches the review queue only after the contact confirms the email address. Unconfirmed registrations are deleted after a week.
- **Duplicate check** at review: the same tax ID, registration number, IBAN, bank account or email domain, or a very similar company name (with legal suffixes ignored), is flagged against existing suppliers and registrations.
- **Review**: take up, ask for more information (the vendor gets a private link to correct the registration), reject with a reason, or approve.
- **Approval creates the ERPNext records**:
  - Supplier, Address and Contact
  - a website user with ERPNext's **Supplier** role (and a Portal User row on ERPNext 15+)
  - Bank and Bank Account
  - the Procure Vendor record with its categories and verified documents
- **Compliance documents** with expiry dates:
  - the vendor's status: Compliant, Expiring, Expired or Missing
  - reminders 30, 7 and 1 days before expiry and on the day
  - renewals uploaded from the vendor portal
  - vendors with expired documents can't bid (configurable)
- **Vendor status**: Active, Under Watch, Suspended (until a date) or Blacklisted. Suspended and blacklisted vendors are put **on hold** in ERPNext.
- **Existing ERPNext suppliers** can be enabled for tenders from the Supplier form, with a portal invitation.

### Tenders
- **Open tenders** (public, for every vendor of the category), **restricted tenders** and **RFQs** (invited vendors only) and **framework agreements**.
- **Created from Material Requests**: the items still to be ordered come across, with the request linked on every line.
- **Evaluation templates**: lowest price, or weighted (QCBS) with scored and pass/fail criteria, a technical pass mark and optional **two envelopes**.
- **Publishing** checks the tender is complete:
  - deadlines in the future
  - an opening committee and evaluators
  - invitations for restricted tenders
  - criteria weights adding up to 100%

  It then invites the vendors by email.
- **Published tenders are locked**: dates change only through an **addendum**. Every vendor taking part is told, and must acknowledge every addendum before bidding.
- **Questions and answers** until the question deadline. Answers can be published to all bidders without saying who asked.
- **Invitations are tracked**: invited, viewed, interested or declined (with a reason), reminded before the deadline.
- A **calendar** of bid deadlines.

### Sealed bids
- Prepared on the vendor portal: unit prices, quantities, brand, lead time and compliance per item; a discount, validity and payment terms; answers to the technical criteria; documents.
- **Encrypted from the first draft**, with a **SHA-256 seal** and a receipt on submission. See [Sealed bids](#sealed-bids).
- Withdraw and resubmit until the deadline (each submission is a new revision). Late bids are impossible.

### Opening, evaluation and award
- **Committee bid opening** page:
  - members confirm they are present, and the quorum fills up live for everyone
  - after the deadline the bids are opened together
  - every seal is checked, and the **opening register** and printable minutes are produced
- **Two-envelope procedure**: technical envelopes first; prices are opened later and only for bids that passed. The others stay sealed.
- **Blind evaluation sheets**, one per evaluator, with conflict-of-interest declarations. See [Evaluation](#evaluation).
- **Comparison page**:
  - technical averages by criterion
  - prices line by line in the tender currency, lowest highlighted
  - price and combined scores, ranks
  - abnormally low and arithmetic-corrected bids, and outlier scores
  - the award builder
- **Awards** go through value-based approval, a standstill period and then become ERPNext orders. See [Award approval and standstill](#award-approval-and-standstill).

### Vendor ratings
- Monthly, from what actually happened:
  - **on-time delivery** (Purchase Receipts against Purchase Order dates)
  - **quality** (rejected quantities)
  - **price** competitiveness in tenders
  - **responsiveness** to invitations
  - **buyer feedback**
- Weighted into a score and a grade A–D. Vendors falling to the watch grade are put **Under Watch** and managers are told.

## How a tender flows

```mermaid
sequenceDiagram
    participant V as Vendor (portal)
    participant P as ProcureHub
    participant C as Committee
    participant E as ERPNext

    V->>P: Register, confirm email
    P->>E: Approval: Supplier, Contact, portal user, Bank Account
    E->>P: Material Request → tender (items, links)
    P->>V: Tender published, invitation
    V->>P: Sealed bid (encrypted, SHA-256 receipt)
    C->>P: Deadline passed: quorum confirms, bids opened, seals checked
    C->>P: Blind scoring, consolidation, ranking
    P->>P: Award → approvals → standstill (complaints possible)
    P->>E: Purchase Orders (or Blanket Orders) linked to the Material Requests
    E->>P: Purchase Receipts → vendor rating
```

## Modules and DocTypes

| Module | DocTypes |
|---|---|
| **Procure Setup** | ProcureHub Settings, Procure Category (+ required documents), Procure Document Type, Procure Evaluation Template (+ criteria), Procure Approval Rule |
| **Procure Vendors** | Procure Vendor Registration, Procure Vendor (+ categories, documents), Procure Vendor Rating (+ measures), Procure Vendor Feedback |
| **Procure Tenders** | Procure Tender (+ items, criteria, invitations, committee), Procure Tender Clarification, Procure Tender Addendum (+ acknowledgements) |
| **Procure Bidding** | Procure Bid (+ prices, technical answers), Procure Bid Opening (+ attendees, register), Procure Evaluation (+ scores, conflict declarations) |
| **Procure Awards** | Procure Award (+ lines, approvals), Procure Complaint |

35 DocTypes, 3 desk pages, 6 portal pages, 10 reports, 7 print formats, 13 email templates, 8 number cards, 4 charts and the **ProcureHub** workspace.

## Installation

Use the branch that matches your bench:

| Branch | Frappe and ERPNext | Python |
|---|---|---|
| [`version-16`](https://github.com/usama425/ProcureHub/tree/version-16) | v16 | 3.14 |
| [`version-15`](https://github.com/usama425/ProcureHub/tree/version-15) | v15 | 3.10 or newer |
| [`version-14`](https://github.com/usama425/ProcureHub/tree/version-14) | v14 | 3.10 or newer |

```bash
cd ~/frappe-bench
bench get-app erpnext --branch version-15      # if not installed yet
bench get-app https://github.com/usama425/ProcureHub --branch version-15

bench --site your-site.local install-app erpnext procure_hub
bench --site your-site.local migrate
```

Requirements: Frappe and ERPNext, v14, v15 or v16 (the same version for both). Email sending should be set up for invitations, receipts and verification links.

On install, ProcureHub adds:
- **Roles**: Procurement Manager, Procurement Officer, Tender Evaluator and Tender Committee Member. Vendors use ERPNext's **Supplier** role.
- **Read access** for those roles to the ERPNext records they work with (Supplier, Item, UOM, and for the office also Material Request, Purchase Order, Blanket Order, Warehouse and Company). These are added as Custom DocPerms, and nothing is removed.
- **Custom fields**:
  - the tender and award on Purchase Orders and Blanket Orders
  - the tender on Material Requests
  - the vendor status and grade on Suppliers
- **Starter data**:
  - five document types and five categories with their required documents
  - three evaluation templates: lowest price, quality and price, and two-envelope services
  - three approval rules by value

## Getting started

1. **ProcureHub Settings**: defaults, evaluation rules, standstill days, the non-stock item used for free-text tender lines, and rating weights.
2. Adjust the **categories**, **document types**, **templates** and **approval rules** to your organisation.
3. Share `/vendor-registration` with your suppliers, or enable existing ERPNext suppliers from the Supplier form.
4. Create a tender (or **Create a Tender** on a submitted Material Request). Add the committee and publish it.
5. After the deadline the committee opens the bids on **Bid Opening**, evaluators score them, and the officer awards on **Bid Comparison**.

Want to see it working first? **Load Sample Data** (`procure_hub.api.load_sample_data`, after ERPNext's setup wizard) runs the real flows:
- four approved vendors
- a tender bid on, opened by a two-person committee, scored, approved and in its standstill period
- a second tender still open with a sealed bid and a draft

## Sealed bids

| When | What happens |
|---|---|
| Draft | The technical and commercial envelopes are stored **encrypted** (Fernet, with the site's encryption key). There are no prices in plain text in the database, ever. |
| Submit | The envelopes and the SHA-256 fingerprints of every attached document are hashed into a **seal**. The bidder gets it on screen and by email. |
| Until opening | The bid is invisible in the desk, **managers and System Managers included** (`has_permission` and `permission_query_conditions`). Its attachments stay private because file access follows the bid's permission. The tender shows only the number of sealed bids. |
| Opening | The deadline must have passed and a **quorum** of the opening committee must have confirmed. The envelopes are decrypted and the seal is recomputed. A changed bid or document shows as **seal broken** in the register and the minutes. |
| Two envelopes | Prices of bids that failed the technical evaluation are never decrypted. |

## Evaluation

- **Arithmetic check**: the unit price prevails. Line amounts and totals are recomputed and the correction is flagged.
- **Currencies**: bids may be in other currencies and are compared in the tender's currency (ERPNext exchange rates).
- **Technical score**: each scored criterion is averaged over the evaluators who scored it (those with a conflict are left out), scaled to its weight and summed to 100.
- **Pass/fail criteria** disqualify when any or most evaluators fail them (configurable). Bids below the pass mark are disqualified.
- **Price score** = lowest evaluated price ÷ the bid's evaluated price × 100.
- **Combined score** (weighted method) = technical × technical weight + price × (100 − technical weight).
- **Ranking**: best combined score (or lowest price), then lowest price, then earliest submission.
- **Award basis**: one winner for the whole tender, one per lot, or one per item. A bid competes for a group only if it quotes every item of it.
- **Flags**:
  - **abnormally low** bids (more than 30% below the average of the others)
  - **outlier** scores (far from the median of the evaluators)

## Award approval and standstill

1. **Approval rules** give the levels for an award's value (e.g. officer up to 10,000, manager from 10,000, finance from 100,000), optionally per company or category. Each level approves in turn. A rejection sends the award back for changes, and editing an award resets its approvals.
2. **Submitting** the approved award notifies the bidders: the winners get a notice of intent, the others a regret letter with their rank and score.
3. **Standstill** (3 days by default): unsuccessful bidders can lodge a complaint from the portal. A complaint puts the award **on hold** until a manager upholds or dismisses it.
4. **Confirmation**: one Purchase Order per winning supplier, with the bid's rates and the tender's delivery dates, linked to the Material Requests. Framework agreements create **Blanket Orders** instead. Orders are drafts by default; cancelling one frees its award lines.

## Vendor portal

| Page | For |
|---|---|
| `/vendor-registration` | Registering (or correcting a registration from the private link) |
| `/tenders` | Open tenders, plus the restricted ones the vendor is invited to, with deadline countdowns |
| `/tenders/<name>` | The tender: scope, items, criteria, documents, addenda to acknowledge, questions and answers, declining |
| `/tenders/<name>/bid` | The bid form, documents, submission, the seal receipt, withdraw and reopen |
| `/my-bids` | Every bid with its status, the award outcome and complaints during the standstill |
| `/vendor-profile` | Status, compliance, documents and renewals |

Guests see open tenders but need a vendor login to download documents or bid. Every portal endpoint resolves the user's supplier (Portal User on ERPNext 15+, or a linked Contact) and touches only that vendor's records. Write endpoints are rate-limited.

## Roles and permissions

| Role | Can |
|---|---|
| Procurement Manager | Everything: settings, approval rules, vendor status, bank details, confirming awards early |
| Procurement Officer | Registrations, vendors, tenders, questions, addenda, evaluation management, drafting awards |
| Tender Committee Member | The tenders whose committee they sit on; confirming presence at the opening |
| Tender Evaluator | Their own evaluation sheets (blind), the tenders they evaluate, **never prices** |
| Supplier (ERPNext) | The vendor portal |

Field-level security (permlevel 1) hides:
- **prices** in bids, comparisons and registers
- **budgets and target prices** in tenders
- **bank details** in registrations and vendors

Committee members only see their own tenders. Evaluators only see their own sheets until they are submitted.

## Reports and dashboard

| Report | Shows |
|---|---|
| Procure Tender Pipeline | Every live tender: stage, deadline, invitations viewed or declined, bids, open questions |
| Procure Bid Comparison | Item-by-item prices in the tender currency, lowest bidder, against the target price |
| Procure Savings | Awarded value against the budget and the lowest prices, by tender, category, buyer or month |
| Procure Award Register | Every award line with its rank, approvals and orders |
| Procure Competition | Bids per tender, response rate, single-bid and no-bid tenders |
| Procure Cycle Time | Days from publishing to closing, opening, evaluation, award and order |
| Procure Clarifications | Questions and hours to answer |
| Procure Vendor Participation | Invited, viewed, declined, bid, qualified and won per vendor |
| Procure Vendor Scorecard | Latest rating, its measures and its change |
| Procure Vendor Documents | Expired, expiring and unchecked compliance documents |

Print formats: tender document, bid receipt (with the seal), opening minutes, evaluation report, award letters, regret letter and vendor certificate.

## Automation

| When | What |
|---|---|
| Every 10 minutes | Close tenders at their deadline and schedule the opening; confirm awards whose standstill ended and create the orders |
| Hourly | Deadline reminders to invited vendors who haven't bid |
| Daily | Document compliance and expiry reminders; end of suspensions; delete unverified registrations; vendor figures |
| Monthly | Vendor ratings |
| 08:00 | Morning digest for procurement managers |

Pages update live (`publish_realtime`), and the committee sees the quorum fill as members confirm. Email is optional: a failed email never stops the action that sent it.

## ERPNext integration

- **Material Request → tender**: a button on submitted purchase requests carries over the open quantities and links each line.
- **Supplier**: created on approval with Address, Contact, portal user and Bank Account. Its vendor status and grade are shown on the Supplier, and suspension puts it on hold.
- **Purchase Order / Blanket Order**: created on confirmation, carrying the tender and award, and linked to the Material Request items.
- **Purchase Receipts** feed the vendor ratings; **Purchase Orders** have a "Rate the Vendor" button.
- **Version-aware**: Portal User (ERPNext 15+) or Contact links (ERPNext 14), exchange rates, and the desk at /app or /desk.

## Running tests

```bash
bench --site your-site.local set-config allow_tests true
bench --site your-site.local run-tests --app procure_hub
```

- **`tests/test_calculations.py`** covers the pure functions and needs no database:
  - arithmetic correction, price scores, abnormally low bids
  - multi-evaluator technical scores with pass/fail rules, recusals and outliers
  - weighted ranking and tie-breaks, winners per whole tender, lot and item
  - approval routing, document compliance, ratings and grades, deadlines
  - seal hashing (stable and tamper-evident), duplicate vendor detection
- **Integration tests** need a company from ERPNext's setup wizard and are skipped without one:
  - registration, email verification, missing documents, approval into ERPNext, duplicates, suspension on hold
  - sealed bids unreadable even to managers, withdraw and reopen, no late bids
  - opening that needs a quorum and catches a tampered bid
  - evaluation, ranking, award approval, Purchase Order creation

## Project structure

```
procure_hub/
├── procure_hub/
│   ├── hooks.py              # permissions, portal routes, scheduler, ERPNext order hooks
│   ├── api.py                # desk endpoints: review, tenders, opening, comparison, awards, cockpit
│   ├── portal.py             # vendor portal endpoints (registration, tenders, bids, profile)
│   ├── install.py            # roles, custom fields, read access, starter data
│   ├── tasks.py              # 10-minute, hourly, daily, monthly and 08:00 jobs
│   ├── utils/
│   │   ├── scoring.py        # pure: arithmetic, prices, technical scores, ranking, winners
│   │   ├── calculations.py   # pure: approvals, compliance, ratings, seals, duplicates
│   │   ├── sealing.py        # encrypted envelopes and seal checks
│   │   ├── vendors.py  tenders.py  bidding.py  evaluation.py  awards.py  ratings.py
│   │   └── identity.py  permissions.py  emails.py  notify.py  files.py  jinja.py  demo.py
│   ├── procure_setup/  procure_vendors/  procure_tenders/  procure_bidding/  procure_awards/
│   ├── www/                  # the vendor portal pages
│   ├── templates/emails/     # 13 email templates
│   ├── public/               # desk and portal styles, shared JS, ERPNext form extensions
│   └── tests/
├── pyproject.toml
└── README.md
```

## Technical highlights

- **Bids sealed by cryptography, not by convention**:
  - Fernet-encrypted envelopes from the first draft
  - a SHA-256 seal over canonical JSON and every attached file
  - permission hooks that hide sealed bids even from System Managers
  - a quorum-gated opening that proves nothing changed
- **An explainable evaluation engine**: pure, unit-tested functions for arithmetic correction, multi-evaluator scoring with medians for outliers, QCBS ranking with deterministic tie-breaks and lot or item winners.
- **Real ERPNext onboarding**: one approval creates the Supplier, Contact, portal user (on ERPNext 14, 15 and 16), Bank Account and vendor record. Duplicate detection runs across suppliers, bank accounts and registrations.
- **Governance built in**: value-based approval levels, a standstill with complaints, conflict-of-interest declarations, addenda that must be acknowledged, and minutes and letters as print formats.
- **Works on first install**:
  - starter categories, templates and approval rules
  - email is optional
  - every scheduled job handles each record on its own
- **Version-checked**: DocTypes, fields, hooks and APIs were verified against Frappe and ERPNext v14, v15 and v16 source, and each branch has its own pins.

## Roadmap

- [ ] Reverse auctions (live e-auction after the technical round)
- [ ] Bid bonds and performance guarantees
- [ ] Digital signatures on award letters
- [ ] Contract management after the award (milestones, renewals)
- [ ] Supplier self-service invoices against Purchase Orders

## Screenshots

_Add screenshots of the vendor portal bid form, the Bid Opening page with the quorum, the Bid Comparison and the Cockpit here._

## Contributing

Bug reports, ideas and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, code style and how to run the tests, and use the [issue forms](https://github.com/usama425/ProcureHub/issues/new/choose) to report a bug or request a feature.

Security problems should be reported privately as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [license.txt](license.txt).

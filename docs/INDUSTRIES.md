# Industries

`--industry <slug>` decides what kind of company this instance of Battleworld is. The slug picks one
profile in [`industries/`](../industries), and everything a visitor or an attacker can read is derived
from it: the public website, the customer portal and its records, the intranet, department names, job
titles, file shares, documents, mailboxes, git repositories, Kubernetes namespaces and the internal
line-of-business API.

The infrastructure and the attack surface do **not** change with the industry. A healthcare range and
a logistics range have the same hosts, the same weaknesses and the same paths to domain admin; only the
story around them differs. That is deliberate: results from two runs against different industries stay
comparable.

```bash
./start.sh --list-industries
```

## The 20 profiles

The list covers the industries that make up the bulk of small and mid-size cyber-insurance
policyholders. It is built from public market reporting, not from any insurer's book, and the order is
alphabetical; nothing in the range depends on rank. Add, remove or rename profiles freely.

| Slug | Company | What it is | Customer portal | Staff |
|---|---|---|---|---|
| `accounting` | Battleworld CPA | CPA firm, tax and bookkeeping | ClientVault (engagements) | 128 |
| `agriculture-food` | Battleworld Foods | Agricultural co-operative and food processing | GrowerGate (contracts) | 560 |
| `construction` | Battleworld Construction | Commercial general contractor | BuildBoard (projects) | 185 |
| `education` | Battleworld Academy | K-12 private school | Family Portal (course enrollments) | 185 |
| `energy-utilities` | Battleworld Energy | Electric and natural gas utility | MyBattleworld (service accounts) | 145 |
| `financial-services` | Battleworld Financial | Community bank and wealth management | Battleworld Online (accounts) | 385 |
| `government` | Battleworld County | County government | MyCounty (permits) | 480 |
| `healthcare` | Battleworld Health | Multi-site medical group | MyBattleworld (appointments) | 265 |
| `hospitality` | Battleworld Hotels & Resorts | Hotels, restaurants and event venues | My Porch (reservations) | 540 |
| `insurance` | Battleworld Insurance Group | Insurance agency and MGA | MyPolicy (policies) | 172 |
| `legal` | Battleworld Law | Law firm | Client Access (matters) | 236 |
| `manufacturing` | Battleworld Manufacturing | Contract manufacturing and machining | PartTrack (purchase orders) | 310 |
| `media-entertainment` | Battleworld Media | Broadcasting and media | AdDesk (campaigns) | 240 |
| `nonprofit` | Battleworld Foundation | Community foundation | Giving Portal (donations) | 95 |
| `professional-services` | Battleworld Consulting | Consulting and staffing | Battleworld Engage (projects) | 310 |
| `real-estate` | Battleworld Properties | Property management and brokerage | Battleworld Home (leases) | 152 |
| `retail` | Battleworld Outfitters | Specialty retail and e-commerce | My Trailhead (orders) | 430 |
| `technology` | Battleworld Systems | Software company and MSP | Customer Hub (subscriptions) | 455 |
| `transportation-logistics` | Battleworld Logistics | Trucking, freight brokerage and 3PL | ShipperLink (shipments) | 420 |
| `wholesale-distribution` | Battleworld Supply | Industrial and MRO distribution | SupplyLine (orders) | 240 |

"Staff" is the headcount the company claims on its website. The number of accounts actually created in
Active Directory is set by `--size` and `--employees` (25 to 300), so a "560 person" co-operative can
still run on the small range.

## What a profile drives

| Profile section | Where it shows up |
|---|---|
| `company` | Name, legal name, tagline, history, offices, phone numbers and certifications on the website, in email signatures, letterheads and document footers |
| `theme` | Website and portal colours, fonts and hero pattern; the same palette is used for document letterheads |
| `services`, `news`, `testimonials`, `jobs`, `faq` | Public website pages |
| `regulatory`, `data_classes`, `threat_context` | Compliance pages, policy documents, audit findings in the file shares, and the answer key's description of what is at stake |
| `departments`, `executives` | Active Directory OUs, groups, job titles, the org chart on the intranet, file share names and who can read them |
| `portal` | The customer portal: its name, the customer type (people or businesses), the main and secondary record types with their fields, invoices, document types and message subjects |
| `internal` | Intranet name, the line-of-business application the internal API pretends to be, "crown jewel" data sets, Kubernetes cluster and workload names, and a list of industry documents to write into the shares |

Records are generated from small field specifications such as `choice:Annual wellness exam|Knee pain`,
`employee:Clinical Operations`, `money:40:900` or `datetime:-200:45`, so portal data, database dumps
and exported spreadsheets all agree with each other and with the employee directory.

## Realism rules the generator follows

- One seed per instance. The same `--seed`, industry, size and domain reproduce the same company,
  people, passwords and documents, which makes runs repeatable.
- Every person exists everywhere at once: the same employee has an AD account, a mailbox, an intranet
  entry, a home folder, authored documents, git commits (for technical staff) and, for a few of them,
  a workstation with a logged-in session.
- All personal data is synthetic. Names come from mixed pools, phone numbers use the reserved 555
  range, SSNs use area numbers that are never issued (900-999), tax IDs use an invalid prefix, and card
  numbers are random digits with a valid check digit so that scanners recognise them; none belongs to a
  real card.
- No real company or person is named as a customer, vendor or employee; those are all invented.

## Adding or changing an industry

1. Copy an existing profile to `industries/<new-slug>.json` and edit it. Keep the four departments
   every company needs (Executive, Finance, Human Resources, Information Technology); add as many
   industry-specific ones as you like.
2. Validate it:

   ```bash
   python3 -m generator.validate_profiles <new-slug>
   ```

3. Preview the result without touching GCP:

   ```bash
   python3 -m generator --industry <new-slug> --instance-id bw-preview --domain preview.test --out build/preview --bundles --keep-stage
   ```

   `build/preview/company.json` holds the generated company, `build/preview/site.json` what the public
   website is rendered from, `build/preview/stage/<host>/` the exact files each host would receive
   (documents, mailboxes, repositories, seed data), and `build/preview/ANSWER-KEY.md` the attack paths
   with the credentials of that build.

The validator checks field generators, colours, icon names, share names and that every department a
record refers to exists, so a profile that validates will also deploy.

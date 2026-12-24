"""Builds the two synthetic demo document collections (and the v2 HR set used for regression mode).

The text below was LLM-synthesised from the prompts in demos/*/synthesis_prompt.md and is committed
verbatim so the demos are reproducible. All organisations, people, part numbers and prices are fictional.
Run:  python scripts/build_demo_documents.py
"""

from __future__ import annotations

import csv
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import docx
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table

ROOT = Path(__file__).resolve().parents[1]
FOOTER = "Synthetic document created for the ANCHORTY demonstration. All names and figures are fictional."



class _Flow(HTMLParser):
    """The few HTML tags used below, as page elements. The committed PDFs were made with an earlier writer; the text is the same."""

    STYLES = {
        "p": ParagraphStyle("p", fontName="Helvetica", fontSize=10.5, leading=15, spaceBefore=3, spaceAfter=5),
        "h1": ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=22, spaceAfter=2),
        "h2": ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=12.5, leading=17, spaceBefore=12, spaceAfter=3),
        "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8.5, leading=12, textColor=colors.grey),
        "td": ParagraphStyle("td", fontName="Helvetica", fontSize=9.5, leading=12),
        "th": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=9.5, leading=12),
    }

    def __init__(self) -> None:
        super().__init__()
        self.out: list = []
        self._text, self._style, self._rows = "", "p", []

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "table":
            self._rows = []
        elif tag == "tr":
            self._rows.append([])
        elif tag in self.STYLES:
            self._text, self._style = "", "small" if attrs else tag

    def handle_data(self, data: str) -> None:
        self._text += data

    def handle_endtag(self, tag: str) -> None:
        if tag == "table":
            self.out.append(Table(self._rows, hAlign="LEFT", style=[("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        elif tag in self.STYLES:
            block = Paragraph(escape(" ".join(self._text.split())), self.STYLES[self._style])
            (self._rows[-1] if tag in ("td", "th") else self.out).append(block)


def write_pdf(path: Path, html_body: str) -> None:
    flow = _Flow()
    flow.feed(f"{html_body}<p class='foot'>{FOOTER}</p>")
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=56, rightMargin=56, topMargin=56, bottomMargin=56).build(flow.out)


def write_docx(path: Path, title: str, meta: str, blocks: list[tuple[str, object]]) -> None:
    d = docx.Document()
    d.add_heading(title, level=0)
    d.add_paragraph(meta)
    for kind, content in blocks:
        if kind == "h":
            d.add_heading(str(content), level=1)
        elif kind == "p":
            d.add_paragraph(str(content))
        elif kind == "table":
            rows = content  # type: ignore[assignment]
            t = d.add_table(rows=len(rows), cols=len(rows[0]))
            t.style = "Table Grid"
            for i, row in enumerate(rows):
                for j, cell in enumerate(row):
                    t.cell(i, j).text = str(cell)
    d.add_paragraph(FOOTER)
    d.save(str(path))


# ------------------------------------------------------------------------------------------------ HR
def leave_policy(version: str = "3.2", annual: int = 24, carry: int = 5, carry_deadline: str = "31 March", effective: str = "1 January 2026") -> str:
    return f"""
<h1>Leave Policy for Shore Staff</h1>
<p class="meta">Meridian Fleet Services · Policy HR-POL-004 · Version {version} · Effective {effective} · Owner: Group Human Resources</p>
<h2>1. Purpose and scope</h2>
<p>This policy sets out the leave entitlements of shore-based employees of Meridian Fleet Services in the Singapore, Mumbai and Rotterdam offices.
It applies to all permanent and fixed-term shore staff. Seafarers serving on managed vessels are not covered by this policy; their leave is governed
by the applicable Collective Bargaining Agreement.</p>
<h2>2. Annual leave</h2>
<p>Shore staff are entitled to {annual} working days of paid annual leave per calendar year. Leave accrues at 2 working days per completed month of service.
Employees who have completed five or more years of continuous service receive 2 additional days of annual leave per year.</p>
<p>During the first six months of employment (the probation period) an employee may take a maximum of 5 days of annual leave.</p>
<p>Requests for 3 or more consecutive days must be submitted through the HR portal at least 14 calendar days in advance. Requests for 1 or 2 days
require 2 working days' notice. Line managers must approve or decline a request within 3 working days.</p>
<h2>3. Carry forward and encashment</h2>
<p>Up to {carry} unused days of annual leave may be carried forward into the next calendar year. Carried-forward days must be used by {carry_deadline};
any carried-forward days not used by that date are forfeited. Annual leave cannot be exchanged for cash, except that accrued and unused leave is paid
out at the basic daily rate when employment ends.</p>
<h2>4. Sick leave</h2>
<p>Shore staff are entitled to 14 days of paid sick leave per calendar year. A medical certificate is required for absences of more than 2 consecutive days,
and for any sick day taken immediately before or after a public holiday. Employees must inform their line manager before 10:00 on the first day of absence.</p>
<p>Hospitalisation leave of up to 60 days per calendar year is available when an employee is admitted to hospital; the 14 days of sick leave form part of
this 60-day limit.</p>
<h2>5. Parental leave</h2>
<p>Maternity leave: 16 weeks of paid leave for employees with at least 6 months of continuous service. Paternity leave: 10 working days of paid leave, to be taken
within 6 months of the child's birth. Adoption leave: 8 weeks of paid leave for the primary caregiver of an adopted child under 12 months old.</p>
<h2>6. Compassionate and marriage leave</h2>
<p>Compassionate leave of 3 working days is granted on the death of a spouse, child, parent or sibling, and 1 working day on the death of a grandparent or
parent-in-law. Marriage leave of 3 working days is granted once during employment.</p>
<h2>7. Unpaid leave</h2>
<p>Unpaid leave of up to 30 calendar days per year may be granted with the approval of the department head. Annual leave does not accrue during unpaid leave.</p>
<h2>8. Public holidays</h2>
<p>Public holidays follow the calendar of each office location, which Group HR publishes every December for the following year.</p>
<h2>9. Questions</h2>
<p>Questions about this policy should be sent to the HR helpdesk at hr.helpdesk@meridian-fleet.example.</p>
"""


BENEFITS = """
<h1>Employee Benefits Handbook</h1>
<p class="meta">Meridian Fleet Services · 2024 Edition · Applies to shore staff</p>
<p>This handbook summarises the benefits available to shore-based employees. Where this handbook and a current HR policy differ, the policy prevails.</p>
<h2>Allowances</h2>
<table><tr><th>Benefit</th><th>Amount</th><th>Eligibility</th></tr>
<tr><td>Meal allowance</td><td>USD 12 per office working day</td><td>All shore staff</td></tr>
<tr><td>Transport allowance</td><td>USD 150 per month</td><td>Grades G1 to G3</td></tr>
<tr><td>Mobile phone reimbursement</td><td>Up to USD 40 per month</td><td>Staff required to be on call</td></tr>
<tr><td>Gym and wellness subsidy</td><td>50% of membership, up to USD 60 per month</td><td>All shore staff after probation</td></tr></table>
<h2>Learning and development</h2>
<p>Each employee may claim up to USD 1,500 per calendar year for approved training courses and professional certifications. In addition, up to 5 days of
paid study leave per year may be granted for examinations.</p>
<h2>Retirement savings</h2>
<p>The company contributes 8% of basic monthly salary to the employee's provident fund account. Employee contributions follow local statutory rules.</p>
<h2>Medical and dental insurance</h2>
<p>Group medical and dental insurance is provided through the company's insurer. Coverage limits, claims procedures and the list of network hospitals are set
out in the insurer's Plan Document, which is issued separately and is not part of this handbook.</p>
<h2>Long service awards</h2>
<p>Employees receive a long service award of USD 500 on completing 5 years of service and USD 1,500 on completing 10 years of service.</p>
<h2>Leave at a glance (2024)</h2>
<table><tr><th>Leave type</th><th>Entitlement</th></tr>
<tr><td>Annual leave</td><td>22 working days per year</td></tr>
<tr><td>Sick leave</td><td>14 days per year</td></tr>
<tr><td>Paternity leave</td><td>10 working days</td></tr></table>
"""

PAYROLL_BLOCKS: list[tuple[str, object]] = [
    ("h", "1. Pay cycle"),
    ("p", "Salaries are paid monthly. Net salary is credited to the employee's nominated bank account on the 25th of each month. If the 25th falls on a weekend "
          "or public holiday, salary is credited on the preceding working day."),
    ("p", "Payslips are published on the HR portal by the 23rd of each month. Payroll queries must be raised with the payroll team within 30 days of the payslip date."),
    ("h", "2. Overtime"),
    ("p", "Employees in grades G1 to G4 are eligible for overtime pay. Overtime must be approved in advance by the line manager. Weekday overtime is paid at 1.5 times "
          "the hourly basic rate; overtime on rest days and public holidays is paid at 2 times the hourly basic rate. Overtime is capped at 40 hours per month."),
    ("table", [["Grade", "Overtime eligible", "Hourly basic rate basis"], ["G1-G4", "Yes", "Monthly basic salary / 173"], ["G5 and above", "No", "Not applicable"]]),
    ("h", "3. Salary advance"),
    ("p", "An employee may request one salary advance per calendar year of up to 50% of monthly basic salary, using form HR-F-07. The advance is recovered from "
          "salary over a maximum of 3 months."),
    ("h", "4. Annual salary review"),
    ("p", "Salaries are reviewed once a year in April. Increments are based on the employee's performance rating and take effect from 1 April."),
    ("h", "5. Changes to bank details"),
    ("p", "Changes to bank account details must be submitted on form HR-F-03. Changes received by the 10th of the month apply to that month's salary; later changes "
          "apply from the following month."),
    ("h", "6. Expense reimbursement"),
    ("p", "Business expense claims must be submitted within 60 days of the expense date with original receipts. Approved claims are reimbursed with the next salary payment."),
    ("h", "7. Final settlement"),
    ("p", "When employment ends, the final settlement - including salary to the last working day and any unused annual leave - is paid within 30 days of the last working day."),
]


# ------------------------------------------------------------------------------------------------ procurement
CATALOGUE_HEADER = ["part_number", "description", "category", "equipment", "unit", "unit_price_usd", "lead_time_days", "stock_singapore",
                    "stock_rotterdam", "preferred_supplier", "criticality"]
CATALOGUE = [
    ["ME-INJ-0412", "Fuel injector nozzle, main engine", "Fuel system", "Main engine (2-stroke)", "piece", 420, 21, 4, 2, "Kestrel Marine Supply", "A"],
    ["AE-INJ-1107", "Fuel injector nozzle, auxiliary engine", "Fuel system", "Auxiliary engine (4-stroke)", "piece", 185, 14, 10, 6, "Harbourline Ship Stores", "A"],
    ["ME-FIL-2201", "Fuel oil filter element, 25 micron", "Filtration", "Main engine (2-stroke)", "piece", 64, 7, 30, 18, "Harbourline Ship Stores", "B"],
    ["ME-FIL-2202", "Fuel oil filter element, 10 micron", "Filtration", "Main engine (2-stroke)", "piece", 71, 7, 24, 12, "Harbourline Ship Stores", "B"],
    ["ME-FIL-2210", "Lube oil filter cartridge, automatic filter", "Filtration", "Main engine (2-stroke)", "piece", 118, 10, 12, 8, "Kestrel Marine Supply", "B"],
    ["ME-PST-0101", "Piston ring set, main engine", "Cylinder unit", "Main engine (2-stroke)", "set", 2950, 45, 1, 1, "Kestrel Marine Supply", "A"],
    ["ME-CYL-0105", "Cylinder liner O-ring kit", "Cylinder unit", "Main engine (2-stroke)", "kit", 310, 21, 3, 2, "Kestrel Marine Supply", "A"],
    ["ME-EXV-0330", "Exhaust valve spindle", "Exhaust", "Main engine (2-stroke)", "piece", 6800, 60, 0, 1, "Kestrel Marine Supply", "A"],
    ["ME-EXV-0331", "Exhaust valve seat", "Exhaust", "Main engine (2-stroke)", "piece", 2400, 45, 1, 0, "Kestrel Marine Supply", "A"],
    ["ME-TC-0501", "Turbocharger bearing kit", "Turbocharger", "Main engine (2-stroke)", "kit", 4150, 35, 1, 1, "Kestrel Marine Supply", "A"],
    ["AE-PST-1201", "Piston ring set, auxiliary engine", "Cylinder unit", "Auxiliary engine (4-stroke)", "set", 640, 21, 4, 3, "Harbourline Ship Stores", "A"],
    ["AE-GSK-1220", "Cylinder head gasket, auxiliary engine", "Cylinder unit", "Auxiliary engine (4-stroke)", "piece", 95, 10, 16, 10, "Harbourline Ship Stores", "B"],
    ["AE-WP-1305", "Jacket cooling water pump impeller", "Cooling", "Auxiliary engine (4-stroke)", "piece", 260, 14, 5, 2, "Harbourline Ship Stores", "B"],
    ["AE-THM-1310", "Thermostat element, 75 degrees C", "Cooling", "Auxiliary engine (4-stroke)", "piece", 88, 10, 8, 4, "Harbourline Ship Stores", "B"],
    ["AE-THM-1311", "Thermostat element, 82 degrees C", "Cooling", "Auxiliary engine (4-stroke)", "piece", 91, 10, 6, 6, "Harbourline Ship Stores", "B"],
    ["PU-BWL-4001", "Separator bowl disc set", "Separator", "Fuel oil purifier", "set", 1850, 28, 1, 1, "Kestrel Marine Supply", "A"],
    ["PU-SEL-4010", "Purifier major overhaul seal kit", "Separator", "Fuel oil purifier", "kit", 420, 14, 4, 2, "Kestrel Marine Supply", "B"],
    ["PU-SEL-4011", "Purifier minor service seal kit", "Separator", "Fuel oil purifier", "kit", 160, 14, 7, 4, "Kestrel Marine Supply", "B"],
    ["PU-GVT-4020", "Gravity disc, 82 mm", "Separator", "Fuel oil purifier", "piece", 55, 7, 6, 3, "Harbourline Ship Stores", "C"],
    ["AC-VLV-5101", "Compressor valve assembly, 1st stage", "Valves", "Main air compressor", "piece", 540, 14, 3, 2, "Harbourline Ship Stores", "A"],
    ["AC-VLV-5102", "Compressor valve assembly, 2nd stage", "Valves", "Main air compressor", "piece", 575, 14, 2, 2, "Harbourline Ship Stores", "A"],
    ["AC-PST-5110", "Compressor piston ring set", "Cylinder unit", "Main air compressor", "set", 230, 14, 4, 3, "Harbourline Ship Stores", "B"],
    ["AC-FLT-5120", "Compressor air intake filter", "Filtration", "Main air compressor", "piece", 42, 5, 20, 10, "Harbourline Ship Stores", "C"],
    ["BP-IMP-6001", "Bilge pump impeller, bronze", "Pumps", "Bilge pump (centrifugal)", "piece", 340, 21, 2, 2, "Kestrel Marine Supply", "A"],
    ["BP-MS-6005", "Bilge pump mechanical seal", "Pumps", "Bilge pump (centrifugal)", "piece", 210, 14, 3, 3, "Kestrel Marine Supply", "A"],
    ["BL-IMP-6101", "Ballast pump impeller, stainless", "Pumps", "Ballast pump (centrifugal)", "piece", 720, 28, 1, 1, "Kestrel Marine Supply", "A"],
    ["BL-MS-6105", "Ballast pump mechanical seal", "Pumps", "Ballast pump (centrifugal)", "piece", 260, 14, 2, 2, "Kestrel Marine Supply", "A"],
    ["SG-SEL-7001", "Steering gear ram seal kit", "Hydraulics", "Steering gear (electro-hydraulic)", "kit", 890, 30, 1, 1, "Kestrel Marine Supply", "A"],
    ["SG-FLT-7010", "Steering gear hydraulic oil filter", "Filtration", "Steering gear (electro-hydraulic)", "piece", 76, 7, 8, 6, "Harbourline Ship Stores", "B"],
    ["SG-PMP-7020", "Steering gear hydraulic pump cartridge", "Hydraulics", "Steering gear (electro-hydraulic)", "piece", 3300, 40, 0, 1, "Kestrel Marine Supply", "A"],
    ["BO-NOZ-8001", "Boiler burner nozzle", "Combustion", "Auxiliary boiler", "piece", 145, 10, 6, 4, "Harbourline Ship Stores", "A"],
    ["BO-IGN-8005", "Boiler ignition electrode", "Combustion", "Auxiliary boiler", "piece", 62, 7, 10, 6, "Harbourline Ship Stores", "B"],
    ["BO-GLS-8010", "Boiler water level gauge glass", "Instrumentation", "Auxiliary boiler", "piece", 48, 7, 12, 8, "Harbourline Ship Stores", "B"],
    ["FW-MEM-8501", "Fresh water generator evaporator plate gasket set", "Heat exchange", "Fresh water generator", "set", 980, 30, 1, 1, "Kestrel Marine Supply", "B"],
    ["FW-EJP-8510", "Fresh water generator ejector pump seal", "Pumps", "Fresh water generator", "piece", 175, 14, 3, 2, "Kestrel Marine Supply", "B"],
    ["ST-MBR-9001", "Sewage treatment plant aeration diffuser", "Environmental", "Sewage treatment plant", "piece", 120, 14, 4, 2, "Harbourline Ship Stores", "C"],
    ["ST-UV-9010", "Sewage treatment UV lamp", "Environmental", "Sewage treatment plant", "piece", 210, 14, 3, 3, "Harbourline Ship Stores", "B"],
    ["OW-FLT-9101", "Oily water separator coalescer element", "Environmental", "Oily water separator (15 ppm)", "piece", 390, 21, 2, 2, "Kestrel Marine Supply", "A"],
    ["OW-SEN-9110", "Oil content meter sensor cell", "Instrumentation", "Oily water separator (15 ppm)", "piece", 1450, 30, 1, 0, "Kestrel Marine Supply", "A"],
    ["EL-AVR-9501", "Generator automatic voltage regulator", "Electrical", "Main switchboard / generators", "piece", 1250, 30, 1, 1, "Kestrel Marine Supply", "A"],
    ["EL-BRK-9510", "Air circuit breaker trip unit", "Electrical", "Main switchboard / generators", "piece", 2100, 45, 0, 1, "Kestrel Marine Supply", "A"],
    ["EL-LMP-9520", "Navigation light LED lamp, masthead", "Electrical", "Navigation lights", "piece", 85, 7, 10, 6, "Harbourline Ship Stores", "A"],
    ["DK-WIR-9601", "Mooring wire rope, 36 mm, per metre", "Deck", "Mooring equipment", "metre", 19, 21, 400, 220, "Harbourline Ship Stores", "B"],
    ["DK-BRK-9610", "Windlass brake lining set", "Deck", "Anchor windlass", "set", 680, 28, 1, 1, "Kestrel Marine Supply", "A"],
    ["SF-LJ-9701", "Lifejacket, SOLAS approved, adult", "Safety", "Life-saving appliances", "piece", 58, 7, 40, 30, "Harbourline Ship Stores", "A"],
    ["SF-EXT-9710", "Portable CO2 extinguisher, 5 kg", "Safety", "Fire-fighting equipment", "piece", 140, 10, 12, 8, "Harbourline Ship Stores", "A"],
]

KESTREL = """
<h1>Kestrel Marine Supply Ltd - Supplier Profile and Commercial Terms</h1>
<p class="meta">Approved vendor since 2019 · Head office: Rotterdam, the Netherlands · Document reviewed: February 2026</p>
<h2>Company overview</h2>
<p>Kestrel Marine Supply Ltd supplies genuine and approved-equivalent spare parts for two-stroke main engines, separators, pumps, steering gear and
electrical systems. It delivers to Rotterdam, Antwerp and Hamburg from its Rotterdam warehouse, and to Singapore through a forwarding partner.
Kestrel is certified to ISO 9001:2015 and supplies class-approved parts with manufacturer certificates on request.</p>
<h2>Commercial terms</h2>
<p>Payment terms are net 45 days from the invoice date. The minimum order value is USD 500 per purchase order. A volume discount of 5% applies to orders
above USD 10,000, and 8% to orders above USD 25,000. Discounts are applied to the order total before freight.</p>
<p>Standard delivery within the quoted lead time is free of charge to Rotterdam, Antwerp and Hamburg. Express delivery (dispatch within 48 hours) carries a
surcharge of 12% of the order value. Deliveries to Singapore are charged at cost by the forwarding partner.</p>
<h2>Warranty and returns</h2>
<p>Parts carry a warranty of 12 months from installation or 18 months from delivery, whichever comes first. Unused parts in original packaging may be returned
within 30 days of delivery; a restocking fee of 15% applies to returns that are not caused by a supplier error.</p>
<h2>2026 price adjustments</h2>
<p>Following a manufacturer price increase, the price of fuel injector nozzle ME-INJ-0412 for the main engine is USD 455 per piece from 1 March 2026.
The exhaust valve spindle ME-EXV-0330 now has a lead time of 75 days because of foundry capacity constraints. All other catalogue prices remain unchanged.</p>
<h2>Contacts</h2>
<p>Orders: orders@kestrel-marine.example · Technical queries: tech@kestrel-marine.example · Account manager: Ms. Ilse Vermeer.</p>
"""

HARBOURLINE = """
<h1>Harbourline Ship Stores Pte. Ltd. - Supplier Terms</h1>
<p class="meta">Approved vendor since 2021 · Singapore · Terms valid from 1 January 2026</p>
<h2>About Harbourline</h2>
<p>Harbourline Ship Stores supplies filters, auxiliary engine parts, compressor parts, boiler consumables, deck stores and safety equipment from its
warehouse in Singapore. It is a member of the regional ship suppliers' association and holds ISO 9001:2015 certification.</p>
<h2>Payment and pricing</h2>
<p>Payment terms are net 30 days. An early payment discount of 2% is offered when an invoice is paid within 10 days. Prices are quoted in US dollars and are
fixed for the calendar year unless a raw-material surcharge is announced with 30 days' notice.</p>
<h2>Delivery</h2>
<p>Delivery to vessels at Singapore anchorage is made by delivery boat at USD 180 per delivery. Deliveries to vessels alongside in Singapore port are free of
charge for orders above USD 1,000. Orders confirmed before 12:00 are dispatched the next working day when the items are in stock.</p>
<p>Compressor valve assemblies (AC-VLV-5101 and AC-VLV-5102) are made to order and have a lead time of 21 days.</p>
<h2>Warranty and returns</h2>
<p>Harbourline provides a 6-month warranty on all parts from the date of delivery. Unopened items may be returned within 14 days without a restocking fee.</p>
<h2>Contacts</h2>
<p>Sales desk: sales@harbourline.example · 24-hour vessel supply line for urgent orders · Account manager: Mr. Daniel Tan.</p>
"""

PROCUREMENT_BLOCKS: list[tuple[str, object]] = [
    ("h", "1. Purpose"),
    ("p", "This procedure governs the purchase of spare parts and stores for vessels managed by Meridian Fleet Services. It applies to all procurement staff and "
          "technical superintendents."),
    ("h", "2. Approval limits"),
    ("table", [["Purchase order value (USD)", "Approver"], ["Up to 5,000", "Purchase officer"], ["5,001 to 25,000", "Technical superintendent"],
               ["Above 25,000", "Fleet director"]]),
    ("h", "3. Quotations"),
    ("p", "Three competitive quotations are required for any order above USD 10,000. A single-source purchase above this value requires a written justification on "
          "form PR-07 approved by the technical superintendent."),
    ("h", "4. Approved vendors"),
    ("p", "Purchases may only be placed with suppliers on the Approved Vendor List. The preferred supplier shown in the spares catalogue should be asked first. "
          "Adding a new vendor requires a vendor assessment by the quality department."),
    ("h", "5. Critical spares"),
    ("p", "Parts with criticality A are critical spares. A minimum of 2 units of every criticality A part must be held across the Singapore and Rotterdam "
          "warehouses combined. When combined stock falls below this level, a replenishment order must be raised within 2 working days."),
    ("h", "6. Emergency purchases"),
    ("p", "When a vessel's safe operation is at risk, an emergency purchase may be placed without quotations. The purchase must be approved retroactively within "
          "2 working days and recorded in the emergency purchase log."),
    ("h", "7. Receiving and inspection"),
    ("p", "Critical spares must be inspected on receipt and their certificates checked before being issued to a vessel. Discrepancies must be reported to the "
          "supplier within 7 days of delivery."),
]


def build(root: Path = ROOT) -> None:
    hr = root / "demos" / "hr_assistant" / "documents"
    hr2 = root / "demos" / "hr_assistant" / "documents_v2"
    pr = root / "demos" / "procurement_assistant" / "documents"
    for d in (hr, hr2, pr):
        d.mkdir(parents=True, exist_ok=True)
    payroll_meta = "Meridian Fleet Services · Procedure HR-PRO-011 · Version 2.0 · Effective 1 January 2026"
    write_pdf(hr / "leave_policy.pdf", leave_policy())
    write_pdf(hr / "employee_benefits_handbook.pdf", BENEFITS)
    write_docx(hr / "salary_and_payroll_procedures.docx", "Salary and Payroll Procedures", payroll_meta, PAYROLL_BLOCKS)
    # v2: the leave policy changes (regression-mode demo); the other documents are unchanged
    write_pdf(hr2 / "leave_policy.pdf", leave_policy(version="3.3", annual=25, carry=8, carry_deadline="30 June", effective="1 July 2026"))
    write_pdf(hr2 / "employee_benefits_handbook.pdf", BENEFITS)
    write_docx(hr2 / "salary_and_payroll_procedures.docx", "Salary and Payroll Procedures", payroll_meta, PAYROLL_BLOCKS)
    with (pr / "ship_spares_catalogue.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(CATALOGUE_HEADER)
        w.writerows(CATALOGUE)
    write_pdf(pr / "supplier_kestrel_marine_supply.pdf", KESTREL)
    write_pdf(pr / "supplier_harbourline_ship_stores.pdf", HARBOURLINE)
    write_docx(pr / "procurement_procedure.docx", "Spare Parts Procurement Procedure",
               "Meridian Fleet Services · Procedure PR-PRO-002 · Version 4.1 · Effective 1 January 2026", PROCUREMENT_BLOCKS)


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
    print("demo documents written")

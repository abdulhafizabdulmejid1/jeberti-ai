from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List

TAB_SUMMARY = "ዋና ማጠቃለያ"
TAB_STUDENTS = "የተማሪዎች መዝገብ"
TAB_PAYMENTS = "የክፍያ መዝገብ"
TAB_REPORTS = "ሪፖርቶች"

VERIFIED_STATUS_VALUES = {
    "ተረጋግጧል",
    "approved",
    "verified",
    "confirmed",
    "ok",
}


def parse_amount(raw: Any) -> float:
    if raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).replace(",", "").replace("ETB", "").replace("ብር", "").replace("*", "").strip()
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    return float(m.group(0)) if m else 0.0


def parse_int(raw: Any) -> int:
    if raw is None:
        return 0
    if isinstance(raw, int):
        return raw
    s = str(raw).replace(",", "").replace("*", "").strip()
    m = re.search(r"\d+", s)
    return int(m.group(0)) if m else 0


def clean_text(raw: Any) -> str:
    if raw is None:
        return ""
    return str(raw).replace("*", "").strip()


def compute_payment_hash(payment_id: str, student_name: str, amount: float, week_label: str, status: str) -> str:
    payload = f"{payment_id}|{student_name.strip()}|{amount:.2f}|{week_label.strip()}|{status.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]


def is_verified_payment_status(status: str) -> bool:
    return clean_text(status).lower() in VERIFIED_STATUS_VALUES


def _cell(row: List[Any], idx: int) -> Any:
    return row[idx] if 0 <= idx < len(row) else ""


def parse_summary_tab(rows: List[List[Any]]) -> Dict[str, Any]:
    """Parse 'ዋና ማጠቃለያ' tab dynamically around its real header row."""
    students: List[Dict[str, Any]] = []
    header_idx = -1
    name_col = -1

    for i, row in enumerate(rows):
        joined = " ".join(clean_text(c) for c in row)
        if "የተማሪው ሙሉ ስም" in joined:
            header_idx = i
            for j, c in enumerate(row):
                if "የተማሪው ሙሉ ስም" in clean_text(c):
                    name_col = j
                    break
            break

    if header_idx == -1 or name_col == -1:
        return {
            "students": [],
            "total_collected": 0.0,
            "total_remaining": 0.0,
            "planned_budget": 0.0,
            "telebirr_total": 0.0,
            "cash_total": 0.0,
            "parse_warning": "Could not locate student table header in ዋና ማጠቃለያ",
        }

    # Column offsets relative to name_col (standard: B=seq, C=name, D=method, E=week, F=remaining, G=paid, H=weeks, I=pct, J=status, K=note)
    seq_col = name_col - 1
    method_col = name_col + 1
    week_col = name_col + 2
    rem_col = name_col + 3   # Formula in sheet F is =3500-G (remaining balance!)
    paid_col = name_col + 4
    weeks_col = name_col + 5
    pct_col = name_col + 6
    status_col = name_col + 7
    note_col = name_col + 8

    for row in rows[header_idx + 1 :]:
        seq_raw = clean_text(_cell(row, seq_col))
        name = clean_text(_cell(row, name_col))
        if seq_raw == "ድምር" or name.endswith("ተማሪዎች"):
            break
        if not name:
            continue
        students.append(
            {
                "seq_no": parse_int(seq_raw) or len(students) + 1,
                "student_id": f"STU-{parse_int(seq_raw) or len(students) + 1:03d}",
                "full_name": name,
                "payment_method": clean_text(_cell(row, method_col)),
                "paid_week_label": clean_text(_cell(row, week_col)),
                "remaining_amount": parse_amount(_cell(row, rem_col)),
                "paid_amount": parse_amount(_cell(row, paid_col)),
                "paid_weeks": parse_int(_cell(row, weeks_col)),
                "progress_pct": parse_amount(_cell(row, pct_col)),
                "status": clean_text(_cell(row, status_col)),
                "note": clean_text(_cell(row, note_col)),
            }
        )

    total_collected = sum(s["paid_amount"] for s in students)
    total_remaining = sum(s["remaining_amount"] for s in students)
    planned_budget = total_collected + total_remaining
    telebirr_total = sum(s["paid_amount"] for s in students if "ቴሌብር" in s["payment_method"])
    cash_total = sum(s["paid_amount"] for s in students if "ካሽ" in s["payment_method"])

    return {
        "students": students,
        "student_count": len(students),
        "total_collected": round(total_collected, 2),
        "total_remaining": round(total_remaining, 2),
        "planned_budget": round(planned_budget, 2),
        "telebirr_total": round(telebirr_total, 2),
        "cash_total": round(cash_total, 2),
        "parse_warning": "",
    }


def parse_students_register_tab(rows: List[List[Any]]) -> Dict[str, Any]:
    """Parse 'የተማሪዎች መዝገብ' tab to cross-check against dashboard."""
    count = 0
    total_paid = 0.0
    for row in rows[1:]:
        seq = clean_text(_cell(row, 0))
        name = clean_text(_cell(row, 1))
        if seq == "ድምር" or not name:
            continue
        count += 1
        total_paid += parse_amount(_cell(row, 2))
    return {"student_count": count, "total_paid": round(total_paid, 2)}


def parse_payments_tab(rows: List[List[Any]]) -> List[Dict[str, Any]]:
    """
    Parse 'የክፍያ መዝገብ' tab.
    IMPORTANT: Column H (index 7: የግብይት ቁጥር / ማጣቀሻ) is intentionally NOT stored
    or exposed publicly to protect private transaction references.
    """
    if not rows:
        return []

    payments: List[Dict[str, Any]] = []
    header_idx = 0
    for i, r in enumerate(rows[:5]):
        joined = " ".join(clean_text(c) for c in r)
        if "የክፍያ መለያ" in joined or "የተማሪው ሙሉ ስም" in joined:
            header_idx = i
            break

    for row in rows[header_idx + 1 :]:
        pid = clean_text(_cell(row, 0))
        if not pid or pid == "ድምር":
            continue
        student_id = clean_text(_cell(row, 1))
        student_name = clean_text(_cell(row, 2))
        payment_date = clean_text(_cell(row, 3))
        week_label = clean_text(_cell(row, 4))
        method = clean_text(_cell(row, 5))
        amount = parse_amount(_cell(row, 6))
        # index 7 = TXN ref -> deliberately omitted for privacy!
        receiver_name = clean_text(_cell(row, 8))
        verification_status = clean_text(_cell(row, 9))
        verified_date = clean_text(_cell(row, 10))
        verified_by = clean_text(_cell(row, 11))
        income_account = clean_text(_cell(row, 12))
        note = clean_text(_cell(row, 13))

        if not student_name:
            continue

        payments.append(
            {
                "payment_id": pid,
                "student_id": student_id,
                "student_name": student_name,
                "payment_date": payment_date,
                "week_label": week_label,
                "method": method,
                "amount": round(amount, 2),
                "receiver_name": receiver_name,
                "verification_status": verification_status,
                "verified_date": verified_date,
                "verified_by": verified_by,
                "income_account": income_account,
                "note": note,
                "record_hash": compute_payment_hash(pid, student_name, amount, week_label, verification_status),
            }
        )
    return payments


def parse_reports_tab_errors(rows: List[List[Any]]) -> List[str]:
    errs: List[str] = []
    for r_idx, row in enumerate(rows, start=1):
        for c_idx, val in enumerate(row, start=1):
            s = str(val or "")
            if any(tok in s for tok in ("#REF!", "#NAME?", "#VALUE!", "#DIV/0!", "#N/A", "#ERROR!")):
                errs.append(f"Row {r_idx} Col {c_idx}: {s}")
    return errs


def parse_workbook_tabs(raw_tabs: Dict[str, List[List[Any]]]) -> Dict[str, Any]:
    summary = parse_summary_tab(raw_tabs.get(TAB_SUMMARY, []))
    reg = parse_students_register_tab(raw_tabs.get(TAB_STUDENTS, []))
    payments = parse_payments_tab(raw_tabs.get(TAB_PAYMENTS, []))
    report_errors = parse_reports_tab_errors(raw_tabs.get(TAB_REPORTS, []))

    payments_total = round(sum(p["amount"] for p in payments if is_verified_payment_status(p["verification_status"])), 2)
    discrepancies: List[str] = []

    if summary["total_collected"] != reg["total_paid"] and reg["student_count"] > 0:
        diff = round(summary["total_collected"] - reg["total_paid"], 2)
        discrepancies.append(
            f"ዋና ማጠቃለያ ({summary['total_collected']:,.2f} ETB) vs የተማሪዎች መዝገብ ({reg['total_paid']:,.2f} ETB) ልዩነት: {diff:,.2f} ETB"
        )
    if summary["total_collected"] != payments_total and payments:
        diff = round(summary["total_collected"] - payments_total, 2)
        discrepancies.append(
            f"ዋና ማጠቃለያ ({summary['total_collected']:,.2f} ETB) vs የክፍያ መዝገብ ({payments_total:,.2f} ETB) ልዩነት: {diff:,.2f} ETB"
        )
    if report_errors:
        discrepancies.append(f"ሪፖርቶች ታብ ላይ {len(report_errors)} የፎርሙላ ስህተቶች ተገኝተዋል።")

    return {
        "summary": summary,
        "register": reg,
        "payments": payments,
        "payments_verified_total": payments_total,
        "report_formula_errors": report_errors,
        "discrepancies": discrepancies,
    }

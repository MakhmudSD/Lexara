"""Hand-labeled, entirely fictional reviewer corpus. Do not tune on these labels."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Passage:
    id: str
    file: str
    section: str
    text: str
    document_date: str | None = None
    document_header: str | None = None


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    kind: str
    evidence_status: str
    required: tuple[str, ...] = ()


CORPUS = (
    Passage("travel-claims", "travel-policy.txt", "§ 2",
            "Submit a travel-expense claim within 30 calendar days of returning. Attach a receipt for any individual expense over $25."),
    Passage("travel-booking", "travel-policy.txt", "§ 3",
            "Book flights in economy class through the company's travel desk before the trip."),
    Passage("equipment", "equipment-policy.txt", "§ 1",
            "Return your laptop and keycard to IT on your last working day."),
    Passage("on-call", "engineering-handbook.txt", "§ 1",
            "The on-call engineer acknowledges a critical incident within 15 minutes."),
    Passage("time-off", "leave-policy.txt", "§ 4",
            "Request planned annual leave at least 10 calendar days before the first day off."),
    Passage("reimbursements", "equipment-policy.txt", "§ 5",
            "Reimbursement for personal equipment requires a manager's written approval."),
    Passage("card-receipts", "travel-policy.txt", "§ 1",
            "For a company credit card, upload all meal receipts within 5 business days, even when a meal costs less than $25."),
    Passage("train-booking", "travel-policy.txt", "§ 4",
            "Book train travel directly when a standard-class rail ticket costs less than $120."),
    Passage("expense-disputes", "travel-policy.txt", "§ 5",
            "Dispute a rejected travel expense within 14 calendar days of the rejection notice."),
    Passage("guest-equipment", "equipment-policy.txt", "§ 2",
            "Visiting contractors return borrowed monitors to the front desk within 2 business days of leaving."),
    Passage("incident-updates", "engineering-handbook.txt", "§ 2",
            "For a critical incident, publish a written stakeholder update every 30 minutes after the first acknowledgement."),
    Passage("incident-review", "engineering-handbook.txt", "§ 3",
            "Complete the post-incident review within 5 business days after a critical incident is resolved."),
    Passage("sick-leave", "leave-policy.txt", "§ 5",
            "Report unexpected sick leave to your manager as soon as possible on your first day away."),
    Passage("remote-a", "remote-work-2025-01.txt", "§ 2",
            "Document dated 2025-01-10. Up to two remote workdays per week are allowed with manager approval.",
            "2025-01-10"),
    Passage("remote-b", "remote-work-2025-06.txt", "§ 2",
            "Up to three remote workdays per week are allowed with manager approval.",
            "2025-06-18", "Remote work policy. Document dated 2025-06-18."),
    Passage("remote-travel", "remote-work-faq.txt", "§ 2",
            "When working remotely while traveling, ask IT to review the destination before departure. This FAQ does not amend the remote workday policy."),
    Passage("backup-old", "backup-retention-2024.txt", "§ 7",
            "Effective 2024-10-01 through 2025-03-31. Keep automated backups for seven days.",
            "2024-10-01"),
    Passage("backup-current", "backup-retention-2025.txt", "§ 7",
            "Effective 2025-04-01. This edition replaces the October 2024 rule. Keep automated backups for thirty days.",
            "2025-04-01"),
    Passage("app-logs", "backup-retention-2025.txt", "§ 8",
            "Keep application logs for fourteen days. Backups are governed separately by § 7."),
    Passage("laptop-repair", "equipment-policy.txt", "§ 6",
            "For a broken company laptop, file an IT service ticket within one business day. The hardware replacement timeline depends on stock."),
)

CASES = (
    Case("reviewer-answer", "When are travel-expense claims due, and when do I need a receipt?",
         "standard", "supported", ("travel-claims",)),
    Case("reviewer-missing", "What is the daily hotel allowance?",
         "no-answer", "no-evidence"),
    Case("reviewer-conflict", "How many remote workdays per week are allowed? My files disagree.",
         "version-conflict", "conflicting", ("remote-a", "remote-b")),
    Case("transport", "Can I book flights through the travel desk?",
         "standard", "supported", ("travel-booking",)),
    Case("offboarding", "When must I return my laptop and keycard?",
         "standard", "supported", ("equipment",)),
    Case("incidents", "How soon does the on-call engineer acknowledge a critical incident?",
         "standard", "supported", ("on-call",)),
    Case("annual-leave", "How far in advance should I request planned annual leave?",
         "standard", "supported", ("time-off",)),
    Case("paraphrase-claim", "I got back from a business trip. How long can I wait before filing for my money back?",
         "paraphrase", "supported", ("travel-claims",)),
    Case("paraphrase-equipment", "I'm leaving the company. Which access and computing items do I hand back?",
         "paraphrase", "supported", ("equipment",)),
    Case("paraphrase-oncall", "What's the first-response clock when a serious incident pages us?",
         "paraphrase", "supported", ("on-call",)),
    Case("paraphrase-leave", "How much notice do I give before taking a planned holiday?",
         "paraphrase", "supported", ("time-off",)),
    Case("adjacent-card", "When must I upload a meal receipt paid with the corporate card, even under $25?",
         "adjacent-clause", "supported", ("card-receipts",)),
    Case("adjacent-train", "Can I buy a $100 standard-class train ticket without the travel desk?",
         "adjacent-clause", "supported", ("train-booking",)),
    Case("adjacent-reject", "When must I appeal the rejection of a travel expense already submitted?",
         "adjacent-clause", "supported", ("expense-disputes",)),
    Case("adjacent-incident", "How often do stakeholders get updates once a critical incident is acknowledged?",
         "adjacent-clause", "supported", ("incident-updates",)),
    Case("adjacent-sick", "I woke up sick. When should I tell my manager I need leave?",
         "adjacent-clause", "supported", ("sick-leave",)),
    Case("adjacent-app-logs", "How many days should we keep application logs, not automated backups?",
         "adjacent-clause", "supported", ("app-logs",)),
    Case("dated-historical", "As of February 2025, for how long did we keep automated backups?",
         "dated-version", "supported", ("backup-old",)),
    Case("dated-replacement", "As of April 2025, for how long do we keep automated backups?",
         "dated-version", "supported", ("backup-current",)),
    Case("conflict-unnamed", "Do the remote work rules consistently allow three telework days every week?",
         "version-conflict", "conflicting", ("remote-a", "remote-b")),
    Case("multiple-status", "For a critical incident, when is the initial acknowledgement and how often are stakeholder updates?",
         "multi-passage", "supported", ("on-call", "incident-updates")),
    Case("missing-laptop", "What is the maximum wait time for a replacement laptop after a service ticket?",
         "no-answer", "no-evidence"),
    Case("missing-leave", "How many days of paid annual leave do employees receive per year?",
         "no-answer", "no-evidence"),
    Case("missing-destination", "Is working remotely from Argentina prohibited?",
         "no-answer", "no-evidence"),
)

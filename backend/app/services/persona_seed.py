"""Reproducible transaction fixtures; financial responses are computed by services."""

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select

from app.models import Transaction
from app.schemas.planner import CashflowTransactionOverride
from app.services.errors import DomainValidationError
from app.services.sandbox_adapter import SandboxAdapter, month_start
from app.services.statement_generator import generate_statement_rows, load_persona_profile

PERSONAS = {
    "minh_anh": (
        "Minh Anh",
        [13_000_000] * 3,
        5_500_000,
        [2_400_000, 1_800_000, 1_300_000],
        0,
    ),
    "tuan_kiet": (
        "Tuấn Kiệt",
        [26_000_000] * 3,
        9_000_000,
        [1_000_000, 2_000_000, 4_000_000],
        45_000_000,
    ),
    "thao_vy": (
        "Thảo Vy",
        [12_000_000, 28_000_000, 15_000_000],
        5_000_000,
        [1_000_000, 1_000_000, 2_000_000],
        0,
    ),
}

# (day_offset_from_month_start, direction, amount_vnd, memo)
_COMMON_MONTHLY_ITEMS: dict[str, list[tuple[int, str, int, str]]] = {
    "minh_anh": [
        (0, "INFLOW", 13_000_000, "CK CONG TY TNHH ABC LUONG THANG"),
        (2, "OUTFLOW", 3_800_000, "Gui tien nha co Hoa"),
        (2, "OUTFLOW", 1_000_000, "CK ME NGUYEN THI LAN"),
        (3, "OUTFLOW", 700_000, "TT hoa don dien nuoc internet"),
        (6, "OUTFLOW", 1_350_000, "TT don hang SP29384 Shopee"),
        (13, "OUTFLOW", 1_050_000, "TT TikTok Shop my pham"),
        (8, "OUTFLOW", 650_000, "Grab*Food 22h30"),
        (11, "OUTFLOW", 550_000, "CK NGUYEN VAN A tien com trua"),
        (17, "OUTFLOW", 600_000, "Tra sua Gong Cha chieu T6"),
    ],
    "tuan_kiet": [
        (0, "INFLOW", 26_000_000, "PAYROLL TECHCORP VN LUONG THANG"),
        (2, "OUTFLOW", 6_500_000, "CK thue nha Vinhomes Grand Park"),
        (2, "OUTFLOW", 1_000_000, "CK PHAM THI HONG"),
        (3, "OUTFLOW", 1_200_000, "TT tien dien nuoc va wifi FPT"),
        (4, "OUTFLOW", 300_000, "Phi gui xe ham thang"),
        (7, "OUTFLOW", 1_000_000, "TT don Lazada phu kien cong nghe"),
        (9, "OUTFLOW", 1_200_000, "GrabFood an toi van phong"),
        (14, "OUTFLOW", 800_000, "An uong cuoi tuan nha hang"),
    ],
    "thao_vy": [
        (2, "OUTFLOW", 3_500_000, "CK tien phong tro quan 3"),
        (2, "OUTFLOW", 900_000, "ADOBE CREATIVE CLOUD VN"),
        (3, "OUTFLOW", 600_000, "TT tien dien nuoc wifi"),
        (8, "OUTFLOW", 1_000_000, "Shopee mua do trang tri goc lam viec"),
        (10, "OUTFLOW", 550_000, "Ca phe lam viec The Coffee House"),
        (15, "OUTFLOW", 450_000, "Com trua van phong"),
    ],
}

# Month-specific transactions: ambiguous memos (Tier 2 LLM) and review items (Tier 3)
_MONTHLY_SPECIAL_ITEMS: dict[str, dict[int, list[tuple[int, str, int, str]]]] = {
    "minh_anh": {
        -2: [
            (10, "OUTFLOW", 600_000, "WinMart mua do dung ca nhan"),
            (15, "OUTFLOW", 350_000, "CGV ve xem phim cuoi tuan"),
            (20, "OUTFLOW", 350_000, "Highlands 2 ly freeze"),
        ],
        -1: [
            (10, "OUTFLOW", 550_000, "Bach Hoa Xanh thuc pham"),
            (15, "OUTFLOW", 400_000, "Uniqlo mua ao thun"),
            (20, "OUTFLOW", 350_000, "Katinat o long sua"),
        ],
        0: [
            (10, "OUTFLOW", 450_000, "WinMart do dung gia dinh"),
            (14, "OUTFLOW", 850_000, "CK TRAN MINH TUAN"),
        ],
    },
    "tuan_kiet": {
        -2: [
            (11, "OUTFLOW", 2_200_000, "Coopmart sieu thi cuoi tuan"),
            (16, "OUTFLOW", 900_000, "Xanh SM di chuyen cong tac"),
            (18, "OUTFLOW", 450_000, "Fahasa mua sach ky thuat"),
            (21, "OUTFLOW", 450_000, "Decathlon do tap gym"),
        ],
        -1: [
            (11, "OUTFLOW", 2_300_000, "WinMart mua do dung gia dinh"),
            (16, "OUTFLOW", 850_000, "Be di chuyen san bay"),
            (18, "OUTFLOW", 450_000, "CGV Gold Class cuoi tuan"),
            (21, "OUTFLOW", 400_000, "Apple Bill iCloud Spotify"),
        ],
        0: [
            (11, "OUTFLOW", 4_000_000, ""),
        ],
    },
    "thao_vy": {
        -2: [
            (1, "INFLOW", 7_000_000, "TT du an UI/UX luong freelance dot 1"),
            (17, "INFLOW", 5_000_000, "Thanh toan salary design Brand A"),
            (12, "OUTFLOW", 1_200_000, "WinMart mua do an tai nha"),
            (18, "OUTFLOW", 400_000, "Figma Pro subscription"),
            (21, "OUTFLOW", 400_000, "Grab di gap khach hang"),
        ],
        -1: [
            (2, "INFLOW", 16_000_000, "CK khach hang salary du an app"),
            (18, "INFLOW", 12_000_000, "Luong thiet ke landing page Q4"),
            (12, "OUTFLOW", 1_150_000, "Bach Hoa Xanh thuc pham"),
            (18, "OUTFLOW", 450_000, "Midjourney goi thang"),
            (21, "OUTFLOW", 400_000, "Xanh SM di chup anh"),
        ],
        0: [
            (1, "INFLOW", 15_000_000, "TT hop dong thiet ke luong thang"),
            (12, "OUTFLOW", 800_000, "Coopmart do dung ca nhan"),
            (16, "OUTFLOW", 1_200_000, "CK PHAM HOANG NAM"),
        ],
    },
}


def _build_persona_rows(persona_id: str, today: date) -> list[CashflowTransactionOverride]:
    if (profile := load_persona_profile(persona_id)) is not None:
        return generate_statement_rows(profile, today)
    rows: list[CashflowTransactionOverride] = []
    common = _COMMON_MONTHLY_ITEMS[persona_id]
    special_by_month = _MONTHLY_SPECIAL_ITEMS[persona_id]
    for offset in range(-2, 1):
        first = month_start(today, offset)
        for day_offset, direction, amount, memo in common + special_by_month[offset]:
            rows.append(
                CashflowTransactionOverride(
                    date=min(first + timedelta(days=day_offset), today),
                    direction=direction,
                    amount_vnd=amount,
                    memo=memo,
                )
            )
    return rows


def seed_persona(
    adapter: SandboxAdapter, session_id: str, persona_id: str, today: date,
    *, explicit: bool = True,
) -> None:
    if persona_id not in PERSONAS:
        raise DomainValidationError("Unknown persona")
    session = adapter.ensure_session(session_id)
    if adapter.db.scalar(
        select(Transaction.id).where(Transaction.demo_session_id == session_id).limit(1)
    ):
        if explicit and session.seed_scenario != persona_id:
            raise DomainValidationError("Use a new session to switch personas")
        return
    profile = load_persona_profile(persona_id)
    name, _, _, _, emergency = PERSONAS[persona_id]
    session.display_name, session.seed_scenario = name, persona_id
    adapter.import_history(session_id, _build_persona_rows(persona_id, today), source="SEED")
    wallet, bank = (
        adapter.account(session_id),
        adapter.account(session_id, "SIMULATED_BANK"),
    )
    wallet.available_balance_vnd = profile.initial_wallet_vnd if profile else 20_000_000
    bank.available_balance_vnd = profile.initial_bank_vnd if profile else 5_000_000
    bucket = adapter.account(session_id, "TUI_THAN_TAI")
    bucket.available_balance_vnd = profile.initial_emergency_fund_vnd if profile else emergency
    # Historical internal transfer (blank memo) must never count as spending.
    adapter.db.add(
        Transaction(
            demo_session_id=session_id,
            source_account_id=bank.id,
            destination_account_id=wallet.id,
            amount_vnd=5_000_000,
            memo="",
            cashflow_source="SEED",
            status="IMPORTED",
            created_at=datetime.combine(month_start(today), datetime.min.time(), UTC),
        )
    )
    adapter.db.flush()

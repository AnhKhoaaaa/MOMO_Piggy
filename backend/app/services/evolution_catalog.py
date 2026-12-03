"""Curated 15-scenario catalog, deterministic pre-filtering, and exact scenario compiler for Idea #15."""

from dataclasses import dataclass, field

from app.schemas.evolution import (
    AdverseEventType,
    MagnitudeBand,
    PlanningSnapshot,
    ScenarioEventSpec,
    ScenarioGroup,
    ScenarioSource,
    ScenarioSpec,
)
from app.services.evolution_evaluator import compile_scenario, map_event_magnitude_vnd


@dataclass(frozen=True)
class CatalogScenarioDef:
    scenario_id: str
    group: ScenarioGroup
    title_vi: str
    default_event_type: AdverseEventType
    default_duration_months: int
    default_magnitude_band: MagnitudeBand
    min_start_month: int
    min_horizon_months: int
    requires_volatility: bool = False
    tags: list[str] = field(default_factory=list)
    second_event_offset: int | None = None
    default_reason_vi: str = ""


CATALOG_SCENARIOS: tuple[CatalogScenarioDef, ...] = (
    # --- Group 1: INCOME (4 scenarios) ---
    CatalogScenarioDef(
        scenario_id="INC_DROP_TEMP_TWO_M",
        group="INCOME",
        title_vi="Thu nhập giảm tạm thời trong 2 tháng",
        default_event_type="TEMP_INCOME_DROP",
        default_duration_months=2,
        default_magnitude_band="MEDIUM",
        min_start_month=2,
        min_horizon_months=3,
        requires_volatility=True,
        tags=["thu_nhap_bien_dong", "trung_han", "giam_thu_2_thang"],
        default_reason_vi="Thu nhập của bạn có dao động theo kỳ nên dễ hụt dòng tiền nếu gặp tháng thấp điểm kéo dài.",
    ),
    CatalogScenarioDef(
        scenario_id="INC_DROP_SHARP_ONE_M",
        group="INCOME",
        title_vi="Hụt thu nhập mạnh trong 1 tháng cao điểm",
        default_event_type="TEMP_INCOME_DROP",
        default_duration_months=1,
        default_magnitude_band="HIGH",
        min_start_month=2,
        min_horizon_months=2,
        requires_volatility=True,
        tags=["thu_nhap_bien_dong", "ngan_han", "soc_thu_nhap"],
        default_reason_vi="Kiểm tra xem kế hoạch có trụ nổi qua 1 tháng giảm thu sâu mà không âm tiền mặt hay không.",
    ),
    CatalogScenarioDef(
        scenario_id="INC_DELAY_BONUS",
        group="INCOME",
        title_vi="Chậm thưởng hoặc giảm nhẹ thu nhập phụ 2 tháng",
        default_event_type="TEMP_INCOME_DROP",
        default_duration_months=2,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=3,
        requires_volatility=True,
        tags=["thu_nhap_bien_dong", "cham_thuong", "nhe"],
        default_reason_vi="Khoản thưởng hoặc thu phụ đến chậm có thể làm căng ngân sách nếu đang góp sát trần.",
    ),
    CatalogScenarioDef(
        scenario_id="INC_GAP_SWITCH",
        group="INCOME",
        title_vi="Gián đoạn thu nhập 1 tháng khi chuyển việc hoặc nghỉ phép",
        default_event_type="TEMP_INCOME_DROP",
        default_duration_months=1,
        default_magnitude_band="HIGH",
        min_start_month=3,
        min_horizon_months=6,
        requires_volatility=False,
        tags=["chuyen_viec", "trung_han", "dai_han", "giam_thu"],
        default_reason_vi="Với kế hoạch từ 6 tháng trở lên, rủi ro gián đoạn 1 tháng thu nhập là phép thử thực tế cho lớp đệm.",
    ),
    # --- Group 2: UNEXPECTED (4 scenarios) ---
    CatalogScenarioDef(
        scenario_id="UNEXP_MEDICAL",
        group="UNEXPECTED",
        title_vi="Chi phí y tế hoặc khám chữa bệnh đột xuất",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="MEDIUM",
        min_start_month=2,
        min_horizon_months=2,
        requires_volatility=False,
        tags=["y_te", "chi_dot_xuat", "khong_bao_truoc"],
        default_reason_vi="Khoản chi y tế đột xuất là rủi ro phổ biến dễ khiến dòng tiền bị hụt nếu chưa có đệm dự phòng.",
    ),
    CatalogScenarioDef(
        scenario_id="UNEXP_VEHICLE_HOME",
        group="UNEXPECTED",
        title_vi="Sửa xe, hỏng đồ gia dụng hoặc điện tử gấp",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=1,
        requires_volatility=False,
        tags=["sua_xe", "gia_dung", "chi_dot_xuat", "ngan_han"],
        default_reason_vi="Các khoản sửa chữa thiết bị hằng ngày thường xuất hiện bất ngờ và lấy đi đúng phần tiền dư tháng đó.",
    ),
    CatalogScenarioDef(
        scenario_id="UNEXP_FAMILY_SUPPORT",
        group="UNEXPECTED",
        title_vi="Hỗ trợ gia đình hoặc việc hiếu hỉ phát sinh lớn",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="HIGH",
        min_start_month=3,
        min_horizon_months=6,
        requires_volatility=False,
        tags=["gia_dinh", "chi_lon", "dai_han", "trung_han"],
        default_reason_vi="Trong kỳ hạn từ 6 tháng trở lên, việc hỗ trợ người thân hoặc hiếu hỉ lớn là biến cố rất hay gặp.",
    ),
    CatalogScenarioDef(
        scenario_id="UNEXP_DOUBLE_HIT",
        group="UNEXPECTED",
        title_vi="Phát sinh 2 khoản chi ngoài dự kiến liên tiếp",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=3,
        requires_volatility=False,
        second_event_offset=1,
        tags=["lien_tiep", "chi_dot_xuat", "mong_manh"],
        default_reason_vi="Hai khoản phát sinh vừa phải rơi vào 2 tháng liền kề sẽ bào mòn nhanh quỹ tiền mặt mỏng.",
    ),
    # --- Group 3: FIXED_COST (4 scenarios) ---
    CatalogScenarioDef(
        scenario_id="FIX_RENT_UTILITY",
        group="FIXED_COST",
        title_vi="Tiền thuê nhà, điện nước hoặc phí sinh hoạt tăng",
        default_event_type="ESSENTIAL_EXPENSE_RISE",
        default_duration_months=6,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=6,
        requires_volatility=False,
        tags=["tien_nha", "sinh_hoat", "dai_han", "chi_co_dinh_cao"],
        default_reason_vi="Chi phí cố định chiếm tỷ trọng đáng kể nên chỉ cần tăng nhẹ kéo dài cũng làm thu hẹp tiền góp.",
    ),
    CatalogScenarioDef(
        scenario_id="FIX_LIVING_INFLATION",
        group="FIXED_COST",
        title_vi="Trượt giá sinh hoạt kéo dài trong nhiều tháng",
        default_event_type="ESSENTIAL_EXPENSE_RISE",
        default_duration_months=6,
        default_magnitude_band="MEDIUM",
        min_start_month=2,
        min_horizon_months=6,
        requires_volatility=False,
        tags=["truot_gia", "dai_han", "lam_phat"],
        default_reason_vi="Với mục tiêu dài hạn, mặt bằng chi phí thiết yếu tăng bền vững sẽ thử thách khả năng giữ nhịp góp.",
    ),
    CatalogScenarioDef(
        scenario_id="FIX_OBLIGATION_NEW",
        group="FIXED_COST",
        title_vi="Phát sinh thêm khoản chi định kỳ mới trong 3 tháng",
        default_event_type="ESSENTIAL_EXPENSE_RISE",
        default_duration_months=3,
        default_magnitude_band="MEDIUM",
        min_start_month=2,
        min_horizon_months=4,
        requires_volatility=False,
        tags=["nghia_vu_moi", "trung_han", "chi_co_dinh"],
        default_reason_vi="Thêm một nghĩa vụ cố định mới (học phí, trả góp, gửi gia đình) dễ làm kế hoạch bị gãy nếu góp quá căng.",
    ),
    CatalogScenarioDef(
        scenario_id="FIX_LIFESTYLE_SPIKE",
        group="FIXED_COST",
        title_vi="Vượt chi mua sắm, ăn uống cá nhân 1 tháng",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=1,
        requires_volatility=False,
        tags=["chi_bien_doi", "vuot_chi", "ngan_han"],
        default_reason_vi="Một tháng chi tiêu linh hoạt tăng nhẹ dễ xảy ra nếu không giữ được kỷ luật ngân sách.",
    ),
    # --- Group 4: SEASONAL (3 scenarios) ---
    CatalogScenarioDef(
        scenario_id="SEA_TET_SPEND",
        group="SEASONAL",
        title_vi="Cao điểm chi tiêu dịp Tết và biếu tặng gia đình",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="HIGH",
        min_start_month=2,
        min_horizon_months=2,
        requires_volatility=False,
        tags=["mua_tet", "cuoi_nam", "chi_cao_diem"],
        default_reason_vi="Dịp Tết thường phát sinh khoản chi mua sắm, đi lại và lì xì lớn hơn nhiều so với tháng thường.",
    ),
    CatalogScenarioDef(
        scenario_id="SEA_YEAR_END_EVENTS",
        group="SEASONAL",
        title_vi="Mùa cưới hỏi, tiệc tùng và tổng kết cuối năm",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="MEDIUM",
        min_start_month=2,
        min_horizon_months=2,
        requires_volatility=False,
        tags=["cuoi_hoi", "cuoi_nam", "su_kien"],
        default_reason_vi="Các dịp cưới hỏi, gặp mặt theo mùa thường dồn vào cùng một tháng khiến chi ngoài kế hoạch tăng vọt.",
    ),
    CatalogScenarioDef(
        scenario_id="SEA_TRAVEL_HOLIDAY",
        group="SEASONAL",
        title_vi="Chi phí du lịch, về quê hoặc nghỉ lễ dài ngày",
        default_event_type="UNEXPECTED_EXPENSE",
        default_duration_months=1,
        default_magnitude_band="LOW",
        min_start_month=2,
        min_horizon_months=2,
        requires_volatility=False,
        tags=["du_lich", "nghi_le", "mua_he"],
        default_reason_vi="Kỳ nghỉ lễ dài ngày dễ phát sinh chi phí di chuyển và vui chơi vượt dự toán ban đầu.",
    ),
)

CATALOG_BY_ID: dict[str, CatalogScenarioDef] = {item.scenario_id: item for item in CATALOG_SCENARIOS}


def filter_catalog_for_snapshot(snapshot: PlanningSnapshot) -> list[CatalogScenarioDef]:
    """Deterministically prune irrelevant catalog scenarios before LLM selection."""
    horizon = snapshot.horizon_months
    filtered: list[CatalogScenarioDef] = []
    for item in CATALOG_SCENARIOS:
        if horizon < item.min_horizon_months:
            continue
        if item.requires_volatility and not snapshot.volatility_flag:
            continue
        filtered.append(item)

    if len(filtered) < 6:
        seen = {c.scenario_id for c in filtered}
        for item in CATALOG_SCENARIOS:
            if item.scenario_id not in seen and not item.requires_volatility:
                filtered.append(item)
                seen.add(item.scenario_id)
            if len(filtered) >= 6:
                break
    return filtered


def _clamp_start_month(catalog_item: CatalogScenarioDef, requested_month: int, horizon: int) -> int:
    min_m = catalog_item.min_start_month if horizon >= catalog_item.min_start_month else 1
    return max(min_m, min(horizon, requested_month))


def compile_catalog_scenario(
    snapshot: PlanningSnapshot,
    catalog_item: CatalogScenarioDef,
    *,
    start_month: int | None = None,
    magnitude_band: MagnitudeBand | None = None,
    source: ScenarioSource = "RULE_FALLBACK",
    title_vi: str | None = None,
) -> ScenarioSpec:
    """Compile a curated catalog item into deterministic monthly cashflow deltas."""
    horizon = snapshot.horizon_months
    effective_start = _clamp_start_month(
        catalog_item,
        start_month if start_month is not None else catalog_item.min_start_month,
        horizon,
    )
    band = magnitude_band or catalog_item.default_magnitude_band

    if catalog_item.default_event_type == "UNEXPECTED_EXPENSE":
        dur = 1
    else:
        max_dur = max(1, horizon - effective_start + 1)
        dur = min(catalog_item.default_duration_months, max_dur)

    events = [
        ScenarioEventSpec(
            event_type=catalog_item.default_event_type,
            start_month=effective_start,
            duration_months=dur,
            magnitude_band=band,
        )
    ]
    if catalog_item.second_event_offset is not None:
        second_m = effective_start + catalog_item.second_event_offset
        if second_m <= horizon:
            events.append(
                ScenarioEventSpec(
                    event_type=catalog_item.default_event_type,
                    start_month=second_m,
                    duration_months=1,
                    magnitude_band=band,
                )
            )

    return compile_scenario(
        snapshot,
        scenario_id=catalog_item.scenario_id,
        category="ADVERSE",
        source=source,
        title_vi=title_vi or catalog_item.title_vi,
        events=events,
    )


def format_event_summary_vi(snapshot: PlanningSnapshot, scenario: ScenarioSpec) -> str:
    """Render an exact, deterministic consumer summary of the shock amount and month range."""
    if not scenario.events:
        return "Không có biến cố phát sinh."
    parts: list[str] = []
    for ev in scenario.events:
        amt = map_event_magnitude_vnd(snapshot, ev)
        if ev.event_type == "UNEXPECTED_EXPENSE":
            parts.append(f"Tháng {ev.start_month}: chi đột xuất {amt:,} đ".replace(",", "."))
        elif ev.event_type == "TEMP_INCOME_DROP":
            end_m = min(snapshot.horizon_months, ev.start_month + ev.duration_months - 1)
            pct_drop = round((amt / snapshot.income_stable_vnd) * 100) if snapshot.income_stable_vnd > 0 else 0
            span = f"Tháng {ev.start_month}" if end_m == ev.start_month else f"Tháng {ev.start_month}–{end_m}"
            parts.append(
                f"{span}: thu nhập giảm ~{pct_drop}% (-{amt:,} đ/tháng)".replace(",", ".")
            )
        elif ev.event_type == "ESSENTIAL_EXPENSE_RISE":
            end_m = min(snapshot.horizon_months, ev.start_month + ev.duration_months - 1)
            span = f"Tháng {ev.start_month}" if end_m == ev.start_month else f"Tháng {ev.start_month}–{end_m}"
            parts.append(
                f"{span}: chi thiết yếu tăng +{amt:,} đ/tháng".replace(",", ".")
            )
    return "; ".join(parts) + "."

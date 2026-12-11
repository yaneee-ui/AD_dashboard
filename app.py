import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from io import BytesIO
from datetime import timedelta

from utils import (
    load_data, aggregate, aggregate_by, format_value,
    yoy_same_weekday_dates, RATIO_DEFS, BASE_METRICS,
    format_million, format_roas_percent, UNIT_OPTIONS,
    get_period_bounds, period_label, build_2026_buckets, bucket_yoy_series,
    get_comparison_periods, build_ref_options, days_in_period,
    load_cattxn_data, aggregate_cattxn, aggregate_cattxn_by, cattxn_group_yoy_wow,
    cattxn_txn_type_breakdown, cattxn_daily_series,
    cattxn_period_buckets, cattxn_bucket_series, cattxn_flow_matrix, cattxn_group_trend_table,
    cattxn_share_series, ad_cost_vs_sa_ep_weekly, flow_overview_buckets,
    category_revenue_forecast,
    load_ad_product_data, aggregate_ad_product, ad_product_group_compare,
    load_ad_product_count_data, avg_operating_products, ad_exposure_breakdown,
    AD_PRODUCT_OWN_OPTIONS, AD_PRODUCT_BASE_METRICS,
    CATTXN_TXN_TYPE_OPTIONS, CATTXN_CHANNEL_OPTIONS, CATTXN_METRIC_OPTIONS,
    load_product_txn_data, top_products_by_revenue, brand_label,
    load_event_calendar, event_days_metrics, event_category_compare, event_breakdown_compare, EVENT_AVG_METRICS,
    event_channel_total, event_source_mismatch_days, yoy_diagnosis, APP_ATTRIBUTION_DATE, category_efficiency_yoy, e_sales_note, load_device_data,
    resolve_event_days, describe_event_pairs,
    top_products_excel_bytes, brand_ad_ep_response, AD_RESPONSE_CLASSES, NEW_PCT, ad_product_flow_points,
)
from styles import (
    inject_css, render_kpi_cards, render_page_header, render_section_title,
    pct_change, format_delta_text, delta_cell_style, render_custom_funnel, render_insight_box,
    render_trend_card_header, render_trend_summary_boxes, render_colored_caption,
    render_comparison_table, render_monthly_comparison_table, highlight_current, signed_cell_style,
)

st.set_page_config(page_title="쇼핑검색광고 실적 대시보드", layout="wide")

# ── 쇼핑검색광고 / EP채널 구분 색상 (03페이지 테이블 공통) ──
AD_COL_COLOR = "#2563EB"   # 쇼핑검색광고 = 파랑
EP_COL_COLOR = "#0D9488"   # EP채널 = 청록


def style_channel_columns(styler, columns):
    """컬럼명에 '쇼핑검색광고'/'EP채널'이 포함된 컬럼을 각각 다른 색으로 강조."""
    ad_cols = [c for c in columns if "쇼핑검색광고" in c]
    ep_cols = [c for c in columns if "EP채널" in c]
    if ad_cols:
        styler = styler.set_properties(subset=ad_cols, **{"color": AD_COL_COLOR, "font-weight": "600"})
    if ep_cols:
        styler = styler.set_properties(subset=ep_cols, **{"color": EP_COL_COLOR, "font-weight": "600"})
    return styler


def _disp_group(series, group_by):
    """그룹 기준이 브랜드일 때만 코드를 '코드 (한글명)'으로 바꿔 표시용 Series를 만든다."""
    return series.map(brand_label) if group_by == "brand" else series


def _top_tag(a_rank, e_rank, n=20):
    """광고·EP 각각 전체 상품 기준 상위 n위 안에 들었는지로 상품 구분 라벨을 만든다."""
    a_ok, e_ok = pd.notna(a_rank) and a_rank <= n, pd.notna(e_rank) and e_rank <= n
    if a_ok and e_ok:
        return "★ 광고·EP 모두 상위"
    if a_ok:
        return "광고 상위"
    if e_ok:
        return "EP 상위"
    return "-"


def _rank_str(v):
    return f"{int(v)}위" if pd.notna(v) else "-"


TXN_GROUP_BG = {"합계": "#E0E7FF", "정상": "#DCFCE7", "이월": "#FEF3C7", "입점": "#FCE7F3"}
CHANNEL_GROUP_BG = {"쇼핑검색광고": "#DBEAFE", "EP채널": "#CCFBF1"}


def _is_zero(v):
    """원 단위로 반올림하면 0인 값(소수점 이하 잔여값 포함)까지 0으로 본다."""
    return v is None or pd.isna(v) or abs(v) < 0.5


def _fmt_amt(v):
    """금액 표시 — 0은 '–'로 흐리게(0이 빼곡하면 표가 지저분해 보이므로)."""
    return "–" if _is_zero(v) else f"{v:,.0f}"


def _delta_pair(cur, prev):
    """(증감 텍스트, 비교값 텍스트). 비교값이 없거나 0이면 '- (0)' 대신 '-' 또는 '신규'만 보여준다."""
    if prev is None or pd.isna(prev):
        return "-", "-"
    if _is_zero(prev):
        return ("신규" if not _is_zero(cur) else "-"), "-"
    return format_delta_text(pct_change(cur, prev)), f"{prev:,.0f}"


def _highlight_both_rows(row):
    return ["background-color: #FEF3C7; font-weight: 600"] * len(row) if row["구분"].startswith("★") else [""] * len(row)


def style_channel_rows(row, label_col="지표"):
    """지표명(행 라벨)에 '쇼핑검색광고'/'EP채널'이 포함된 행 전체를 각각 다른 색으로 강조."""
    label = str(row.get(label_col, ""))
    if "쇼핑검색광고" in label:
        return [f"color: {AD_COL_COLOR}; font-weight: 600"] * len(row)
    if "EP채널" in label:
        return [f"color: {EP_COL_COLOR}; font-weight: 600"] * len(row)
    return [""] * len(row)

# ── 데이터 로드 ────────────────────────────────────────────────────
df = load_data()
MIN_DATE, MAX_DATE = df["date"].min().date(), df["date"].max().date()

cattxn_df = load_cattxn_data()
CATTXN_MIN_DATE, CATTXN_MAX_DATE = cattxn_df["date"].min().date(), cattxn_df["date"].max().date()
CATTXN_CATEGORY_LIST = sorted(cattxn_df["category"].unique())
CATTXN_BRAND_LIST = sorted(cattxn_df["brand"].unique())

product_txn_df = load_product_txn_data()
if product_txn_df is not None:
    PRODUCT_TXN_MIN_DATE = product_txn_df["date"].min().date()
    PRODUCT_TXN_MAX_DATE = product_txn_df["date"].max().date()

# ── 쇼핑검색광고 리포트(NBOS 매칭, 대/중카테고리·브랜드 단위) — 있으면만 로드, 없어도 나머지 페이지는 정상 동작 ──
ad_product_df = load_ad_product_data()
if ad_product_df is not None:
    AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE = ad_product_df["date"].min().date(), ad_product_df["date"].max().date()
    AD_PRODUCT_LARGE_CAT_LIST = sorted(ad_product_df["대카테고리"].unique())
# 운영 상품수 = 클릭이 발생한 서로 다른 상품코드 수(상품코드 기준, 원본을 다시 변환한 날짜부터만 존재) — 없으면 None, 있는 기간만 값을 보여준다
ad_count_df = load_ad_product_count_data()


def _src_info(kind):
    """데이터 종류 -> (구분 이름, 파일, 원본, 최신일자 또는 None, 반영 시점 설명). 없는 데이터면 None."""
    if kind == "tableau":
        return ("일일리포트 지표 (노출·클릭·UV·광고비·거래액·ROAS 등)", "tableau_daily.csv", "일일리포트_RAW.xlsx", MAX_DATE, "1일 전(D-1)까지")
    if kind == "cattxn":
        return ("카테고리·브랜드 거래액 (쇼핑검색광고/EP채널, 정상/이월/입점)", "category_brand_txn_daily.csv", "정상이월입점_RAW.xlsx", CATTXN_MAX_DATE, "1일 전(D-1)까지")
    if kind == "product" and product_txn_df is not None:
        return ("상품명 단위 거래액 (TOP 상품)", "product_txn_daily(_2026H1/H2).csv", "정상이월입점_RAW.xlsx(상품명 포함)", PRODUCT_TXN_MAX_DATE,
                f"1일 전(D-1)까지, {PRODUCT_TXN_MIN_DATE} 이후만 보유")
    if kind == "adprod" and ad_product_df is not None:
        return ("상품군 광고 리포트 (노출·클릭·광고비·판매액, NBOS 매칭)", "ad_product_category_daily(_YYYYH1/H2).csv", "쇼핑검색리포트_RAW.xlsx",
                AD_PRODUCT_MAX_DATE, "1일 전(D-1)까지")
    if kind == "adcount" and ad_count_df is not None:
        return ("운영·매출 상품수 (클릭 / 판매액 발생 상품코드 수)", "ad_product_count_daily(_YYYYH1/H2).csv", "쇼핑검색리포트_RAW.xlsx(상품코드)",
                ad_count_df["date"].max().date(), f"1일 전(D-1)까지, {ad_count_df['date'].min().date()} 이후만 보유")
    if kind == "event":
        return ("행사 일정", "event_calendar.csv", "EP_dashboard 폴더의 행사 달력을 복사", None, "일정이 바뀌면 다시 복사")
    return None


def src_tag(*kinds):
    """섹션 제목 아래 한 줄 출처. 예: 📁 출처: 일일리포트 = tableau_daily.csv ← 일일리포트_RAW.xlsx · 최신 2026-11-04 (보통 D-1)"""
    parts = []
    for k in kinds:
        info = _src_info(k)
        if info is None:
            continue
        label, f, raw, mx, lag = info
        short = label.split(" (")[0]
        parts.append(f"{short} = {f} ← {raw}" + (f" · 최신 {mx}" if mx else "") + (f" ({lag})" if lag else ""))
    return "📁 출처: " + "  /  ".join(parts) if parts else ""


def render_source_panel(kinds, expanded=False):
    """페이지 상단 '데이터 출처 · 반영 시점' 패널(접힘). 제목에 가장 중요한 최신일자를 같이 적는다."""
    infos = [i for i in (_src_info(k) for k in kinds) if i]
    if not infos:
        return
    heads = [f"{i[0].split(' (')[0]} {i[3]}" for i in infos if i[3]]
    title = "📁 데이터 출처 · 반영 시점" + (f"  —  {' · '.join(heads[:2])}" if heads else "")
    with st.expander(title, expanded=expanded):
        rows = ["| 구분 | 파일 | 원본 | 최신일자 | 반영 시점 |", "|---|---|---|---|---|"]
        for label, f, raw, mx, lag in infos:
            rows.append(f"| **{label}** | {f} | {raw} | {('**' + str(mx) + '**') if mx else '-'} | {lag} |")
        st.markdown("\n".join(rows))
        st.caption("⚠️ 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요 — 가장 최근 날짜 값은 잠정치로 보고, 필요하면 하루 지난 뒤 다시 확인하세요.")

# 01페이지 '지표 선택' 알약 중 가장 자주 보는 핵심 9개 — 맨 앞에 배치하고 별도 색으로 강조한다.
CORE_METRICS = ["노출수", "클릭수", "CTR", "UV", "광고비", "거래액", "ROAS", "CR", "객단가"]
_all_metrics_raw = ["노출수", "클릭수", "UV", "광고비"] + list(RATIO_DEFS.keys()) + [
    "거래액", "거래액(총)", "결제고객수", "결제고객수(총)",
    "가입수", "첫구매수", "첫구매거래액", "신규고객수", "신규거래액",
]
ALL_METRICS = CORE_METRICS + [m for m in _all_metrics_raw if m not in CORE_METRICS]
ALL_METRICS = list(dict.fromkeys(ALL_METRICS))  # 중복 제거, 순서 유지

# 02페이지(전년비교) 지표 탭에서 쓰는 축소 지표셋 — ALL_METRICS(26개)는 탭으로 늘어놓기엔 너무 많아
# 핵심 10개만 알약 탭으로 노출한다. 그 외 지표는 01페이지 '지표 선택' 드롭다운에서 볼 수 있다.
WIDE_YOY_METRICS = ["거래액", "광고비", "ROAS", "CTR", "CPC", "UV", "결제고객수", "CR", "객단가", "순결제비중"]

# ── 사이드바 메뉴 ──────────────────────────────────────────────────
st.sidebar.markdown("### 🛍️ 쇼핑검색광고 · 네이버")
_menu_options = ["📋 01. 쇼핑검색광고 실적", "📈 02. 전년비교", "📊 03. 카테고리별 실적"]
if ad_product_df is not None:
    _menu_options.append("🎯 04. 상품군 효율(광고 리포트)")
menu = st.sidebar.radio("메뉴", _menu_options, label_visibility="collapsed")
if "01" in menu:
    menu = "쇼핑검색광고 실적"
elif "02" in menu:
    menu = "전년비교"
elif "03" in menu:
    menu = "카테고리별 실적"
else:
    menu = "상품군 효율"
st.sidebar.markdown("---")
unit = st.sidebar.radio("조회단위", UNIT_OPTIONS, horizontal=True)
st.sidebar.markdown("---")
st.sidebar.caption(f"데이터 기간\n\n{MIN_DATE} ~ {MAX_DATE}")
st.sidebar.markdown("---")
pin_filters = st.sidebar.checkbox(
    "📌 상단 필터 고정", value=True, key="pin_filters",
    help="켜두면 스크롤해도 상단 필터가 항상 보입니다. 끄면 필터가 본문과 같이 스크롤되어 "
         "화면을 가리지 않습니다.",
)
inject_css(pin_filters)


def to_excel_bytes(data: pd.DataFrame) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        data.to_excel(writer, index=False, sheet_name="data")
    return buf.getvalue()


MILLION_SCALE_METRICS = {"거래액", "광고비", "거래액(총)", "신규거래액", "첫구매거래액", "윈백거래액", "전환매출액", "판매액"}


def _to_million(vals):
    """차트에 꽂기 전에 원 단위 리스트를 백만원 단위로 나눈다 (Plotly 축 눈금의 기본 'M' 표기 대신
    ticksuffix='백만'을 쓰려면 데이터 자체를 미리 백만 단위로 스케일해둬야 한다)."""
    return [v / 1_000_000 if v is not None else None for v in vals]


def _money_axis(title: str = None, is_million: bool = True) -> dict:
    """금액(원) 축 설정 — is_million=True면 백만원 단위로 이미 스케일된 데이터를 전제로
    ticksuffix='백만'을 붙인다. Plotly 기본 SI접두어('20M' 등) 대신 '20.0백만'으로 보이게 한다."""
    d = dict(title=title)
    if is_million:
        d.update(tickformat=",.1f", ticksuffix="백만")
    return d


def _period_start(d, unit: str):
    ts = pd.Timestamp(d)
    if unit == "주별":
        return (ts - pd.Timedelta(days=ts.weekday())).date()
    if unit in ("월별", "월마감"):
        return ts.replace(day=1).date()
    return ts.date()


def _ensure_default_date(key, value, min_v=None, max_v=None):
    """date_input에 value=와 key= 세션스테이트를 동시에 주면 Streamlit이 경고를 낸다 — 대신
    최초 1회(또는 범위를 벗어났을 때)만 session_state를 미리 채워두고, 위젯 호출에는 value=를
    빼서 그 경고를 피한다."""
    cur = st.session_state.get(key)
    if cur is None or (min_v is not None and cur < min_v) or (max_v is not None and cur > max_v):
        st.session_state[key] = value


def _ensure_valid_select(key, options):
    """selectbox도 마찬가지 — index=와 key=를 같이 쓰면 경고가 나고, 조회단위를 바꿔 옵션
    목록 자체가 달라지면 이전 선택값이 새 목록에 없을 수도 있다. 둘 다 여기서 방어한다."""
    if st.session_state.get(key) not in options:
        st.session_state[key] = options[0]


def _quick_date_apply(unit, min_date, max_date, date_key, select_key, target_date):
    """버튼 on_click 콜백 — 스크립트 재실행 '직전'에 실행되므로 위젯이 이미 그려진 뒤에
    session_state를 건드려 StreamlitWidgetAlreadyInstantiatedError가 나는 걸 피할 수 있다."""
    target_date = max(min(target_date, max_date), min_date)
    if unit == "일별":
        st.session_state[date_key] = target_date
    else:
        opts = build_ref_options(unit, min_date, max_date)
        target_period = _period_start(target_date, unit)
        match = next((lbl for lbl, d in opts if _period_start(d, unit) == target_period), None)
        if match:
            st.session_state[select_key] = match


def render_quick_date_buttons(unit: str, min_date, max_date, date_key: str, select_key: str):
    """기준일자 위젯 옆에 오늘/어제 · 금주/전주 · 이번달/지난달 빠른 이동 버튼을 그린다.
    date_key는 일별일 때 쓰는 st.date_input의 key, select_key는 주/월/월마감일 때 쓰는
    st.selectbox의 key — 버튼을 누르면 해당 위젯의 session_state를 직접 갱신하고 rerun한다."""
    max_ts = pd.Timestamp(max_date)
    if unit == "일별":
        # 데이터가 D-1 반영이라 max_date 자체가 이미 "어제" 실적이라, 버튼 이름을
        # "오늘/어제"가 아니라 "전일(최신 반영일)/전전일"로 — 실제 오늘 데이터가 있다는 오해를 막는다.
        pairs = [("전일", max_date), ("전전일", (max_ts - pd.Timedelta(days=1)).date())]
    elif unit == "주별":
        pairs = [("금주", max_date), ("전주", (max_ts - pd.Timedelta(days=7)).date())]
    elif unit == "월별":
        this_month = max_ts.replace(day=1)
        last_month = (this_month - pd.Timedelta(days=1)).replace(day=1)
        pairs = [("이번달", this_month.date()), ("지난달", last_month.date())]
    else:  # 월마감 — 이미 마감된 달만 다루므로 "이번달" 대신 최근 두 마감월을 제공
        last_closed = (max_ts.replace(day=1) - pd.Timedelta(days=1)).replace(day=1)
        prev_closed = (last_closed - pd.Timedelta(days=1)).replace(day=1)
        pairs = [("지난달", last_closed.date()), ("전전달", prev_closed.date())]

    btn_cols = st.columns(len(pairs))
    for col, (label, target_date) in zip(btn_cols, pairs):
        with col:
            st.button(
                label, key=f"{date_key}__{label}_btn", use_container_width=True,
                on_click=_quick_date_apply,
                args=(unit, min_date, max_date, date_key, select_key, target_date),
            )


def _hex_to_rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{alpha})"


def _vs_trend(win_pct, lose_pct, win, lose):
    """두 채널 증감 비교 문구: 둘 다 증가 / 둘 다 감소 / 한쪽만 증가를 구분."""
    if win_pct <= 0:
        return "덜 줄었습니다"
    if lose_pct >= 0:
        return "더 빠르게 늘고 있습니다"
    return f"흐름이 좋습니다({win}는 늘고 {lose}는 줄었습니다)"


def _mark_app_attribution(fig, use_date_axis: bool, x_vals) -> None:
    """2026-11-19부터 APP 실적도 쇼핑검색광고로 집계 → 날짜축 차트에 기준선 표시(해석 시 단절 주의)."""
    if not use_date_axis or not len(x_vals):
        return
    try:
        if pd.Timestamp(max(x_vals)) < APP_ATTRIBUTION_DATE:
            return
    except Exception:
        return
    x = APP_ATTRIBUTION_DATE.strftime("%Y-%m-%d")
    fig.add_shape(type="line", x0=x, x1=x, xref="x", y0=0, y1=1, yref="paper",
                  line=dict(color="#DC2626", width=1.5, dash="dash"))
    fig.add_annotation(x=x, xref="x", y=1, yref="paper", yanchor="bottom", xanchor="left",
                       text="11/19 APP 집계 시작", showarrow=False, font=dict(size=11, color="#DC2626"))


def _trend_xaxis(x_vals, is_daily: bool, tickformat: str = "%m/%d") -> dict:
    """추이 차트 x축 설정. 일별/주별(버킷 수가 많은 단위)은 실제 날짜축 + 기간 필터 버튼으로
    바꿔, 기본으로는 최근 90일만 보여주고 필요하면 버튼으로 기간을 바꿔 볼 수 있게 한다.
    월 단위는 버킷 수가 적어(최대 12개) 기존 카테고리축 그대로가 더 낫다."""
    if not is_daily:
        return dict(type="category", title=None)
    max_x = x_vals[-1]
    default_start = max(x_vals[0], max_x - pd.Timedelta(days=89))
    return dict(
        type="date", title=None, tickformat=tickformat,
        range=[default_start, max_x],
        rangeselector=dict(
            buttons=[
                dict(count=7, label="1주", step="day", stepmode="backward"),
                dict(count=1, label="1개월", step="month", stepmode="backward"),
                dict(count=3, label="3개월", step="month", stepmode="backward"),
                dict(count=6, label="6개월", step="month", stepmode="backward"),
                dict(step="all", label="전체"),
            ],
            x=0, y=1.15, xanchor="left", yanchor="bottom",
            font=dict(size=11),
            bgcolor="#F1F5F9", activecolor="#BFDBFE",
        ),
    )


def _render_category_mix_section(start_ts, end_ts, ref_date, unit, mode, key_prefix):
    """카테고리별 거래액 비중(도넛+표) + 전년비 증감 인사이트. 01·02페이지에서 재사용
    (key_prefix로 위젯 key를 구분해서 두 페이지에 동시에 떠도 충돌 안 나게 한다).
    cattxn_df(카테고리·브랜드 정상/이월/입점, D-1 반영) 기준 — 01·02페이지의 메인
    지표(태블로 원본, D-1)와는 별도 집계."""
    render_section_title(f"카테고리별 거래액 비중 (쇼핑검색광고) · {mode}")
    cat_txn_filter = st.radio(
        "정상/이월/입점", CATTXN_TXN_TYPE_OPTIONS, horizontal=True, key=f"{key_prefix}_cat_txn_filter",
    )

    cat_start = max(start_ts, pd.Timestamp(CATTXN_MIN_DATE))
    cat_end = min(end_ts, pd.Timestamp(CATTXN_MAX_DATE))
    if cat_start > cat_end:
        st.info(f"이 기간에는 카테고리별 데이터가 아직 없습니다 (카테고리 데이터 최신일자: {CATTXN_MAX_DATE}).")
        return

    cat_view = cattxn_df[(cattxn_df["date"] >= cat_start) & (cattxn_df["date"] <= cat_end)]
    cat_rank_all = aggregate_cattxn_by(cat_view, group_col="category", txn_type=cat_txn_filter)
    cat_rank = cat_rank_all[cat_rank_all["쇼핑검색광고_거래액"] > 0].sort_values(
        "쇼핑검색광고_거래액", ascending=False
    ).reset_index(drop=True)

    if cat_rank.empty:
        st.info("카테고리별 쇼핑검색광고 거래액 데이터가 없습니다.")
        return

    # 순 합계(환불·취소로 마이너스인 카테고리까지 포함) — 표의 합계(전체)·비중·도넛 가운데 값의 기준.
    # 도넛 조각만 양수 카테고리로 그린다(마이너스는 조각으로 못 그림).
    cat_total = cat_rank_all["쇼핑검색광고_거래액"].sum()
    cat_table_rank = cat_rank_all[cat_rank_all["쇼핑검색광고_거래액"] != 0].sort_values(
        "쇼핑검색광고_거래액", ascending=False
    ).reset_index(drop=True)
    cat_negative = cat_rank_all[cat_rank_all["쇼핑검색광고_거래액"] < 0].sort_values("쇼핑검색광고_거래액")

    # 비교기간(직전기간 + 전년비)도 cattxn 자체 날짜범위 안에서 별도 산출
    cat_comp_periods = get_comparison_periods(ref_date, unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
    cat_immediate_label = next(iter(cat_comp_periods.keys()))

    def _cat_period_series(period, metric_col="쇼핑검색광고_거래액"):
        if period is None:
            return None
        p_start = max(period[0], pd.Timestamp(CATTXN_MIN_DATE))
        p_end = min(period[1], pd.Timestamp(CATTXN_MAX_DATE))
        if p_start > p_end:
            return None
        p_view = cattxn_df[(cattxn_df["date"] >= p_start) & (cattxn_df["date"] <= p_end)]
        if p_view.empty:
            return None
        return aggregate_cattxn_by(p_view, group_col="category", txn_type=cat_txn_filter).set_index("category")[
            metric_col
        ]

    cat_yoy_series = _cat_period_series(cat_comp_periods.get("전년비"))
    cat_imm_series = _cat_period_series(cat_comp_periods.get(cat_immediate_label))
    ep_yoy_series = _cat_period_series(cat_comp_periods.get("전년비"), metric_col="EP채널_거래액")
    ep_imm_series = _cat_period_series(cat_comp_periods.get(cat_immediate_label), metric_col="EP채널_거래액")

    CAT_TOP_N = 8
    CAT_DONUT_COLORS = ["#1E40AF", "#2563EB", "#3B82F6", "#60A5FA", "#7DD3FC",
                         "#93C5FD", "#0EA5E9", "#0284C7", "#CBD5E1"]
    top_rows = cat_rank.head(CAT_TOP_N)
    rest_sum = cat_rank["쇼핑검색광고_거래액"].iloc[CAT_TOP_N:].sum()
    rest_n = len(cat_rank) - CAT_TOP_N

    donut_labels = top_rows["category"].tolist()
    donut_values = top_rows["쇼핑검색광고_거래액"].tolist()
    if rest_sum > 0:
        donut_labels.append(f"기타 ({rest_n}개)")
        donut_values.append(rest_sum)

    col_donut, col_table = st.columns([1, 1.6])
    with col_donut:
        fig_cat_donut = go.Figure(go.Pie(
            labels=donut_labels, values=donut_values, hole=0.62,
            marker=dict(colors=CAT_DONUT_COLORS[:len(donut_labels)]),
            textinfo="none", sort=False,
        ))
        fig_cat_donut.update_layout(
            height=320, margin=dict(t=10, b=10, l=10, r=10),
            legend=dict(orientation="v", yanchor="middle", y=0.5, xanchor="left", x=1.02, font=dict(size=11)),
            annotations=[dict(
                text=f"총 거래액<br><b>{format_million(cat_total)}</b>",
                x=0.5, y=0.5, showarrow=False, font=dict(size=13),
            )],
        )
        st.plotly_chart(fig_cat_donut, use_container_width=True)
        if not cat_negative.empty:
            st.caption(
                "※ 환불·취소가 매출보다 많아 거래액이 마이너스인 카테고리는 도넛에서 빼고 표에만 표시했어요 — "
                + " · ".join(f"{r['category']} {format_million(r['쇼핑검색광고_거래액'])}" for _, r in cat_negative.iterrows())
            )

    yoy_pct_by_cat = {}
    with col_table:
        cat_table_rows = []
        for _, r in cat_table_rank.iterrows():
            cname = r["category"]
            cur_v = r["쇼핑검색광고_거래액"]
            share = (cur_v / cat_total * 100) if cat_total > 0 else None
            yoy_v = cat_yoy_series.loc[cname] if cat_yoy_series is not None and cname in cat_yoy_series.index else None
            imm_v = cat_imm_series.loc[cname] if cat_imm_series is not None and cname in cat_imm_series.index else None
            yoy_pct = pct_change(cur_v, yoy_v) if yoy_v is not None else None
            imm_pct = pct_change(cur_v, imm_v) if imm_v is not None else None
            if yoy_pct is not None and cur_v > 0:  # 마이너스 카테고리는 증감률이 왜곡돼 인사이트에서 제외
                yoy_pct_by_cat[cname] = (yoy_pct, cur_v, yoy_v)
            cat_table_rows.append({
                "카테고리": cname,
                "거래액": f"{cur_v:,.0f}",
                "비중": f"{share:.1f}%" if share is not None else "-",
                "전년동요일": format_delta_text(yoy_pct) if yoy_v is not None else "-",
                "전년동요일 값": f"{yoy_v:,.0f}" if yoy_v is not None else "-",
                cat_immediate_label: format_delta_text(imm_pct) if imm_v is not None else "-",
                f"{cat_immediate_label} 값": f"{imm_v:,.0f}" if imm_v is not None else "-",
            })
        # 맨 위 합계 행 — 전체 카테고리 합산 기준(전년·직전기간도 전체 합산과 비교)
        tot_cur = cat_total
        tot_yoy = cat_yoy_series.sum() if cat_yoy_series is not None else None
        tot_imm = cat_imm_series.sum() if cat_imm_series is not None else None
        cat_table_rows.insert(0, {
            "카테고리": "합계(전체)",
            "거래액": f"{tot_cur:,.0f}",
            "비중": "100.0%",
            "전년동요일": format_delta_text(pct_change(tot_cur, tot_yoy)) if tot_yoy is not None else "-",
            "전년동요일 값": f"{tot_yoy:,.0f}" if tot_yoy is not None else "-",
            cat_immediate_label: format_delta_text(pct_change(tot_cur, tot_imm)) if tot_imm is not None else "-",
            f"{cat_immediate_label} 값": f"{tot_imm:,.0f}" if tot_imm is not None else "-",
        })
        cat_table_df = pd.DataFrame(cat_table_rows)
        render_comparison_table(
            cat_table_df, delta_cols=["전년동요일", cat_immediate_label], bold_rows={"합계(전체)"},
            highlight_cols=["거래액"],
        )
    cat_comp_strs = [
        f"{lbl} = {p[0].date()} ~ {p[1].date()}" if p else f"{lbl} = 데이터 없음"
        for lbl, p in [(cat_immediate_label, cat_comp_periods.get(cat_immediate_label)),
                       ("전년비", cat_comp_periods.get("전년비"))]
    ]
    st.caption(
        f"ℹ️ 이 표는 1일 전 실적까지 반영됩니다 (최신일자: {CATTXN_MAX_DATE}, 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요) "
        f"· 집계기간: {cat_start.date()} ~ {cat_end.date()} · 비교대상 기간 — {' · '.join(cat_comp_strs)}"
    )
    st.caption("📁 데이터 출처: category_brand_txn_daily.csv ← 정상이월입점_RAW.xlsx (01·02페이지 태블로 원본과는 별도 집계)")

    if yoy_pct_by_cat:
        TOP_N_INSIGHT = 3
        ranked = sorted(yoy_pct_by_cat.items(), key=lambda kv: kv[1][0], reverse=True)
        top_gainers = ranked[:TOP_N_INSIGHT]
        top_decliners = list(reversed(ranked[-TOP_N_INSIGHT:])) if len(ranked) > TOP_N_INSIGHT else list(reversed(ranked))
        # 카테고리 수가 적어 상승/하락 TOP3가 겹치면, 겹치는 항목은 하락 쪽에서 빼서 중복 표시를 막는다.
        gainer_cats = {c for c, _ in top_gainers}
        top_decliners = [item for item in top_decliners if item[0] not in gainer_cats]

        insight_lines = [
            f"📈 전년 대비 거래액이 가장 크게 **늘어난** 카테고리 TOP{len(top_gainers)}: "
            + " · ".join(
                f"**{cat}** {format_delta_text(pct)} ({prev:,.0f} → {cur:,.0f})"
                for cat, (pct, cur, prev) in top_gainers
            ),
        ]
        if top_decliners:
            insight_lines.append(
                f"📉 전년 대비 거래액이 가장 크게 **줄어든** 카테고리 TOP{len(top_decliners)}: "
                + " · ".join(
                    f"**{cat}** {format_delta_text(pct)} ({prev:,.0f} → {cur:,.0f})"
                    for cat, (pct, cur, prev) in top_decliners
                )
            )
        render_insight_box(insight_lines, title="카테고리별 전년비 인사이트")

    # ── EP채널 거래액 (참고용) — 광고 반응은 낮지만 EP(오가닉)에서 반응 좋은 카테고리를
    # 찾아 광고 확대 후보를 가늠해볼 수 있도록, 광고 거래액 유무와 무관하게 EP 거래액
    # 기준으로 별도 집계한다.
    # 환불·취소로 마이너스인 카테고리도 표에는 남긴다(0인 카테고리만 제외) — 광고 표와 같은 기준
    ep_rank = cat_rank_all[cat_rank_all["EP채널_거래액"] != 0].sort_values(
        "EP채널_거래액", ascending=False
    ).reset_index(drop=True)
    if not ep_rank.empty:
        st.divider()
        render_section_title(f"EP채널 거래액 비중 (참고용) · {mode}")
        ep_total = cat_rank_all["EP채널_거래액"].sum()
        ep_table_rows = []
        for _, r in ep_rank.iterrows():
            cname = r["category"]
            cur_v = r["EP채널_거래액"]
            share = (cur_v / ep_total * 100) if ep_total > 0 else None
            yoy_v = ep_yoy_series.loc[cname] if ep_yoy_series is not None and cname in ep_yoy_series.index else None
            imm_v = ep_imm_series.loc[cname] if ep_imm_series is not None and cname in ep_imm_series.index else None
            yoy_pct = pct_change(cur_v, yoy_v) if yoy_v is not None else None
            imm_pct = pct_change(cur_v, imm_v) if imm_v is not None else None
            ep_table_rows.append({
                "카테고리": cname,
                "EP 거래액": f"{cur_v:,.0f}",
                "비중": f"{share:.1f}%" if share is not None else "-",
                "전년동요일": format_delta_text(yoy_pct) if yoy_v is not None else "-",
                "전년동요일 값": f"{yoy_v:,.0f}" if yoy_v is not None else "-",
                cat_immediate_label: format_delta_text(imm_pct) if imm_v is not None else "-",
                f"{cat_immediate_label} 값": f"{imm_v:,.0f}" if imm_v is not None else "-",
            })
        ep_tot_cur = cat_rank_all["EP채널_거래액"].sum()
        ep_tot_yoy = ep_yoy_series.sum() if ep_yoy_series is not None else None
        ep_tot_imm = ep_imm_series.sum() if ep_imm_series is not None else None
        ep_table_rows.insert(0, {
            "카테고리": "합계(전체)",
            "EP 거래액": f"{ep_tot_cur:,.0f}",
            "비중": "100.0%",
            "전년동요일": format_delta_text(pct_change(ep_tot_cur, ep_tot_yoy)) if ep_tot_yoy is not None else "-",
            "전년동요일 값": f"{ep_tot_yoy:,.0f}" if ep_tot_yoy is not None else "-",
            cat_immediate_label: format_delta_text(pct_change(ep_tot_cur, ep_tot_imm)) if ep_tot_imm is not None else "-",
            f"{cat_immediate_label} 값": f"{ep_tot_imm:,.0f}" if ep_tot_imm is not None else "-",
        })
        ep_table_df = pd.DataFrame(ep_table_rows)
        render_comparison_table(
            ep_table_df, delta_cols=["전년동요일", cat_immediate_label], bold_rows={"합계(전체)"},
            highlight_cols=["EP 거래액"],
        )
        st.caption(
            "💡 EP(오가닉) 채널 거래액이 높은 카테고리는 광고 반응 가능성이 있는 확대 후보로 "
            "참고할 수 있습니다 (광고 집행 여부와 무관하게 EP 거래액 기준으로 집계)."
        )


# ════════════════════════════════════════════════════════════════
# PAGE 1: 쇼핑검색광고 실적
# ════════════════════════════════════════════════════════════════
if menu == "쇼핑검색광고 실적":
    # ── 기준일자: 조회단위에 맞춰 일/주/월 단위로 선택 ──
    with st.container(key="page1_filters"):
        c_ref, c_quick, c_mode = st.columns([2, 1.6, 1.3])
        with c_ref:
            if unit == "일별":
                _ensure_default_date("page1_ref_date", MAX_DATE, MIN_DATE, MAX_DATE)
                ref_date = st.date_input("기준일자", min_value=MIN_DATE, max_value=MAX_DATE, key="page1_ref_date")
            else:
                ref_options = build_ref_options(unit, MIN_DATE, MAX_DATE)
                label_to_date = dict(ref_options)
                picker_label = "기준 주차" if unit == "주별" else "기준 월"
                _ensure_valid_select("page1_ref_select", list(label_to_date.keys()))
                chosen = st.selectbox(picker_label, list(label_to_date.keys()), key="page1_ref_select")
                ref_date = label_to_date[chosen]
        with c_quick:
            st.markdown("<div style='margin-top:1.8rem'></div>", unsafe_allow_html=True)
            render_quick_date_buttons(unit, MIN_DATE, MAX_DATE, "page1_ref_date", "page1_ref_select")
        with c_mode:
            mode = st.radio("표시방식", ["누계", "일평균"], horizontal=True, index=1)

    start_ts, end_ts = get_period_bounds(ref_date, unit, MIN_DATE, MAX_DATE)
    cur_label = period_label(start_ts, end_ts, unit)
    cur_days = days_in_period(start_ts, end_ts)

    render_page_header(
        eyebrow="쇼핑검색광고 · 네이버",
        title=f"쇼핑검색광고 실적 — {cur_label}",
        sub=f"조회단위: {unit}  ·  표시방식: {mode}  ·  집계기간: {start_ts.date()} ~ {end_ts.date()} ({cur_days}일)",
    )
    render_source_panel(["tableau", "cattxn", "adcount"])
    if _es := e_sales_note(start_ts, end_ts, "daily"):
        st.info(_es, icon="ℹ️")

    mask =(df["date"] >= start_ts) & (df["date"] <= end_ts)
    view = df.loc[mask].copy()

    if view.empty:
        st.warning("선택한 기간에 데이터가 없습니다.")
        st.stop()

    agg = aggregate(view)

    def scaled(metric, value, days):
        """누계/일평균 모드 적용: base(합산) metric만 일수로 나누고, 비율지표는 그대로 둔다."""
        if value is None:
            return None
        if mode == "일평균" and metric in BASE_METRICS and days:
            return value / days
        return value

    def format_kpi_value(metric, value):
        if value is None:
            return None
        if metric in ("거래액", "광고비", "거래액(총)"):
            return format_million(value)
        if metric in ("ROAS", "ROAS(총)"):
            return format_roas_percent(value)
        return format_value(metric, value)

    # ── 비교기간 (전일/전주/전월비 + 전년비) 산출 ──
    comp_periods = get_comparison_periods(ref_date, unit, MIN_DATE, MAX_DATE)
    comp_aggs = {}
    comp_days = {}
    for label, (p_start, p_end) in comp_periods.items():
        p_view = df[(df["date"] >= p_start) & (df["date"] <= p_end)]
        comp_aggs[label] = aggregate(p_view) if not p_view.empty else None
        comp_days[label] = days_in_period(p_start, p_end)

    def deltas_for(metric):
        out = []
        cur_v = scaled(metric, agg[metric], cur_days)
        for label, p_agg in comp_aggs.items():
            prev_raw = p_agg[metric] if p_agg else None
            prev_v = scaled(metric, prev_raw, comp_days[label])
            prev_str = format_kpi_value(metric, prev_v)
            out.append((label, pct_change(cur_v, prev_v), prev_str))
        return out

    # ── 가장 부진한 전환 구간 진단(퍼널용, 인사이트 박스에도 재사용): 물량이 아니라
    # '전환율'(CTR/UV-클릭율/CR) 기준으로 판단. 전년비가 있으면 그걸 우선 쓰고(더 안정적인
    # 시그널), 없으면 직전기간으로 대체한다.
    funnel_labels = ["노출", "클릭", "방문(UV)", "구매"]
    stage_rate_defs = [("CTR", 1), ("UV/클릭", 2), ("CR", 3)]  # (지표, funnel stage index)
    yoy_agg_avail = comp_aggs.get("전년비")
    rate_candidates = []
    for metric, idx in stage_rate_defs:
        cur_r = agg[metric]
        if yoy_agg_avail is not None:
            pct = pct_change(cur_r, yoy_agg_avail[metric])
            basis = "전년비"
        else:
            pct = None
            basis = None
        if pct is None:
            imm_label, imm_pct, _ = deltas_for(metric)[0]
            pct, basis = imm_pct, imm_label
        if pct is not None:
            rate_candidates.append((idx, metric, pct, basis))

    weak_index, weak_note = None, None
    if rate_candidates:
        w_idx, w_metric, w_pct, w_basis = min(rate_candidates, key=lambda x: x[2])
        if w_pct < 0:
            weak_index = w_idx
            weak_note = f"{w_metric} {w_basis} {format_delta_text(w_pct)}"

    # ── KPI 카드: 메인(거래액·광고비·ROAS·EP채널) + 보조 지표 2단 구성 ──
    def ep_revenue_raw(p_start, p_end):
        """cattxn_df(카테고리 데이터, D-1 반영) 기준 EP채널 거래액 합계. 기간이 cattxn 데이터
        범위를 벗어나면 클립해서 계산하고, 겹치는 데이터가 없으면 None."""
        c_start = max(p_start, pd.Timestamp(CATTXN_MIN_DATE))
        c_end = min(p_end, pd.Timestamp(CATTXN_MAX_DATE))
        if c_start > c_end:
            return None
        ep_view = cattxn_df[(cattxn_df["date"] >= c_start) & (cattxn_df["date"] <= c_end)]
        if ep_view.empty:
            return None
        return aggregate_cattxn(ep_view, "전체", "전체", "전체")["EP채널_거래액"]

    def ep_deltas_for():
        cur_raw = ep_revenue_raw(start_ts, end_ts)
        cur_v = (cur_raw / cur_days) if (mode == "일평균" and cur_raw is not None and cur_days) else cur_raw
        out = []
        for label, (p_start, p_end) in comp_periods.items():
            prev_raw = ep_revenue_raw(p_start, p_end)
            days = comp_days[label]
            prev_v = (prev_raw / days) if (mode == "일평균" and prev_raw is not None and days) else prev_raw
            prev_str = format_million(prev_v) if prev_v is not None else None
            out.append((label, pct_change(cur_v, prev_v), prev_str))
        return cur_v, out

    primary_metrics = ["거래액", "광고비", "ROAS"]
    primary_label_map = {"거래액": "순결제거래액"}
    primary_cards = []
    for m in primary_metrics:
        display_val = scaled(m, agg[m], cur_days)
        base_label = primary_label_map.get(m, m)
        label_txt = base_label if m not in BASE_METRICS else f"{base_label} · {mode}"
        primary_cards.append({"label": label_txt, "value": format_kpi_value(m, display_val), "deltas": deltas_for(m)})

    ep_cur_v, ep_deltas = ep_deltas_for()
    primary_cards.append({
        "label": f"EP채널 거래액 · {mode}",
        "value": format_million(ep_cur_v) if ep_cur_v is not None else "-",
        "deltas": ep_deltas,
    })

    render_kpi_cards(primary_cards, size="lg")
    st.markdown(
        '<div class="kpi-footnote">※ 광고비·거래액·ROAS는 쇼핑검색광고 핵심 지표이며, EP채널 거래액을 나란히 두어 '
        '광고 흐름과 EP 흐름을 함께 볼 수 있게 했습니다.<br>'
        f'📁 광고비·거래액·ROAS 등 = tableau_daily.csv (최신 {MAX_DATE}, 보통 D-1) · '
        f'EP채널 거래액 = category_brand_txn_daily.csv (최신 {CATTXN_MAX_DATE}, 보통 D-1)</div>',
        unsafe_allow_html=True,
    )

    secondary_metrics = ["CR", "결제고객수", "UV", "거래액(총)", "ROAS(총)"]
    secondary_label_map = {"거래액(총)": "총결제거래액", "ROAS(총)": "총결제ROAS"}
    secondary_cards = []
    for m in secondary_metrics:
        display_val = scaled(m, agg[m], cur_days)
        base_label = secondary_label_map.get(m, m)
        label_txt = base_label if m not in BASE_METRICS else f"{base_label} · {mode}"
        secondary_cards.append({"label": label_txt, "value": format_kpi_value(m, display_val), "deltas": deltas_for(m)})

    render_kpi_cards(secondary_cards, size="sm", tier_label="보조 지표")
    st.markdown(
        '<div class="kpi-footnote">※ 거래액·광고비·UV 등 수량·금액 지표는 선택한 '
        f'표시방식({mode}) 기준이며, ROAS·CR·CTR 등 비율지표는 합산이 아닌 재산정한 값입니다.</div>',
        unsafe_allow_html=True,
    )
    comp_period_strs = [
        f"{label} = {period_label(p_start, p_end, unit)}"
        for label, (p_start, p_end) in comp_periods.items()
    ]
    st.caption("📅 비교대상 기간 — " + " · ".join(comp_period_strs))

    # ── 핵심 요약 (규칙 기반 자동 인사이트) ──
    insight_lines = []

    main_moves = []
    for m in ["거래액", "광고비", "ROAS"]:
        lbl, pct, _ = deltas_for(m)[0]
        if pct is not None:
            main_moves.append((m, lbl, pct))
    if main_moves:
        m, lbl, pct = max(main_moves, key=lambda x: abs(x[2]))
        insight_lines.append(f"메인 지표 중 **{m}**이 {lbl} {format_delta_text(pct)}로 가장 크게 움직였습니다.")

    sa_imm_label, sa_imm_pct, _ = deltas_for("거래액")[0]
    ep_imm_pct = ep_deltas[0][1] if ep_deltas else None
    if sa_imm_pct is not None and ep_imm_pct is not None:
        gap = ep_imm_pct - sa_imm_pct
        if gap > 10:
            insight_lines.append(
                f"EP채널 거래액({format_delta_text(ep_imm_pct)})이 쇼핑검색광고 거래액({format_delta_text(sa_imm_pct)})보다 "
                f"{_vs_trend(ep_imm_pct, sa_imm_pct, 'EP', '광고')} — 광고 확대 여지가 있는지 03페이지에서 확인해보세요."
            )
        elif gap < -10:
            insight_lines.append(
                f"쇼핑검색광고 거래액({format_delta_text(sa_imm_pct)})이 EP채널({format_delta_text(ep_imm_pct)})보다 "
                f"{_vs_trend(sa_imm_pct, ep_imm_pct, '광고', 'EP')} — "
                f"{'광고 쪽이 상대적으로 잘 버티고 있습니다' if sa_imm_pct <= 0 else '광고 효과가 상대적으로 뚜렷합니다'}."
            )

    if weak_index is not None:
        insight_lines.append(
            f"퍼널에서는 **{funnel_labels[weak_index]}** 전환 구간이 가장 부진합니다 ({weak_note}) — 아래 실적 퍼널을 확인하세요."
        )

    render_insight_box(insight_lines)

    p1_tabs = st.tabs(["📋 실적요약", "🔻 실적 퍼널", "📈 2026년 추이"])
    with p1_tabs[0]:
        # ── 실적요약 (직전기간 대비 + 전년비) 테이블 ──
        immediate_label = next(iter(comp_periods.keys()))
        prev_agg_for_table = comp_aggs.get(immediate_label)
        prev_days_for_table = comp_days[immediate_label]
        prev_start, prev_end = comp_periods[immediate_label]

        yoy_agg_for_table = comp_aggs.get("전년비")
        yoy_days_for_table = comp_days["전년비"]
        yoy_start, yoy_end = comp_periods["전년비"]

        render_section_title(f"실적요약 · {immediate_label} · 전년비 비교 ({mode})")
        st.caption(src_tag("tableau", "adcount"))

        summary_metrics = ["노출수", "클릭수", "CTR", "CR", "객단가", "결제고객수",
                           "CPC", "CPUV", "UV", "광고비", "거래액", "ROAS",
                           "거래액(총)", "ROAS(총)"]
        summary_label_map = {"거래액(총)": "총결제거래액", "ROAS(총)": "총결제ROAS"}
        prev_col_name = period_label(prev_start, prev_end, unit)
        yoy_col_name = f"전년({period_label(yoy_start, yoy_end, unit)})"
        rows = []
        for m in summary_metrics:
            cur_v = scaled(m, agg[m], cur_days)

            prev_raw = prev_agg_for_table[m] if prev_agg_for_table else None
            prev_v = scaled(m, prev_raw, prev_days_for_table)
            delta = pct_change(cur_v, prev_v)

            yoy_raw = yoy_agg_for_table[m] if yoy_agg_for_table else None
            yoy_v = scaled(m, yoy_raw, yoy_days_for_table)
            yoy_delta = pct_change(cur_v, yoy_v)

            rows.append({
                "지표": summary_label_map.get(m, m),
                prev_col_name: format_value(m, prev_v) if prev_v is not None else "-",
                cur_label: format_value(m, cur_v),
                f"{immediate_label}(%)": format_delta_text(delta),
                yoy_col_name: format_value(m, yoy_v) if yoy_v is not None else "-",
                "전년비(%)": format_delta_text(yoy_delta),
            })
        # 운영 상품수 = 그 날 클릭이 발생한 서로 다른 상품 수의 '일평균' (합계가 아니라 항상 일평균) — 상품 데이터가 있는 기간만 값이 나온다
        op_cur, _ = avg_operating_products(ad_count_df, start_ts, end_ts)
        op_prev, _ = avg_operating_products(ad_count_df, prev_start, prev_end)
        op_yoy, _ = avg_operating_products(ad_count_df, yoy_start, yoy_end)
        if op_cur is not None:
            rows.insert(1, {
                "지표": "운영 상품수(클릭 발생·일평균)",
                prev_col_name: f"{op_prev:,.0f}" if op_prev is not None else "-",
                cur_label: f"{op_cur:,.0f}",
                f"{immediate_label}(%)": format_delta_text(pct_change(op_cur, op_prev)),
                yoy_col_name: f"{op_yoy:,.0f}" if op_yoy is not None else "-",
                "전년비(%)": format_delta_text(pct_change(op_cur, op_yoy)),
            })
        # 매출 발생 상품수: 그 날 상품별 판매액 순합(취소·반품 반영)이 0보다 큰 상품 수의 일평균
        sl_cur, _ = avg_operating_products(ad_count_df, start_ts, end_ts, col="매출상품수")
        sl_prev, _ = avg_operating_products(ad_count_df, prev_start, prev_end, col="매출상품수")
        sl_yoy, _ = avg_operating_products(ad_count_df, yoy_start, yoy_end, col="매출상품수")
        if sl_cur is not None and op_cur is not None:
            rows.insert(2, {
                "지표": "매출 발생 상품수(일평균)",
                prev_col_name: f"{sl_prev:,.0f}" if sl_prev is not None else "-",
                cur_label: f"{sl_cur:,.0f}",
                f"{immediate_label}(%)": format_delta_text(pct_change(sl_cur, sl_prev)),
                yoy_col_name: f"{sl_yoy:,.0f}" if sl_yoy is not None else "-",
                "전년비(%)": format_delta_text(pct_change(sl_cur, sl_yoy)),
            })
        summary_df = pd.DataFrame(rows)

        st.dataframe(
            highlight_current(
                summary_df.style.map(delta_cell_style, subset=[f"{immediate_label}(%)", "전년비(%)"]), [cur_label]),
            use_container_width=True, hide_index=True, height=35 * (len(summary_df) + 1) + 3,
        )
        if op_cur is not None and (op_prev is None or op_yoy is None):
            st.caption(
                "ℹ️ 운영 상품수(그 날 클릭이 발생한 서로 다른 상품 수)는 상품코드가 들어 있는 쇼핑검색리포트 원본으로 변환한 "
                "날짜부터만 집계돼, 그 이전 기간은 '-'로 표시됩니다."
            )
        elif op_cur is None:
            st.caption("ℹ️ 선택한 기간의 운영 상품수 데이터가 없어 행을 숨겼어요 (상품코드가 있는 쇼핑검색리포트 원본 변환 후 표시).")

        # ── 모바일 · PC 나눠 보기 (일일리포트의 모바일/PC 시트) ──
        device_df = load_device_data()
        if device_df is not None:
            render_section_title(f"📱 모바일 · PC 비교 ({mode})")

            def device_agg(dev, p_start, p_end):
                """해당 기간의 모든 날짜가 있을 때만 집계 (일부만 있으면 비교가 틀어져 None)."""
                v = device_df[(device_df["device"] == dev) & (device_df["date"] >= p_start)
                              & (device_df["date"] <= p_end)]
                return aggregate(v) if len(v) == days_in_period(p_start, p_end) else None

            dev_cur = {d: device_agg(d, start_ts, end_ts) for d in ("모바일", "PC")}
            if any(v is None for v in dev_cur.values()):
                st.caption("ℹ️ 선택한 기간의 모바일·PC 데이터가 다 있지 않아 표를 숨겼어요.")
            else:
                dev_prev = {d: device_agg(d, prev_start, prev_end) for d in dev_cur}
                dev_yoy = {d: device_agg(d, yoy_start, yoy_end) for d in dev_cur}
                dev_rows, dev_delta_cols = [], []
                for m in ["광고비", "거래액", "ROAS", "노출수", "클릭수", "CTR", "CPC", "UV", "CR", "객단가",
                          "결제고객수", "거래액(총)", "ROAS(총)", "순결제비중"]:
                    row = {"지표": summary_label_map.get(m, "순결제거래액" if m == "거래액" else m)}
                    for d in dev_cur:
                        cur_v = scaled(m, dev_cur[d][m], cur_days)
                        row[d] = format_value(m, cur_v)
                        for tag, src, days in ((immediate_label, dev_prev[d], prev_days_for_table),
                                               ("전년비", dev_yoy[d], yoy_days_for_table)):
                            base = scaled(m, src[m], days) if src else None
                            row[f"{d} {tag}"] = format_delta_text(pct_change(cur_v, base))
                    total = dev_cur["모바일"][m] + dev_cur["PC"][m] if m in BASE_METRICS else None
                    row["PC 비중"] = f"{dev_cur['PC'][m] / total * 100:,.1f}%" if total else "-"
                    dev_rows.append(row)
                dev_table = pd.DataFrame(dev_rows)
                dev_delta_cols = [c for c in dev_table.columns if c.endswith((immediate_label, "전년비"))]
                st.dataframe(
                    highlight_current(dev_table.style.map(delta_cell_style, subset=dev_delta_cols), ["모바일", "PC"]),
                    use_container_width=True, hide_index=True, height=35 * (len(dev_table) + 1) + 3,
                )
                st.caption(
                    "일일리포트의 모바일·PC 시트 기준 (모바일+PC = 전체) · 네이버 광고 리포트도 모바일·PC만 구분해 앱·웹은 나눌 수 없어요."
                    + (" · ⚠️ 11/19부터 APP 실적이 집계에 포함돼 이후 효율은 이전·전년과 기준이 달라요."
                       if end_ts >= APP_ATTRIBUTION_DATE else "")
                )


    with p1_tabs[1]:
        # ── 실적 퍼널 (노출 → 클릭 → 방문 → 구매) ──
        render_section_title(f"실적 퍼널 (노출 → 클릭 → 방문 → 구매) · {mode}")
        st.caption(src_tag("tableau"))

        funnel_stages = ["노출수", "클릭수", "UV", "결제고객수"]
        funnel_cur_vals = [scaled(m, agg[m], cur_days) for m in funnel_stages]

        funnel_deltas = []
        funnel_yoy_deltas = []
        for m in funnel_stages:
            d = deltas_for(m)
            d_label, d_pct, d_prev = d[0]
            funnel_deltas.append(
                f"{d_label} {format_delta_text(d_pct)} ({d_prev})" if d_pct is not None and d_prev else
                (f"{d_label} {format_delta_text(d_pct)}" if d_pct is not None else f"{d_label} -")
            )
            yoy_entry = next((x for x in d if x[0] == "전년비"), None)
            yoy_pct = yoy_entry[1] if yoy_entry else None
            yoy_prev = yoy_entry[2] if yoy_entry else None
            funnel_yoy_deltas.append(
                f"전년비 {format_delta_text(yoy_pct)} ({yoy_prev})" if yoy_pct is not None and yoy_prev else
                (f"전년비 {format_delta_text(yoy_pct)}" if yoy_pct is not None else "전년비 -")
            )

        render_custom_funnel(
            funnel_labels, funnel_cur_vals, deltas=funnel_deltas, yoy_deltas=funnel_yoy_deltas,
            sub_labels=[f"{cur_label} · {mode}"] * 4,
            colors=["#2563EB", "#0EA5E9", "#F59E0B", "#22C55E"],
            weak_index=weak_index, weak_note=weak_note,
        )
        st.caption("💡 도형 폭은 값 비율이 아니라 보기 좋게 고정한 형태입니다 — 정확한 크기는 옆 숫자를 보세요.")
        st.caption(f"📅 전년비 기준: {'정확히 12개월 전 같은 달(마감 실적 기준)' if unit == '월마감' else '전년 동요일비(364일=52주 전, 요일 정렬)'}")
        if weak_index is not None:
            render_colored_caption(
                f"🔻 **{funnel_labels[weak_index]} 전환 구간이 가장 부진합니다** — {weak_note}. "
                "노출·클릭 등 물량이 아니라 단계별 전환율(CTR/UV·클릭율/CR) 기준 진단이라, "
                "트래픽은 늘어도 이 구간만 새는 중일 수 있습니다."
            )

        funnel_table_rows = []
        prev_val = None
        base_val = funnel_cur_vals[0] if funnel_cur_vals else None
        for flabel, fval in zip(funnel_labels, funnel_cur_vals):
            step_rate = (fval / prev_val * 100) if prev_val else None
            total_rate = (fval / base_val * 100) if base_val else None
            funnel_table_rows.append({
                "단계": flabel,
                "값": f"{fval:,.0f}",
                "이전 단계 대비": f"{step_rate:.1f}%" if step_rate is not None else "-",
                "노출 대비": f"{total_rate:.2f}%" if total_rate is not None else "-",
            })
            prev_val = fval
        st.dataframe(pd.DataFrame(funnel_table_rows), hide_index=True, use_container_width=True)
        st.caption(
            f"💡 '이전 단계 대비'는 CTR(클릭/노출) → UV/클릭 → CR(구매/UV) 순서와 같습니다. "
            f"참고: 객단가 {format_value('객단가', agg['객단가'])} · ROAS {format_value('ROAS', agg['ROAS'])} "
            f"(퍼널 단계에는 포함하지 않고 참고용으로만 표시)"
        )

    with p1_tabs[2]:
        # ── 추이 차트: 2026년 기준 + 전년비 비교선 (조회단위별 집계) ──
        render_section_title(f"2026년 추이 (전년비 비교) · {mode}")
        st.caption(src_tag("tableau"))
        st.caption("지표 선택")
        with st.container(key="pill_trend_metric"):
            metric_choice = st.radio(
                "지표 선택", ALL_METRICS, index=ALL_METRICS.index("거래액"),
                horizontal=True, label_visibility="collapsed", key="trend_metric_choice",
            )

        show_combo = False
        if metric_choice == "거래액":
            show_combo = st.checkbox("광고비 · ROAS 함께 보기 (막대 + 보조축)", value=True, key="trend_combo")

        buckets = build_2026_buckets(df, unit)
        if not buckets:
            st.info("2026년 데이터가 없거나, 선택한 조회단위 기준으로 마감된 구간이 없습니다.")
        else:
            labels, cur_vals, prev_vals = bucket_yoy_series(df, buckets, metric_choice, mode, unit)
            axis_metric_label = metric_choice if metric_choice not in BASE_METRICS else f"{metric_choice} ({mode})"

            # ── 일별/주별은 버킷 수가 많아 카테고리축에 다 우겨넣으면 라벨이 겹쳐 읽기 어렵다.
            # 실제 날짜(date)축으로 바꾸고 레인지슬라이더 + 기본 최근 90일(주별은 약 12주) 확대 뷰를
            # 줘서, 평소엔 최근 구간만 깔끔하게 보고 필요하면 슬라이더를 끌어 전체 연도를 볼 수 있게 한다.
            # 월별/월마감은 버킷 수가 적어(최대 12개) 기존 카테고리축 그대로가 더 낫다.
            is_daily = (unit == "일별")
            use_date_axis = unit in ("일별", "주별")
            x_vals = [dates[0] for _, dates in buckets] if use_date_axis else labels
            line_mode = "lines" if is_daily else "lines+markers"

            show_ma = False
            if is_daily:
                show_ma = st.checkbox("7일 이동평균선 함께 보기 (일별 변동 완화)", value=False, key="trend_ma")

            def _ma7(vals):
                s = pd.Series(vals, dtype="float64")
                return s.rolling(7, min_periods=3).mean().tolist()

            fig = go.Figure()
            is_million_metric = metric_choice in MILLION_SCALE_METRICS

            if show_combo:
                _, ad_cost_vals, ad_cost_prev_vals = bucket_yoy_series(df, buckets, "광고비", mode, unit)
                _, roas_vals, _ = bucket_yoy_series(df, buckets, "ROAS", mode, unit)
                roas_pct_vals = [round(v * 100, 1) if v is not None else None for v in roas_vals]
                ad_cost_plot = _to_million(ad_cost_vals)
                ad_cost_prev_plot = _to_million(ad_cost_prev_vals)
                cur_plot, prev_plot = _to_million(cur_vals), _to_million(prev_vals)

                fig.add_trace(go.Bar(
                    x=x_vals, y=ad_cost_plot, name="광고비", yaxis="y2",
                    marker_color="rgba(148,163,184,0.55)",
                ))
                fig.add_trace(go.Scatter(
                    x=x_vals, y=cur_plot, mode=line_mode, name="거래액(올해)",
                    line=dict(width=2, color="#2563EB"),
                    customdata=roas_pct_vals,
                    hovertemplate="%{x}<br>거래액: %{y:,.1f}백만<br>ROAS: %{customdata}%<extra></extra>",
                ))
                fig.add_trace(go.Scatter(
                    x=x_vals, y=prev_plot, mode=line_mode, name="거래액(전년비)",
                    line=dict(width=2, dash="dash", color="#93C5FD"), connectgaps=True,
                ))
                fig.add_trace(go.Bar(
                    x=x_vals, y=ad_cost_prev_plot, name="광고비(전년비)", yaxis="y2",
                    marker_color="rgba(249,115,22,0.55)",
                    hovertemplate="%{x}<br>전년 광고비: %{y:,.1f}백만<extra></extra>",
                ))
                if show_ma:
                    fig.add_trace(go.Scatter(
                        x=x_vals, y=_ma7(cur_plot), mode="lines", name="거래액 7일 이동평균",
                        line=dict(width=3, color="#F59E0B"),
                    ))
                fig.update_layout(
                    height=480 if is_daily else 440,
                    margin=dict(t=70 if use_date_axis else 20, b=20, l=10, r=10),
                    xaxis=_trend_xaxis(x_vals, use_date_axis, "%m/%d"),
                    yaxis=_money_axis(f"거래액 ({mode})"),
                    yaxis2=dict(**_money_axis("광고비"), overlaying="y", side="right", showgrid=False),
                    hovermode="closest",
                    barmode="group", bargap=0.2,
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                    dragmode="pan",
                )
                _mark_app_attribution(fig, use_date_axis, x_vals)
                st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True})
                st.caption("📊 막대 나란히: 회색=올해 광고비 · 주황=전년 광고비(우측 보조축) · 거래액 라인에 마우스를 올리면 해당 시점 ROAS%가 함께 표시됩니다."
                          + (" 마우스 스크롤로 확대/축소, 클릭한 채로 드래그하면 좌우 이동됩니다." if use_date_axis else "")
                          + (" 위쪽 버튼으로 기간(1주/1개월/3개월/6개월/전체)을 바꿔볼 수 있습니다." if use_date_axis else ""))
            else:
                cur_plot = _to_million(cur_vals) if is_million_metric else cur_vals
                prev_plot = _to_million(prev_vals) if is_million_metric else prev_vals
                fig.add_trace(go.Scatter(
                    x=x_vals, y=cur_plot, mode=line_mode, name="2026년(올해)",
                    line=dict(width=2),
                ))
                fig.add_trace(go.Scatter(
                    x=x_vals, y=prev_plot, mode=line_mode, name="전년비",
                    line=dict(width=2, dash="dash"), connectgaps=True,
                ))
                if show_ma:
                    fig.add_trace(go.Scatter(
                        x=x_vals, y=_ma7(cur_plot), mode="lines", name="7일 이동평균",
                        line=dict(width=3, color="#F59E0B"),
                    ))
                fig.update_layout(
                    height=460 if is_daily else 420,
                    margin=dict(t=70 if use_date_axis else 20, b=20, l=10, r=10),
                    yaxis=_money_axis(axis_metric_label, is_million_metric),
                    xaxis_title=None,
                    xaxis=_trend_xaxis(x_vals, use_date_axis, "%m/%d"),
                    hovermode="closest",
                    dragmode="pan",
                )
                _mark_app_attribution(fig, use_date_axis, x_vals)
                st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True})
                if use_date_axis:
                    default_window_note = "최근 90일" if is_daily else "최근 약 12주"
                    st.caption(f"💡 기본으로 {default_window_note}만 보여줍니다 — 마우스 스크롤로 확대/축소, "
                               "클릭한 채로 드래그하면 좌우 이동됩니다. 위쪽 버튼으로 1주/1개월/3개월/6개월/전체 기간을 바로 바꿔볼 수 있습니다.")

            yoy_basis = "정확히 12개월 전 같은 달(마감 실적 기준)" if unit == "월마감" else "전년 동요일비(364일=52주 전, 요일 정렬)"
            st.caption(f"📅 전년비 비교 기준: {yoy_basis}")


# ════════════════════════════════════════════════════════════════
# PAGE 2: 전년비교
# ════════════════════════════════════════════════════════════════
elif menu == "전년비교":
    render_page_header(
        eyebrow="쇼핑검색광고 · 네이버",
        title="전년비교",
        sub="일자별(전년 동요일) 및 월별 누적 기준으로 전년 대비 실적을 비교합니다.",
    )
    st.caption(
        f"📅 전년비 비교는 전년 동요일(364일 전, 요일 정렬) 기준입니다 · "
        f"데이터는 {MAX_DATE}까지 반영되어 있습니다 (그 이후 실적은 아직 집계 전)."
    )
    render_source_panel(["tableau", "cattxn", "product", "event"])
    tab1, tab2, tab3, tab4, tab5 = st.tabs([
        "일자별 YoY (전년 동요일)", f"{unit} 종합 YoY", "📆 월별 실적 비교 (연간)", "📦 카테고리별 거래액 비중",
        "🎉 행사기간 비교",
    ])

    # ── TAB 1: 일자별 YoY ──
    with tab1:
        with st.container(key="card_yoy1_filter"):
            render_section_title("🔍 비교 구간 선택")
            st.caption(f"조회단위({unit}) 기준으로 비교 구간을 고르면, 전년 동요일(364일 전)과 비교합니다.")

            yoy1_min_date = MIN_DATE + timedelta(days=364)
            if unit == "일별":
                _ensure_default_date("yoy_start", max(yoy1_min_date, MAX_DATE - timedelta(days=29)),
                                      yoy1_min_date, MAX_DATE)
                _ensure_default_date("yoy_end", MAX_DATE, yoy1_min_date, MAX_DATE)
                c1, c2 = st.columns(2)
                with c1:
                    cur_start = st.date_input(
                        "비교 시작일", min_value=yoy1_min_date, max_value=MAX_DATE, key="yoy_start",
                    )
                with c2:
                    cur_end = st.date_input(
                        "비교 종료일", min_value=yoy1_min_date, max_value=MAX_DATE, key="yoy_end",
                    )
            else:
                yoy1_options = build_ref_options(unit, MIN_DATE, MAX_DATE)
                yoy1_label_to_date = dict(yoy1_options)
                yoy1_labels = list(yoy1_label_to_date.keys())
                picker_label = {"주별": "주차", "월별": "월", "월마감": "마감월"}[unit]
                _ensure_valid_select("yoy_start_period", yoy1_labels)
                _ensure_valid_select("yoy_end_period", yoy1_labels)
                c1, c2 = st.columns(2)
                with c1:
                    yoy1_start_label = st.selectbox(f"비교 시작 {picker_label}", yoy1_labels, key="yoy_start_period")
                with c2:
                    yoy1_end_label = st.selectbox(f"비교 종료 {picker_label}", yoy1_labels, key="yoy_end_period")
                cur_start = get_period_bounds(yoy1_label_to_date[yoy1_start_label], unit, MIN_DATE, MAX_DATE)[0].date()
                cur_end = get_period_bounds(yoy1_label_to_date[yoy1_end_label], unit, MIN_DATE, MAX_DATE)[1].date()

            if cur_start > cur_end:
                st.error("시작 구간이 종료 구간보다 늦을 수 없습니다.")
                st.stop()

            if cur_end >= APP_ATTRIBUTION_DATE.date():
                if st.checkbox(
                    "11/19 이전(APP 집계 전·전년과 같은 기준) 구간만 보기", value=False, key="yoy_pre_app",
                    help="11/19부터 APP 실적도 쇼핑검색광고로 집계돼 이후 효율이 높게 나옵니다. 켜면 종료일을 11/18로 잘라 같은 기준끼리 비교해요.",
                ):
                    cur_end = APP_ATTRIBUTION_DATE.date() - timedelta(days=1)
                    if cur_start > cur_end:
                        st.warning("선택한 구간이 모두 11/19 이후라 같은 기준으로 비교할 구간이 없어요.")
                        st.stop()

        if _es := e_sales_note(cur_start, cur_end, "both"):
            st.info(_es, icon="ℹ️")

        cur_range = pd.date_range(cur_start, cur_end, freq="D")
        prev_range = yoy_same_weekday_dates(pd.Series(cur_range))

        cur_view = df[df["date"].isin(cur_range)].copy()
        prev_view = df[df["date"].isin(prev_range)].copy()

        if prev_view.empty:
            st.warning("전년 동요일에 해당하는 데이터가 없습니다. (데이터 시작일 이전)")
        else:
            cur_agg = aggregate(cur_view)
            prev_agg = aggregate(prev_view)

            # ── 해석 · 액션 (선택한 비교 구간 기준 자동 진단, 항상 표시) ──
            _diag = yoy_diagnosis(df, cattxn_df, ad_product_df, list(cur_range), list(prev_range))
            if _diag:
                render_insight_box(
                    [_diag["headline"]] + _diag["reads"],
                    title=f"전년비 해석 · {cur_start} ~ {cur_end}", tone=_diag["tone"],
                )
                if _diag["actions"]:
                    render_insight_box(_diag["actions"], title="이렇게 해보세요 (액션)")
                for _n in _diag["notes"]:
                    st.caption(f"ℹ️ {_n}")

            # ── 카테고리별 광고 효율 전년비 (광고비·ROAS·CR·CPC) ──
            with st.container(key="card_yoy1_cateff"):
                render_section_title("🧮 카테고리별 광고 효율 · 전년비")
                st.caption(src_tag("adprod"))
                _ce1, _ce2 = st.columns(2)
                with _ce1:
                    _ce_group = st.radio("기준", ["대카테고리", "중카테고리", "브랜드"], horizontal=True, key="yoy_cateff_group")
                with _ce2:
                    _ce_own = st.radio("구분", ["전체", "자사", "입점"], horizontal=True, key="yoy_cateff_own")
                _ce_col = {"대카테고리": "대카테고리", "중카테고리": "중카테고리", "브랜드": "브랜드명"}[_ce_group]
                _ce = category_efficiency_yoy(ad_product_df, cur_range, prev_range, _ce_col, _ce_own)
                if _ce.empty:
                    st.info("선택한 구간에 광고 상품 리포트 데이터가 없습니다. (보유 기간 밖이거나 최신일 미반영)")
                else:
                    _ce_total = _ce.iloc[[0]]
                    _ce_rest = _ce.iloc[1:]
                    _ce_rest = _ce_rest[(_ce_rest["광고비|올해"] + _ce_rest["광고비|전년"]) > 0].head(30)
                    _ce = pd.concat([_ce_total, _ce_rest]).reset_index(drop=True)

                    def _m(v):
                        return "-" if pd.isna(v) else f"{v:,.0f}"

                    _ce_disp = pd.DataFrame({_ce_group: _ce[_ce_col]})
                    for _nm in ("판매액", "광고비", "클릭수"):
                        _ce_disp[f"{_nm}(일평균)"] = _ce[f"{_nm}|올해"].apply(_m)
                        _ce_disp[f"{_nm} 전년비"] = _ce[f"{_nm}|전년비"].apply(format_delta_text)
                    for _nm, _f in (("ROAS", lambda v: "-" if pd.isna(v) else f"{v * 100:,.0f}%"),
                                    ("CR", lambda v: "-" if pd.isna(v) else f"{v * 100:.2f}%"),
                                    ("CPC", lambda v: "-" if pd.isna(v) else f"{v:,.0f}")):
                        _ce_disp[f"{_nm}(전년)"] = _ce[f"{_nm}|전년"].apply(_f)
                        _ce_disp[f"{_nm}(올해)"] = _ce[f"{_nm}|올해"].apply(_f)
                        _ce_disp[f"{_nm} 전년비"] = _ce[f"{_nm}|전년비"].apply(format_delta_text)
                    _ce_delta_cols = [c for c in _ce_disp.columns if c.endswith("전년비")]
                    _ce_cur_cols = [c for c in _ce_disp.columns if c.endswith("(올해)") or c.endswith("(일평균)")]
                    st.dataframe(
                        _ce_disp.style.map(delta_cell_style, subset=_ce_delta_cols)
                        .apply(lambda r: ["font-weight:700" if r.name == 0 else "" for _ in r], axis=1)
                        .pipe(highlight_current, _ce_cur_cols),
                        use_container_width=True, hide_index=True,
                        height=min(35 * (len(_ce_disp) + 1) + 3, 560),
                    )
                    st.caption(
                        f"📅 올해 {cur_start} ~ {cur_end} vs 전년 동요일(364일 전) · 판매액·광고비·클릭수는 일평균 · "
                        "ROAS=판매액/광고비, CR=구매수량/클릭수, CPC=광고비/클릭수 · 맨 위 '합계'는 선택한 구분 전체 · 판매액 큰 순 상위 30개 · "
                        "CPC는 낮아져도 클릭 품질이 떨어졌을 수 있어 CR과 함께 보세요."
                        + (" · ⚠️ 11/19부터 APP 집계 시작으로 이후 구간은 효율이 높게 나올 수 있어요." if cur_end >= APP_ATTRIBUTION_DATE.date() else "")
                    )

            with st.container(key="card_yoy1_result"):
                render_section_title("📊 지표 비교")
                st.caption("지표 선택")
                with st.container(key="pill_yoy_metric"):
                    metric_choice2 = st.radio(
                        "지표 선택", WIDE_YOY_METRICS, index=WIDE_YOY_METRICS.index("거래액"),
                        horizontal=True, label_visibility="collapsed", key="yoy_metric",
                    )

                v_cur, v_prev = cur_agg[metric_choice2], prev_agg[metric_choice2]
                delta_pct = pct_change(v_cur, v_prev)

                render_kpi_cards([
                    {
                        "label": f"올해 ({cur_start} ~ {cur_end})",
                        "value": format_value(metric_choice2, v_cur),
                        "deltas": [("전년비", delta_pct, format_value(metric_choice2, v_prev))]
                                  if delta_pct is not None else [],
                    },
                    {
                        "label": f"전년 동요일 ({prev_range.min().date()} ~ {prev_range.max().date()})",
                        "value": format_value(metric_choice2, v_prev),
                        "deltas": [],
                    },
                ])

                # 일자별 라인 비교 (순서상 매칭: n번째 날짜끼리)
                cur_sorted = cur_view.sort_values("date").reset_index(drop=True)
                prev_sorted = prev_view.sort_values("date").reset_index(drop=True)
                n = min(len(cur_sorted), len(prev_sorted))

                is_million2 = metric_choice2 in MILLION_SCALE_METRICS
                fig2_cur = _to_million(cur_sorted[metric_choice2][:n]) if is_million2 else cur_sorted[metric_choice2][:n]
                fig2_prev = _to_million(prev_sorted[metric_choice2][:n]) if is_million2 else prev_sorted[metric_choice2][:n]

                fig2 = go.Figure()
                fig2.add_trace(go.Scatter(
                    x=cur_sorted["date"][:n], y=fig2_cur,
                    mode="lines+markers", name="26년",
                    line=dict(width=2, color="#2563EB"),
                ))
                fig2.add_trace(go.Scatter(
                    x=cur_sorted["date"][:n], y=fig2_prev,
                    mode="lines+markers", name="전년 동요일",
                    line=dict(width=2, color="#93C5FD"),
                ))
                xaxis2 = dict(type="date", tickformat="%m/%d")
                if n <= 10:
                    # 비교 구간이 짧으면(예: 주 초반만 마감된 주차) Plotly가 하루 미만 단위로
                    # 눈금을 쪼개 "00:00, 06:00 ..." 처럼 표시하는 문제가 있어, 하루 단위로 고정한다.
                    xaxis2["dtick"] = "D1"
                fig2.update_layout(
                    height=420, margin=dict(t=20, b=20, l=10, r=10),
                    xaxis=xaxis2, yaxis=_money_axis(metric_choice2, is_million2), hovermode="closest",
                    dragmode="pan",
                )
                st.plotly_chart(fig2, use_container_width=True, config={"scrollZoom": True})

            with st.expander("📋 일자별 상세 (선택한 지표 · 표/Excel)", expanded=False):
                compare_table = pd.DataFrame({
                    "날짜(올해)": cur_sorted["date"][:n].dt.date,
                    "올해": cur_sorted[metric_choice2][:n],
                    "날짜(전년)": prev_sorted["date"][:n].dt.date,
                    "전년": prev_sorted[metric_choice2][:n],
                })
                compare_table["증감률(%)"] = [
                    pct_change(c, p) for c, p in zip(compare_table["올해"], compare_table["전년"])
                ]
                compare_table["증감률(%)"] = compare_table["증감률(%)"].apply(format_delta_text)
                st.dataframe(
                    highlight_current(compare_table.style.map(delta_cell_style, subset=["증감률(%)"]), ["날짜(올해)", "올해"]),
                    use_container_width=True, height=300,
                )
                st.download_button(
                    "📥 Excel 다운로드",
                    data=to_excel_bytes(compare_table),
                    file_name=f"일자별YoY_{cur_start}_{cur_end}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_yoy_daily",
                )

    # ── TAB 2: 조회단위 종합 YoY (여러 지표를 한 표에서 전년 동요일비 비교) ──
    with tab2:
        st.caption(f"사이드바 조회단위({unit}) 기준으로 2026년 각 구간을 전년 동일 구간(요일 정렬)과 "
                  "여러 지표를 한 번에 비교합니다.")
        with st.container(key="pill_wide_mode"):
            wide_mode = st.radio("표시방식", ["누계", "일평균"], horizontal=True, index=1, key="wide_yoy_mode")

        wide_metrics = WIDE_YOY_METRICS
        period_col = {"일별": "일자", "주별": "주차", "월별": "월", "월마감": "마감월"}[unit]

        def _wide_fmt(metric, value):
            if value is None or pd.isna(value):
                return "-"
            if metric == "ROAS":
                return format_roas_percent(value)
            return format_value(metric, value)

        wide_buckets = build_2026_buckets(df, unit)
        if not wide_buckets:
            st.info("2026년 데이터가 없거나, 선택한 조회단위 기준으로 마감된 구간이 없습니다.")
        else:
            labels = [b[0] for b in wide_buckets]
            start_dates = [b[1][0].date() for b in wide_buckets]
            metric_series = {
                m: bucket_yoy_series(df, wide_buckets, m, wide_mode, unit)[1:]  # (cur_vals, prev_vals)
                for m in wide_metrics
            }

            wide_raw_rows = []
            for i, (label, sdate) in enumerate(zip(labels, start_dates)):
                row = {period_col: label, "시작일자": sdate}
                for m in wide_metrics:
                    cur_vals, prev_vals = metric_series[m]
                    row[f"{m} · 전년"] = prev_vals[i]
                    row[f"{m} · 올해"] = cur_vals[i]
                    row[f"{m} · YoY%"] = pct_change(cur_vals[i], prev_vals[i])
                wide_raw_rows.append(row)
            wide_raw = pd.DataFrame(wide_raw_rows)

            # ── 요약: YoY%만 한눈에 (상단) ──
            with st.container(key="card_yoy2_summary"):
                render_section_title("📊 YoY% 요약")
                yoy_summary_cols = {period_col: wide_raw[period_col]}
                yoy_only_names = []
                for m in wide_metrics:
                    col = f"{m} · YoY%"
                    yoy_summary_cols[m] = wide_raw[col].apply(format_delta_text)
                    yoy_only_names.append(m)
                yoy_summary_display = pd.DataFrame(yoy_summary_cols)
                st.dataframe(
                    yoy_summary_display.style.map(delta_cell_style, subset=yoy_only_names),
                    use_container_width=True, hide_index=True, height=320,
                )

            # ── 상세: 지표별 전년/올해 원값 + YoY% ──
            with st.expander("📋 상세 · 지표별 전년·올해 원값 (표/Excel)", expanded=False):
                display_cols = {period_col: wide_raw[period_col], "시작일자": wide_raw["시작일자"]}
                yoy_col_names = []
                for m in wide_metrics:
                    display_cols[f"{m} · 전년"] = wide_raw[f"{m} · 전년"].apply(lambda v, mm=m: _wide_fmt(mm, v))
                    display_cols[f"{m} · 올해"] = wide_raw[f"{m} · 올해"].apply(lambda v, mm=m: _wide_fmt(mm, v))
                    yoy_col = f"{m} · YoY%"
                    display_cols[yoy_col] = wide_raw[yoy_col].apply(format_delta_text)
                    yoy_col_names.append(yoy_col)
                wide_display = pd.DataFrame(display_cols)

                st.dataframe(
                    highlight_current(wide_display.style.map(delta_cell_style, subset=yoy_col_names),
                                      [f"{m} · 올해" for m in wide_metrics]),
                    use_container_width=True, hide_index=True, height=560,
                )
                st.download_button(
                    "📥 Excel 다운로드",
                    data=to_excel_bytes(wide_raw),
                    file_name=f"{unit}종합YoY_{start_dates[0]}_{start_dates[-1]}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_yoy_wide",
                )
                wide_yoy_basis = "정확히 12개월 전 같은 달(마감 실적 기준)" if unit == "월마감" else "전년 동요일비(364일=52주 전, 요일 정렬)"
                st.caption(
                    f"📅 전년비 비교 기준: {wide_yoy_basis} · 비율지표(ROAS·CTR·CR·객단가·순결제비중)는 "
                    "일자별 값을 평균내지 않고 분자/분모를 합산한 뒤 재계산한 값입니다."
                )

    # ── TAB 3: 월별 실적 비교 (연간, 26년|전년비|25년 매트릭스) ──
    with tab3:
        render_section_title("📆 월별 실적 비교 (연간)")
        render_monthly_comparison_table(
            df[["date", "거래액", "광고비", "UV", "결제고객수"]], "전체",
        )
        st.caption("📁 데이터 출처: tableau_daily.csv (01페이지와 동일 소스)")

    # ── TAB 4: 카테고리별 거래액 비중 (01페이지와 동일 섹션 + 전년비 인사이트) ──
    with tab4:
        c2_ref, c2_mode = st.columns([2, 1.3])
        with c2_ref:
            if unit == "일별":
                _ensure_default_date("page2_cat_ref_date", CATTXN_MAX_DATE, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
                cat2_ref_date = st.date_input("기준일자", min_value=CATTXN_MIN_DATE, max_value=CATTXN_MAX_DATE,
                                               key="page2_cat_ref_date")
            else:
                cat2_ref_options = build_ref_options(unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
                cat2_label_to_date = dict(cat2_ref_options)
                picker_label = "기준 주차" if unit == "주별" else "기준 월"
                _ensure_valid_select("page2_cat_ref_select", list(cat2_label_to_date.keys()))
                cat2_chosen = st.selectbox(picker_label, list(cat2_label_to_date.keys()), key="page2_cat_ref_select")
                cat2_ref_date = cat2_label_to_date[cat2_chosen]
        with c2_mode:
            cat2_mode = st.radio("표시방식", ["누계", "일평균"], horizontal=True, index=1, key="page2_cat_mode")

        cat2_start_ts, cat2_end_ts = get_period_bounds(cat2_ref_date, unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
        _render_category_mix_section(cat2_start_ts, cat2_end_ts, cat2_ref_date, unit, cat2_mode, key_prefix="page2")

    # ── TAB 5: 행사기간 비교 (EP 대시보드 12번 페이지와 같은 방식 — 두 구간을 일평균으로 맞대본다) ──
    with tab5:
        render_section_title("🎉 행사기간 비교")
        st.caption(src_tag("tableau", "event"))
        st.caption(
            "행사 시작·종료일은 조회단위·전년 동요일(364일) 로직과 무관하게 해마다 며칠씩 밀리기 때문에, "
            "'이번 행사'와 '비교할 행사'를 직접 골라 두 구간을 일평균으로 비교합니다."
        )
        ev_cal = load_event_calendar()
        if not ev_cal.empty:
            ev_cal = ev_cal[ev_cal["시작일"].dt.date <= MAX_DATE].reset_index(drop=True)
        ev_labels = (
            ev_cal.apply(
                lambda r: f"{int(r['연도'])}.{int(r['월']):02d} · {r['행사명']} "
                          f"({r['시작일']:%m/%d}~{r['종료일']:%m/%d})", axis=1,
            ).tolist() if not ev_cal.empty else []
        )
        if not ev_labels:
            st.warning("event_calendar.csv에서 행사 목록을 불러오지 못했어요 — 아래에서 기간을 직접 선택해주세요.")

        ev_c1, ev_c2 = st.columns(2)
        with ev_c1:
            ev_b_label = st.selectbox(
                "이번 행사", ev_labels, index=len(ev_labels) - 1, key="event_b_select",
            ) if ev_labels else None
        ev_default_a_idx = 0
        if ev_b_label is not None:
            ev_row_b = ev_cal.iloc[ev_labels.index(ev_b_label)]
            ev_same_slot = ev_cal[(ev_cal["연도"] == ev_row_b["연도"] - 1) & (ev_cal["월"] == ev_row_b["월"])]
            # 달력에 '전년비교행사'가 적혀 있으면(같은 달에 행사가 둘 이상인 경우 등) 그 전년 행사를 우선 비교 대상으로 쓴다
            if "전년비교행사" in ev_cal.columns and pd.notna(ev_row_b.get("전년비교행사")):
                ev_pref = ev_cal[(ev_cal["연도"] == ev_row_b["연도"] - 1) & (ev_cal["행사명"] == ev_row_b["전년비교행사"])]
                if not ev_pref.empty:
                    ev_same_slot = ev_pref
                    st.caption(f"ℹ️ 행사 달력에서 이 행사의 전년 비교 대상으로 '{ev_row_b['전년비교행사']}'(전년)이 지정돼 있어 기본값으로 골랐어요.")
            ev_default_a_idx = (
                int(ev_same_slot.index[0]) if not ev_same_slot.empty else max(ev_labels.index(ev_b_label) - 1, 0)
            )
        with ev_c2:
            ev_a_label = st.selectbox(
                "비교할 행사 (보통 작년 같은 행사)", ev_labels, index=ev_default_a_idx,
                key=f"event_a_select::{ev_b_label}",
            ) if ev_labels else None

        def _event_default_range(label, fallback):
            if label is None:
                return fallback
            r = ev_cal.iloc[ev_labels.index(label)]
            s, e = max(r["시작일"].date(), MIN_DATE), min(r["종료일"].date(), MAX_DATE)
            return (min(s, e), e)

        ev_default_a = _event_default_range(ev_a_label, (MAX_DATE - timedelta(days=13), MAX_DATE - timedelta(days=7)))
        ev_default_b = _event_default_range(ev_b_label, (MAX_DATE - timedelta(days=6), MAX_DATE))
        if ev_b_label is not None and ev_cal.iloc[ev_labels.index(ev_b_label)]["종료일"].date() > MAX_DATE:
            st.caption(f"ℹ️ 이번 행사는 아직 진행 중이라 데이터가 있는 {MAX_DATE:%m/%d}까지만 기본값으로 채웠어요.")
        st.caption("자동으로 채워진 기간이 실제 행사일과 다르면 아래에서 직접 조정할 수 있어요.")

        ev_d1, ev_d2 = st.columns(2)
        with ev_d1:
            ev_a_in = st.date_input(
                "비교 기간", value=ev_default_a, min_value=MIN_DATE, max_value=MAX_DATE,
                key=f"event_range_a::{ev_a_label}",
            )
        with ev_d2:
            ev_b_in = st.date_input(
                "이번 기간", value=ev_default_b, min_value=MIN_DATE, max_value=MAX_DATE,
                key=f"event_range_b::{ev_b_label}",
            )

        ev_cmp_label = st.radio(
            "비교 기준", ["행사 진행일 (N일차끼리)", "동요일 (같은 요일끼리)"], horizontal=True, key="event_cmp_mode",
            help="행사 진행일: 행사 첫날부터 1일차·2일차…끼리 비교해요(보통은 이 기준). "
                 "동요일: 행사 시작 요일이 작년과 다를 때(예: 올해 월~월 / 작년 금~금) 같은 요일끼리 맞춰 비교해요.",
        )
        ev_cmp_mode = "동요일" if ev_cmp_label.startswith("동요일") else "진행일"

        if not (isinstance(ev_a_in, tuple) and len(ev_a_in) == 2 and isinstance(ev_b_in, tuple) and len(ev_b_in) == 2):
            st.info("두 기간 모두 시작일~종료일을 선택해주세요.")
        else:
            ev_range_a = (pd.Timestamp(ev_a_in[0]), pd.Timestamp(ev_a_in[1]))
            ev_range_b = (pd.Timestamp(ev_b_in[0]), pd.Timestamp(ev_b_in[1]))
            ev_label_a = ev_a_label.split(" · ")[0] if ev_a_label else "비교 기간"
            ev_label_b = ev_b_label.split(" · ")[0] if ev_b_label else "이번 기간"
            ev_have = set(pd.to_datetime(df["date"].unique()))
            ev_days_a, ev_days_b = resolve_event_days(ev_have, ev_range_a, ev_range_b, ev_cmp_mode)
            ev_m_a = event_days_metrics(df, ev_days_a)
            ev_m_b = event_days_metrics(df, ev_days_b)

            def _fmt_ev_days(ds):
                """실제로 비교에 쓰는 날짜를 짧게: 이어진 날짜는 '11/21~11/23', 아니면 '11/24, 11/25'."""
                if not ds:
                    return "-"
                contig = all((ds[i + 1] - ds[i]).days == 1 for i in range(len(ds) - 1))
                if contig and len(ds) > 1:
                    return f"{ds[0]:%Y-%m-%d}~{ds[-1]:%m-%d} ({len(ds)}일)"
                return ", ".join(f"{d:%m/%d}" for d in ds) + f" ({len(ds)}일)"

            if ev_m_a is None or ev_m_b is None:
                st.warning("선택한 기간 중 데이터가 없는 구간이 있습니다.")
            else:
                st.markdown(
                    f"<div style='background:#F8FAFC;border:1px solid #E5E9F0;border-radius:8px;padding:10px 14px;margin:8px 0;'>"
                    f"<div style='font-size:0.85rem;'>📅 <b>{ev_label_b}</b> {_fmt_ev_days(ev_days_b)}"
                    f" &nbsp;vs&nbsp; <b>{ev_label_a}</b> {_fmt_ev_days(ev_days_a)}"
                    f" &nbsp;·&nbsp; <b>{'동요일' if ev_cmp_mode == '동요일' else '행사 진행일'}</b> 기준 {ev_m_b['_ndays']}일 비교</div>"
                    f"<div style='font-size:0.76rem;color:#6B7280;margin-top:3px;'>선택한 기간: 이번 {ev_b_in[0]}~{ev_b_in[1]} · "
                    f"비교 {ev_a_in[0]}~{ev_a_in[1]} 중 위 날짜만 사용</div>"
                    f"<div style='font-size:0.76rem;color:#6B7280;margin-top:3px;'>대응 날짜(이번 ↔ 비교): "
                    f"{describe_event_pairs(ev_days_a, ev_days_b, ev_cmp_mode)}</div>"
                    f"<div style='font-size:0.76rem;color:#6B7280;margin-top:3px;'>거래액·광고비·UV·결제고객수는 일평균(비교한 날짜의 합계 ÷ 일수), "
                    f"ROAS·CTR·CR·객단가는 비교한 날짜 전체의 분자/분모로 다시 계산한 값입니다.</div></div>",
                    unsafe_allow_html=True,
                )
                if ev_cmp_mode == "동요일":
                    ev_dropped = [d for d in pd.date_range(ev_range_b[0], ev_range_b[1])
                                  if d in ev_have and d not in set(ev_days_b)]
                    if ev_dropped:
                        st.caption(
                            "ℹ️ 같은 요일 짝이 없어서 비교에서 뺀 이번 기간 날짜: "
                            + ", ".join(f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]})" for d in ev_dropped)
                        )
                elif ev_m_a["_ndays"] != ev_m_b["_ndays"]:
                    st.caption(f"⚠️ 비교 기간이 이번 기간보다 짧아요 ({ev_m_a['_ndays']}일 vs {ev_m_b['_ndays']}일) — "
                               "있는 날짜까지만 비교해요.")

                ev_card_metrics = ["거래액", "광고비", "ROAS", "CTR", "CR", "객단가", "UV", "결제고객수"]

                def _ev_fmt(m, v):
                    return format_million(v) if m in ("거래액", "광고비") else format_value(m, v)

                render_kpi_cards([
                    {
                        "label": m + (" · 일평균" if m in EVENT_AVG_METRICS else ""),
                        "value": _ev_fmt(m, ev_m_b[m]),
                        "deltas": [(f"{ev_label_a}비", pct_change(ev_m_b[m], ev_m_a[m]), _ev_fmt(m, ev_m_a[m]))],
                    } for m in ev_card_metrics
                ])

                # ── 행사 N일차 정렬 라인 비교 ──
                render_section_title("📈 행사 일차별 추이")
                ev_metric = st.radio(
                    "지표", WIDE_YOY_METRICS, index=WIDE_YOY_METRICS.index("거래액"),
                    horizontal=True, key="event_metric",
                )
                ev_series = df.set_index("date")[ev_metric]
                ev_is_m = ev_metric in MILLION_SCALE_METRICS
                fig_ev = go.Figure()
                for _days, _lbl, _color in [(ev_days_a, ev_label_a, "#93C5FD"), (ev_days_b, ev_label_b, "#2563EB")]:
                    _vals = [ev_series.get(d) for d in _days]
                    _y = _to_million(_vals) if ev_is_m else _vals
                    fig_ev.add_trace(go.Scatter(
                        x=list(range(1, len(_days) + 1)), y=_y, mode="lines+markers", name=_lbl,
                        line=dict(width=2, color=_color),
                        customdata=[f"{d:%m/%d}({'월화수목금토일'[d.weekday()]})" for d in _days],
                        hovertemplate="%{x}번째 · %{customdata}<br>%{y:,.2f}<extra>" + _lbl + "</extra>",
                    ))
                fig_ev.update_layout(
                    height=380, margin=dict(t=20, b=20, l=10, r=10),
                    xaxis=dict(title="행사 N일차" if ev_cmp_mode == "진행일" else "대응 순서 (같은 요일끼리)", dtick=1),
                    yaxis=_money_axis(ev_metric, ev_is_m),
                    hovermode="closest", dragmode="pan",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                )
                st.plotly_chart(fig_ev, use_container_width=True, config={"scrollZoom": True})

                # ── 지표별 상세 ──
                render_section_title("📋 지표별 상세")
                ev_rows = []
                for m in WIDE_YOY_METRICS:
                    ev_rows.append({
                        "지표": m + (" (일평균)" if m in EVENT_AVG_METRICS else ""),
                        ev_label_a: format_value(m, ev_m_a[m]),
                        ev_label_b: format_value(m, ev_m_b[m]),
                        "증감률": format_delta_text(pct_change(ev_m_b[m], ev_m_a[m])),
                    })
                ev_table = pd.DataFrame(ev_rows)
                st.dataframe(
                    highlight_current(ev_table.style.map(delta_cell_style, subset=["증감률"]), [ev_label_b]),
                    use_container_width=True, hide_index=True,
                )
                st.download_button(
                    "📥 Excel 다운로드", data=to_excel_bytes(ev_table),
                    file_name=f"행사기간비교_{ev_b_in[0]}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="dl_event_compare",
                )

                # ── 카테고리별 거래액 변동 (cattxn, 1일 전까지 반영) ──
                render_section_title("📦 카테고리별 거래액 변동")
                ev_channel = st.radio(
                    "채널", ["쇼핑검색광고", "EP채널", "합계"], horizontal=True, key="event_cat_channel",
                    help="위 '지표별 상세'의 거래액은 쇼핑검색광고 거래액이에요. 같은 기준으로 비교하려면 '쇼핑검색광고'를 보세요. "
                         "'합계'는 EP채널 거래액까지 더한 값이라 지표별 상세와 숫자가 달라요.",
                )
                ev_cat_days_a, ev_cat_days_b = resolve_event_days(
                    set(pd.to_datetime(cattxn_df["date"].unique())), ev_range_a, ev_range_b, ev_cmp_mode,
                )

                def _bold_total(styler):
                    return styler.apply(
                        lambda r: ["font-weight:700;border-bottom:2px solid #9CA3AF"] * len(r) if r.name == 0 else [""] * len(r),
                        axis=1,
                    )

                def _prepend_total(t, a, b, label="합계"):
                    """표 맨 위에 합계 행(일평균 A·B·증감)을 붙인다. t: 이름 열이 맨 앞에 있는 서식 적용된 표."""
                    net = b - a
                    row = {c: "" for c in t.columns}
                    row[t.columns[0]] = label
                    for c in t.columns:
                        if c.endswith("(일평균)") and c.startswith(ev_label_a):
                            row[c] = f"{a:,.0f}"
                        elif c.endswith("(일평균)") and c.startswith(ev_label_b):
                            row[c] = f"{b:,.0f}"
                    if "증감액(일평균)" in t.columns:
                        row["증감액(일평균)"] = f"{net:+,.0f}"
                    row["증감률"] = format_delta_text(pct_change(b, a))
                    if "기여도" in t.columns:
                        row["기여도"] = f"{net / a * 100:+.1f}%p" if a else "-"
                    return pd.concat([pd.DataFrame([row]), t], ignore_index=True)

                # 지표별 상세(태블로)와 이 분해(category_brand_txn_daily)의 합계가 맞는지 대조
                if ev_cat_days_a and ev_cat_days_b:
                    _rc_a = event_channel_total(cattxn_df, ev_cat_days_a, ev_channel)
                    _rc_b = event_channel_total(cattxn_df, ev_cat_days_b, ev_channel)
                    _tab_a, _tab_b = ev_m_a["거래액"], ev_m_b["거래액"]
                    if ev_channel == "쇼핑검색광고":
                        _bad = event_source_mismatch_days(df, cattxn_df, list(ev_cat_days_a) + list(ev_cat_days_b))
                        _rc_txt = (
                            f"✅ 위 '지표별 상세' 거래액(일평균) {ev_label_a} {_tab_a:,.0f} → {ev_label_b} {_tab_b:,.0f} "
                            f"({format_delta_text(pct_change(_tab_b, _tab_a))}) / 이 분해 합계 {_rc_a:,.0f} → {_rc_b:,.0f} "
                            f"({format_delta_text(pct_change(_rc_b, _rc_a))})"
                        )
                        if _bad:
                            st.warning(
                                "⚠️ 아래 날짜는 '정상이월입점' 파일의 쇼핑검색광고 거래액이 태블로 일일리포트와 달라요 "
                                "(최근 D-1 데이터는 다음 날 보정될 수 있어요): "
                                + " · ".join(f"{d:%m/%d} (카테고리 {c:,.0f} vs 태블로 {t:,.0f})" for d, c, t in _bad)
                                + " — 이 날짜가 포함돼 합계가 지표별 상세와 어긋납니다. 해당 파일을 다시 받아 업데이트해주세요."
                            )
                        else:
                            st.caption(_rc_txt)
                    else:
                        st.caption(
                            f"ℹ️ '{ev_channel}' 기준이라 위 '지표별 상세'(쇼핑검색광고 거래액 {_tab_a:,.0f} → {_tab_b:,.0f}, "
                            f"{format_delta_text(pct_change(_tab_b, _tab_a))})와 숫자가 달라요. "
                            f"이 분해 합계(일평균): {_rc_a:,.0f} → {_rc_b:,.0f} ({format_delta_text(pct_change(_rc_b, _rc_a))})"
                        )
                ev_cat = event_category_compare(cattxn_df, ev_cat_days_a, ev_cat_days_b, ev_channel)
                if ev_cat.empty or not ev_cat.attrs.get("ndays", (0, 0))[0] or not ev_cat.attrs["ndays"][1]:
                    st.info("카테고리 데이터가 없는 구간이 있어 비교할 수 없습니다.")
                else:
                    ev_na, ev_nb = ev_cat.attrs["ndays"]
                    ev_up = ev_cat.sort_values("증감액", ascending=False).head(3)
                    ev_down = ev_cat.sort_values("증감액").head(3)
                    ev_lines = [
                        "📈 일평균 거래액이 가장 크게 **늘어난** 카테고리: " + " · ".join(
                            f"**{r['category']}** {format_delta_text(r['증감률'])} ({r['A']:,.0f} → {r['B']:,.0f})"
                            for _, r in ev_up.iterrows() if r["증감액"] > 0
                        ),
                        "📉 일평균 거래액이 가장 크게 **줄어든** 카테고리: " + " · ".join(
                            f"**{r['category']}** {format_delta_text(r['증감률'])} ({r['A']:,.0f} → {r['B']:,.0f})"
                            for _, r in ev_down.iterrows() if r["증감액"] < 0
                        ),
                    ]
                    render_insight_box(ev_lines, title=f"행사기간 카테고리 변동 ({ev_channel})")
                    ev_cat_table = pd.DataFrame({
                        "카테고리": ev_cat["category"],
                        f"{ev_label_a} (일평균)": ev_cat["A"].apply(lambda v: f"{v:,.0f}"),
                        f"{ev_label_b} (일평균)": ev_cat["B"].apply(lambda v: f"{v:,.0f}"),
                        "증감액(일평균)": ev_cat["증감액"].apply(lambda v: f"{v:+,.0f}"),
                        "증감률": ev_cat["증감률"].apply(format_delta_text),
                    })
                    ev_cat_table = _prepend_total(ev_cat_table, float(ev_cat["A"].sum()), float(ev_cat["B"].sum()))
                    st.dataframe(
                        _bold_total(highlight_current(ev_cat_table.style.map(delta_cell_style, subset=["증감률"]).map(signed_cell_style, subset=["증감액(일평균)"]),
                                          [f"{ev_label_b} (일평균)"])),
                        use_container_width=True, hide_index=True,
                        height=min(35 * (len(ev_cat_table) + 1) + 3, 560),
                    )
                    st.caption(
                        f"카테고리 데이터는 1일 전 실적까지 반영됩니다(최신일자: {CATTXN_MAX_DATE}, 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요) · "
                        f"집계일수 {ev_label_a} {ev_na}일 / {ev_label_b} {ev_nb}일 · "
                        "📁 데이터 출처: category_brand_txn_daily.csv (위 지표 카드의 태블로 원본과는 별도 집계)"
                    )

                # ── 어디서 빠졌나: 정상/이월/입점 · 카테고리 · 브랜드 · 상품 분해 ──
                if ev_cat_days_a and ev_cat_days_b:
                    render_section_title("🔍 어디서 늘고 빠졌나 (정상/이월/입점 · 카테고리 · 브랜드 · 상품)")
                    st.caption(src_tag("cattxn", "product"))
                    st.caption(
                        f"위와 같은 비교 기준·날짜({ev_label_b} vs {ev_label_a}), 채널 '{ev_channel}'로 일평균 거래액을 쪼개 봅니다. "
                        "기여도는 전체 거래액(비교 기간 일평균) 대비 그 항목의 증감액이 몇 %p인지예요 — 항목별 기여도를 모두 더하면 전체 증감률이 됩니다."
                    )
                    ev_bd_total = event_breakdown_compare(cattxn_df, ev_cat_days_a, ev_cat_days_b, ["txn_type"], ev_channel)
                    ev_tot_a, ev_tot_b = ev_bd_total.attrs["total"]

                    def _bd_fmt(frame, name_cols, name_labels):
                        t = pd.DataFrame({lbl: frame[c] if c != "brand" else frame[c].map(brand_label)
                                          for c, lbl in zip(name_cols, name_labels)})
                        t[f"{ev_label_a} (일평균)"] = frame["A"].apply(lambda v: f"{v:,.0f}")
                        t[f"{ev_label_b} (일평균)"] = frame["B"].apply(lambda v: f"{v:,.0f}")
                        t["증감액(일평균)"] = frame["증감액"].apply(lambda v: f"{v:+,.0f}")
                        t["증감률"] = frame["증감률"].apply(format_delta_text)
                        t["기여도"] = frame["기여도"].apply(lambda v: "-" if pd.isna(v) else f"{v:+.1f}%p")
                        return t

                    ev_bd_total = ev_bd_total.sort_values("B", ascending=False).reset_index(drop=True)
                    st.markdown("**① 정상 / 이월 / 입점별**")
                    ev_t1 = _prepend_total(_bd_fmt(ev_bd_total, ["txn_type"], ["구분"]), ev_tot_a, ev_tot_b)
                    st.dataframe(
                        _bold_total(highlight_current(ev_t1.style.map(delta_cell_style, subset=["증감률"]).map(signed_cell_style, subset=["증감액(일평균)"]),
                                          [f"{ev_label_b} (일평균)"])),
                        use_container_width=True, hide_index=True, height=35 * (len(ev_t1) + 1) + 3,
                    )

                    st.markdown("**② 카테고리 · 브랜드별 (구분을 골라 좁혀볼 수 있어요)**")
                    bd1, bd2, bd3 = st.columns([1.4, 1.6, 1.2])
                    with bd1:
                        ev_bd_txn = st.radio("구분", ["전체", "정상", "이월", "입점"], horizontal=True, key="event_bd_txn")
                    with bd2:
                        ev_bd_level_label = st.radio(
                            "단위", ["카테고리", "브랜드", "카테고리 × 브랜드"], horizontal=True, key="event_bd_level",
                        )
                    with bd3:
                        ev_bd_dir = st.radio("보기", ["감소만", "증가만", "전체"], horizontal=True, key="event_bd_dir")
                    ev_bd_cols = {"카테고리": ["category"], "브랜드": ["brand"],
                                  "카테고리 × 브랜드": ["category", "brand"]}[ev_bd_level_label]
                    ev_bd_names = {"category": "카테고리", "brand": "브랜드"}
                    ev_bd = event_breakdown_compare(cattxn_df, ev_cat_days_a, ev_cat_days_b, ev_bd_cols, ev_channel, ev_bd_txn)
                    bd_a, bd_b = ev_bd.attrs["total"]
                    if ev_bd.empty or not bd_a:
                        st.info("조건에 맞는 데이터가 없습니다.")
                    else:
                        bd_net = bd_b - bd_a
                        ev_down_sum = ev_bd.loc[ev_bd["증감액"] < 0, "증감액"].sum()
                        ev_up_sum = ev_bd.loc[ev_bd["증감액"] > 0, "증감액"].sum()
                        render_insight_box(
                            [
                                f"{ev_bd_txn} 합계 일평균 거래액 {bd_a:,.0f} → {bd_b:,.0f} "
                                f"(**{bd_net:+,.0f}**, {format_delta_text(pct_change(bd_b, bd_a))})",
                                f"📉 줄어든 항목들의 감소분 합계 {ev_down_sum:,.0f} · 📈 늘어난 항목들의 증가분 합계 {ev_up_sum:+,.0f}",
                            ],
                            title=f"{ev_bd_txn} · {ev_bd_level_label} 기준",
                        )
                        if ev_bd_dir == "감소만":
                            ev_bd_view = ev_bd[ev_bd["증감액"] < 0].sort_values("증감액")
                        elif ev_bd_dir == "증가만":
                            ev_bd_view = ev_bd[ev_bd["증감액"] > 0].sort_values("증감액", ascending=False)
                        else:
                            ev_bd_view = ev_bd.sort_values("B", ascending=False)
                        ev_bd_view = ev_bd_view[ev_bd_view["증감액"].abs() >= 0.5] if ev_bd_dir != "전체" else ev_bd_view
                        if ev_bd_view.empty:
                            st.info(f"'{ev_bd_dir}'에 해당하는 항목이 없습니다.")
                        else:
                            ev_t2 = _prepend_total(
                                _bd_fmt(ev_bd_view, ev_bd_cols, [ev_bd_names[c] for c in ev_bd_cols]), bd_a, bd_b,
                                label=f"합계 ({ev_bd_txn} 전체)",
                            )
                            st.dataframe(
                                _bold_total(highlight_current(ev_t2.style.map(delta_cell_style, subset=["증감률"]).map(signed_cell_style, subset=["증감액(일평균)"]),
                                          [f"{ev_label_b} (일평균)"])),
                                use_container_width=True, hide_index=True,
                                height=min(35 * (len(ev_t2) + 1) + 3, 520),
                            )
                            st.download_button(
                                "📥 Excel 다운로드", data=to_excel_bytes(ev_t2),
                                file_name=f"행사비교_{ev_bd_txn}_{ev_bd_level_label}_{ev_b_in[0]}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="dl_event_breakdown",
                            )
                        st.caption(
                            "'증감률' 이 '-' 인 항목은 비교 기간에 거래액이 없던 신규 항목이에요. 이월·정상 구분은 브랜드/카테고리 단위로 달라질 수 있어 "
                            "구분을 바꿔가며 같이 보세요."
                        )

                    st.markdown("**③ 상품별 (상품 RAW)**")
                    if product_txn_df is None:
                        st.info("상품 RAW 파일이 없어 상품 단위는 볼 수 없습니다.")
                    else:
                        ev_pr_days_a, ev_pr_days_b = resolve_event_days(
                            set(pd.to_datetime(product_txn_df["date"].unique())), ev_range_a, ev_range_b, ev_cmp_mode,
                        )
                        # 상품 RAW는 2026년부터라, 비교 기간이 전부 그 안에 있어야 두 구간을 똑같이 비교할 수 있다
                        if (not ev_pr_days_a or len(ev_pr_days_a) != len(ev_cat_days_a)
                                or len(ev_pr_days_b) != len(ev_cat_days_b)):
                            st.info(
                                f"상품 RAW는 {PRODUCT_TXN_MIN_DATE}부터 {PRODUCT_TXN_MAX_DATE}까지만 있어 이 비교 기간 전체를 상품 단위로 "
                                "맞출 수 없어요(전년 행사 등은 위 ①②의 카테고리·브랜드 단위로 확인). "
                                "올해 안의 두 행사를 비교하면 상품 단위도 볼 수 있어요."
                            )
                        else:
                            ev_pr_txn = st.radio("구분", ["전체", "정상", "이월", "입점"], horizontal=True, key="event_pr_txn")
                            ev_pr = event_breakdown_compare(
                                product_txn_df, ev_pr_days_a, ev_pr_days_b,
                                ["product_name", "brand", "category"], ev_channel, ev_pr_txn,
                            )
                            ev_pr_n = st.slider("표시 개수", 5, 50, 20, key="event_pr_n")
                            ev_pr_dir = st.radio("보기 ", ["감소 상위", "증가 상위"], horizontal=True, key="event_pr_dir")
                            ev_pr_view = (
                                ev_pr[ev_pr["증감액"] < 0].sort_values("증감액") if ev_pr_dir == "감소 상위"
                                else ev_pr[ev_pr["증감액"] > 0].sort_values("증감액", ascending=False)
                            ).head(ev_pr_n)
                            if ev_pr_view.empty:
                                st.info("해당하는 상품이 없습니다.")
                            else:
                                ev_t3 = _prepend_total(
                                    _bd_fmt(ev_pr_view, ["product_name", "brand", "category"], ["상품명", "브랜드", "카테고리"]),
                                    *ev_pr.attrs["total"], label=f"합계 ({ev_pr_txn} 전체 상품)",
                                )
                                st.dataframe(
                                    _bold_total(highlight_current(ev_t3.style.map(delta_cell_style, subset=["증감률"]).map(signed_cell_style, subset=["증감액(일평균)"]),
                                          [f"{ev_label_b} (일평균)"])),
                                    use_container_width=True, hide_index=True,
                                    height=min(35 * (len(ev_t3) + 1) + 3, 560),
                                )
                                st.download_button(
                                    "📥 Excel 다운로드", data=to_excel_bytes(ev_t3),
                                    file_name=f"행사비교_상품_{ev_b_in[0]}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="dl_event_product",
                                )


# ════════════════════════════════════════════════════════════════
# PAGE 3: 카테고리별 실적 (정상/이월/입점, 쇼핑검색광고 vs EP채널)
# ════════════════════════════════════════════════════════════════
elif menu == "카테고리별 실적":
    with st.container(key="page3_filters"):
        c_ref, c_quick, c_mode = st.columns([2, 1.6, 1.3])
        with c_ref:
            if unit == "일별":
                _ensure_default_date("cattxn_ref_date", CATTXN_MAX_DATE, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
                cattxn_ref_date = st.date_input("기준일자", min_value=CATTXN_MIN_DATE, max_value=CATTXN_MAX_DATE,
                                                 key="cattxn_ref_date")
            else:
                cattxn_ref_options = build_ref_options(unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
                cattxn_label_to_date = dict(cattxn_ref_options)
                picker_label = "기준 주차" if unit == "주별" else "기준 월"
                _ensure_valid_select("cattxn_ref_select", list(cattxn_label_to_date.keys()))
                cattxn_chosen = st.selectbox(picker_label, list(cattxn_label_to_date.keys()),
                                              key="cattxn_ref_select")
                cattxn_ref_date = cattxn_label_to_date[cattxn_chosen]
        with c_quick:
            st.markdown("<div style='margin-top:1.8rem'></div>", unsafe_allow_html=True)
            render_quick_date_buttons(unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE, "cattxn_ref_date", "cattxn_ref_select")
        with c_mode:
            cattxn_mode = st.radio("표시방식", ["누계", "일평균"], horizontal=True, index=1, key="cattxn_mode")

        c_txn, c_cat, c_brand = st.columns([2, 2, 2])
        with c_txn:
            cattxn_txn_filter = st.selectbox("정상/이월/입점", CATTXN_TXN_TYPE_OPTIONS, key="cattxn_txn_filter")
        # 정상/이월/입점을 고르면 그 유형에 실제로 거래가 있는 카테고리·브랜드만 선택지로 보여준다
        # (브랜드는 선택한 카테고리 안에 있는 것만). 선택지가 바뀌어 이전 선택값이 목록에서 사라지면 '전체'로 되돌린다.
        cattxn_opt_scope = (
            cattxn_df if cattxn_txn_filter == "전체" else cattxn_df[cattxn_df["txn_type"] == cattxn_txn_filter]
        )
        with c_cat:
            cattxn_cat_options = ["전체"] + sorted(cattxn_opt_scope["category"].unique())
            _ensure_valid_select("cattxn_cat_filter", cattxn_cat_options)
            cattxn_category_filter = st.selectbox("카테고리", cattxn_cat_options, key="cattxn_cat_filter")
        with c_brand:
            cattxn_brand_scope = (
                cattxn_opt_scope if cattxn_category_filter == "전체"
                else cattxn_opt_scope[cattxn_opt_scope["category"] == cattxn_category_filter]
            )
            cattxn_brand_options = ["전체"] + sorted(cattxn_brand_scope["brand"].unique())
            _ensure_valid_select("cattxn_brand_filter", cattxn_brand_options)
            cattxn_brand_filter = st.selectbox(
                "브랜드", cattxn_brand_options, key="cattxn_brand_filter",
                format_func=lambda b: b if b == "전체" else brand_label(b),
            )

    cattxn_start_ts, cattxn_end_ts = get_period_bounds(cattxn_ref_date, unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
    cattxn_cur_label = period_label(cattxn_start_ts, cattxn_end_ts, unit)
    cattxn_cur_days = days_in_period(cattxn_start_ts, cattxn_end_ts)
    cattxn_cat_suffix = f" · {cattxn_category_filter}" if cattxn_category_filter != "전체" else ""
    cattxn_brand_suffix = f" · {brand_label(cattxn_brand_filter)}" if cattxn_brand_filter != "전체" else ""
    cattxn_txn_suffix = f" · {cattxn_txn_filter}" if cattxn_txn_filter != "전체" else ""

    render_page_header(
        eyebrow="쇼핑검색광고 · EP채널",
        title=f"카테고리별 실적 — {cattxn_cur_label}{cattxn_cat_suffix}{cattxn_brand_suffix}{cattxn_txn_suffix}",
        sub=f"조회단위: {unit}  ·  표시방식: {cattxn_mode}  ·  집계기간: {cattxn_start_ts.date()} ~ {cattxn_end_ts.date()} ({cattxn_cur_days}일)",
    )
    # ── 데이터 출처 · 반영 시점: 이 페이지의 모든 데이터는 1일 전(D-1)까지 반영 ──
    _today_ts = pd.Timestamp.today().normalize()

    def _ago(d):
        n = (_today_ts - pd.Timestamp(d)).days
        return "오늘" if n == 0 else f"{n}일 전"

    CATTXN_SRC = {
        "cattxn": ("category_brand_txn_daily.csv", "정상이월입점_RAW.xlsx", CATTXN_MAX_DATE, "D-1"),
        "tableau": ("tableau_daily.csv", "일일리포트_RAW.xlsx", MAX_DATE, "D-1"),
    }

    def cattxn_src_tag(*kinds):
        """섹션 제목 아래에 붙이는 한 줄 출처 표기."""
        names = {
            "cattxn": "거래액·주문고객수",
            "tableau": "광고비·ROAS",
        }
        parts = []
        for k in kinds:
            f, raw, mx, lag = CATTXN_SRC[k]
            parts.append(f"{names[k]} = {f} ← {raw} · 최신 {mx} (보통 {lag} 반영)")
        return "📁 출처: " + "  /  ".join(parts)

    with st.expander("📁 데이터 출처 · 반영 시점 (모두 1일 전 D-1 기준)", expanded=True):
        _src_rows = [
            "| 구분 | 어디서 | 원본 | 최신일자 | 반영 시점 |",
            "|---|---|---|---|---|",
            f"| **거래액·주문고객수·객단가** (쇼핑검색광고 / EP채널, 카테고리·브랜드·정상/이월/입점) "
            f"| category_brand_txn_daily.csv | 정상이월입점_RAW.xlsx | **{CATTXN_MAX_DATE}** ({_ago(CATTXN_MAX_DATE)}) | **1일 전(D-1)** 까지 |",
            f"| **광고비·ROAS** (전체채널, 카테고리 구분 없음 · 01·02페이지와 동일) "
            f"| tableau_daily.csv | 일일리포트_RAW.xlsx | **{MAX_DATE}** ({_ago(MAX_DATE)}) | **1일 전(D-1)** 까지 |",
        ]
        if product_txn_df is not None:
            _src_rows.append(
                f"| **TOP20 상품** (상품명 단위) | product_txn_daily(_2026H1/H2).csv | 정상이월입점_RAW.xlsx(상품명 포함) "
                f"| **{PRODUCT_TXN_MAX_DATE}** ({_ago(PRODUCT_TXN_MAX_DATE)}) | **1일 전(D-1)** 까지, **{PRODUCT_TXN_MIN_DATE} 이후만** 보유 |"
            )
        st.markdown("\n".join(_src_rows))
        if CATTXN_MAX_DATE != MAX_DATE:
            _gap = abs((pd.Timestamp(MAX_DATE) - pd.Timestamp(CATTXN_MAX_DATE)).days)
            _min_d = min(CATTXN_MAX_DATE, MAX_DATE)
            st.caption(
                f"⚠️ 지금은 일일리포트가 {MAX_DATE}, 카테고리 거래액이 {CATTXN_MAX_DATE}까지라 {_gap}일 차이가 나요. "
                f"광고비·ROAS와 거래액을 같은 날짜로 맞춰 보려면 {_min_d} 이하 기간을 보세요."
            )
        else:
            st.caption(
                f"모든 데이터가 {CATTXN_MAX_DATE}(1일 전)까지 같은 날짜로 반영돼 있어요."
            )
        st.caption("⚠️ 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요 — 가장 최근 날짜 값은 잠정치로 보고, 필요하면 하루 지난 뒤 다시 확인하세요.")

    cattxn_mask = (cattxn_df["date"] >= cattxn_start_ts) & (cattxn_df["date"] <= cattxn_end_ts)
    cattxn_view = cattxn_df.loc[cattxn_mask]

    if cattxn_view.empty:
        st.warning("선택한 기간에 데이터가 없습니다.")
        st.stop()

    cattxn_agg = aggregate_cattxn(cattxn_view, cattxn_txn_filter, cattxn_category_filter, cattxn_brand_filter)
    CATTXN_BASE_METRICS = {"쇼핑검색광고_거래액", "쇼핑검색광고_주문고객수", "EP채널_거래액", "EP채널_주문고객수"}

    def cattxn_scaled(metric, value, days):
        if value is None:
            return None
        if cattxn_mode == "일평균" and metric in CATTXN_BASE_METRICS and days:
            return value / days
        return value

    def format_cattxn_kpi_value(metric, value):
        """KPI 카드 전용: 거래액류는 백만 단위로 축약 표시."""
        if value is None or pd.isna(value):
            return "-"
        if "거래액" in metric:
            return format_million(value)
        return f"{value:,.0f}"

    def format_cattxn_table_value(metric, value):
        """테이블 전용: 원 단위 그대로 표시 (백만 축약 안 함)."""
        if value is None or pd.isna(value):
            return "-"
        return f"{value:,.0f}"

    # ── 비교기간 (전일/전주/전월비 + 전년비) ──
    cattxn_comp_periods = get_comparison_periods(cattxn_ref_date, unit, CATTXN_MIN_DATE, CATTXN_MAX_DATE)
    cattxn_comp_aggs, cattxn_comp_days = {}, {}
    for label, (p_start, p_end) in cattxn_comp_periods.items():
        p_view = cattxn_df[(cattxn_df["date"] >= p_start) & (cattxn_df["date"] <= p_end)]
        cattxn_comp_aggs[label] = (
            aggregate_cattxn(p_view, cattxn_txn_filter, cattxn_category_filter, cattxn_brand_filter) if not p_view.empty else None
        )
        cattxn_comp_days[label] = days_in_period(p_start, p_end)

    def cattxn_deltas_for(metric):
        out = []
        cur_v = cattxn_scaled(metric, cattxn_agg[metric], cattxn_cur_days)
        for label, p_agg in cattxn_comp_aggs.items():
            prev_raw = p_agg[metric] if p_agg else None
            prev_v = cattxn_scaled(metric, prev_raw, cattxn_comp_days[label])
            prev_str = format_cattxn_kpi_value(metric, prev_v)
            out.append((label, pct_change(cur_v, prev_v), prev_str))
        return out

    # ── 쇼핑검색광고 광고비 · ROAS (카테고리별 광고비 원본이 없어 '전체 채널' 기준) ──
    df_period_view = df[(df["date"] >= cattxn_start_ts) & (df["date"] <= cattxn_end_ts)]
    total_ad_agg = aggregate(df_period_view) if not df_period_view.empty else None

    total_ad_comp_aggs = {}
    for label, (p_start, p_end) in cattxn_comp_periods.items():
        p_view = df[(df["date"] >= p_start) & (df["date"] <= p_end)]
        total_ad_comp_aggs[label] = aggregate(p_view) if not p_view.empty else None

    def total_ad_scaled(metric, value, days):
        if value is None:
            return None
        if cattxn_mode == "일평균" and metric == "광고비" and days:
            return value / days
        return value

    def total_ad_deltas_for(metric):
        out = []
        cur_v = total_ad_scaled(metric, total_ad_agg[metric] if total_ad_agg else None, cattxn_cur_days)
        for label, p_agg in total_ad_comp_aggs.items():
            prev_raw = p_agg[metric] if p_agg else None
            prev_v = total_ad_scaled(metric, prev_raw, cattxn_comp_days[label])
            if metric == "광고비":
                prev_str = format_million(prev_v) if prev_v is not None else None
            else:
                prev_str = format_roas_percent(prev_v) if prev_v is not None else None
            out.append((label, pct_change(cur_v, prev_v), prev_str))
        return out

    # ── KPI 카드 ──
    cattxn_kpi_metrics = ["쇼핑검색광고_거래액", "EP채널_거래액", "쇼핑검색광고_객단가", "EP채널_객단가"]
    cattxn_cards = []
    for m in cattxn_kpi_metrics:
        display_val = cattxn_scaled(m, cattxn_agg[m], cattxn_cur_days)
        label_txt = m.replace("_", " · ") + (f" · {cattxn_mode}" if m in CATTXN_BASE_METRICS else "")
        value_str = format_cattxn_kpi_value(m, display_val)
        cattxn_cards.append({"label": label_txt, "value": value_str, "deltas": cattxn_deltas_for(m)})

    ad_cost_val = total_ad_scaled("광고비", total_ad_agg["광고비"] if total_ad_agg else None, cattxn_cur_days)
    roas_val = total_ad_agg["ROAS"] if total_ad_agg else None
    cattxn_cards.append({
        "label": f"쇼핑검색광고 · 광고비(전체채널) · {cattxn_mode}",
        "value": format_million(ad_cost_val) if ad_cost_val is not None else "-",
        "deltas": total_ad_deltas_for("광고비"),
    })
    cattxn_cards.append({
        "label": "쇼핑검색광고 · ROAS(전체채널)",
        "value": format_roas_percent(roas_val) if roas_val is not None else "-",
        "deltas": total_ad_deltas_for("ROAS"),
    })

    render_kpi_cards(cattxn_cards)
    st.markdown(
        f'<div class="kpi-footnote">※ 거래액·주문고객수는 선택한 표시방식({cattxn_mode}) 기준이며, '
        f'객단가는 거래액÷주문고객수로 재산정한 값입니다. 광고비·ROAS는 카테고리별 광고비 원본이 없어 '
        f'<b>쇼핑검색광고 전체 채널 기준</b>입니다(카테고리 필터와 무관, 01페이지와 동일 소스).<br>'
        f'📁 거래액·주문고객수·객단가 = category_brand_txn_daily.csv (최신 {CATTXN_MAX_DATE}, 보통 D-1) · '
        f'광고비·ROAS = tableau_daily.csv (최신 {MAX_DATE}, 보통 D-1)</div>',
        unsafe_allow_html=True,
    )
    cattxn_comp_strs = [
        f"{label} = {period_label(p_start, p_end, unit)}"
        for label, (p_start, p_end) in cattxn_comp_periods.items()
    ]
    st.caption("📅 비교대상 기간 — " + " · ".join(cattxn_comp_strs))

    # ── 핵심 요약 (규칙 기반 자동 인사이트) ──
    page3_insight_lines = []

    sa_lbl, sa_pct, _ = cattxn_deltas_for("쇼핑검색광고_거래액")[0]
    ep_lbl, ep_pct, _ = cattxn_deltas_for("EP채널_거래액")[0]
    if sa_pct is not None and ep_pct is not None:
        gap = ep_pct - sa_pct
        if gap > 10:
            page3_insight_lines.append(
                f"EP채널 거래액({format_delta_text(ep_pct)})이 쇼핑검색광고({format_delta_text(sa_pct)})보다 "
                f"{sa_lbl} 기준 {_vs_trend(ep_pct, sa_pct, 'EP', '광고')}."
            )
        elif gap < -10:
            page3_insight_lines.append(
                f"쇼핑검색광고 거래액({format_delta_text(sa_pct)})이 EP채널({format_delta_text(ep_pct)})보다 "
                f"{sa_lbl} 기준 {_vs_trend(sa_pct, ep_pct, '광고', 'EP')}."
            )

    roas_lbl, roas_pct, _ = total_ad_deltas_for("ROAS")[0]
    if roas_pct is not None and abs(roas_pct) > 10:
        direction = "개선" if roas_pct > 0 else "악화"
        page3_insight_lines.append(
            f"쇼핑검색광고 ROAS(전체채널)가 {roas_lbl} {format_delta_text(roas_pct)}로 {direction}됐습니다."
        )

    render_insight_box(page3_insight_lines)

    # ══════════════════════════════════════════════════════════
    # 정상 / 이월 / 입점별 실적 — 위 필터와 무관하게 항상 구분해서 보여준다
    # (거래유형에 따라 실적이 크게 달라 한 값으로 합쳐 보면 판단이 어렵기 때문)
    # ══════════════════════════════════════════════════════════
    render_section_title(f"정상 / 이월 / 입점별 실적 · {cattxn_cur_label} ({cattxn_mode})")
    st.caption(cattxn_src_tag("cattxn"))
    st.caption(
        "위 '정상/이월/입점' 필터와 상관없이 세 유형을 항상 나눠서 보여줍니다. "
        "카테고리·브랜드 필터는 그대로 적용되고, 거래액이 큰 순서로 정렬해요."
    )
    txs_types = ["정상", "이월", "입점"]
    cattxn_immediate_label = next(iter(cattxn_comp_periods.keys()))
    txs_labels = [cattxn_immediate_label, "전년비"]
    txs_views = {}
    for _lbl in txs_labels:
        _ps, _pe = cattxn_comp_periods[_lbl]
        txs_views[_lbl] = cattxn_df[(cattxn_df["date"] >= _ps) & (cattxn_df["date"] <= _pe)]

    def _txs_scale(v, days):
        return v / days if (cattxn_mode == "일평균" and days) else v

    txs_data = {}
    for _t in txs_types:
        _cur = aggregate_cattxn(cattxn_view, _t, cattxn_category_filter, cattxn_brand_filter)
        _d = {
            "sa": _txs_scale(_cur["쇼핑검색광고_거래액"], cattxn_cur_days),
            "ep": _txs_scale(_cur["EP채널_거래액"], cattxn_cur_days),
        }
        for _lbl in txs_labels:
            if txs_views[_lbl].empty:
                _d[f"sa_{_lbl}"] = _d[f"ep_{_lbl}"] = None
            else:
                _p = aggregate_cattxn(txs_views[_lbl], _t, cattxn_category_filter, cattxn_brand_filter)
                _d[f"sa_{_lbl}"] = _txs_scale(_p["쇼핑검색광고_거래액"], cattxn_comp_days[_lbl])
                _d[f"ep_{_lbl}"] = _txs_scale(_p["EP채널_거래액"], cattxn_comp_days[_lbl])
        txs_data[_t] = _d
    txs_total = {}
    for _k in txs_data[txs_types[0]]:
        _vals = [txs_data[_t][_k] for _t in txs_types]
        txs_total[_k] = None if any(v is None for v in _vals) else sum(_vals)

    _txs_delta = _delta_pair

    def _txs_row(name, d):
        row = {"거래유형": name, "쇼핑검색광고 거래액": _fmt_amt(d["sa"])}
        for _lbl in txs_labels:
            row[f"쇼핑검색광고 {_lbl}"], row[f"쇼핑검색광고 {_lbl} 값"] = _txs_delta(d["sa"], d[f"sa_{_lbl}"])
        row["EP채널 거래액"] = _fmt_amt(d["ep"])
        for _lbl in txs_labels:
            row[f"EP채널 {_lbl}"], row[f"EP채널 {_lbl} 값"] = _txs_delta(d["ep"], d[f"ep_{_lbl}"])
        _sum = d["sa"] + d["ep"]
        row["광고 비중"] = f"{d['sa'] / _sum * 100:.1f}%" if _sum > 0 else "-"
        row["합계 거래액"] = _fmt_amt(_sum)
        return row

    txs_order = sorted(txs_types, key=lambda t: -(txs_data[t]["sa"] + txs_data[t]["ep"]))
    txs_rows = [_txs_row("합계(전체)", txs_total)] + [_txs_row(t, txs_data[t]) for t in txs_order]
    _txs_groups, _txs_sub = [], {}
    for _ch in ["쇼핑검색광고", "EP채널"]:
        _cols = [f"{_ch} 거래액"] + [f"{_ch} {l}" for l in txs_labels]
        _txs_groups.append({"title": _ch, "cols": _cols, "bg": CHANNEL_GROUP_BG[_ch]})
        _txs_sub[f"{_ch} 거래액"] = "거래액"
        for _l in txs_labels:
            _txs_sub[f"{_ch} {_l}"] = _l
    render_comparison_table(
        pd.DataFrame(txs_rows),
        delta_cols=[f"쇼핑검색광고 {l}" for l in txs_labels] + [f"EP채널 {l}" for l in txs_labels],
        bold_rows={"합계(전체)"}, groups=_txs_groups, sub_labels=_txs_sub,
        highlight_cols=["쇼핑검색광고 거래액", "EP채널 거래액", "합계 거래액"],
    )

    # ── 카테고리 × 정상/이월/입점 (선택 기간, 직전기간 대비) ──
    st.markdown("**카테고리 × 정상 / 이월 / 입점**")
    txc_channel = st.radio(
        "채널", ["합계 (광고+EP)", "쇼핑검색광고", "EP채널"], horizontal=True, key="cattxn_txc_channel",
    )

    def _txc_totals(view):
        sub = view
        if cattxn_brand_filter != "전체":
            sub = sub[sub["brand"] == cattxn_brand_filter]
        if cattxn_category_filter != "전체":
            sub = sub[sub["category"] == cattxn_category_filter]
        if sub.empty:
            return pd.Series(dtype=float)
        g = sub.groupby(["txn_type", "category"])[["ad_거래액", "ep_거래액"]].sum()
        if txc_channel == "쇼핑검색광고":
            return g["ad_거래액"]
        if txc_channel == "EP채널":
            return g["ep_거래액"]
        return g["ad_거래액"] + g["ep_거래액"]

    txc_cur = _txc_totals(cattxn_view)
    txc_prevs = {_l: _txc_totals(txs_views[_l]) for _l in txs_labels}
    if txc_cur.empty:
        st.info("선택한 기간에 데이터가 없습니다.")
    else:
        txc_groups = ["합계"] + txs_types
        txc_rows = []
        for _cat in sorted({c for (_, c) in txc_cur.index}):
            _row = {"카테고리": _cat}
            _cur_sum = 0.0
            _psum = {_l: 0.0 for _l in txs_labels}
            for _t in txs_types:
                _c = _txs_scale(float(txc_cur.get((_t, _cat), 0.0)), cattxn_cur_days)
                _row[_t] = _c
                _cur_sum += _c
                for _l in txs_labels:
                    _pv = txc_prevs[_l]
                    _p = _txs_scale(float(_pv.get((_t, _cat), 0.0)), cattxn_comp_days[_l]) if not _pv.empty else None
                    _row[f"{_t}__{_l}"] = _p
                    _psum[_l] = (_psum[_l] + _p) if (_p is not None and _psum[_l] is not None) else None
            _row["합계"] = _cur_sum
            for _l in txs_labels:
                _row[f"합계__{_l}"] = _psum[_l]
            txc_rows.append(_row)
        txc_df = pd.DataFrame(txc_rows)
        # 이번·비교 기간 모두 0인 카테고리는 빈 줄만 늘려서 뺀다. 나머지는 합계 거래액 큰 순.
        _keep = txc_df["합계"].abs() >= 0.5
        for _l in txs_labels:
            _keep = _keep | (txc_df[f"합계__{_l}"].fillna(0).abs() >= 0.5)
        txc_df = txc_df[_keep].sort_values("합계", ascending=False).reset_index(drop=True)

        def _txc_display_row(name, src):
            out = {"카테고리": name}
            for _g in txc_groups:
                out[_g] = _fmt_amt(src[_g])
                for _l in txs_labels:
                    out[f"{_g} {_l}"], out[f"{_g} {_l} 값"] = _txs_delta(src[_g], src[f"{_g}__{_l}"])
            return out

        txc_total_src = {"카테고리": "합계(전체)"}
        for _g in txc_groups:
            txc_total_src[_g] = txc_df[_g].sum()
            for _l in txs_labels:
                _prevs = txc_df[f"{_g}__{_l}"]
                txc_total_src[f"{_g}__{_l}"] = None if _prevs.isna().any() else _prevs.sum()
        txc_display = pd.DataFrame(
            [_txc_display_row("합계(전체)", txc_total_src)] + [_txc_display_row(r["카테고리"], r) for _, r in txc_df.iterrows()]
        )
        render_comparison_table(
            txc_display, delta_cols=[f"{g} {l}" for g in txc_groups for l in txs_labels], bold_rows={"합계(전체)"},
            groups=[{"title": g, "cols": [g] + [f"{g} {l}" for l in txs_labels], "bg": TXN_GROUP_BG[g]} for g in txc_groups],
            sub_labels={**{g: "거래액" for g in txc_groups},
                        **{f"{g} {l}": l for g in txc_groups for l in txs_labels}},
            highlight_cols=list(txc_groups),
        )
        st.caption(
            f"📅 {cattxn_cur_label} vs {' · '.join(txs_labels)} 기간 · {cattxn_mode} 기준 · 합계 = 정상+이월+입점 · "
            "카테고리는 합계 거래액이 큰 순서 · 전년비는 전년 동요일(364일 전) 기준"
        )

    # ── 실적요약 (직전기간 · 전년비) ──
    cattxn_immediate_label = next(iter(cattxn_comp_periods.keys()))
    cattxn_prev_agg = cattxn_comp_aggs.get(cattxn_immediate_label)
    cattxn_prev_days = cattxn_comp_days[cattxn_immediate_label]
    cattxn_prev_start, cattxn_prev_end = cattxn_comp_periods[cattxn_immediate_label]

    cattxn_yoy_agg = cattxn_comp_aggs.get("전년비")
    cattxn_yoy_days = cattxn_comp_days["전년비"]
    cattxn_yoy_start, cattxn_yoy_end = cattxn_comp_periods["전년비"]

    render_section_title(f"실적요약 · {cattxn_immediate_label} · 전년비 비교 ({cattxn_mode})")
    st.caption(cattxn_src_tag("cattxn"))

    cattxn_summary_metrics = [
        "쇼핑검색광고_거래액", "쇼핑검색광고_주문고객수", "쇼핑검색광고_객단가",
        "EP채널_거래액", "EP채널_주문고객수", "EP채널_객단가",
    ]
    cattxn_prev_col = period_label(cattxn_prev_start, cattxn_prev_end, unit)
    cattxn_yoy_col = f"전년({period_label(cattxn_yoy_start, cattxn_yoy_end, unit)})"
    cattxn_rows = []
    for m in cattxn_summary_metrics:
        cur_v = cattxn_scaled(m, cattxn_agg[m], cattxn_cur_days)
        prev_raw = cattxn_prev_agg[m] if cattxn_prev_agg else None
        prev_v = cattxn_scaled(m, prev_raw, cattxn_prev_days)
        yoy_raw = cattxn_yoy_agg[m] if cattxn_yoy_agg else None
        yoy_v = cattxn_scaled(m, yoy_raw, cattxn_yoy_days)
        cattxn_rows.append({
            "지표": m.replace("_", " · "),
            cattxn_prev_col: format_cattxn_table_value(m, prev_v),
            cattxn_cur_label: format_cattxn_table_value(m, cur_v),
            f"{cattxn_immediate_label}(%)": format_delta_text(pct_change(cur_v, prev_v)),
            cattxn_yoy_col: format_cattxn_table_value(m, yoy_v),
            "전년비(%)": format_delta_text(pct_change(cur_v, yoy_v)),
        })
    cattxn_summary_df = pd.DataFrame(cattxn_rows)
    st.dataframe(
        cattxn_summary_df.style
            .apply(style_channel_rows, axis=1)
            .map(delta_cell_style, subset=[f"{cattxn_immediate_label}(%)", "전년비(%)"])
            .pipe(highlight_current, [cattxn_cur_label]),
        use_container_width=True, hide_index=True,
    )

    # ══════════════════════════════════════════════════════════
    # 탭으로 분리: 흐름 비교를 맨 앞에 (가장 많이 찾는 뷰)
    # ══════════════════════════════════════════════════════════
    tab_flow, tab_syn, tab_cat, tab_brand, tab_txn = st.tabs([
        "📈 채널 흐름 비교", "🔗 광고 상향 검증 (브랜드)", "📦 카테고리별 상세", "🏷️ 브랜드별 상세", "🔀 거래유형 구성",
    ])

    def _normalize_series(vals):
        base = next((v for v in vals if v not in (None, 0)), None)
        if not base:
            return [None] * len(vals)
        return [(v / base * 100) if v is not None else None for v in vals]

    def _render_single_trend(x_vals, cur_vals, prev_vals, channel_label, metric_label,
                             show_yoy, x_categorical, prev_label="전년 동요일"):
        is_money = metric_label == "거래액"
        cur_plot = _to_million(cur_vals) if is_money else cur_vals
        prev_plot = _to_million(prev_vals) if is_money else prev_vals
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=x_vals, y=cur_plot, mode="lines+markers", name="26년",
                                  line=dict(width=2, color="#2563EB")))
        if show_yoy:
            fig.add_trace(go.Scatter(x=x_vals, y=prev_plot, mode="lines+markers", name=prev_label,
                                      line=dict(width=2, color="#93C5FD")))
        layout = dict(height=440, margin=dict(t=20, b=20, l=10, r=10),
                      yaxis=_money_axis(f"{channel_label} {metric_label}", is_money),
                      xaxis_title=None, hovermode="closest", dragmode="pan")
        if x_categorical:
            layout["xaxis"] = dict(type="category")
        fig.update_layout(**layout)
        st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True})

    def _render_compare_trend(x_vals, ad_vals, ep_vals, metric_label, x_categorical, normalize=False):
        if normalize:
            ad_norm, ep_norm = _normalize_series(ad_vals), _normalize_series(ep_vals)
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=x_vals, y=ad_norm, mode="lines+markers", name="쇼핑검색광고(지수)",
                                      line=dict(width=2, color="#2563EB")))
            fig.add_trace(go.Scatter(x=x_vals, y=ep_norm, mode="lines+markers", name="EP채널(지수)",
                                      line=dict(width=2, color="#0D9488")))
            layout = dict(
                height=440, margin=dict(t=20, b=20, l=10, r=10),
                yaxis_title="지수 (시작 시점=100)", xaxis_title=None, hovermode="closest",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                dragmode="pan",
            )
            if x_categorical:
                layout["xaxis"] = dict(type="category")
            fig.update_layout(**layout)
            st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True})
            st.caption("💡 두 채널을 시작 시점=100으로 지수화해서 같은 축에 겹쳐 그렸습니다 — "
                      "선이 비슷하게 움직이면 흐름이 유사한 것이고, 벌어지면 다르게 움직이는 것입니다.")
        else:
            is_money = metric_label == "거래액"
            ad_plot = _to_million(ad_vals) if is_money else ad_vals
            ep_plot = _to_million(ep_vals) if is_money else ep_vals
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=x_vals, y=ad_plot, mode="lines+markers", name="쇼핑검색광고",
                                      line=dict(width=2, color="#2563EB")))
            fig.add_trace(go.Scatter(x=x_vals, y=ep_plot, mode="lines+markers", name="EP채널",
                                      line=dict(width=2, color="#94A3B8"), yaxis="y2"))
            layout = dict(
                height=440, margin=dict(t=20, b=20, l=10, r=60),
                yaxis=_money_axis(f"쇼핑검색광고 {metric_label}", is_money),
                yaxis2=dict(**_money_axis(f"EP채널 {metric_label}", is_money), overlaying="y", side="right"),
                xaxis_title=None, hovermode="closest",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                dragmode="pan",
            )
            if x_categorical:
                layout["xaxis"] = dict(type="category")
            fig.update_layout(**layout)
            st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": True})
            st.caption("📊 두 채널의 규모 차이가 커서 좌/우 보조축으로 나눠 표시했습니다 — "
                      "절대값 그대로 비교하고 싶을 때 사용하세요 (흐름 패턴 비교는 '지수화' 옵션을 추천합니다).")

    # ══════════════════════════════════════════════════════════
    # 탭 1: 채널 흐름 비교 (가장 자주 찾는 뷰 — 맨 앞으로)
    # ══════════════════════════════════════════════════════════
    with tab_flow:
        trend_channel_options = CATTXN_CHANNEL_OPTIONS + ["쇼핑검색광고 vs EP채널 (흐름 비교)"]

        c1, c2, c6 = st.columns([2.5, 3, 2.5])
        with c1:
            trend_channel = st.radio("채널", trend_channel_options, horizontal=True,
                                     index=2, key="cattxn_trend_channel")
        with c2:
            trend_metric = st.radio("지표", CATTXN_METRIC_OPTIONS, horizontal=True, key="cattxn_trend_metric")
        with c6:
            trend_txn_type = st.radio("정상/이월/입점", CATTXN_TXN_TYPE_OPTIONS, horizontal=True, key="cattxn_trend_txn")

        is_compare_mode = trend_channel == "쇼핑검색광고 vs EP채널 (흐름 비교)"
        normalize_flow = False
        if is_compare_mode:
            normalize_flow = st.radio(
                "비교 방식", ["지수화 (시작=100, 겹쳐보기 · 흐름 비교에 추천)", "실제값 (보조축)"],
                horizontal=True, key="cattxn_trend_normalize",
            ) == "지수화 (시작=100, 겹쳐보기 · 흐름 비교에 추천)"

        if unit == "일별":
            # ── 일별: 날짜 범위 피커 ──
            default_trend_start = max(CATTXN_MAX_DATE - timedelta(days=29), CATTXN_MIN_DATE)

            def _reset_trend_range():
                st.session_state["cattxn_trend_range"] = (default_trend_start, CATTXN_MAX_DATE)

            if is_compare_mode:
                c3, c4 = st.columns([3, 1])
                show_yoy_line = False
            else:
                c3, c4, c5 = st.columns([3, 1, 1.3])
            with c3:
                trend_range = st.date_input(
                    "기간", value=(default_trend_start, CATTXN_MAX_DATE),
                    min_value=CATTXN_MIN_DATE, max_value=CATTXN_MAX_DATE, key="cattxn_trend_range",
                )
            with c4:
                st.markdown("<div style='margin-top:1.8rem'></div>", unsafe_allow_html=True)
                st.button("🔄 최근으로", key="cattxn_trend_recent", on_click=_reset_trend_range)
            if not is_compare_mode:
                with c5:
                    st.markdown("<div style='margin-top:1.8rem'></div>", unsafe_allow_html=True)
                    show_yoy_line = st.checkbox("전년 비교선 표시", value=True, key="cattxn_trend_yoy")

            if isinstance(trend_range, tuple) and len(trend_range) == 2:
                t_start, t_end = trend_range
            else:
                t_start = t_end = trend_range[0] if isinstance(trend_range, tuple) else trend_range

            if t_start > t_end:
                st.error("시작일이 종료일보다 늦을 수 없습니다.")
            elif is_compare_mode:
                t_dates, ad_vals, _ = cattxn_daily_series(
                    cattxn_df, "쇼핑검색광고", trend_metric, trend_txn_type, cattxn_category_filter, t_start, t_end, cattxn_brand_filter
                )
                _, ep_vals, _ = cattxn_daily_series(
                    cattxn_df, "EP채널", trend_metric, trend_txn_type, cattxn_category_filter, t_start, t_end, cattxn_brand_filter
                )
                _render_compare_trend(t_dates, ad_vals, ep_vals, trend_metric, x_categorical=False, normalize=normalize_flow)
                st.caption(f"📅 기간: {t_start} ~ {t_end}")
            else:
                t_dates, t_cur, t_prev = cattxn_daily_series(
                    cattxn_df, trend_channel, trend_metric, trend_txn_type, cattxn_category_filter, t_start, t_end, cattxn_brand_filter
                )
                _render_single_trend(t_dates, t_cur, t_prev, trend_channel, trend_metric, show_yoy_line, x_categorical=False)
                st.caption(f"📅 기간: {t_start} ~ {t_end}" + ("  ·  전년 비교선: 364일(52주) 전 동요일 매칭" if show_yoy_line else ""))

        elif unit == "주별":
            # ── 주별: 'M월 W주차' 슬라이더 ──
            all_weeks = cattxn_period_buckets(cattxn_df, "주별")
            week_labels = [b[0] for b in all_weeks]
            default_n = min(12, len(week_labels))
            default_week_range = (week_labels[-default_n], week_labels[-1])

            def _reset_week_range():
                st.session_state["cattxn_trend_week_range"] = default_week_range

            if is_compare_mode:
                c3, c4 = st.columns([4, 1])
                show_yoy_line = False
            else:
                c3, c4, c5 = st.columns([4, 1, 1.3])
            with c3:
                st.caption("주차 범위")
                week_range = st.select_slider(
                    "주차 범위", options=week_labels, value=default_week_range,
                    key="cattxn_trend_week_range", label_visibility="collapsed",
                )
            with c4:
                st.button("🔄 최근으로", key="cattxn_trend_week_recent", on_click=_reset_week_range)
            if not is_compare_mode:
                with c5:
                    show_yoy_line = st.checkbox("전년 비교선 표시", value=True, key="cattxn_trend_week_yoy")

            start_idx, end_idx = week_labels.index(week_range[0]), week_labels.index(week_range[1])
            if start_idx > end_idx:
                st.error("시작 주차가 종료 주차보다 늦을 수 없습니다.")
            else:
                sel_buckets = all_weeks[start_idx:end_idx + 1]
                if is_compare_mode:
                    labels, ad_vals, _ = cattxn_bucket_series(
                        cattxn_df, sel_buckets, "쇼핑검색광고", trend_metric, trend_txn_type, cattxn_category_filter,
                        brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                    )
                    _, ep_vals, _ = cattxn_bucket_series(
                        cattxn_df, sel_buckets, "EP채널", trend_metric, trend_txn_type, cattxn_category_filter,
                        brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                    )
                    _render_compare_trend(labels, ad_vals, ep_vals, trend_metric, x_categorical=True, normalize=normalize_flow)
                else:
                    labels, cur_vals, prev_vals = cattxn_bucket_series(
                        cattxn_df, sel_buckets, trend_channel, trend_metric, trend_txn_type, cattxn_category_filter,
                        brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                    )
                    _render_single_trend(labels, cur_vals, prev_vals, trend_channel, trend_metric, show_yoy_line,
                                         x_categorical=True, prev_label="전년 동일주차")
                st.caption(f"📅 주차: {week_range[0]} ~ {week_range[1]}"
                          + ("  ·  거래액·주문고객수는 일평균(주 단위 합계÷일수)" if cattxn_mode == "일평균" and trend_metric != "객단가" else "")
                          + ("  ·  전년 비교선: 동일 주차(364일 전) 매칭" if not is_compare_mode and show_yoy_line else ""))

        else:  # 월별 / 월마감
            # ── 월별: 선택 없이 2026년 전체 표시 (레퍼런스와 동일) ──
            all_months = cattxn_period_buckets(cattxn_df, "월별")

            if is_compare_mode:
                show_yoy_line = False
            else:
                show_yoy_line = st.checkbox("전년 비교선 표시", value=True, key="cattxn_trend_month_yoy")

            if not all_months:
                st.info("2026년 데이터가 없습니다.")
            elif is_compare_mode:
                labels, ad_vals, _ = cattxn_bucket_series(
                    cattxn_df, all_months, "쇼핑검색광고", trend_metric, trend_txn_type, cattxn_category_filter,
                    brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                )
                _, ep_vals, _ = cattxn_bucket_series(
                    cattxn_df, all_months, "EP채널", trend_metric, trend_txn_type, cattxn_category_filter,
                    brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                )
                _render_compare_trend(labels, ad_vals, ep_vals, trend_metric, x_categorical=True, normalize=normalize_flow)
                st.caption("📅 2026년 전체"
                           + ("  ·  거래액·주문고객수는 일평균(월 합계÷일수, 진행 중인 달은 지난 일수 기준)" if cattxn_mode == "일평균" and trend_metric != "객단가" else ""))
            else:
                labels, cur_vals, prev_vals = cattxn_bucket_series(
                    cattxn_df, all_months, trend_channel, trend_metric, trend_txn_type, cattxn_category_filter,
                    brand=cattxn_brand_filter, per_day=cattxn_mode == "일평균"
                )
                _render_single_trend(labels, cur_vals, prev_vals, trend_channel, trend_metric, show_yoy_line,
                                     x_categorical=True, prev_label="전년 동월(동요일 기준)")
                st.caption("📅 2026년 전체" + ("  ·  전년 비교선: 동월 동요일(364일 전) 매칭" if show_yoy_line else "")
                           + ("  ·  거래액·주문고객수는 일평균(월 합계÷일수, 진행 중인 달은 지난 일수 기준)" if cattxn_mode == "일평균" and trend_metric != "객단가" else ""))

        # ── SA/EP 거래액 비중 추이 (조회단위 기준 최근 구간) ──
        render_section_title(f"SA/EP 거래액 비중 추이 · {unit}")
        st.caption(cattxn_src_tag("cattxn"))
        share_buckets = flow_overview_buckets(cattxn_df, unit)
        share_labels, sa_share, ep_share = cattxn_share_series(
            cattxn_df, share_buckets, cattxn_txn_filter, cattxn_category_filter, cattxn_brand_filter
        )
        fig_share = go.Figure()
        fig_share.add_trace(go.Scatter(x=share_labels, y=sa_share, mode="lines+markers", name="SA(쇼핑검색광고) 비중",
                                       line=dict(width=2, color="#2563EB"), stackgroup="one"))
        fig_share.add_trace(go.Scatter(x=share_labels, y=ep_share, mode="lines+markers", name="EP채널 비중",
                                       line=dict(width=2, color="#0D9488"), stackgroup="one"))
        fig_share.update_layout(
            height=380, margin=dict(t=20, b=20, l=10, r=10),
            xaxis=dict(type="category", title=None), yaxis=dict(title="비중 (%)", range=[0, 100]),
            hovermode="closest",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
            dragmode="pan",
        )
        st.plotly_chart(fig_share, use_container_width=True, config={"scrollZoom": True})
        st.caption(f"📅 {share_labels[0]} ~ {share_labels[-1]}  ·  SA와 EP를 합쳐 100%로 보고 비중 변화를 봅니다. "
                  f"SA 비중이 늘고 있다면 광고 의존도가 커지고 있다는 뜻이고, 줄고 있다면 EP가 상대적으로 더 크고 있다는 뜻입니다.")

        # ── SA×EP 통합 흐름: 광고비 · 거래액 · ROAS · EP채널 (메인 3지표 + EP 흐름 한 화면) ──
        render_section_title(f"SA×EP 통합 흐름 — 광고비 · 거래액 · ROAS · EP채널 · {unit}")
        st.caption(cattxn_src_tag("tableau", "cattxn"))
        overview = ad_cost_vs_sa_ep_weekly(df, cattxn_df, share_buckets, cattxn_txn_filter)
        roas_pct = (overview["ROAS"] * 100).round(1)
        ad_cost_m = _to_million(overview["광고비"])
        sa_rev_m = _to_million(overview["SA_거래액"])
        ep_rev_m = _to_million(overview["EP_거래액"])

        fig_overview = go.Figure()
        fig_overview.add_trace(go.Bar(
            x=overview["주차"], y=ad_cost_m, name="광고비(전체채널·일평균)", yaxis="y2",
            marker_color="rgba(148,163,184,0.55)",
        ))
        fig_overview.add_trace(go.Scatter(
            x=overview["주차"], y=sa_rev_m, mode="lines+markers", name="쇼핑검색광고 거래액(일평균)",
            line=dict(width=2, color="#2563EB"),
            customdata=roas_pct, hovertemplate="%{x}<br>SA 거래액: %{y:,.1f}백만<br>ROAS: %{customdata}%<extra></extra>",
        ))
        fig_overview.add_trace(go.Scatter(
            x=overview["주차"], y=ep_rev_m, mode="lines+markers", name="EP채널 거래액(일평균)",
            line=dict(width=2, color="#0D9488"),
        ))
        fig_overview.update_layout(
            height=440, margin=dict(t=20, b=20, l=10, r=10),
            xaxis=dict(type="category", title=None),
            yaxis=_money_axis("거래액(일평균)"),
            yaxis2=dict(**_money_axis("광고비(일평균)"), overlaying="y", side="right", showgrid=False),
            hovermode="closest",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
            dragmode="pan",
        )
        st.plotly_chart(fig_overview, use_container_width=True, config={"scrollZoom": True})
        st.caption(
            "📊 막대=광고비(우측 보조축, 전체채널) · SA 거래액 라인에 마우스를 올리면 해당 시점 ROAS%가 함께 표시됩니다 · "
            "EP채널 거래액은 SA와 같은 좌측 축에서 나란히 비교합니다."
        )

        ad_vs_total_display = pd.DataFrame({
            unit: overview["주차"],
            "광고비(일평균)": overview["광고비"].apply(lambda v: f"{v:,.0f}" if pd.notna(v) else "-"),
            "ROAS": overview["ROAS"].apply(lambda v: f"{v * 100:,.0f}%" if pd.notna(v) else "-"),
            "SA 거래액(일평균)": overview["SA_거래액"].apply(lambda v: f"{v:,.0f}"),
            "EP 거래액(일평균)": overview["EP_거래액"].apply(lambda v: f"{v:,.0f}"),
            "광고비 증감률": overview["광고비_증감률"].apply(format_delta_text),
            "SA 증감률": overview["SA_거래액_증감률"].apply(format_delta_text),
            "EP 증감률": overview["EP_거래액_증감률"].apply(format_delta_text),
        })
        st.dataframe(
            ad_vs_total_display.style.map(
                delta_cell_style, subset=["광고비 증감률", "SA 증감률", "EP 증감률"]
            ),
            use_container_width=True, hide_index=True,
        )
        st.caption(
            "💡 광고비가 늘어난 구간에 SA뿐 아니라 EP 증감률도 같이 플러스면 '광고가 전체 수요를 키운' 것이고, "
            "SA는 늘고 EP는 그대로거나 줄면 '광고가 SA 안에서만 도는(EP를 못 키우는)' 신호일 수 있습니다. "
            "광고비·ROAS는 카테고리 구분 없는 전체 채널 기준(01페이지와 동일 소스)입니다."
        )

    # ══════════════════════════════════════════════════════════
    # 탭 2: 광고 상향 검증 — 광고와 EP 모두 거래액 반응이 있는 브랜드
    # ══════════════════════════════════════════════════════════
    with tab_syn:
        render_section_title("광고 상향 검증 · 광고와 EP 모두 반응 있는 브랜드")
        st.caption(
            "브랜드별로 쇼핑검색광고 거래액과 EP채널 거래액이 직전기간 대비 함께 늘었는지 비교해, 광고 상향 조정이 필요한 "
            "후보를 검증합니다. 상단 필터의 기간·정상/이월/입점·카테고리를 그대로 따라가요."
        )
        syn_cur_range = (cattxn_start_ts, cattxn_end_ts)
        syn_prev_range = cattxn_comp_periods[cattxn_immediate_label]
        if cattxn_cur_days < 7:
            st.info(
                f"현재 집계기간이 {cattxn_cur_days}일이라 하루 변동(취소·반품 등)에 분류가 쉽게 흔들려요. "
                "상단 조회단위를 '주별' 또는 '월별'로 바꿔 보시길 권해요."
            )
        sy1, sy2 = st.columns([1.3, 1.3])
        with sy1:
            syn_min_amt = st.number_input(
                "최소 거래액 (일평균 합계, 원)", min_value=0, max_value=5_000_000, value=100_000, step=50_000,
                key="syn_min_amt", help="광고+EP 거래액 합계(일평균)가 이 금액 미만인 브랜드는 노이즈라 제외합니다.",
            )
        with sy2:
            syn_thr = st.number_input(
                "변화 기준 (±%)", min_value=1, max_value=50, value=5, step=1, key="syn_thr",
                help="직전기간 대비 이 % 넘게 늘면 '상승'으로 봅니다.",
            )
        syn_df = brand_ad_ep_response(
            cattxn_df, syn_cur_range, syn_prev_range, cattxn_txn_filter, cattxn_category_filter,
            cattxn_brand_filter, float(syn_thr),
        )
        syn_df = syn_df[syn_df["합계"] >= syn_min_amt]

        if syn_df.empty:
            st.info("조건에 맞는 브랜드가 없습니다. 최소 거래액을 낮추거나 기간을 넓혀 보세요.")
        else:
            def _syn_pct(v):
                return "신규" if v >= NEW_PCT else format_delta_text(v)

            def _syn_top(cls, n=5, by="합계"):
                sub = syn_df[syn_df["분류"] == cls].sort_values(by, ascending=False).head(n)
                return " · ".join(
                    f"**{brand_label(r['brand'])}** (광고 {_syn_pct(r['광고증감'])} · EP {_syn_pct(r['EP증감'])})"
                    for _, r in sub.iterrows()
                )

            syn_counts = syn_df["분류"].value_counts()
            syn_lines = []
            n_both = int(syn_counts.get(AD_RESPONSE_CLASSES[0], 0))
            n_ep = int(syn_counts.get(AD_RESPONSE_CLASSES[1], 0))
            n_ad = int(syn_counts.get(AD_RESPONSE_CLASSES[2], 0))
            if n_both:
                syn_lines.append(
                    f"🟢 **광고·EP 모두 상승 {n_both}개** — 광고 상향 검증 1순위(거래액 큰 순): {_syn_top(AD_RESPONSE_CLASSES[0])}"
                )
            if n_ep:
                syn_lines.append(
                    f"🔵 **EP만 상승 {n_ep}개** — EP는 반응하는데 광고가 못 따라온 곳, 광고 반영 여지(EP 거래액 큰 순): "
                    f"{_syn_top(AD_RESPONSE_CLASSES[1], by='EP')}"
                )
            if n_ad:
                syn_lines.append(
                    f"🟡 **광고만 상승 {n_ad}개** — EP가 따라오지 않아 증가분이 광고 안에서만 도는지 점검이 필요해요."
                )
            if not syn_lines:
                syn_lines.append("이 기간에는 광고·EP가 함께 오른 브랜드가 없습니다.")
            render_insight_box(syn_lines, title="광고 상향 검증 요약")

            syn_view = st.radio(
                "분류 보기", ["전체"] + AD_RESPONSE_CLASSES, horizontal=True, key="syn_view",
            )
            syn_show = syn_df if syn_view == "전체" else syn_df[syn_df["분류"] == syn_view]
            syn_table = pd.DataFrame({
                "브랜드": syn_show["brand"].map(brand_label),
                "분류": syn_show["분류"],
                "광고 거래액": syn_show["광고"].apply(lambda v: f"{v:,.0f}"),
                "광고 증감": syn_show["광고증감"].apply(_syn_pct),
                "EP 거래액": syn_show["EP"].apply(lambda v: f"{v:,.0f}"),
                "EP 증감": syn_show["EP증감"].apply(_syn_pct),
                "광고 비중": syn_show["광고비중"].apply(lambda v: f"{v:.1f}%" if pd.notna(v) else "-"),
                "합계 거래액": syn_show["합계"].apply(lambda v: f"{v:,.0f}"),
            })
            if syn_table.empty:
                st.info("선택한 분류에 해당하는 브랜드가 없습니다.")
            else:
                st.dataframe(
                    syn_table.style.map(delta_cell_style, subset=["광고 증감", "EP 증감"]),
                    use_container_width=True, hide_index=True,
                    height=min(35 * (len(syn_table) + 1) + 3, 560),
                )
            syn_export = syn_show.assign(brand=syn_show["brand"].map(brand_label)).rename(columns={
                "brand": "브랜드", "광고": "광고 거래액(일평균)", "EP": "EP 거래액(일평균)",
                "광고_전기": "광고 거래액 직전기간(일평균)", "EP_전기": "EP 거래액 직전기간(일평균)",
                "광고증감": "광고 증감(%)", "EP증감": "EP 증감(%)", "합계": "합계 거래액(일평균)", "광고비중": "광고 비중(%)",
            })
            st.download_button(
                "📥 Excel 다운로드", data=to_excel_bytes(syn_export),
                file_name=f"광고상향검증_{cattxn_start_ts.date()}_{cattxn_end_ts.date()}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", key="dl_syn_brand",
            )
            n_cur_d, n_prev_d = syn_df.attrs.get("ndays", (0, 0))
            st.caption(
                f"📅 이번 {cattxn_start_ts.date()} ~ {cattxn_end_ts.date()} ({n_cur_d}일) vs "
                f"{cattxn_immediate_label} {syn_prev_range[0].date()} ~ {syn_prev_range[1].date()} ({n_prev_d}일) · 거래액은 일평균 · "
                "'신규'는 직전기간 거래액이 없거나 0 이하였다가 이번에 생긴 경우예요 · "
                "광고·EP 동반 상승은 광고 효과를 증명하지 않아요(시즌·프로모션 영향 가능) — 소규모 증액 테스트로 검증하세요."
            )
            st.caption("📁 데이터 출처: category_brand_txn_daily.csv (D-1 반영, 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요 · 01·02페이지 태블로 원본과는 별도 집계)")

    # ══════════════════════════════════════════════════════════
    # 탭 2: 카테고리별 상세
    # ══════════════════════════════════════════════════════════
    with tab_cat:
        # ── 카테고리 거래액 추이 분석 카드 (실제 30일 + 14일 추세 예측) ──
        with st.container(key="cat_trend_card"):
            render_trend_card_header(
                "📊", "카테고리 거래액 추이 분석",
                "채널별 카테고리 일별 거래액 추세와 14일 추세 예측 (실제 최근 30일 · 정상/이월/입점 전체 기준)",
            )
            tc1, tc2 = st.columns([1.6, 4])
            with tc1:
                trend_channel_pick = st.radio(
                    "채널", ["전체", "쇼핑검색광고", "EP채널"], horizontal=True, key="cat_trend_channel_pick",
                )
            recent30_start = pd.Timestamp(CATTXN_MAX_DATE) - timedelta(days=29)
            recent30 = cattxn_df[cattxn_df["date"] >= recent30_start]
            if trend_channel_pick == "쇼핑검색광고":
                recent30_rev = recent30.groupby("category")["ad_거래액"].sum()
            elif trend_channel_pick == "EP채널":
                recent30_rev = recent30.groupby("category")["ep_거래액"].sum()
            else:
                recent30_rev = recent30.groupby("category").apply(
                    lambda g: g["ad_거래액"].sum() + g["ep_거래액"].sum()
                )
            default_cats = recent30_rev.sort_values(ascending=False).head(5).index.tolist()
            with tc2:
                trend_cat_pick = st.multiselect(
                    "카테고리 선택 (최근 30일 거래액 상위 5개 기본)", CATTXN_CATEGORY_LIST,
                    default=default_cats, key="cat_trend_cat_pick",
                )

            if not trend_cat_pick:
                st.info("카테고리를 1개 이상 선택하세요.")
            else:
                trend_forecast = category_revenue_forecast(
                    cattxn_df, trend_cat_pick, trend_channel_pick, txn_type="전체",
                    days_actual=30, days_forecast=14, trend_days=14,
                )
                trend_forecast_m = {
                    cat: {
                        "actual_dates": d["actual_dates"], "actual_vals": _to_million(d["actual_vals"]),
                        "forecast_dates": d["forecast_dates"], "forecast_vals": _to_million(d["forecast_vals"]),
                        "band_upper": _to_million(d["band_upper"]), "band_lower": _to_million(d["band_lower"]),
                    } for cat, d in trend_forecast.items()
                }
                palette = ["#1E293B", "#2563EB", "#0EA5E9", "#8B5CF6", "#F59E0B", "#22C55E", "#EC4899"]

                fig_trend = go.Figure()
                boundary_date, forecast_end = None, None
                for i, cat in enumerate(trend_cat_pick):
                    d = trend_forecast_m[cat]
                    color = palette[i % len(palette)]
                    fig_trend.add_trace(go.Scatter(
                        x=d["actual_dates"], y=d["actual_vals"], mode="lines", name=cat,
                        line=dict(width=2, color=color), legendgroup=cat,
                    ))
                    if d["forecast_vals"]:
                        boundary_date = d["actual_dates"][-1]
                        forecast_end = d["forecast_dates"][-1]
                        fx = [boundary_date] + d["forecast_dates"]
                        fy = [d["actual_vals"][-1]] + d["forecast_vals"]
                        fig_trend.add_trace(go.Scatter(
                            x=fx, y=fy, mode="lines+markers", name=f"{cat}(예측)",
                            line=dict(width=2, color=color, dash="dot"),
                            marker=dict(size=5, symbol="circle-open"),
                            legendgroup=cat, showlegend=False,
                        ))
                        band_x = [boundary_date] + d["forecast_dates"] + d["forecast_dates"][::-1] + [boundary_date]
                        band_y = ([d["actual_vals"][-1]] + d["band_upper"]
                                  + d["band_lower"][::-1] + [d["actual_vals"][-1]])
                        fig_trend.add_trace(go.Scatter(
                            x=band_x, y=band_y, mode="none", fill="toself",
                            fillcolor=_hex_to_rgba(color, 0.10),
                            legendgroup=cat, showlegend=False, hoverinfo="skip",
                        ))
                if boundary_date is not None:
                    fig_trend.add_vrect(x0=boundary_date, x1=forecast_end,
                                        fillcolor="#F1F5F9", opacity=0.6, layer="below", line_width=0)
                    fig_trend.add_vline(x=boundary_date, line_width=1, line_dash="dash", line_color="#CBD5E1")
                fig_trend.update_layout(
                    height=420, margin=dict(t=10, b=10, l=10, r=10),
                    yaxis=_money_axis("거래액"), xaxis_title=None,
                    hovermode="closest",
                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                    dragmode="pan",
                )
                st.plotly_chart(fig_trend, use_container_width=True, config={"scrollZoom": True})
                if boundary_date is not None:
                    st.caption(f"📅 실제: {trend_forecast[trend_cat_pick[0]]['actual_dates'][0].date()} ~ "
                              f"{boundary_date.date()}  ·  예측: {boundary_date.date()} ~ {forecast_end.date()} "
                              "(연한 배경 = 예측 구간)")

                # ── 인사이트 + 예측 요약 (규칙 기반) ──
                recent7_totals = {cat: sum(trend_forecast[cat]["actual_vals"][-7:]) for cat in trend_cat_pick}
                top_cat = max(recent7_totals, key=recent7_totals.get) if recent7_totals else None

                def _volatility(vals):
                    s = pd.Series(vals)
                    return (s.std() / s.mean()) if s.mean() else None

                stability = {cat: _volatility(trend_forecast[cat]["actual_vals"]) for cat in trend_cat_pick}
                stable_valid = {c: v for c, v in stability.items() if v is not None}
                stable_cat = min(stable_valid, key=stable_valid.get) if stable_valid else None

                insight_parts = []
                if top_cat:
                    insight_parts.append(f"**{top_cat}** 카테고리가 최근 7일 거래액을 가장 크게 견인하고 있습니다.")
                if stable_cat and stable_cat != top_cat:
                    insight_parts.append(f"**{stable_cat}** 카테고리는 변동성이 가장 낮아 안정적인 흐름을 보이고 있습니다.")
                insight_text = " ".join(insight_parts) or "선택한 카테고리의 데이터가 충분하지 않습니다."

                growth_parts = []
                for cat in trend_cat_pick:
                    d = trend_forecast[cat]
                    if d["forecast_vals"]:
                        last7_avg = sum(d["actual_vals"][-7:]) / 7
                        fcst7_avg = sum(d["forecast_vals"][:7]) / min(7, len(d["forecast_vals"]))
                        if last7_avg:
                            growth_parts.append((cat, (fcst7_avg - last7_avg) / last7_avg * 100))

                forecast_text = "예측을 계산할 데이터가 부족합니다."
                if growth_parts:
                    avg_growth = sum(g for _, g in growth_parts) / len(growth_parts)
                    best_cat, best_growth = max(growth_parts, key=lambda x: x[1])
                    direction = "증가" if avg_growth >= 0 else "감소"
                    forecast_text = (
                        f"선택 카테고리 평균 거래액은 향후 1주 기준 직전 7일 대비 {abs(avg_growth):.1f}% {direction}할 "
                        f"것으로 추정되며, **{best_cat}** 카테고리의 성장세가 가장 두드러질 전망입니다."
                    )

                render_trend_summary_boxes([
                    {"icon": "📈", "title": "인사이트", "text": insight_text},
                    {"icon": "✨", "title": "예측 요약 (추세 기반, 참고용)", "text": forecast_text},
                ])
                st.caption("⚠️ 예측은 최근 14일 선형추세를 단순 연장한 대략적 방향성 참고용입니다 "
                          "(계절성·프로모션·광고 예산 변경 등은 반영되지 않습니다).")

        render_section_title("카테고리·브랜드별 거래액 추이")
        st.caption(cattxn_src_tag("cattxn"))
        fc0, fc1 = st.columns([2, 2])
        with fc0:
            flow_group_label = st.radio("그룹 기준", ["카테고리", "브랜드"], horizontal=True, key="cattxn_flow_group")
        with fc1:
            flow_channel = st.radio("채널", CATTXN_CHANNEL_OPTIONS, horizontal=True, key="cattxn_flow_channel")

        flow_group_by = "category" if flow_group_label == "카테고리" else "brand"

        if unit == "일별":
            flow_range = pd.date_range(max(CATTXN_MAX_DATE - timedelta(days=29), CATTXN_MIN_DATE), CATTXN_MAX_DATE)
            flow_buckets = [(d.strftime("%m-%d"), [d]) for d in flow_range]
            flow_period_note = f"최근 {len(flow_buckets)}일 · 일별"
        elif unit == "주별":
            all_weeks_flow = cattxn_period_buckets(cattxn_df, "주별")
            flow_buckets = all_weeks_flow[-12:]
            flow_period_note = f"{flow_buckets[0][0]} ~ {flow_buckets[-1][0]}" if flow_buckets else ""
        else:
            flow_buckets = cattxn_period_buckets(cattxn_df, "월별")
            flow_period_note = "2026년 전체 · 월별"

        if not flow_buckets:
            st.info("표시할 데이터가 없습니다.")
        else:
            trend_table = cattxn_group_trend_table(
                cattxn_df, flow_buckets, flow_channel, cattxn_txn_filter,
                group_by=flow_group_by, category=cattxn_category_filter, brand=cattxn_brand_filter,
                mode=cattxn_mode,
            )
            latest_col_label = "최근 일평균 거래액" if cattxn_mode == "일평균" else "최근 거래액"
            trend_display = pd.DataFrame({
                flow_group_label: _disp_group(trend_table["group"], flow_group_by),
                "추이": trend_table["trend"],
                latest_col_label: trend_table["latest"],
                "직전 대비": trend_table["delta_pct"],
            })
            st.dataframe(
                trend_display,
                column_config={
                    flow_group_label: st.column_config.TextColumn(flow_group_label, width="small"),
                    "추이": st.column_config.LineChartColumn("추이", width="medium", y_min=0),
                    latest_col_label: st.column_config.NumberColumn(latest_col_label, format="%d"),
                    "직전 대비": st.column_config.NumberColumn("직전 대비", format="%.1f%%"),
                },
                use_container_width=True, hide_index=True,
                height=min(35 * (len(trend_display) + 1) + 3, 560),
            )
            st.caption(f"📅 {flow_period_note}  ·  {'일평균' if cattxn_mode == '일평균' else '누계'} 기준, 거래액이 큰 순서로 정렬했습니다. "
                      f"마지막 구간이 아직 끝나지 않은 부분기간이어도 일평균으로 맞춰서 공정하게 비교됩니다.")

        render_section_title(f"카테고리별 비교(스냅샷) · {cattxn_cur_label} ({cattxn_mode}{cattxn_txn_suffix})")
        st.caption(cattxn_src_tag("cattxn"))
        cattxn_rank_metric = st.radio("비교 지표", ["거래액", "객단가"], horizontal=True, key="cattxn_rank_metric")

        cattxn_rank = aggregate_cattxn_by(cattxn_view, "category", cattxn_txn_filter, brand=cattxn_brand_filter)
        ad_col = f"쇼핑검색광고_{cattxn_rank_metric}"
        ep_col = f"EP채널_{cattxn_rank_metric}"
        if cattxn_mode == "일평균" and cattxn_cur_days and cattxn_rank_metric == "거래액":
            cattxn_rank[ad_col] = cattxn_rank[ad_col] / cattxn_cur_days
            cattxn_rank[ep_col] = cattxn_rank[ep_col] / cattxn_cur_days
        cattxn_rank = cattxn_rank.sort_values(ad_col, ascending=False)

        cattxn_is_million = cattxn_rank_metric == "거래액"
        fig_cattxn = go.Figure()
        fig_cattxn.add_trace(go.Bar(
            x=cattxn_rank["category"],
            y=_to_million(cattxn_rank[ep_col]) if cattxn_is_million else cattxn_rank[ep_col],
            name="EP채널", marker_color="#CBD5E1"))
        fig_cattxn.add_trace(go.Bar(
            x=cattxn_rank["category"],
            y=_to_million(cattxn_rank[ad_col]) if cattxn_is_million else cattxn_rank[ad_col],
            name="쇼핑검색광고", marker_color="#2563EB"))
        fig_cattxn.update_layout(
            barmode="group", height=420, margin=dict(t=20, b=20, l=10, r=10),
            yaxis=_money_axis(f"{cattxn_rank_metric} ({cattxn_mode})" if cattxn_is_million else "객단가", cattxn_is_million),
            hovermode="closest",
            dragmode="pan",
        )
        st.plotly_chart(fig_cattxn, use_container_width=True, config={"scrollZoom": True})

        cattxn_table_display = pd.DataFrame({
            "카테고리": cattxn_rank["category"],
            f"쇼핑검색광고 {cattxn_rank_metric}": cattxn_rank[ad_col].apply(lambda v: format_cattxn_table_value(cattxn_rank_metric, v)),
            f"EP채널 {cattxn_rank_metric}": cattxn_rank[ep_col].apply(lambda v: format_cattxn_table_value(cattxn_rank_metric, v)),
        })
        st.dataframe(
            style_channel_columns(cattxn_table_display.style, cattxn_table_display.columns),
            use_container_width=True, hide_index=True,
        )

        st.download_button(
            "📥 Excel 다운로드",
            data=to_excel_bytes(cattxn_rank),
            file_name=f"카테고리별실적_{cattxn_start_ts.date()}_{cattxn_end_ts.date()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dl_cattxn_rank",
        )

        # ── 카테고리별 거래액 랭킹 · 전년비·전주비(EP리포트 스타일) ──
        render_section_title(f"카테고리별 거래액 랭킹 · 전년비·{cattxn_immediate_label}{cattxn_txn_suffix}")
        cattxn_cat_yoy_channel = st.radio(
            "채널", ["전체(Total)", "쇼핑검색광고", "EP채널"], horizontal=True, key="cattxn_cat_yoy_channel",
        )
        cattxn_cat_yoy = cattxn_group_yoy_wow(
            cattxn_df, "category", cattxn_start_ts, cattxn_end_ts, cattxn_comp_periods,
            cattxn_txn_filter, brand=cattxn_brand_filter,
            channel="전체" if cattxn_cat_yoy_channel == "전체(Total)" else cattxn_cat_yoy_channel,
        )
        if cattxn_cat_yoy.empty:
            st.info("표시할 데이터가 없습니다.")
        else:
            cat_yoy_cols = {
                "카테고리": cattxn_cat_yoy["category"],
                "거래액": cattxn_cat_yoy["거래액"].apply(
                    lambda v: format_million(v / cattxn_cur_days) if cattxn_mode == "일평균" and cattxn_cur_days else format_million(v)
                ),
                "비중": cattxn_cat_yoy["비중"].apply(lambda v: f"{v:.1f}%"),
            }
            comp_pct_cols = []
            for lbl in cattxn_comp_periods:
                cat_yoy_cols[lbl] = cattxn_cat_yoy[f"{lbl}(%)"].apply(format_delta_text)
                comp_pct_cols.append(lbl)
                cat_yoy_cols[f"{lbl} 값"] = cattxn_cat_yoy[f"{lbl}_이전값"].apply(
                    lambda v: format_million(v / cattxn_cur_days) if cattxn_mode == "일평균" and cattxn_cur_days else format_million(v)
                )
            cat_yoy_display = pd.DataFrame(cat_yoy_cols)
            render_comparison_table(cat_yoy_display, delta_cols=comp_pct_cols, highlight_cols=["거래액"])
            st.caption(f"📅 전년비 기준: 전년 동요일비(364일=52주 전, 요일 정렬) · 거래액은 {cattxn_cat_yoy_channel} 기준입니다.")
            st.caption("📅 비교대상 기간 — " + " · ".join(cattxn_comp_strs))
            st.caption("📁 데이터 출처: category_brand_txn_daily.csv ← 정상이월입점_RAW.xlsx (01·02페이지 태블로 원본과는 별도 집계)")

        # ── 거래액 TOP20 상품 (상품명 단위, 2026년부터만 보유) ──
        render_section_title(f"거래액 TOP20 상품{cattxn_cat_suffix}{cattxn_brand_suffix}{cattxn_txn_suffix}")
        if product_txn_df is None:
            st.info("상품명 단위 데이터가 아직 없습니다 (product_txn_daily.csv 미존재).")
        else:
            prod_start = max(cattxn_start_ts, pd.Timestamp(PRODUCT_TXN_MIN_DATE))
            prod_end = min(cattxn_end_ts, pd.Timestamp(PRODUCT_TXN_MAX_DATE))
            if prod_start > prod_end:
                st.info(f"이 기간에는 상품명 단위 데이터가 아직 없습니다 (보유 범위: {PRODUCT_TXN_MIN_DATE} ~ {PRODUCT_TXN_MAX_DATE}).")
            else:
                prod_channel = st.radio(
                    "채널", ["합계", "쇼핑검색광고", "EP채널"], horizontal=True, index=2,
                    key="cattxn_top_products_channel",
                )
                top_products = top_products_by_revenue(
                    product_txn_df, prod_start, prod_end, cattxn_txn_filter,
                    cattxn_category_filter, cattxn_brand_filter, channel=prod_channel, top_n=20,
                )
                if top_products.empty:
                    st.info("조건에 맞는 상품 거래액 데이터가 없습니다.")
                else:
                    # 광고·EP 각각 TOP20(전체 상품 기준 순위) 안에 모두 든 상품은 "광고·EP 모두 상위"로 구분
                    top_products_display = pd.DataFrame({
                        "순위": range(1, len(top_products) + 1),
                        "구분": [_top_tag(a, e) for a, e in zip(top_products["광고순위"], top_products["EP순위"])],
                        "상품명": top_products["product_name"],
                        "상품코드": top_products["product_code"],
                        "카테고리": top_products["category"],
                        "브랜드": top_products["brand"].map(brand_label),
                        "거래액": top_products["거래액"].apply(lambda v: f"{v:,.0f}"),
                        "쇼핑검색광고 거래액": top_products["ad_거래액"].apply(lambda v: f"{v:,.0f}"),
                        "광고 순위": top_products["광고순위"].map(_rank_str),
                        "EP채널 거래액": top_products["ep_거래액"].apply(lambda v: f"{v:,.0f}"),
                        "EP 순위": top_products["EP순위"].map(_rank_str),
                        "주문고객수": top_products["주문고객수"].apply(lambda v: f"{v:,.0f}"),
                    })
                    st.dataframe(
                        top_products_display.style.apply(_highlight_both_rows, axis=1),
                        use_container_width=True, hide_index=True,
                        column_config={"구분": st.column_config.TextColumn("구분", width="medium")},
                    )
                    st.caption(
                        f"⭐ 이 범위에서 쇼핑검색광고·EP채널 거래액이 각각 상위 20위 안에 **모두** 든 상품은 "
                        f"{top_products.attrs.get('both_top_count', 0)}개예요 (표에서 노란 배경 + '★ 광고·EP 모두 상위'). "
                        "순위는 표에 보이는 20개가 아니라 현재 필터 범위의 전체 상품 기준입니다."
                    )
                    top_dl_scope = st.radio(
                        "다운로드 범위", ["지금 보는 필터", "전체 (정상·이월·입점 · 모든 카테고리/브랜드)"],
                        horizontal=True, key="dl_scope_cattxn",
                        help="'전체'는 위 필터와 무관하게 기간만 적용해서 전체 + 정상 / 이월 / 입점 각각의 상위 상품과, "
                             "정상·이월의 카테고리별·브랜드별 상품 목록(그룹당 상위 20개)을 한 파일에 담습니다.",
                    )
                    top_all_scope = top_dl_scope.startswith("전체")
                    top_xlsx = top_products_excel_bytes(
                        prod_start, prod_end, cattxn_txn_filter, cattxn_category_filter, cattxn_brand_filter,
                        20, int(product_txn_df[(product_txn_df["date"] >= prod_start)
                                               & (product_txn_df["date"] <= prod_end)]["date"].nunique()),
                        top_all_scope,
                    )
                    if top_xlsx is not None:
                        st.download_button(
                            "📥 광고 / EP / 광고·EP 모두 상위 상품 Excel 다운로드", data=top_xlsx,
                            file_name=f"상위상품{'_전체' if top_all_scope else ''}_{prod_start.date()}_{prod_end.date()}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="dl_cattxn_top_products",
                        )
                    else:
                        st.caption("다운로드할 상품 데이터가 없습니다.")
                    st.caption(
                        f"📅 집계기간: {prod_start.date()} ~ {prod_end.date()} · 정렬 채널: {prod_channel} "
                        f"(상품명 단위 데이터는 {PRODUCT_TXN_MIN_DATE} 이후만 보유 — 기간 중 그 이전 구간은 제외됩니다) · "
                        "Excel은 광고 상위 / EP 상위 / 모두 상위를 시트로 나눠 담고, 값은 기간 누계예요."
                    )
                    st.caption("📁 데이터 출처: product_txn_daily.csv ← 정상이월입점_RAW.xlsx(상품명 포함) (카테고리·브랜드 집계와 별도 소스)")

    # ══════════════════════════════════════════════════════════
    # 탭 3: 브랜드별 상세
    # ══════════════════════════════════════════════════════════
    with tab_brand:
        brand_scope_note = f" · {cattxn_category_filter} 안에서" if cattxn_category_filter != "전체" else " · 전체 카테고리"
        render_section_title(f"브랜드별 비교(스냅샷){brand_scope_note} · {cattxn_cur_label} ({cattxn_mode}{cattxn_txn_suffix})")
        st.caption(cattxn_src_tag("cattxn"))
        cattxn_brand_rank_metric = st.radio("비교 지표", ["거래액", "객단가"], horizontal=True, key="cattxn_brand_rank_metric")

        cattxn_brand_rank = aggregate_cattxn_by(cattxn_view, "brand", cattxn_txn_filter, category=cattxn_category_filter)
        brand_ad_col = f"쇼핑검색광고_{cattxn_brand_rank_metric}"
        brand_ep_col = f"EP채널_{cattxn_brand_rank_metric}"
        if cattxn_mode == "일평균" and cattxn_cur_days and cattxn_brand_rank_metric == "거래액":
            cattxn_brand_rank[brand_ad_col] = cattxn_brand_rank[brand_ad_col] / cattxn_cur_days
            cattxn_brand_rank[brand_ep_col] = cattxn_brand_rank[brand_ep_col] / cattxn_cur_days
        cattxn_brand_rank = cattxn_brand_rank.sort_values(brand_ad_col, ascending=False)
        cattxn_brand_rank_top = cattxn_brand_rank.head(15)

        brand_is_million = cattxn_brand_rank_metric == "거래액"
        fig_brand = go.Figure()
        fig_brand.add_trace(go.Bar(
            x=cattxn_brand_rank_top["brand"].map(brand_label),
            y=_to_million(cattxn_brand_rank_top[brand_ep_col]) if brand_is_million else cattxn_brand_rank_top[brand_ep_col],
            name="EP채널", marker_color="#CBD5E1"))
        fig_brand.add_trace(go.Bar(
            x=cattxn_brand_rank_top["brand"].map(brand_label),
            y=_to_million(cattxn_brand_rank_top[brand_ad_col]) if brand_is_million else cattxn_brand_rank_top[brand_ad_col],
            name="쇼핑검색광고", marker_color="#2563EB"))
        fig_brand.update_layout(
            barmode="group", height=420, margin=dict(t=20, b=20, l=10, r=10),
            yaxis=_money_axis(f"{cattxn_brand_rank_metric} ({cattxn_mode})" if brand_is_million else "객단가", brand_is_million),
            xaxis=dict(type="category"), hovermode="closest",
            dragmode="pan",
        )
        st.plotly_chart(fig_brand, use_container_width=True, config={"scrollZoom": True})
        st.caption(f"※ 전체 {len(cattxn_brand_rank)}개 브랜드 중 상위 15개만 차트에 표시합니다. 전체 목록은 아래 표·다운로드에서 확인하세요.")

        cattxn_brand_table_display = pd.DataFrame({
            "브랜드": cattxn_brand_rank["brand"].map(brand_label),
            f"쇼핑검색광고 {cattxn_brand_rank_metric}": cattxn_brand_rank[brand_ad_col].apply(lambda v: format_cattxn_table_value(cattxn_brand_rank_metric, v)),
            f"EP채널 {cattxn_brand_rank_metric}": cattxn_brand_rank[brand_ep_col].apply(lambda v: format_cattxn_table_value(cattxn_brand_rank_metric, v)),
        })
        st.dataframe(
            style_channel_columns(cattxn_brand_table_display.style, cattxn_brand_table_display.columns),
            use_container_width=True, hide_index=True, height=350,
        )

        st.download_button(
            "📥 Excel 다운로드",
            data=to_excel_bytes(cattxn_brand_rank.assign(brand=cattxn_brand_rank["brand"].map(brand_label))),
            file_name=f"브랜드별실적_{cattxn_start_ts.date()}_{cattxn_end_ts.date()}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dl_cattxn_brand_rank",
        )

        # ── 브랜드별 거래액 랭킹 · 전년비·전주비(EP리포트 스타일) ──
        render_section_title(f"브랜드별 거래액 랭킹{brand_scope_note} · 전년비·{cattxn_immediate_label}{cattxn_txn_suffix}")
        cattxn_brand_yoy_channel = st.radio(
            "채널", ["전체(Total)", "쇼핑검색광고", "EP채널"], horizontal=True, key="cattxn_brand_yoy_channel",
        )
        cattxn_brand_yoy = cattxn_group_yoy_wow(
            cattxn_df, "brand", cattxn_start_ts, cattxn_end_ts, cattxn_comp_periods,
            cattxn_txn_filter, category=cattxn_category_filter,
            channel="전체" if cattxn_brand_yoy_channel == "전체(Total)" else cattxn_brand_yoy_channel,
        )
        if cattxn_brand_yoy.empty:
            st.info("표시할 데이터가 없습니다.")
        else:
            brand_yoy_cols = {
                "브랜드": cattxn_brand_yoy["brand"].map(brand_label),
                "거래액": cattxn_brand_yoy["거래액"].apply(
                    lambda v: format_million(v / cattxn_cur_days) if cattxn_mode == "일평균" and cattxn_cur_days else format_million(v)
                ),
                "비중": cattxn_brand_yoy["비중"].apply(lambda v: f"{v:.1f}%"),
            }
            brand_comp_pct_cols = []
            for lbl in cattxn_comp_periods:
                brand_yoy_cols[lbl] = cattxn_brand_yoy[f"{lbl}(%)"].apply(format_delta_text)
                brand_comp_pct_cols.append(lbl)
                brand_yoy_cols[f"{lbl} 값"] = cattxn_brand_yoy[f"{lbl}_이전값"].apply(
                    lambda v: format_million(v / cattxn_cur_days) if cattxn_mode == "일평균" and cattxn_cur_days else format_million(v)
                )
            brand_yoy_display = pd.DataFrame(brand_yoy_cols)
            render_comparison_table(brand_yoy_display, delta_cols=brand_comp_pct_cols, highlight_cols=["거래액"])
            st.caption(f"※ 전체 {len(brand_yoy_display)}개 브랜드입니다. "
                      f"📅 전년비 기준: 전년 동요일비(364일=52주 전, 요일 정렬) · 거래액은 {cattxn_brand_yoy_channel} 기준입니다.")
            st.caption("📅 비교대상 기간 — " + " · ".join(cattxn_comp_strs))
            st.caption("📁 데이터 출처: category_brand_txn_daily.csv ← 정상이월입점_RAW.xlsx (01·02페이지 태블로 원본과는 별도 집계)")

    # ══════════════════════════════════════════════════════════
    # 탭 4: 거래유형 구성
    # ══════════════════════════════════════════════════════════
    with tab_txn:
        render_section_title(f"정상/이월/입점별 구성 · {cattxn_cur_label}{cattxn_cat_suffix}{cattxn_brand_suffix}")
        st.caption(cattxn_src_tag("cattxn"))
        cattxn_breakdown = cattxn_txn_type_breakdown(cattxn_view, cattxn_category_filter, cattxn_brand_filter)
        cattxn_breakdown = cattxn_breakdown.iloc[
            (-(cattxn_breakdown["쇼핑검색광고 거래액"] + cattxn_breakdown["EP채널 거래액"])).argsort()
        ].reset_index(drop=True)  # 광고+EP 거래액 큰 순
        cattxn_breakdown_display = pd.DataFrame({
            "정상/이월/입점": cattxn_breakdown["거래유형"],
            "쇼핑검색광고 거래액": cattxn_breakdown["쇼핑검색광고 거래액"].apply(lambda v: f"{v:,.0f}"),
            "쇼핑검색광고 주문고객수": cattxn_breakdown["쇼핑검색광고 주문고객수"].apply(lambda v: f"{v:,.0f}"),
            "EP채널 거래액": cattxn_breakdown["EP채널 거래액"].apply(lambda v: f"{v:,.0f}"),
            "EP채널 주문고객수": cattxn_breakdown["EP채널 주문고객수"].apply(lambda v: f"{v:,.0f}"),
        })
        st.dataframe(
            style_channel_columns(cattxn_breakdown_display.style, cattxn_breakdown_display.columns),
            use_container_width=True, hide_index=True,
        )
        st.caption("※ 정상/이월/입점 필터와 무관하게 구성을 항상 보여줍니다.")

        # ── 정상/이월/입점 × 카테고리 · 연간 누계(전년 vs 올해) 한눈에 보기 ──
        cattxn_wide_cur_year = cattxn_end_ts.year
        cattxn_wide_prev_year = cattxn_wide_cur_year - 1
        cattxn_wide_cur_start = max(pd.Timestamp(year=cattxn_wide_cur_year, month=1, day=1), pd.Timestamp(CATTXN_MIN_DATE))
        cattxn_wide_cur_end = cattxn_end_ts
        try:
            cattxn_wide_prev_end = pd.Timestamp(year=cattxn_wide_prev_year, month=cattxn_end_ts.month, day=cattxn_end_ts.day)
        except ValueError:  # 2/29처럼 전년에 없는 날짜면 그 달 마지막날로
            cattxn_wide_prev_end = pd.Timestamp(year=cattxn_wide_prev_year, month=cattxn_end_ts.month, day=1) + pd.offsets.MonthEnd(0)
        cattxn_wide_prev_start = max(pd.Timestamp(year=cattxn_wide_prev_year, month=1, day=1), pd.Timestamp(CATTXN_MIN_DATE))

        render_section_title(
            f"정상/이월/입점 × 카테고리 · 연간 비교 ({cattxn_wide_prev_year}년 vs {cattxn_wide_cur_year}년, {cattxn_mode})"
        )
        st.caption(cattxn_src_tag("cattxn"))
        cattxn_wide_channel = st.radio(
            "채널", ["전체(Total)", "쇼핑검색광고", "EP채널"], horizontal=True, key="cattxn_wide_channel",
        )
        cattxn_wide_cur_days = (cattxn_wide_cur_end - cattxn_wide_cur_start).days + 1
        cattxn_wide_prev_days = (cattxn_wide_prev_end - cattxn_wide_prev_start).days + 1
        st.caption(
            f"📅 {cattxn_wide_prev_year}년: {cattxn_wide_prev_start.date()} ~ {cattxn_wide_prev_end.date()}  ·  "
            f"{cattxn_wide_cur_year}년: {cattxn_wide_cur_start.date()} ~ {cattxn_wide_cur_end.date()} "
            f"(기준일자와 같은 월/일까지 누계 — 연간 진행 정도를 맞춰서 비교합니다) · "
            f"상단 표시방식({cattxn_mode})을 따릅니다."
        )

        def _cattxn_year_group_totals(y_start, y_end):
            sub = cattxn_df[(cattxn_df["date"] >= y_start) & (cattxn_df["date"] <= y_end)]
            g = sub.groupby(["txn_type", "category"])[["ad_거래액", "ep_거래액"]].sum()
            if cattxn_wide_channel == "쇼핑검색광고":
                return g["ad_거래액"]
            if cattxn_wide_channel == "EP채널":
                return g["ep_거래액"]
            return g["ad_거래액"] + g["ep_거래액"]

        cattxn_wide_cur_totals = _cattxn_year_group_totals(cattxn_wide_cur_start, cattxn_wide_cur_end)
        cattxn_wide_prev_totals = _cattxn_year_group_totals(cattxn_wide_prev_start, cattxn_wide_prev_end)

        cattxn_wide_txn_types = ["정상", "이월", "입점"]
        cattxn_wide_groups = ["합계"] + cattxn_wide_txn_types  # 열 합계(정상+이월+입점)를 맨 앞에
        cattxn_wide_rows = []
        for cat in CATTXN_CATEGORY_LIST:
            row = {"카테고리": cat}
            cat_cur_total, cat_prev_total = 0, 0
            for t in cattxn_wide_txn_types:
                cur_v = cattxn_wide_cur_totals.get((t, cat), 0)
                prev_v = cattxn_wide_prev_totals.get((t, cat), 0)
                row[f"{t} · {cattxn_wide_prev_year}년"] = prev_v
                row[f"{t} · {cattxn_wide_cur_year}년"] = cur_v
                row[f"{t} · 전년비"] = pct_change(cur_v, prev_v)
                cat_cur_total += cur_v
                cat_prev_total += prev_v
            row[f"합계 · {cattxn_wide_prev_year}년"] = cat_prev_total
            row[f"합계 · {cattxn_wide_cur_year}년"] = cat_cur_total
            row["합계 · 전년비"] = pct_change(cat_cur_total, cat_prev_total)
            cattxn_wide_rows.append(row)
        cattxn_wide_df = pd.DataFrame(cattxn_wide_rows)
        # 전년·올해 모두 0인 카테고리(예: OFM·유니섹스)는 빈 줄만 늘려서 빼고, 올해 합계 거래액 큰 순으로 정렬
        _wide_cur_sum_col = f"합계 · {cattxn_wide_cur_year}년"
        _wide_prev_sum_col = f"합계 · {cattxn_wide_prev_year}년"
        cattxn_wide_df = cattxn_wide_df[
            (cattxn_wide_df[_wide_cur_sum_col].abs() >= 0.5) | (cattxn_wide_df[_wide_prev_sum_col].abs() >= 0.5)
        ].sort_values(_wide_cur_sum_col, ascending=False).reset_index(drop=True)

        # 행 합계("합계(전체)" 행): 카테고리 전체를 다 더한 줄 — 맨 위에 고정 노출(스크롤해도
        # 헤더 바로 아래라 항상 보임)되도록 맨 앞에 둔다.
        cattxn_wide_total_row = {"카테고리": "합계(전체)"}
        for g in cattxn_wide_groups:
            prev_col, cur_col = f"{g} · {cattxn_wide_prev_year}년", f"{g} · {cattxn_wide_cur_year}년"
            prev_sum, cur_sum = cattxn_wide_df[prev_col].sum(), cattxn_wide_df[cur_col].sum()
            cattxn_wide_total_row[prev_col] = prev_sum
            cattxn_wide_total_row[cur_col] = cur_sum
            cattxn_wide_total_row[f"{g} · 전년비"] = pct_change(cur_sum, prev_sum)
        cattxn_wide_df = pd.concat([pd.DataFrame([cattxn_wide_total_row]), cattxn_wide_df], ignore_index=True)

        def _wide_scaled(v, is_prev_col):
            if cattxn_mode != "일평균":
                return v
            days = cattxn_wide_prev_days if is_prev_col else cattxn_wide_cur_days
            return v / days if days else v

        cattxn_wide_display_cols = {"카테고리": cattxn_wide_df["카테고리"]}
        cattxn_wide_pct_cols = []
        cattxn_wide_grp_defs, cattxn_wide_sub = [], {}
        for g in cattxn_wide_groups:
            prev_col, cur_col = f"{g} · {cattxn_wide_prev_year}년", f"{g} · {cattxn_wide_cur_year}년"
            pct_col = f"{g} · 전년비"
            cur_scaled = cattxn_wide_df[cur_col].apply(lambda v: _wide_scaled(v, False))
            prev_scaled = cattxn_wide_df[prev_col].apply(lambda v: _wide_scaled(v, True))
            pairs = [_delta_pair(c, p) for c, p in zip(cur_scaled, prev_scaled)]
            cattxn_wide_display_cols[cur_col] = cur_scaled.apply(_fmt_amt)
            cattxn_wide_display_cols[pct_col] = [p[0] for p in pairs]
            cattxn_wide_display_cols[f"{pct_col} 값"] = [p[1] for p in pairs]
            cattxn_wide_pct_cols.append(pct_col)
            cattxn_wide_grp_defs.append({"title": g, "cols": [cur_col, pct_col], "bg": TXN_GROUP_BG[g]})
            cattxn_wide_sub[cur_col] = f"{cattxn_wide_cur_year}년"
            cattxn_wide_sub[pct_col] = "전년비"
        cattxn_wide_display = pd.DataFrame(cattxn_wide_display_cols)

        render_comparison_table(
            cattxn_wide_display, delta_cols=cattxn_wide_pct_cols, bold_rows={"합계(전체)"},
            groups=cattxn_wide_grp_defs, sub_labels=cattxn_wide_sub,
            highlight_cols=[f"{g} · {cattxn_wide_cur_year}년" for g in cattxn_wide_groups],
        )
        st.caption("💡 맨 왼쪽 \"합계\" 열 = 정상+이월+입점 합산 · 맨 위 \"합계(전체)\" 행 = 전체 카테고리 합산")
        st.caption("📁 데이터 출처: category_brand_txn_daily.csv ← 정상이월입점_RAW.xlsx (01·02페이지 태블로 원본과는 별도 집계)")
        st.download_button(
            "📥 Excel 다운로드",
            data=to_excel_bytes(cattxn_wide_df),
            file_name=f"정상이월입점_카테고리_연간비교_{cattxn_wide_prev_year}_{cattxn_wide_cur_year}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dl_cattxn_wide_year",
        )


# ════════════════════════════════════════════════════════════════
# PAGE 4: 상품군 효율 — 쇼핑검색광고 리포트(NBOS 매칭, 대/중카테고리·브랜드 단위)
# 03페이지(태블로 기반)와 데이터 소스·카테고리 체계가 다른 별도 페이지.
# ════════════════════════════════════════════════════════════════
elif menu == "상품군 효율":
    with st.container(key="page4_filters"):
        c_ref, c_quick, c_mode = st.columns([2, 1.6, 1.3])
        with c_ref:
            if unit == "일별":
                _ensure_default_date("adprod_ref_date", AD_PRODUCT_MAX_DATE, AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE)
                ap_ref_date = st.date_input("기준일자", min_value=AD_PRODUCT_MIN_DATE, max_value=AD_PRODUCT_MAX_DATE,
                                            key="adprod_ref_date")
            else:
                ap_ref_options = build_ref_options(unit, AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE)
                if not ap_ref_options:
                    st.info(f"'{unit}' 단위로 마감된 구간이 아직 없습니다 (보유 기간: "
                            f"{AD_PRODUCT_MIN_DATE} ~ {AD_PRODUCT_MAX_DATE}). 사이드바에서 '일별'을 선택해주세요.")
                    st.stop()
                ap_label_to_date = dict(ap_ref_options)
                ap_picker_label = "기준 주차" if unit == "주별" else "기준 월"
                _ensure_valid_select("adprod_ref_select", list(ap_label_to_date.keys()))
                ap_chosen = st.selectbox(ap_picker_label, list(ap_label_to_date.keys()), key="adprod_ref_select")
                ap_ref_date = ap_label_to_date[ap_chosen]
        with c_quick:
            st.markdown("<div style='margin-top:1.8rem'></div>", unsafe_allow_html=True)
            render_quick_date_buttons(unit, AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE, "adprod_ref_date", "adprod_ref_select")
        with c_mode:
            ap_mode = st.radio("표시방식", ["누계", "일평균"], horizontal=True, index=1, key="adprod_mode")

        # 대/중카테고리 선택지를 "지금 고른 기준일자/기간" 범위로 좁히기 위해, 자사/입점 위젯보다
        # 먼저 기간부터 계산해둔다 (예전엔 전체 기간 통틀어 데이터가 있었는지로만 걸러서,
        # 이번 달엔 실적이 하나도 없는 카테고리가 계속 선택지에 남는 문제가 있었음).
        ap_start_ts, ap_end_ts = get_period_bounds(ap_ref_date, unit, AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE)

        c_own, c_large, c_mid = st.columns([1.5, 2, 2])
        with c_own:
            ap_own = st.selectbox("자사/입점", AD_PRODUCT_OWN_OPTIONS, key="adprod_own")
        with c_large:
            # 자사/입점 + 현재 선택한 기간에 실제로 데이터가 있는 대카테고리만 선택지로 보여준다
            # (없는 조합을 골라 빈 화면을 보는 걸 방지).
            ap_period_scope = ad_product_df[
                (ad_product_df["date"] >= ap_start_ts) & (ad_product_df["date"] <= ap_end_ts)
            ]
            if ap_own != "전체":
                ap_period_scope = ap_period_scope[ap_period_scope["자사/입점"] == ap_own]
            ap_large_options = ["전체"] + sorted(ap_period_scope["대카테고리"].unique())
            _ensure_valid_select("adprod_large", ap_large_options)
            ap_large = st.selectbox("대카테고리", ap_large_options, key="adprod_large")
        with c_mid:
            ap_mid_scope = ap_period_scope
            if ap_large != "전체":
                ap_mid_scope = ap_mid_scope[ap_mid_scope["대카테고리"] == ap_large]
            ap_mid_options = ["전체"] + sorted(ap_mid_scope["중카테고리"].unique())
            _ensure_valid_select("adprod_mid", ap_mid_options)
            ap_mid = st.selectbox("중카테고리", ap_mid_options, key="adprod_mid")
    ap_cur_label = period_label(ap_start_ts, ap_end_ts, unit)
    ap_cur_days = days_in_period(ap_start_ts, ap_end_ts)
    ap_scope_note = " · ".join(
        v for v in [ap_own if ap_own != "전체" else None, ap_large if ap_large != "전체" else None,
                    ap_mid if ap_mid != "전체" else None] if v
    )

    render_page_header(
        eyebrow="쇼핑검색광고 리포트 · NBOS 매칭",
        title=f"상품군 효율 — {ap_cur_label}" + (f" · {ap_scope_note}" if ap_scope_note else ""),
        sub=f"조회단위: {unit}  ·  표시방식: {ap_mode}  ·  집계기간: {ap_start_ts.date()} ~ {ap_end_ts.date()} ({ap_cur_days}일)",
    )
    render_source_panel(["adprod", "adcount", "cattxn", "product"])
    if _es := e_sales_note(ap_start_ts, ap_end_ts, "ad"):
        st.info(_es, icon="ℹ️")
    with st.expander("ℹ️ 이 페이지의 데이터 기준 (판매액·카테고리 체계)", expanded=False):
        st.markdown(
            f"- **분류 체계:** 이 페이지의 대카테고리·중카테고리·브랜드명은 03페이지(태블로 기반, EP 비교)와 다른 "
            f"광고 리포트 자체의 분류라 서로 직접 매핑되지 않습니다.\n"
            f"- **판매액:** NBOS 매칭 실매출 기준입니다. 광고 플랫폼이 자체 귀속하는 '전환매출액'은 간접전환까지 넓게 잡아 "
            f"실매출보다 크게 부풀려질 수 있어 ROAS 계산에서 일부러 제외했습니다.\n"
            f"- **보유 기간:** {AD_PRODUCT_MIN_DATE} ~ {AD_PRODUCT_MAX_DATE} (이 기간 안에서 전일·전주·전월·전년비가 계산됩니다).\n"
            f"- **카테고리 거래액 · 상품 TOP10 탭:** 03페이지와 같은 태블로 기반 카테고리 체계를 씁니다."
        )

    ap_view = ad_product_df[(ad_product_df["date"] >= ap_start_ts) & (ad_product_df["date"] <= ap_end_ts)]
    if ap_view.empty:
        st.warning("선택한 기간에 데이터가 없습니다.")
        st.stop()

    ap_agg = aggregate_ad_product(ap_view, ap_own, ap_large, ap_mid)

    def ap_scaled(metric, value, days):
        if value is None:
            return None
        if ap_mode == "일평균" and metric in AD_PRODUCT_BASE_METRICS and days:
            return value / days
        return value

    # ── 비교기간 (전일/전주/전월비 + 전년비) — 보유 기간이 짧으면 일부만 존재 ──
    ap_comp_periods = get_comparison_periods(ap_ref_date, unit, AD_PRODUCT_MIN_DATE, AD_PRODUCT_MAX_DATE)
    ap_comp_aggs, ap_comp_days = {}, {}
    for label, (p_start, p_end) in ap_comp_periods.items():
        p_view = ad_product_df[(ad_product_df["date"] >= p_start) & (ad_product_df["date"] <= p_end)]
        ap_comp_aggs[label] = aggregate_ad_product(p_view, ap_own, ap_large, ap_mid) if not p_view.empty else None
        ap_comp_days[label] = days_in_period(p_start, p_end)

    def ap_format_value(metric, value):
        if value is None:
            return None
        if metric in ("판매액", "광고비"):
            return format_million(value)
        if metric == "ROAS":
            return format_roas_percent(value)
        if metric == "CVR":
            return f"{value * 100:.2f}%"
        return f"{value:,.0f}"  # 구매수량 · 객단가

    def ap_deltas_for(metric):
        out = []
        cur_v = ap_scaled(metric, ap_agg[metric], ap_cur_days)
        for label, p_agg in ap_comp_aggs.items():
            prev_raw = p_agg[metric] if p_agg else None
            prev_v = ap_scaled(metric, prev_raw, ap_comp_days[label])
            out.append((label, pct_change(cur_v, prev_v), ap_format_value(metric, prev_v)))
        return out

    ap_kpi_metrics = ["판매액", "광고비", "ROAS", "CVR", "구매수량", "객단가"]
    ap_kpi_label_map = {
        "판매액": "판매액", "광고비": "광고비", "ROAS": "ROAS(판매액 기준)", "CVR": "CR(구매/클릭)",
        "구매수량": "구매건수", "객단가": "객단가",
    }
    ap_cards = []
    for m in ap_kpi_metrics:
        v = ap_scaled(m, ap_agg[m], ap_cur_days)
        ap_cards.append({"label": ap_kpi_label_map[m], "value": ap_format_value(m, v), "deltas": ap_deltas_for(m)})
    ap_op_cur, _ = avg_operating_products(ad_count_df, ap_start_ts, ap_end_ts, ap_own, ap_large, ap_mid)
    if ap_op_cur is not None:
        ap_op_deltas = []
        for _lbl, (_ps, _pe) in ap_comp_periods.items():
            _pv = avg_operating_products(ad_count_df, _ps, _pe, ap_own, ap_large, ap_mid)[0] if _ps <= _pe else None
            ap_op_deltas.append((_lbl, pct_change(ap_op_cur, _pv), f"{_pv:,.0f}" if _pv is not None else None))
        ap_cards.append({"label": "운영 상품수 · 일평균 (클릭 발생)", "value": f"{ap_op_cur:,.0f}", "deltas": ap_op_deltas})
    ap_sl_cur, _ = avg_operating_products(ad_count_df, ap_start_ts, ap_end_ts, ap_own, ap_large, ap_mid, col="매출상품수")
    if ap_sl_cur is not None and ap_op_cur is not None:
        ap_sl_deltas = []
        for _lbl, (_ps, _pe) in ap_comp_periods.items():
            _pv = avg_operating_products(ad_count_df, _ps, _pe, ap_own, ap_large, ap_mid, col="매출상품수")[0] if _ps <= _pe else None
            ap_sl_deltas.append((_lbl, pct_change(ap_sl_cur, _pv), f"{_pv:,.0f}" if _pv is not None else None))
        ap_cards.append({"label": "매출 발생 상품수 · 일평균", "value": f"{ap_sl_cur:,.0f}", "deltas": ap_sl_deltas})
    render_kpi_cards(ap_cards)
    ap_comp_strs = [
        f"{label} = {period_label(p_start, p_end, unit) if p_start <= p_end else '데이터 없음(보유 기간 밖)'}"
        for label, (p_start, p_end) in ap_comp_periods.items()
    ]
    st.caption("📅 비교대상 기간 — " + " · ".join(ap_comp_strs) +
              "  (해당 기간에 데이터가 아직 없으면 배지가 '-'로 표시됩니다)")

    ap_immediate_label = next(iter(ap_comp_periods.keys()))
    ap_prev_start, ap_prev_end = ap_comp_periods[ap_immediate_label]

    # ── 핵심 요약 (규칙 기반 자동 인사이트) — 대카테고리 기준 성과 분포를 항상 보여준다 ──
    ap_default_rank = ad_product_group_compare(
        ad_product_df, "대카테고리", ap_start_ts, ap_end_ts, ap_prev_start, ap_prev_end,
        ap_own, ap_large, ap_mid,
    )
    ap_insight_lines = []
    if not ap_default_rank.empty:
        perf_counts = ap_default_rank["성과"].value_counts()
        good_n = int(perf_counts.get("🟢 우수(증액 검토)", 0))
        watch_n = int(perf_counts.get("🟡 물량↑효율↓(점검 필요)", 0))
        bad_n = int(perf_counts.get("🔴 부진(축소·재검토)", 0))
        if good_n or watch_n or bad_n:
            ap_insight_lines.append(
                f"대카테고리 {len(ap_default_rank)}개 중 🟢 우수 {good_n}개 · 🟡 점검 필요 {watch_n}개 · "
                f"🔴 부진 {bad_n}개입니다 ({ap_immediate_label} 기준)."
            )
        top_sale = ap_default_rank.sort_values("판매액_증감", ascending=False, na_position="last").iloc[0]
        if pd.notna(top_sale["판매액_증감"]) and top_sale["판매액_증감"] > 10:
            ap_insight_lines.append(
                f"**{top_sale['대카테고리']}**의 판매액이 {ap_immediate_label} {format_delta_text(top_sale['판매액_증감'])}로 "
                f"가장 큰 폭으로 늘었습니다 (ROAS {format_delta_text(top_sale['ROAS_증감']) if pd.notna(top_sale['ROAS_증감']) else '-'})."
            )
        bottom_sale = ap_default_rank.sort_values("판매액_증감", ascending=True, na_position="last").iloc[0]
        if pd.notna(bottom_sale["판매액_증감"]) and bottom_sale["판매액_증감"] < -10:
            ap_insight_lines.append(
                f"**{bottom_sale['대카테고리']}**의 판매액이 {ap_immediate_label} {format_delta_text(bottom_sale['판매액_증감'])}로 "
                f"가장 크게 줄었습니다."
            )
        # 증감률(%)만 보면 기저값이 작은 카테고리가 과장돼 보일 수 있어, 절대 증감액(원) 기준
        # 1위도 같이 보여준다 — 실제 매출 영향이 가장 큰 곳이 어디인지 놓치지 않기 위함.
        top_abs = ap_default_rank.sort_values("판매액_증감액", ascending=False).iloc[0]
        if top_abs["판매액_증감액"] > 0:
            ap_insight_lines.append(
                f"절대액 기준으로는 **{top_abs['대카테고리']}**의 판매액이 {ap_immediate_label} 가장 크게 늘었습니다 "
                f"({format_million(top_abs['판매액_전기'])} → {format_million(top_abs['판매액'])}, "
                f"▲{format_million(top_abs['판매액_증감액'])} 증가)."
            )
        bottom_abs = ap_default_rank.sort_values("판매액_증감액", ascending=True).iloc[0]
        if bottom_abs["판매액_증감액"] < 0:
            ap_insight_lines.append(
                f"절대액 기준으로는 **{bottom_abs['대카테고리']}**의 판매액이 {ap_immediate_label} 가장 크게 줄었습니다 "
                f"({format_million(bottom_abs['판매액_전기'])} → {format_million(bottom_abs['판매액'])}, "
                f"▼{format_million(abs(bottom_abs['판매액_증감액']))} 감소)."
            )
    render_insight_box(ap_insight_lines)

    p4_tabs = st.tabs(["🔻 퍼널 · 진단", "🏷️ 랭킹", "🧭 판매액 × ROAS 추이", "⚖️ 광고비 조정 후보", "📦 카테고리 거래액 · 상품 TOP10", "🔎 노출·클릭·판매액 분해"])
    with p4_tabs[0]:
        # ── 실적 퍼널 (노출 → 클릭 → 구매) — 상단 자사/입점·대/중카테고리 필터를 그대로 반영.
        # ad_product 리포트에는 UV(방문) 개념이 없어(광고 클릭→매칭된 구매만 추적) 01페이지와
        # 달리 3단계로 구성한다.
        ap_title_col, ap_title_pill_col = st.columns([2.4, 1.6])
        with ap_title_col:
            render_section_title(
                f"실적 퍼널 (노출 → 클릭 → 구매)" + (f" · {ap_scope_note}" if ap_scope_note else "") + f" · {ap_mode}"
            )
        st.caption(src_tag("adprod"))
        with ap_title_pill_col:
            st.markdown("<div style='margin-top:26px'></div>", unsafe_allow_html=True)
            with st.container(key="pill_ap_diag_metric"):
                ap_diag_metric = st.radio(
                    "정렬 기준(TOP5)", ["구매전환", "판매액"], horizontal=True,
                    label_visibility="collapsed", key="adprod_diag_metric",
                )
        ap_funnel_stages = ["노출수", "클릭수", "구매수량"]
        ap_funnel_labels = ["노출", "클릭", "구매"]
        ap_funnel_vals = [ap_scaled(m, ap_agg[m], ap_cur_days) for m in ap_funnel_stages]

        ap_funnel_deltas = []
        ap_funnel_yoy_deltas = []
        for m in ap_funnel_stages:
            d = ap_deltas_for(m)
            d_label, d_pct, d_prev = d[0]
            ap_funnel_deltas.append(
                f"{d_label} {format_delta_text(d_pct)} ({d_prev})" if d_pct is not None and d_prev else
                (f"{d_label} {format_delta_text(d_pct)}" if d_pct is not None else f"{d_label} -")
            )
            yoy_entry = next((x for x in d if x[0] == "전년비"), None)
            yoy_pct = yoy_entry[1] if yoy_entry else None
            yoy_prev = yoy_entry[2] if yoy_entry else None
            ap_funnel_yoy_deltas.append(
                f"전년비 {format_delta_text(yoy_pct)} ({yoy_prev})" if yoy_pct is not None and yoy_prev else
                (f"전년비 {format_delta_text(yoy_pct)}" if yoy_pct is not None else "전년비 -")
            )

        # 물량이 아니라 전환율(CTR=클릭/노출, CVR=구매/클릭) 기준으로 가장 부진한 구간 진단 —
        # 01페이지 퍼널과 동일한 방식, 전년비가 있으면 우선 사용하고 없으면 직전기간으로 대체.
        ap_stage_rate_defs = [("CTR", 1), ("CVR", 2)]  # (지표, 퍼널 단계 인덱스)
        ap_yoy_agg = ap_comp_aggs.get("전년비")
        ap_rate_candidates = []
        for metric, idx in ap_stage_rate_defs:
            cur_r = ap_agg[metric]
            pct, basis = (pct_change(cur_r, ap_yoy_agg[metric]), "전년비") if ap_yoy_agg is not None else (None, None)
            if pct is None:
                imm_label, imm_pct, _ = ap_deltas_for(metric)[0]
                pct, basis = imm_pct, imm_label
            if pct is not None:
                ap_rate_candidates.append((idx, metric, pct, basis))

        ap_weak_index, ap_weak_note = None, None
        if ap_rate_candidates:
            w_idx, w_metric, w_pct, w_basis = min(ap_rate_candidates, key=lambda x: x[2])
            if w_pct < 0:
                ap_weak_index, ap_weak_note = w_idx, f"{w_metric} {w_basis} {format_delta_text(w_pct)}"

        ap_funnel_col, ap_diag_col = st.columns([2.3, 1.7])
        with ap_funnel_col:
            render_custom_funnel(
                ap_funnel_labels, ap_funnel_vals, deltas=ap_funnel_deltas, yoy_deltas=ap_funnel_yoy_deltas,
                sub_labels=[f"{ap_cur_label} · {ap_mode}"] * 3,
                colors=["#2563EB", "#0EA5E9", "#22C55E"],
                weak_index=ap_weak_index, weak_note=ap_weak_note,
            )
            if ap_weak_index is not None:
                render_colored_caption(f"🔻 **{ap_funnel_labels[ap_weak_index]} 전환 구간이 가장 부진합니다** — {ap_weak_note}.")
            st.caption("💡 상단 필터(자사/입점·대카테고리·중카테고리)를 바꾸면 이 퍼널도 그 범위로 다시 계산됩니다.")
            st.caption(f"📅 전년비 기준: {'정확히 12개월 전 같은 달(마감 실적 기준)' if unit == '월마감' else '전년 동요일비(364일=52주 전, 요일 정렬)'}")

        with ap_diag_col:
            # 상단 필터와 무관하게 항상 "전체" 기준으로 대카테고리별 부진/우수 순위를 보여준다 —
            # 필터를 하나하나 바꿔보지 않아도 어디가 문제인지 바로 알 수 있게.
            # 대/중카테고리 필터는 무시(카테고리를 굳이 안 좁혀도 전체를 훑어보려는 패널의 목적과
            # 맞지 않으므로)하지만, 자사/입점은 "보고 있는 관점" 자체를 바꾸는 선택이라 반영한다.
            # (정렬 기준 알약 버튼은 위쪽 섹션 타이틀 옆으로 이동 — ap_diag_metric은 거기서 정의됨)
            # 판매액 모드는 %증감이 아니라 증감액(원) 기준으로 순위를 매긴다 — 기존 베이스가
            # 거의 0인 카테고리(예: 0.3백만→0.0백만)가 "▼100.0%"로 항상 부진 TOP에 끼는 것과
            # 달리, 실제 금액 임팩트가 큰 카테고리가 위로 오게 된다. 구매전환(CVR)은 금액
            # 개념이 없어 그대로 %증감 기준을 쓴다.
            ap_diag_is_amount = ap_diag_metric != "구매전환"
            ap_diag_sort_col = "CVR_증감" if ap_diag_metric == "구매전환" else "판매액_증감액"
            ap_diag_label = "CVR" if ap_diag_metric == "구매전환" else "판매액"
            ap_diag_other_col = "판매액_증감" if ap_diag_metric == "구매전환" else "CVR_증감"
            ap_diag_other_label = "판매액" if ap_diag_metric == "구매전환" else "CVR"

            ap_diag_rank = ad_product_group_compare(
                ad_product_df, "대카테고리", ap_start_ts, ap_end_ts, ap_prev_start, ap_prev_end,
                ap_own, "전체", "전체",
            )
            ap_diag_valid = ap_diag_rank[ap_diag_rank[ap_diag_sort_col].notna()]
            ap_diag_worst = ap_diag_valid.sort_values(ap_diag_sort_col).head(5)
            ap_diag_best = ap_diag_valid.sort_values(ap_diag_sort_col, ascending=False).head(5)
            ap_own_note = ap_own if ap_own != "전체" else "자사+입점 전체"

            def _diag_lines(rows, positive: bool):
                lines = []
                for _, row in rows.iterrows():
                    if (row[ap_diag_sort_col] > 0) != positive:
                        continue
                    prev_v, cur_v = row.get(f"{ap_diag_label}_전기"), row.get(ap_diag_label)
                    change_str = (
                        f" ({ap_format_value(ap_diag_label, prev_v)} → {ap_format_value(ap_diag_label, cur_v)})"
                        if prev_v is not None and cur_v is not None else ""
                    )
                    if ap_diag_is_amount:
                        amt = row[ap_diag_sort_col]
                        arrow = "▲" if amt > 0 else ("▼" if amt < 0 else "")
                        diag_delta_display = f"{arrow}{format_million(abs(amt))}"
                    else:
                        diag_delta_display = format_delta_text(row[ap_diag_sort_col])
                    lines.append(
                        f"**{row['대카테고리']}** — {ap_diag_label} {diag_delta_display}"
                        f"{change_str} · {ap_diag_other_label} {format_delta_text(row[ap_diag_other_col])}"
                    )
                return lines

            worst_lines = _diag_lines(ap_diag_worst, positive=False)
            render_insight_box(
                worst_lines or [f"{ap_own_note} 기준, 카테고리 전반에서 뚜렷한 {ap_diag_metric} 부진 신호가 없습니다."],
                title=f"{ap_diag_metric} 부진 TOP5 ({ap_immediate_label} · {ap_own_note} · 카테고리 필터 무관)",
                tone="danger",
            )
            best_lines = _diag_lines(ap_diag_best, positive=True)
            render_insight_box(
                best_lines or [f"{ap_own_note} 기준, 카테고리 전반에서 뚜렷한 {ap_diag_metric} 개선 신호가 없습니다."],
                title=f"{ap_diag_metric} 우수 TOP5 ({ap_immediate_label} · {ap_own_note} · 카테고리 필터 무관)",
                tone="success",
            )

    with p4_tabs[4]:
        # ══════════════════════════════════════════════════════════
        # 카테고리별 거래액 현황 → 행을 클릭하면 그 카테고리의 거래액 상위 상품 TOP10
        # (03페이지와 같은 카테고리 체계·상품명 데이터 — 이 페이지 위·아래의 NBOS 대/중카테고리와는 별개)
        # ══════════════════════════════════════════════════════════
        render_section_title("카테고리별 거래액 현황 · 클릭하면 상위 상품 TOP10")
        st.caption(src_tag("cattxn", "product"))
        st.caption(
            "ℹ️ 이 섹션은 03페이지와 같은 카테고리 체계(태블로 기반)와 상품명 데이터를 씁니다 — 이 페이지 다른 영역의 "
            "NBOS 대/중카테고리와 직접 매핑되지 않아요. 표에서 카테고리 행을 클릭하면 아래에 그 카테고리의 "
            "거래액 상위 10개 상품이 나옵니다 (선택이 없으면 '합계(전체)' 기준). 기간·표시방식은 이 페이지 상단 필터를 따라가요."
        )
        ap_cs_txn = st.radio("정상/이월/입점", CATTXN_TXN_TYPE_OPTIONS, horizontal=True, key="adprod_cs_txn")
        ap_cs_start = max(ap_start_ts, pd.Timestamp(CATTXN_MIN_DATE))
        ap_cs_end = min(ap_end_ts, pd.Timestamp(CATTXN_MAX_DATE))
        ap_cs_view = (
            cattxn_df[(cattxn_df["date"] >= ap_cs_start) & (cattxn_df["date"] <= ap_cs_end)]
            if ap_cs_start <= ap_cs_end else cattxn_df.iloc[0:0]
        )
        ap_cs_rank = aggregate_cattxn_by(ap_cs_view, "category", ap_cs_txn) if not ap_cs_view.empty else None
        if ap_cs_rank is not None:
            ap_cs_rank["합계"] = ap_cs_rank["쇼핑검색광고_거래액"] + ap_cs_rank["EP채널_거래액"]
            ap_cs_rank = ap_cs_rank[ap_cs_rank["합계"] > 0].sort_values("합계", ascending=False).reset_index(drop=True)

        if ap_cs_rank is None or ap_cs_rank.empty:
            st.info(f"이 기간에는 카테고리별 데이터가 없습니다 (카테고리 데이터 최신일자: {CATTXN_MAX_DATE}).")
        else:
            ap_cs_days = ap_cs_view["date"].nunique() if ap_mode == "일평균" else 1
            ap_cs_table = pd.DataFrame({
                "카테고리": ["합계(전체)"] + ap_cs_rank["category"].tolist(),
                "쇼핑검색광고 거래액": [ap_cs_rank["쇼핑검색광고_거래액"].sum()] + ap_cs_rank["쇼핑검색광고_거래액"].tolist(),
                "EP채널 거래액": [ap_cs_rank["EP채널_거래액"].sum()] + ap_cs_rank["EP채널_거래액"].tolist(),
                "합계 거래액": [ap_cs_rank["합계"].sum()] + ap_cs_rank["합계"].tolist(),
            })
            for _c in ["쇼핑검색광고 거래액", "EP채널 거래액", "합계 거래액"]:
                ap_cs_table[_c] = ap_cs_table[_c] / ap_cs_days
            ap_cs_ad_share = (
                ap_cs_table["쇼핑검색광고 거래액"] / ap_cs_table["합계 거래액"] * 100
            ).where(ap_cs_table["합계 거래액"] > 0)
            # 쉼표 포함 문자열로 보여주되(다른 표와 동일), 선택 로직은 행 순서(index)만 쓰므로 영향 없다.
            ap_cs_display = ap_cs_table.copy()
            for _c in ["쇼핑검색광고 거래액", "EP채널 거래액", "합계 거래액"]:
                ap_cs_display[_c] = ap_cs_table[_c].apply(lambda v: f"{v:,.0f}")
            ap_cs_display["광고 비중"] = ap_cs_ad_share.apply(lambda v: f"{v:.1f}%" if pd.notna(v) else "-")
            ap_cs_event = st.dataframe(
                ap_cs_display, hide_index=True, use_container_width=True,
                on_select="rerun", selection_mode="single-row", key="adprod_cs_table",
                height=min(35 * (len(ap_cs_display) + 1) + 3, 460),
            )
            ap_cs_sel_rows = ap_cs_event.selection.rows if ap_cs_event is not None else []
            ap_cs_sel_idx = ap_cs_sel_rows[0] if ap_cs_sel_rows and ap_cs_sel_rows[0] < len(ap_cs_table) else 0
            ap_cs_sel_cat = ap_cs_table.iloc[ap_cs_sel_idx]["카테고리"]
            ap_cs_cat_filter = "전체" if ap_cs_sel_cat == "합계(전체)" else ap_cs_sel_cat
            st.caption(
                f"📅 집계기간 {ap_cs_start.date()} ~ {ap_cs_end.date()} · {ap_mode} 기준 · 카테고리 데이터는 1일 전 실적까지 반영 "
                f"(최신일자: {CATTXN_MAX_DATE}, 최근 1일(D-1) 데이터는 다음 날 보정될 수 있어요) · 합계 거래액 = 쇼핑검색광고 + EP채널"
            )

            st.markdown(f"**📦 {ap_cs_sel_cat} · 거래액 상위 10개 상품**")
            if product_txn_df is None:
                st.info("상품명 단위 데이터가 아직 없습니다 (product_txn_daily 파일 미존재).")
            else:
                ap_cs_channel = st.radio(
                    "정렬 기준 채널", ["합계", "쇼핑검색광고", "EP채널"], horizontal=True, key="adprod_cs_channel",
                )
                ap_ps = max(ap_cs_start, pd.Timestamp(PRODUCT_TXN_MIN_DATE))
                ap_pe = min(ap_cs_end, pd.Timestamp(PRODUCT_TXN_MAX_DATE))
                if ap_ps > ap_pe:
                    st.info(f"이 기간에는 상품명 단위 데이터가 없습니다 (보유 범위: {PRODUCT_TXN_MIN_DATE} ~ {PRODUCT_TXN_MAX_DATE}).")
                else:
                    ap_top = top_products_by_revenue(
                        product_txn_df, ap_ps, ap_pe, ap_cs_txn, ap_cs_cat_filter, "전체",
                        channel=ap_cs_channel, top_n=10, both_rank_n=20,
                    )
                    if ap_top.empty:
                        st.info("조건에 맞는 상품 거래액 데이터가 없습니다.")
                    else:
                        ap_pdays = (
                            product_txn_df[(product_txn_df["date"] >= ap_ps) & (product_txn_df["date"] <= ap_pe)]["date"].nunique()
                            if ap_mode == "일평균" else 1
                        ) or 1
                        ap_top_display = pd.DataFrame({
                            "순위": range(1, len(ap_top) + 1),
                            "구분": [_top_tag(a, e) for a, e in zip(ap_top["광고순위"], ap_top["EP순위"])],
                            "상품명": ap_top["product_name"],
                            "상품코드": ap_top["product_code"],
                            "카테고리": ap_top["category"],
                            "브랜드": ap_top["brand"].map(brand_label),
                            f"거래액({ap_cs_channel})": (ap_top["거래액"] / ap_pdays).apply(lambda v: f"{v:,.0f}"),
                            "쇼핑검색광고 거래액": (ap_top["ad_거래액"] / ap_pdays).apply(lambda v: f"{v:,.0f}"),
                            "광고 순위": ap_top["광고순위"].map(_rank_str),
                            "EP채널 거래액": (ap_top["ep_거래액"] / ap_pdays).apply(lambda v: f"{v:,.0f}"),
                            "EP 순위": ap_top["EP순위"].map(_rank_str),
                            "주문고객수": (ap_top["주문고객수"] / ap_pdays).apply(lambda v: f"{v:,.1f}" if ap_mode == "일평균" else f"{v:,.0f}"),
                        })
                        st.dataframe(
                            ap_top_display.style.apply(_highlight_both_rows, axis=1),
                            use_container_width=True, hide_index=True,
                            column_config={"구분": st.column_config.TextColumn("구분", width="medium")},
                        )
                        st.caption(
                            f"⭐ 이 범위에서 쇼핑검색광고·EP채널 거래액이 각각 상위 20위 안에 **모두** 든 상품은 "
                            f"{ap_top.attrs.get('both_top_count', 0)}개예요 (노란 배경 + '★ 광고·EP 모두 상위'). "
                            "순위는 표의 10개가 아니라 현재 필터 범위의 전체 상품 기준입니다."
                        )
                        ap_dl_scope = st.radio(
                            "다운로드 범위", ["지금 보는 필터", "전체 (정상·이월·입점 · 모든 카테고리/브랜드)"],
                            horizontal=True, key="dl_scope_adprod",
                            help="'전체'는 위 필터와 무관하게 기간만 적용해서 전체 + 정상 / 이월 / 입점 각각의 상위 상품과, "
                                 "정상·이월의 카테고리별·브랜드별 상품 목록(그룹당 상위 20개)을 한 파일에 담습니다.",
                        )
                        ap_all_scope = ap_dl_scope.startswith("전체")
                        ap_top_xlsx = top_products_excel_bytes(
                            ap_ps, ap_pe, ap_cs_txn, ap_cs_cat_filter, "전체", 20,
                            int(product_txn_df[(product_txn_df["date"] >= ap_ps)
                                               & (product_txn_df["date"] <= ap_pe)]["date"].nunique()),
                            ap_all_scope,
                        )
                        if ap_top_xlsx is not None:
                            st.download_button(
                                "📥 광고 / EP / 광고·EP 모두 상위 상품 Excel 다운로드", data=ap_top_xlsx,
                                file_name=f"상위상품{'_전체' if ap_all_scope else ''}_{ap_ps.date()}_{ap_pe.date()}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="dl_adprod_top_products",
                            )
                        else:
                            st.caption("다운로드할 상품 데이터가 없습니다.")
                        st.caption(
                            f"📅 집계기간 {ap_ps.date()} ~ {ap_pe.date()} · {ap_mode} 기준 "
                            f"(상품명 단위 데이터는 {PRODUCT_TXN_MIN_DATE} 이후만 보유) · "
                            "Excel은 광고 상위 / EP 상위 / 모두 상위를 시트로 나눠 담고, 값은 기간 누계예요 · 📁 product_txn_daily"
                        )

    with p4_tabs[1]:
        render_section_title("랭킹 · 직전기간 대비 증감")
        st.caption(src_tag("adprod"))
        ap_r1, ap_r2, ap_r3, ap_r4 = st.columns([2.2, 2.3, 1.9, 2.4])
        with ap_r1:
            ap_group_label = st.radio("기준", ["대카테고리", "중카테고리", "브랜드"], horizontal=True, key="adprod_group")
            ap_split_own = st.checkbox(
                "자사/입점 구분해서 보기", value=False, key="adprod_rank_split_own",
                help="켜면 선택한 기준을 자사/입점 별개 행으로 나눠서 계산합니다 (브랜드는 원래 한쪽에만 속해 줄 수가 같습니다).",
            )
        with ap_r2:
            ap_sort_metric = st.radio("정렬", ["판매액", "광고비", "ROAS", "판매액 증감률"], horizontal=True, key="adprod_sort")
        with ap_r3:
            ap_perf_filter = st.radio("성과 필터", ["전체", "🟢 우수만", "🔴 부진만"], horizontal=True, key="adprod_perf_filter")
        with ap_r4:
            ap_roas_status_filter = st.radio(
                "ROAS 상태 필터", ["전체", "▼ 효율개선 필요", "⚠ 광고비 소액", "정상(700%↑)"],
                horizontal=True, key="adprod_roas_status_filter",
            )
        ap_group_col = {"대카테고리": "대카테고리", "중카테고리": "중카테고리", "브랜드": "브랜드명"}[ap_group_label]

        ap_rank = ad_product_group_compare(
            ad_product_df, ap_group_col, ap_start_ts, ap_end_ts, ap_prev_start, ap_prev_end,
            ap_own, ap_large, ap_mid, split_own=ap_split_own,
        ) if (ap_group_col != "대카테고리" or ap_split_own) else ap_default_rank.copy()

        # 광고비가 거의 0에 가까우면(예: 769원) 판매액이 조금만 잡혀도 ROAS가 수백~수천%로 튀는데
        # (분모가 너무 작아 통계적으로 불안정) — ROAS 정렬에서는 이런 항목을 뒤로 미루고, 표에도
        # "광고비 소액(참고용)" 표시를 같이 달아서 "정렬이 갑자기 튀는" 것처럼 보이지 않게 한다.
        AP_MIN_AD_COST_FOR_ROAS_SORT = 10_000

        if ap_perf_filter == "🟢 우수만":
            ap_rank = ap_rank[ap_rank["성과"] == "🟢 우수(증액 검토)"]
        elif ap_perf_filter == "🔴 부진만":
            ap_rank = ap_rank[ap_rank["성과"] == "🔴 부진(축소·재검토)"]

        # ROAS 상태: 광고비 소액 > 효율개선 필요(ROAS 700% 미만) > 정상 순으로 우선 적용 (표의 'ROAS 상태' 열과 동일)
        ap_rank = ap_rank.copy()
        ap_roas_status = pd.Series("-", index=ap_rank.index, dtype=object)
        ap_roas_status[ap_rank["ROAS"] < 7.0] = "▼ 효율개선 필요"
        ap_roas_status[ap_rank["광고비"] < AP_MIN_AD_COST_FOR_ROAS_SORT] = "⚠ 광고비 소액(참고용, 순위 밀림)"
        ap_rank["ROAS 상태"] = ap_roas_status
        if ap_roas_status_filter == "▼ 효율개선 필요":
            ap_rank = ap_rank[ap_rank["ROAS 상태"] == "▼ 효율개선 필요"]
        elif ap_roas_status_filter == "⚠ 광고비 소액":
            ap_rank = ap_rank[ap_rank["ROAS 상태"].str.startswith("⚠")]
        elif ap_roas_status_filter == "정상(700%↑)":
            ap_rank = ap_rank[ap_rank["ROAS 상태"] == "-"]

        ap_sort_col = "판매액_증감" if ap_sort_metric == "판매액 증감률" else ap_sort_metric
        if ap_sort_metric == "ROAS":
            ap_roas_unreliable = ap_rank["광고비"] < AP_MIN_AD_COST_FOR_ROAS_SORT
            ap_reliable_rank = ap_rank[~ap_roas_unreliable].sort_values("ROAS", ascending=False, na_position="last")
            ap_unreliable_rank = ap_rank[ap_roas_unreliable].sort_values("ROAS", ascending=False, na_position="last")
            ap_rank = pd.concat([ap_reliable_rank, ap_unreliable_rank])
        else:
            ap_rank = ap_rank.sort_values(ap_sort_col, ascending=False, na_position="last")
        ap_rank_total = len(ap_rank)
        if ap_group_col == "브랜드명":
            ap_rank = ap_rank.head(20)

        if ap_rank.empty:
            st.info("조건에 해당하는 항목이 없습니다.")
        else:
            # st.dataframe은 마크다운(**볼드**)을 텍스트 그대로 렌더링하지 않아서(글자 단위 스타일
            # 불가) "이전"/"현재"를 아예 별도 컬럼으로 나누고, "현재" 컬럼 전체에 Styler로
            # font-weight를 줘서 굵게 강조한다.
            ap_display = pd.DataFrame({
                **({"자사/입점": ap_rank["자사/입점"]} if ap_split_own else {}),
                **({"대카테고리": ap_rank["대카테고리"]} if ap_group_col == "중카테고리" else {}),
                ap_group_label: ap_rank[ap_group_col],
                "성과": ap_rank["성과"],
                f"판매액 (이전)": ap_rank["판매액_전기"].apply(lambda v: f"{v:,.0f}"),
                f"판매액 (현재)": ap_rank["판매액"].apply(lambda v: f"{v:,.0f}"),
                f"판매액 {ap_immediate_label}": ap_rank["판매액_증감"].apply(format_delta_text),
                f"광고비 (이전)": ap_rank["광고비_전기"].apply(lambda v: f"{v:,.0f}"),
                f"광고비 (현재)": ap_rank["광고비"].apply(lambda v: f"{v:,.0f}"),
                f"광고비 {ap_immediate_label}": ap_rank["광고비_증감"].apply(format_delta_text),
                f"ROAS (이전)": ap_rank["ROAS_전기"].apply(lambda v: f"{v * 100:,.0f}%"),
                f"ROAS (현재)": ap_rank["ROAS"].apply(lambda v: f"{v * 100:,.0f}%"),
                f"ROAS {ap_immediate_label}": ap_rank["ROAS_증감"].apply(format_delta_text),
                "ROAS 상태": ap_rank["ROAS 상태"],
                f"CR(구매/클릭) (이전)": ap_rank["CVR_전기"].apply(lambda v: f"{v * 100:.2f}%"),
                f"CR(구매/클릭) (현재)": ap_rank["CVR"].apply(lambda v: f"{v * 100:.2f}%"),
                f"CR {ap_immediate_label}": ap_rank["CVR_증감"].apply(format_delta_text),
                "구매건수": ap_rank["구매수량"].apply(lambda v: f"{v:,.0f}"),
                "객단가": ap_rank["객단가"].apply(lambda v: f"{v:,.0f}"),
            })
            ap_current_cols = ["판매액 (현재)", "광고비 (현재)", "ROAS (현재)", "CR(구매/클릭) (현재)"]
            st.dataframe(
                ap_display.style.map(
                    delta_cell_style,
                    subset=[f"판매액 {ap_immediate_label}", f"광고비 {ap_immediate_label}",
                            f"ROAS {ap_immediate_label}", f"CR {ap_immediate_label}", "ROAS 상태"],
                ).pipe(highlight_current, ap_current_cols),
                use_container_width=True, hide_index=True,
                height=min(35 * (len(ap_display) + 1) + 3, 560),
            )
        ap_prev_label_str = period_label(ap_prev_start, ap_prev_end, unit) if ap_prev_start <= ap_prev_end else "데이터 없음(보유 기간 밖)"
        st.caption(
            f"📅 비교기준: {ap_immediate_label} = {ap_prev_label_str}  ·  "
            + (f"※ 전체 {ap_rank_total}개 브랜드 중 {ap_sort_metric} 상위 20개만 표시합니다.  ·  " if ap_group_col == "브랜드명" else "")
            + (f"※ 광고비 {AP_MIN_AD_COST_FOR_ROAS_SORT:,}원 미만인 항목은 ROAS가 분모(광고비)가 작아 비정상적으로 튀기 쉬워서, "
               "ROAS 정렬 시 순위를 뒤로 미루고 표에는 'ROAS 상태'에 '광고비 소액(참고용)'으로 표시합니다(그래서 정렬이 중간에 튀는 것처럼 보일 수 있어요).  ·  "
               if ap_sort_metric == "ROAS" else "")
            + "💡 🟢 우수(판매액·ROAS 동반상승, ROAS 700%↑)=증액 검토 · 🟠 개선 중(추세는 좋지만 ROAS 700%↓)=증액 보류 · "
              "🟡 물량↑효율↓=소재/입찰 점검 · "
              "🔵 효율 개선=회복 여지 · 🔴 부진(둘 다 하락)=축소·재검토 대상입니다. (±5%p 이내 변화는 ⚫ 변화 미미로 취급) · "
              "ROAS 상태: ROAS 700% 미만이면 '효율개선 필요'로 표시합니다."
        )

    with p4_tabs[2]:
        render_section_title("판매액 × ROAS 추이 · 카테고리별 흐름 지도")
        st.caption(src_tag("adprod"))
        st.caption(
            "가로축은 판매액(일평균), 세로축은 ROAS예요. 점 하나가 한 구간(주/월)이고 선이 시간 흐름이며, 가장 큰 점이 "
            "최근 구간입니다. 오른쪽 위로 갈수록 규모와 효율이 함께 좋아지고, 점선 아래는 ROAS 700% 미만이에요."
        )
        fm_own_view = st.radio(
            "자사 / 입점", ["자사 · 입점 나란히", "합산 (상단 자사/입점 필터 기준)"], horizontal=True, key="adprod_flow_own",
            help="'나란히'는 상단 자사/입점 필터와 무관하게 두 그룹을 항상 따로 그려요. 세로축(ROAS)은 같게 맞춰 효율을 바로 비교할 수 있고, 가로축(판매액)은 규모 차이가 커서 차트마다 맞춰요.",
        )
        fm1, fm2, fm3, fm4 = st.columns([1.7, 1.2, 1.3, 1.5])
        with fm1:
            fm_group_label = st.radio("묶음 기준", ["대카테고리", "중카테고리", "브랜드"], horizontal=True, key="adprod_flow_group")
        with fm2:
            fm_unit = st.radio("추이 단위", ["주별", "월별"], horizontal=True, key="adprod_flow_unit")
        with fm3:
            fm_n = st.slider("구간 수", min_value=3, max_value=12, value=6, key="adprod_flow_n")
        with fm4:
            fm_top = st.slider("표시 개수 (판매액 상위)", min_value=3, max_value=15, value=8, key="adprod_flow_top")
        fm_group_col = {"대카테고리": "대카테고리", "중카테고리": "중카테고리", "브랜드": "브랜드명"}[fm_group_label]
        fm_side = fm_own_view.startswith("자사")
        fm_owns = ["자사", "입점"] if fm_side else [ap_own]
        fm_sets = []
        for _own in fm_owns:
            _fdf = ad_product_flow_points(
                ad_product_df, fm_group_col, fm_unit, fm_n, ap_end_ts, _own, ap_large, ap_mid, fm_top,
            )
            fm_sets.append((_own, _fdf))
        fm_roas_parts = [f["ROAS"].dropna() * 100 for _, f in fm_sets if not f.empty]
        fm_all_roas = pd.concat(fm_roas_parts, ignore_index=True) if fm_roas_parts else pd.Series(dtype=float)

        if fm_all_roas.empty:
            st.info("선택한 조건에서 그릴 데이터가 없습니다 (광고비가 거의 없으면 ROAS를 계산하지 않아요).")
        else:
            # 세로축은 이상치(광고비가 작아 ROAS가 튄 구간)에 끌려가지 않게 상위 5% 기준으로 상한을 두고,
            # 자사·입점을 나란히 볼 때는 두 차트가 같은 세로축(ROAS) 범위를 쓰게 한다.
            fm_y_cap = min(max(1500.0, fm_all_roas.quantile(0.95) * 1.25), fm_all_roas.max() * 1.08)
            fm_clipped = fm_all_roas.max() > fm_y_cap
            fm_palette = ["#2563EB", "#F59E0B", "#10B981", "#EF4444", "#8B5CF6", "#0EA5E9", "#EC4899",
                          "#84CC16", "#F97316", "#14B8A6", "#6366F1", "#A16207", "#DB2777", "#0891B2", "#65A30D"]

            def _flow_move(sales_pct, roas_pct, thr=5.0):
                if sales_pct is None or roas_pct is None:
                    return "-"
                if sales_pct > thr and roas_pct > thr:
                    return "🟢 판매액↑ ROAS↑"
                if sales_pct > thr and roas_pct < -thr:
                    return "🟡 판매액↑ ROAS↓"
                if sales_pct < -thr and roas_pct > thr:
                    return "🔵 판매액↓ ROAS↑"
                if sales_pct < -thr and roas_pct < -thr:
                    return "🔴 판매액↓ ROAS↓"
                return "⚫ 변화 미미"

            def _flow_fig(fdf, title):
                last_sales = fdf[fdf["bucket"] == fdf["bucket"].max()].set_index("group")["판매액"]
                groups = last_sales.sort_values(ascending=False).index.tolist()
                fig = go.Figure()
                for i, grp in enumerate(groups):
                    gdf = fdf[(fdf["group"] == grp) & fdf["ROAS"].notna()].sort_values("bucket")
                    if gdf.empty:
                        continue
                    color = fm_palette[i % len(fm_palette)]
                    fig.add_trace(go.Scatter(
                        x=_to_million(gdf["판매액"].tolist()), y=(gdf["ROAS"] * 100).tolist(),
                        mode="lines+markers+text", name=grp, legendgroup=grp,
                        line=dict(width=1.6, color=color),
                        marker=dict(size=[8] * (len(gdf) - 1) + [16], color=color, opacity=0.9),
                        text=[""] * (len(gdf) - 1) + [grp], textposition="top center", textfont=dict(size=11, color=color),
                        customdata=list(zip(
                            gdf["label"], gdf["days"], (gdf["광고비"] / 1_000_000).round(2),
                            ["(진행 중)" if pp else "" for pp in gdf["is_partial"]],
                        )),
                        hovertemplate=(
                            "<b>" + grp.replace("<", "&lt;") + "</b> · %{customdata[0]} %{customdata[3]}<br>"
                            "판매액(일평균): %{x:,.2f}백만<br>ROAS: %{y:,.0f}%<br>"
                            "광고비(일평균): %{customdata[2]:,.2f}백만 · 집계 %{customdata[1]}일<extra></extra>"
                        ),
                    ))
                fig.add_hline(
                    y=700, line_dash="dash", line_color="#94A3B8",
                    annotation_text="ROAS 700% 기준", annotation_position="bottom right", annotation_font_color="#64748B",
                )
                fig.update_layout(
                    title=dict(text=title, x=0.01, font=dict(size=15)) if title else None,
                    height=520 if fm_side else 540, margin=dict(t=90 if title else 20, b=20, l=10, r=10),
                    xaxis=dict(title="판매액 (일평균, 백만원)", tickformat=",.1f", ticksuffix="백만",
                               range=[0, fdf["판매액"].max() / 1_000_000 * 1.12], rangemode="tozero"),
                    yaxis=dict(title="ROAS (%)", tickformat=",.0f", range=[0, fm_y_cap]),
                    hovermode="closest", dragmode="pan",
                    legend=dict(orientation="h", yanchor="bottom", y=1.0 if title else 1.02, xanchor="left", x=0,
                                font=dict(size=10 if fm_side else 12)),
                )
                return fig, groups

            fm_cmp = "전주비" if fm_unit == "주별" else "전월비"
            fm_cols = st.columns(len(fm_sets))
            fm_rows = []
            for col, (own_name, fdf) in zip(fm_cols, fm_sets):
                with col:
                    if fdf.empty or fdf["ROAS"].notna().sum() == 0:
                        st.info(f"{own_name}: 그릴 데이터가 없습니다.")
                        continue
                    fig_flow, fm_groups = _flow_fig(fdf, own_name if fm_side else None)
                    st.plotly_chart(fig_flow, use_container_width=True, config={"scrollZoom": True},
                                    key=f"adprod_flow_chart_{own_name}")
                # 하단 표 = 가장 최근 구간 vs 바로 앞 구간(주별이면 전주, 월별이면 전월) 대비
                fm_buckets = sorted(fdf["bucket"].unique())
                fm_last_b = fm_buckets[-1]
                fm_prev_b = fm_buckets[-2] if len(fm_buckets) >= 2 else None
                for grp in fm_groups:
                    gdf_all = fdf[fdf["group"] == grp].set_index("bucket")
                    if fm_last_b not in gdf_all.index:
                        continue
                    last = gdf_all.loc[fm_last_b]
                    prev = gdf_all.loc[fm_prev_b] if (fm_prev_b is not None and fm_prev_b in gdf_all.index) else None
                    last_roas = last["ROAS"] if pd.notna(last["ROAS"]) else None
                    prev_roas = prev["ROAS"] if (prev is not None and pd.notna(prev["ROAS"])) else None
                    s_pct = pct_change(last["판매액"], prev["판매액"]) if prev is not None else None
                    r_pct = pct_change(last_roas, prev_roas) if (last_roas is not None and prev_roas is not None) else None
                    row = {"그룹": grp}
                    if fm_side:
                        row = {"자사/입점": own_name, **row}
                    row.update({
                        "최근 판매액(일평균)": f"{last['판매액']:,.0f}",
                        f"판매액 {fm_cmp}": format_delta_text(s_pct) if s_pct is not None else "-",
                        f"판매액 {fm_cmp} 값": f"{prev['판매액']:,.0f}" if prev is not None else "-",
                        "최근 ROAS": f"{last_roas * 100:,.0f}%" if last_roas is not None else "-",
                        f"ROAS {fm_cmp}": format_delta_text(r_pct) if r_pct is not None else "-",
                        f"ROAS {fm_cmp} 값": f"{prev_roas * 100:,.0f}%" if prev_roas is not None else "-",
                        "움직임": _flow_move(s_pct, r_pct),
                        "_s": last["판매액"],
                    })
                    fm_rows.append(row)

            if fm_rows:
                fm_table = pd.DataFrame(fm_rows)
                fm_table = fm_table.sort_values("_s", ascending=False).drop(columns="_s").reset_index(drop=True)
                render_comparison_table(fm_table, delta_cols=[f"판매액 {fm_cmp}", f"ROAS {fm_cmp}"],
                                        highlight_cols=["최근 판매액(일평균)", "최근 ROAS"])
            if fm_clipped:
                st.caption(
                    f"※ 일부 구간의 ROAS가 {fm_all_roas.max():,.0f}%까지 올라가 차트 세로축은 {fm_y_cap:,.0f}%까지만 보여줘요 "
                    "(범위를 넘은 점은 잘려 보이니 아래 표의 값을 참고하세요)."
                )
            st.caption(
                f"📅 마지막 구간은 기준일자({ap_end_ts.date()})까지 · 판매액·광고비는 구간의 데이터 일수로 나눈 일평균이라 "
                "진행 중인 주/월도 공정하게 비교돼요(진행 중 구간은 마우스를 올리면 표시) · 광고비 일평균이 3,000원 미만이거나 "
                f"판매액이 0 이하인 구간은 ROAS가 의미 없어 그리지 않아요 · 아래 표는 가장 최근 구간을 바로 앞 구간"
                f"({'전주' if fm_unit == '주별' else '전월'})과 비교하고(회색 괄호는 앞 구간 값), 움직임은 ±5% 초과 변화 기준, "
                "정렬은 최근 판매액 큰 순서예요."
                + (" · '나란히'는 상단 자사/입점 필터와 무관하게 두 그룹을 항상 보여줘요." if fm_side else "")
            )


    with p4_tabs[3]:
        # ══════════════════════════════════════════════════════════
        # 광고비 조정 후보 — 줄일 후보(저효율) / 늘릴 후보(고효율)
        # ══════════════════════════════════════════════════════════
        render_section_title("광고비 조정 후보 · 줄일 후보 / 늘릴 후보")
        st.caption(src_tag("adprod"))
        if ap_cur_days < 7:
            st.info(
                f"현재 집계기간이 {ap_cur_days}일이라 취소·반품이 몰린 날의 영향으로 효율이 실제보다 나쁘게 보일 수 있어요. "
                "조정 후보는 상단 조회단위를 '주별' 또는 '월별'로 바꿔 최소 1주 이상으로 보시길 권해요."
            )
        adj_g1, adj_g2, adj_g3, adj_g4 = st.columns([2.2, 1.3, 1.3, 1.6])
        with adj_g1:
            ap_adj_group_label = st.radio(
                "분석 단위", ["중카테고리", "브랜드", "자사/입점"], horizontal=True, key="adprod_adj_group",
            )
            ap_adj_split_own = st.checkbox(
                "자사/입점 구분해서 보기", value=False, key="adprod_adj_split_own",
                disabled=ap_adj_group_label == "자사/입점",
                help="켜면 중카테고리·브랜드를 자사/입점 별개 행으로 나눠서 계산합니다.",
            ) and ap_adj_group_label != "자사/입점"
        with adj_g2:
            ap_adj_low = st.number_input("줄일 후보: ROAS(%) 미만", min_value=100, max_value=3000, value=700, step=50,
                                         key="adprod_adj_low")
        with adj_g3:
            ap_adj_high = st.number_input("늘릴 후보: ROAS(%) 이상", min_value=100, max_value=5000, value=1200, step=100,
                                          key="adprod_adj_high")
        with adj_g4:
            ap_adj_min_daily = st.number_input("최소 광고비 (일평균, 원)", min_value=0, max_value=1_000_000, value=20_000,
                                               step=5_000, key="adprod_adj_min_daily")
        ap_adj_group_col = {"중카테고리": "중카테고리", "브랜드": "브랜드명", "자사/입점": "자사/입점"}[ap_adj_group_label]
        ap_adj_min_cost = ap_adj_min_daily * ap_cur_days

        ap_adj_all = ad_product_group_compare(
            ad_product_df, ap_adj_group_col, ap_start_ts, ap_end_ts, ap_prev_start, ap_prev_end,
            ap_own, ap_large, ap_mid, split_own=ap_adj_split_own,
        )
        ap_adj_total_cost = ap_adj_all["광고비"].sum() if not ap_adj_all.empty else 0
        ap_adj_valid = ap_adj_all[ap_adj_all["광고비"] >= ap_adj_min_cost] if not ap_adj_all.empty else ap_adj_all

        if ap_adj_valid.empty or not ap_adj_total_cost:
            st.info("선택한 기간·필터에서 기준(최소 광고비) 이상인 항목이 없습니다.")
        else:
            ap_adj_target = ap_adj_low / 100
            ap_adj_cut = ap_adj_valid[ap_adj_valid["ROAS"] < ap_adj_target].copy()
            ap_adj_boost = ap_adj_valid[ap_adj_valid["ROAS"] >= ap_adj_high / 100].copy()

            # 진단 기준 = 선택 범위 전체의 평균 CTR/CVR/CPC (분자·분모 합산 후 재계산)
            ap_adj_avg_ctr = ap_adj_all["클릭수"].sum() / ap_adj_all["노출수"].sum() if ap_adj_all["노출수"].sum() else 0
            ap_adj_avg_cvr = ap_adj_all["구매수량"].sum() / ap_adj_all["클릭수"].sum() if ap_adj_all["클릭수"].sum() else 0
            ap_adj_avg_cpc = ap_adj_all["광고비"].sum() / ap_adj_all["클릭수"].sum() if ap_adj_all["클릭수"].sum() else 0

            def _ap_adj_diag(r):
                if ap_adj_avg_cvr and r["CVR"] < ap_adj_avg_cvr * 0.7:
                    return "전환 낮음 → 상품·가격·결품·상세 점검"
                if ap_adj_avg_ctr and r["CTR"] < ap_adj_avg_ctr * 0.7:
                    return "클릭률 낮음 → 소재·노출 점검"
                cpc = r["광고비"] / r["클릭수"] if r["클릭수"] else 0
                if ap_adj_avg_cpc and cpc > ap_adj_avg_cpc * 1.3:
                    return "클릭단가 높음 → 입찰 하향"
                return "복합 요인 → 소재·입찰 함께 점검"

            ap_adj_lines = []
            if not ap_adj_cut.empty:
                ap_adj_cut["초과광고비"] = ap_adj_cut["광고비"] - ap_adj_cut["판매액"] / ap_adj_target
                ap_adj_lines.append(
                    f"🔻 줄일 후보 **{len(ap_adj_cut)}개** — 광고비 **{ap_adj_cut['광고비'].sum():,.0f}원** "
                    f"(전체의 {ap_adj_cut['광고비'].sum() / ap_adj_total_cost:.1%})이 ROAS {ap_adj_low}% 미만에서 쓰이고 있어요. "
                    f"ROAS {ap_adj_low}% 수준으로 맞추면 약 **{ap_adj_cut['초과광고비'].sum():,.0f}원** 절감 여지가 있습니다."
                )
            else:
                ap_adj_lines.append(f"🔻 ROAS {ap_adj_low}% 미만이면서 최소 광고비 이상인 항목이 없습니다.")
            if not ap_adj_boost.empty:
                ap_adj_lines.append(
                    f"🔺 늘릴 후보 **{len(ap_adj_boost)}개** — 현재 광고비 비중은 "
                    f"**{ap_adj_boost['광고비'].sum() / ap_adj_total_cost:.1%}**에 그치지만 ROAS는 {ap_adj_high}% 이상입니다. "
                    "단계적으로(+20~30%) 올려보고 ROAS가 유지되는지 확인하세요."
                )
            else:
                ap_adj_lines.append(f"🔺 ROAS {ap_adj_high}% 이상이면서 최소 광고비 이상인 항목이 없습니다.")
            if ap_own == "전체" and ap_adj_group_col != "자사/입점":
                ap_own_scope = ad_product_df[(ad_product_df["date"] >= ap_start_ts) & (ad_product_df["date"] <= ap_end_ts)]
                if ap_large != "전체":
                    ap_own_scope = ap_own_scope[ap_own_scope["대카테고리"] == ap_large]
                if ap_mid != "전체":
                    ap_own_scope = ap_own_scope[ap_own_scope["중카테고리"] == ap_mid]
                ap_own_g = ap_own_scope.groupby("자사/입점")[["광고비", "판매액"]].sum()
                if {"자사", "입점"} <= set(ap_own_g.index) and ap_own_g["광고비"].min() > 0:
                    ap_own_roas = ap_own_g["판매액"] / ap_own_g["광고비"]
                    ap_own_share = ap_own_g["광고비"] / ap_own_g["광고비"].sum()
                    ap_adj_lines.append(
                        f"🏷️ 자사 ROAS **{ap_own_roas['자사'] * 100:,.0f}%** (광고비 {ap_own_share['자사']:.0%}) vs "
                        f"입점 ROAS **{ap_own_roas['입점'] * 100:,.0f}%** (광고비 {ap_own_share['입점']:.0%}) — "
                        "입점 쪽 효율 차이가 크면 입점 상품 선별·입찰 조정부터 보세요."
                    )
            render_insight_box(ap_adj_lines, title="광고비 조정 요약")

            ap_adj_cols_head = (["자사/입점"] if ap_adj_split_own else []) + (
                ["대카테고리"] if ap_adj_group_col == "중카테고리" else []
            )
            ap_adj_name_label = {"중카테고리": "중카테고리", "브랜드명": "브랜드", "자사/입점": "자사/입점"}[ap_adj_group_col]
            ap_adj_roas_delta_col = f"ROAS {ap_immediate_label}"

            st.markdown("**🔻 줄일 후보** — 초과 광고비(목표 ROAS 대비)가 큰 순")
            if ap_adj_cut.empty:
                st.info("해당 항목이 없습니다.")
            else:
                ap_adj_cut = ap_adj_cut.sort_values("초과광고비", ascending=False).head(15)
                ap_adj_cut_display = pd.DataFrame({
                    **{c: ap_adj_cut[c] for c in ap_adj_cols_head},
                    ap_adj_name_label: ap_adj_cut[ap_adj_group_col],
                    "광고비": ap_adj_cut["광고비"].apply(lambda v: f"{v:,.0f}"),
                    "판매액": ap_adj_cut["판매액"].apply(lambda v: f"{v:,.0f}"),
                    "ROAS": ap_adj_cut["ROAS"].apply(lambda v: f"{v * 100:,.0f}%"),
                    ap_adj_roas_delta_col: ap_adj_cut["ROAS_증감"].apply(format_delta_text),
                    "CR(구매/클릭)": ap_adj_cut["CVR"].apply(lambda v: f"{v * 100:.2f}%"),
                    f"초과 광고비 (ROAS {ap_adj_low}% 기준)": ap_adj_cut["초과광고비"].apply(lambda v: f"{v:,.0f}"),
                    "진단": ap_adj_cut.apply(_ap_adj_diag, axis=1),
                })
                st.dataframe(
                    ap_adj_cut_display.style.map(delta_cell_style, subset=[ap_adj_roas_delta_col]),
                    use_container_width=True, hide_index=True,
                    height=min(35 * (len(ap_adj_cut_display) + 1) + 3, 560),
                )

            st.markdown("**🔺 늘릴 후보** — 판매액이 큰 순")
            if ap_adj_boost.empty:
                st.info("해당 항목이 없습니다.")
            else:
                ap_adj_boost = ap_adj_boost.sort_values("판매액", ascending=False).head(15)
                ap_adj_boost_display = pd.DataFrame({
                    **{c: ap_adj_boost[c] for c in ap_adj_cols_head},
                    ap_adj_name_label: ap_adj_boost[ap_adj_group_col],
                    "광고비": ap_adj_boost["광고비"].apply(lambda v: f"{v:,.0f}"),
                    "광고비 비중": ap_adj_boost["광고비"].apply(lambda v: f"{v / ap_adj_total_cost:.1%}"),
                    "판매액": ap_adj_boost["판매액"].apply(lambda v: f"{v:,.0f}"),
                    "ROAS": ap_adj_boost["ROAS"].apply(lambda v: f"{v * 100:,.0f}%"),
                    ap_adj_roas_delta_col: ap_adj_boost["ROAS_증감"].apply(format_delta_text),
                    "CR(구매/클릭)": ap_adj_boost["CVR"].apply(lambda v: f"{v * 100:.2f}%"),
                    f"판매액 {ap_immediate_label}": ap_adj_boost["판매액_증감"].apply(format_delta_text),
                })
                st.dataframe(
                    ap_adj_boost_display.style.map(
                        delta_cell_style, subset=[ap_adj_roas_delta_col, f"판매액 {ap_immediate_label}"]),
                    use_container_width=True, hide_index=True,
                    height=min(35 * (len(ap_adj_boost_display) + 1) + 3, 560),
                )

            st.caption(
                f"📅 집계기간 {ap_start_ts.date()} ~ {ap_end_ts.date()} ({ap_cur_days}일) · 광고비·판매액은 누계 기준 · "
                f"최소 광고비 = 일평균 {ap_adj_min_daily:,}원 × {ap_cur_days}일 = {ap_adj_min_cost:,.0f}원 이상만 대상 · "
                "진단은 선택 범위 평균 대비 CR·CTR이 70% 미만, 클릭단가가 130% 초과인지로 판단한 참고용입니다. "
                "ROAS가 낮아도 신규 노출·시즌 준비 목적일 수 있고, 짧은 기간은 변동이 커서 최소 1~2주 단위로 보길 권합니다."
            )


    # ════════════════════════════════════════════════════════════════
    # 🔎 노출·클릭 변화 분해: 어느 카테고리에서 늘고 줄었는지 + 운영 상품수 영향
    # ════════════════════════════════════════════════════════════════
    with p4_tabs[5]:
        render_section_title("노출·클릭·판매액 변화 분해 (어디서, 왜 늘고 줄었나)")
        st.caption(src_tag("adprod", "adcount"))
        ex_opts = {lbl: pr for lbl, pr in ap_comp_periods.items() if pr[0] <= pr[1]}
        if not ex_opts:
            st.info("비교할 수 있는 이전 기간이 없습니다.")
        else:
            ex_r1a, ex_r1b = st.columns([1.2, 2.4])
            with ex_r1a:
                ex_target = st.radio(
                    "분해 대상", ["노출", "클릭", "판매액"], horizontal=True, key="adprod_ex_target",
                    help="선택한 지표의 증감을 '상품수가 달라진 몫'과 '상품 1개당 값이 달라진 몫'으로 나눠 보여줘요. "
                         "노출·클릭은 '클릭이 발생한 상품 수(운영 상품수)', 판매액은 '매출이 발생한 상품 수' 기준이에요.",
                )
            ex_metric = {"노출": "노출수", "클릭": "클릭수", "판매액": "판매액"}[ex_target]
            ex_count_col = "매출상품수" if ex_target == "판매액" else "클릭상품수"
            ex_count_label = "매출 발생 상품수" if ex_target == "판매액" else "운영 상품수"
            ex_unit_word = ex_target
            with ex_r1b:
                ex_split = st.radio(
                    "자사 / 입점", ["자사 · 입점 나누어 보기", "합산 (상단 자사/입점 필터 기준)"], horizontal=True,
                    key="adprod_ex_split",
                    help="'나누어 보기'는 상단 자사/입점 필터와 무관하게 자사와 입점을 각각 따로 분해해서 위아래로 보여줘요. "
                         "대/중카테고리 필터는 그대로 적용돼요.",
                )
            ex1, ex2, ex3, ex4 = st.columns([1.9, 2.2, 1.6, 1.1])
            with ex1:
                ex_label = st.radio("비교 기준", list(ex_opts.keys()), horizontal=True, key="adprod_ex_cmp")
            with ex2:
                # '나누어 보기'에서는 섹션마다 자사(또는 입점)만 보이므로 자사/입점 단위는 의미가 없어 합산 모드에서만 고를 수 있게 한다
                _ex_split_on = ex_split.startswith("자사")
                ex_group_label = st.radio(
                    "분해 단위", ["대카테고리", "중카테고리", "브랜드"] + ([] if _ex_split_on else ["자사/입점"]),
                    horizontal=True, key=f"adprod_ex_group_{'split' if _ex_split_on else 'sum'}",
                    help="자사/입점 단위는 '합산' 보기에서만 고를 수 있어요 — 자사와 입점을 한 표에서 비교하는 용도예요." if _ex_split_on else None,
                )
            with ex3:
                ex_dir = st.radio("보기", ["전체", "감소만", "증가만"], horizontal=True, key="adprod_ex_dir")
            with ex4:
                ex_top_label = st.selectbox("표시 개수", ["상위 20", "상위 50", "전체"], key="adprod_ex_top")
            ex_top = {"상위 20": 20, "상위 50": 50, "전체": None}[ex_top_label]
            ex_group_col = {"대카테고리": "대카테고리", "중카테고리": "대·중카테고리", "브랜드": "브랜드명",
                            "자사/입점": "자사/입점"}[ex_group_label]
            ex_ps, ex_pe = ex_opts[ex_label]
            with st.expander("❓ '몫'은 어떻게 계산되나요?", expanded=False):
                st.markdown(
                    f"**{ex_unit_word} = {ex_count_label} × 상품 1개당 {ex_unit_word}** 이라서, {ex_unit_word}이 늘거나 줄어든 이유를 두 가지로 나눠요.\n\n"
                    f"- **상품수 몫** = (이번 {ex_count_label} − 이전 {ex_count_label}) × **이전** 상품당 {ex_unit_word}\n"
                    f"- **상품당 {ex_unit_word} 몫** = **이번** {ex_count_label} × (이번 상품당 {ex_unit_word} − 이전 상품당 {ex_unit_word})\n"
                    f"- 두 몫을 더하면 실제 {ex_unit_word} 증감과 정확히 같아요.\n\n"
                    "**예시** — 이전: 상품 100개 × 상품당 1,000 = 100,000 / 이번: 상품 90개 × 상품당 1,200 = 108,000 (증감 +8,000)\n\n"
                    "- 상품수 몫 = (90 − 100) × 1,000 = **−10,000** (상품이 10개 줄어서 빠진 양)\n"
                    "- 상품당 몫 = 90 × (1,200 − 1,000) = **+18,000** (상품당 값이 올라서 늘어난 양)\n"
                    "- 합계 −10,000 + 18,000 = **+8,000** ✔\n\n"
                    "**알아둘 점**\n"
                    "- 상품수와 상품당 값이 동시에 크게 바뀌면(예: 상품수 4배) 두 몫이 큰 값으로 서로 상쇄돼요 — 그럴 땐 크기보다 부호·방향을 보세요.\n"
                    f"- 카테고리·브랜드별 표의 몫을 합친 값은 항목마다 계산한 몫의 합이라 전체 {ex_count_label} 증감과 부호가 다를 수 있어요.\n"
                    "- 이전 기간에 상품이 없던 항목은 증감 전체를 상품수 몫으로 봐요.\n"
                    "- 상품수 기준: 노출·클릭은 '클릭이 발생한 상품 수', 판매액은 '판매액이 발생한 상품 수'예요. 표의 숫자는 화면 표시용으로 반올림돼 있고 계산은 소수점까지 해요."
                )

            def _ex_render(own_val, tag):
                ex = ad_exposure_breakdown(
                    ad_product_df, ad_count_df, ex_group_col, ap_start_ts, ap_end_ts, ex_ps, ex_pe,
                    own_val, ap_large, ap_mid, metric=ex_metric, count_col=ex_count_col,
                )
                ex_has_n = bool(ex.attrs.get("has_counts"))

                def _ex_nm(v):
                    return brand_label(v) if ex_group_col == "브랜드명" else v

                if ex.empty:
                    st.info("조건에 맞는 데이터가 없습니다.")
                    return

                def _fmt0(v):
                    return "-" if pd.isna(v) else f"{v:,.0f}"

                def _arrow(a, b, fmt):
                    return f"{fmt(a)} → {fmt(b)}"

                def _roas_txt(v):
                    return "-" if (v is None or pd.isna(v)) else f"{v * 100:,.0f}%"

                def _ctr_txt(v):
                    return "-" if pd.isna(v) else f"{v * 100:.2f}%"

                def _sig(ca, cb, ra, rb):
                    """광고비·ROAS 방향으로 본 효율 신호 (±5% 초과를 변화로 봄)."""
                    if ra is None or rb is None or pd.isna(ra) or pd.isna(rb) or ca <= 0 or cb <= 0 or ra <= 0:
                        return "-"
                    c_pct = (cb / ca - 1) * 100
                    r_pct = (rb / ra - 1) * 100
                    if c_pct > 5 and r_pct < -5:
                        return "🔴 광고비↑ ROAS↓ (효율화 필요)"
                    if c_pct > 5:
                        return "🟢 광고비↑ ROAS 유지·↑ (확대 양호)"
                    if c_pct < -5 and r_pct < -5:
                        return "🟡 광고비↓ ROAS↓ (점검)"
                    if c_pct < -5:
                        return "🔵 광고비↓ ROAS 유지·↑ (효율화 진행)"
                    if r_pct < -5:
                        return "🟠 광고비 유지 ROAS↓ (점검)"
                    if r_pct > 5:
                        return "🟢 광고비 유지 ROAS↑"
                    return "⚫ 변화 미미"

                def _eff_signal(r):
                    return _sig(r["광고비_전"], r["광고비_후"], r["ROAS_전"], r["ROAS_후"])

                SIG_BG = {"🔴": "#FEE2E2", "🟢": "#DCFCE7", "🟡": "#FEF9C3", "🔵": "#DBEAFE", "🟠": "#FFEDD5", "⚫": "#F3F4F6"}
                SIG_COLOR = {"🔴": "#DC2626", "🟢": "#16A34A", "🟡": "#CA8A04", "🔵": "#2563EB", "🟠": "#EA580C", "⚫": "#94A3B8"}

                def _sig_style(v):
                    bg = SIG_BG.get(str(v)[:1])
                    return f"background-color:{bg};color:#0F172A;font-weight:600;" if bg else ""

                _sign_color = signed_cell_style

                # ── ① 한눈에: 전체 요약 타일 ──
                t_a, t_b = ex["대상_전"].sum(), ex["대상_후"].sum()
                tot_a, tot_b = ex["노출수_전"].sum(), ex["노출수_후"].sum()
                clk_a, clk_b = ex["클릭수_전"].sum(), ex["클릭수_후"].sum()
                sal_a, sal_b = ex["판매액_전"].sum(), ex["판매액_후"].sum()
                cost_a, cost_b = ex["광고비_전"].sum(), ex["광고비_후"].sum()
                roas_a = (sal_a / cost_a) if cost_a > 0 else None
                roas_b = (sal_b / cost_b) if cost_b > 0 else None
                n_a = n_b = None
                if ex_has_n:
                    n_a, _ = avg_operating_products(ad_count_df, ex_ps, ex_pe, own_val, ap_large, ap_mid, col=ex_count_col)
                    n_b, _ = avg_operating_products(ad_count_df, ap_start_ts, ap_end_ts, own_val, ap_large, ap_mid, col=ex_count_col)
                cards = [
                    {"label": f"{ex_unit_word} · 일평균", "value": _fmt0(t_b),
                     "deltas": [(ex_label, pct_change(t_b, t_a), _fmt0(t_a))]},
                    {"label": "광고비 · 일평균", "value": _fmt0(cost_b),
                     "deltas": [(ex_label, pct_change(cost_b, cost_a), _fmt0(cost_a))]},
                    {"label": "ROAS", "value": _roas_txt(roas_b),
                     "deltas": [(ex_label,
                                 pct_change(roas_b, roas_a) if (roas_a is not None and roas_b is not None) else None,
                                 _roas_txt(roas_a))]},
                ]
                op_a, _ = avg_operating_products(ad_count_df, ex_ps, ex_pe, own_val, ap_large, ap_mid, col="클릭상품수")
                op_b, _ = avg_operating_products(ad_count_df, ap_start_ts, ap_end_ts, own_val, ap_large, ap_mid, col="클릭상품수")
                sl_a, _ = avg_operating_products(ad_count_df, ex_ps, ex_pe, own_val, ap_large, ap_mid, col="매출상품수")
                sl_b, _ = avg_operating_products(ad_count_df, ap_start_ts, ap_end_ts, own_val, ap_large, ap_mid, col="매출상품수")
                if op_a is not None and op_b is not None:
                    cards.append({"label": "운영 상품수 · 일평균 (클릭 발생)", "value": _fmt0(op_b),
                                  "deltas": [(ex_label, pct_change(op_b, op_a), _fmt0(op_a))]})
                if ex_target == "판매액":
                    cards.insert(1, {"label": "클릭 · 일평균", "value": _fmt0(clk_b),
                                     "deltas": [(ex_label, pct_change(clk_b, clk_a), _fmt0(clk_a))]})
                    if sl_a is not None and sl_b is not None:
                        cards.append({"label": "매출 발생 상품수 · 일평균", "value": _fmt0(sl_b),
                                      "deltas": [(ex_label, pct_change(sl_b, sl_a), _fmt0(sl_a))]})
                render_kpi_cards(cards, size="sm")

                total_sig = _sig(cost_a, cost_b, roas_a, roas_b)
                lines = []
                if total_sig != "-":
                    lines.append(f"📌 전체 효율 신호: **{total_sig}**")
                _bad = ex[(ex["광고비증감"] > 0) & (ex["광고비_전"] > 0)
                          & ((ex["광고비_후"] / ex["광고비_전"] - 1) * 100 > 5)
                          & (ex["ROAS_후"] < ex["ROAS_전"] * 0.95)].sort_values("광고비증감", ascending=False).head(3)
                if not _bad.empty:
                    lines.append("🔴 **효율화 필요**(광고비↑ ROAS↓): " + " · ".join(
                        f"**{_ex_nm(r[ex_group_col])}** 광고비 {r['광고비증감']:+,.0f} · ROAS {r['ROAS_전'] * 100:,.0f}%→{r['ROAS_후'] * 100:,.0f}%"
                        for _, r in _bad.iterrows()))
                drop = ex[ex["대상증감"] < 0].head(3)
                rise = ex[ex["대상증감"] > 0].sort_values("대상증감", ascending=False).head(3)
                if not drop.empty:
                    lines.append(f"📉 {ex_unit_word}이 가장 크게 **줄어든** 곳: " + " · ".join(
                        f"**{_ex_nm(r[ex_group_col])}** {r['대상증감']:+,.0f}" for _, r in drop.iterrows()))
                if not rise.empty:
                    lines.append(f"📈 {ex_unit_word}이 가장 크게 **늘어난** 곳: " + " · ".join(
                        f"**{_ex_nm(r[ex_group_col])}** {r['대상증감']:+,.0f}" for _, r in rise.iterrows()))
                if ex_target == "판매액" and op_a and op_b and sl_a is not None and sl_b is not None:
                    lines.append(
                        f"📦 상품수: 운영(클릭 발생) {op_a:,.0f} → {op_b:,.0f}개 ({format_delta_text(pct_change(op_b, op_a))}) · "
                        f"매출 발생 {sl_a:,.0f} → {sl_b:,.0f}개 ({format_delta_text(pct_change(sl_b, sl_a))}) — "
                        f"클릭 난 상품 중 매출 난 상품 비율 {sl_a / op_a * 100:.1f}% → {sl_b / op_b * 100:.1f}%"
                    )
                if ex_has_n and n_a is not None and n_b is not None:
                    eff_n, eff_i = ex["상품수효과"].sum(), ex["상품당노출효과"].sum()
                    lines.append(
                        f"🧮 {ex_unit_word} 증감 {ex['대상증감'].sum():+,.0f} = {ex_count_label} 변화 몫 **{eff_n:+,.0f}** + 상품 1개당 {ex_unit_word} 변화 몫 **{eff_i:+,.0f}** "
                        f"({ex_group_label}별 몫을 합친 값 · 전체 {ex_count_label}는 일평균 {n_a:,.0f}개 → {n_b:,.0f}개)"
                    )
                render_insight_box(lines, title=f"{ex_label} 기준 · {ex_group_label}별 · {ex_unit_word} · {own_val}")

                # ── 해석 · 액션: 표를 보고 '그래서 뭘 해야 하나'를 규칙으로 정리 (참고용) ──
                def _dr(pct, th=5.0):
                    return "상" if (pct is not None and pct > th) else ("하" if (pct is not None and pct < -th) else "보합")

                c_pct, r_pct = pct_change(cost_b, cost_a), (pct_change(roas_b, roas_a) if (roas_a and roas_b is not None) else None)
                k_pct, s_pct, t_pct = pct_change(clk_b, clk_a), pct_change(sal_b, sal_a), pct_change(t_b, t_a)
                acts = []
                if ex_target == "판매액":
                    kd, sd, rd = _dr(k_pct), _dr(s_pct), _dr(r_pct)
                    if kd == "상" and sd == "하":
                        acts.append("**진단** 클릭은 늘었는데 판매액이 줄었어요 → 유입은 오는데 구매로 이어지지 않는 상태(전환·상품 경쟁력 문제).")
                        acts.append("**액션** 아래 '클릭↑ 매출↓' 항목부터 가격·재고·대표이미지·상세를 점검하고, 클릭만 받고 안 팔리는 상품은 입찰을 낮추거나 제외하세요.")
                    elif kd == "하" and sd == "하":
                        acts.append("**진단** 클릭 자체가 줄어 판매액이 줄었어요 → 노출·입찰 쪽 문제(물량 부족).")
                        acts.append("**액션** ROAS가 유지·양호한 항목은 입찰 상향·상품 확대로 물량을 되살리고, 노출이 크게 빠진 카테고리를 먼저 점검하세요.")
                    elif sd == "상" and rd == "하":
                        acts.append("**진단** 판매액은 늘었지만 ROAS가 떨어졌어요 → 광고비를 더 쓰고 얻은 매출이라 효율은 악화.")
                        acts.append("**액션** 광고비 증가분이 큰 🔴 항목의 입찰을 낮추거나 목표 ROAS를 설정해 증액이 효율을 깎지 않게 하세요.")
                    elif sd == "상":
                        acts.append("**진단** 판매액이 늘었고 ROAS도 유지·개선 — 광고가 잘 먹히는 상태예요.")
                        acts.append("**액션** ROAS 높은데 광고비를 아직 안 늘린 항목(아래 '증액 후보')에 소규모 증액 테스트를 해보세요.")
                    else:
                        acts.append("**진단** 클릭·판매액에 뚜렷한 변화가 없어요 — 항목별 신호(🔴/🟡)만 선별해서 보세요.")
                    if op_a and op_b and sl_a is not None and sl_b is not None:
                        od, ld = _dr(pct_change(op_b, op_a)), _dr(pct_change(sl_b, sl_a))
                        if od != "하" and ld == "하":
                            acts.append("**상품 풀** 운영 상품은 유지·증가인데 매출 나는 상품이 줄었어요 → 새로 붙인 상품이 클릭만 받고 팔리지 않는지 확인하고, 클릭 많은데 매출 0인 상품을 정리하세요.")
                        elif od == "하" and ld == "하":
                            acts.append("**상품 풀** 운영 상품 자체가 줄어 매출 상품도 줄었어요 → 빠진 상품이 의도된 종료인지, 입찰·재고 문제인지 확인하세요.")
                else:
                    td, rd = _dr(t_pct), _dr(r_pct)
                    if td == "상" and rd == "하":
                        acts.append(f"**진단** {ex_unit_word}은 늘었는데 ROAS가 떨어졌어요 → 물량을 키우며 효율이 희생된 상태.")
                        acts.append("**액션** 🔴 항목(광고비↑ ROAS↓)부터 입찰을 낮추고, 매출로 이어지지 않는 상품을 제외하세요.")
                    elif td == "하" and rd == "하":
                        acts.append(f"**진단** {ex_unit_word}과 ROAS가 함께 나빠졌어요 → 물량·효율 모두 악화(우선 점검 대상).")
                        acts.append("**액션** 판매액 분해 보기로 바꿔 클릭이 매출로 이어지는지 확인하고, 줄어든 항목의 입찰·상품 상태를 점검하세요.")
                    elif td == "하" and rd != "하":
                        acts.append(f"**진단** {ex_unit_word}은 줄었지만 ROAS는 유지·개선 — 효율 위주로 정리된 상태일 수 있어요.")
                        acts.append("**액션** 의도한 축소가 아니라면 ROAS 좋은 항목의 입찰을 올려 물량을 회복하세요.")
                    elif td == "상":
                        acts.append(f"**진단** {ex_unit_word}이 늘었고 ROAS도 유지·개선 — 양호.")
                        acts.append("**액션** 판매액 분해 보기에서 늘어난 물량이 실제 매출로 이어지는지 확인하세요.")
                    else:
                        acts.append(f"**진단** {ex_unit_word}에 뚜렷한 변화가 없어요 — 항목별 신호만 선별해서 보세요.")
                    if ex_has_n and ex["상품수효과"].notna().any():
                        _en, _ei = abs(ex["상품수효과"].sum()), abs(ex["상품당노출효과"].sum())
                        if _en >= _ei:
                            acts.append(f"**원인** {ex_unit_word} 변화는 주로 운영 상품 수 변화 때문이에요 → 상품 풀(추가·종료)을 점검하세요.")
                        else:
                            acts.append(f"**원인** {ex_unit_word} 변화는 주로 상품당 {ex_unit_word} 변화(입찰·경쟁·노출 순위) 때문이에요 → 입찰가·키워드 경쟁을 점검하세요.")
                # 항목별 액션 후보
                if ex_target == "판매액":
                    _fl = ex[(ex["클릭수_전"] > 0) & (ex["판매액_전"] > 0)].copy()
                    _fl["_k"] = (_fl["클릭수_후"] / _fl["클릭수_전"] - 1) * 100
                    _fl["_s"] = (_fl["판매액_후"] / _fl["판매액_전"] - 1) * 100
                    _fl = _fl[(_fl["_k"] > 5) & (_fl["_s"] < -5)].sort_values("판매액증감" if "판매액증감" in _fl else "대상증감").head(3)
                    if not _fl.empty:
                        acts.append("**클릭↑ 매출↓ (전환 점검)** " + " · ".join(
                            f"{_ex_nm(r[ex_group_col])} 클릭 {r['_k']:+.0f}% · 판매액 {r['_s']:+.0f}%" for _, r in _fl.iterrows()))
                if not _bad.empty:
                    acts.append("**효율화 우선(입찰↓·제외)** " + " · ".join(_ex_nm(v) for v in _bad[ex_group_col]))
                if roas_b:
                    _up = ex[(ex["광고비_후"] >= 1000) & (ex["ROAS_후"] >= roas_b * 1.2)
                             & (ex["광고비_전"] > 0) & ((ex["광고비_후"] / ex["광고비_전"] - 1) * 100 <= 5)].sort_values("ROAS_후", ascending=False).head(3)
                    if not _up.empty:
                        acts.append("**증액 후보(ROAS 높은데 광고비는 안 늘림)** " + " · ".join(
                            f"{_ex_nm(r[ex_group_col])} ROAS {r['ROAS_후'] * 100:,.0f}%" for _, r in _up.iterrows()))
                acts.append("※ 규칙 기반 참고용이에요. 하루치는 변동이 크고 최근 1일은 다음 날 보정될 수 있으니 주 단위로도 확인하세요.")
                render_insight_box(acts, title=f"🧭 해석 · 액션 · {own_val}")


                view = ex.copy()
                if ex_dir == "감소만":
                    view = view[view["대상증감"] < 0].sort_values("대상증감")
                elif ex_dir == "증가만":
                    view = view[view["대상증감"] > 0].sort_values("대상증감", ascending=False)
                else:
                    view = view.sort_values("대상_후", ascending=False)
                view = view[(view["대상_전"].abs() + view["대상_후"].abs()) > 0]
                n_all = len(view)
                if ex_top:
                    view = view.head(ex_top)
                if view.empty:
                    st.info(f"'{ex_dir}'에 해당하는 항목이 없습니다.")
                else:
                    # ── ② 효율 지도(광고비 변화 × ROAS 변화) + 몫 막대 ──
                    chart_l, chart_r = st.columns(2)
                    with chart_l:
                        st.markdown("**효율 지도** · 광고비 변화 × ROAS 변화")
                        m = view[(view["광고비_전"] >= 1000) & (view["광고비_후"] >= 1000)
                                 & view["ROAS_전"].notna() & view["ROAS_후"].notna() & (view["ROAS_전"] > 0)].copy()
                        if m.empty:
                            st.caption("그릴 항목이 없어요 (광고비 일평균 1,000원 이상인 항목만 표시).")
                        else:
                            LIM = 150
                            m["x"] = (m["광고비_후"] / m["광고비_전"] - 1) * 100
                            m["y"] = (m["ROAS_후"] / m["ROAS_전"] - 1) * 100
                            m["sig"] = m.apply(_eff_signal, axis=1)
                            m["xc"], m["yc"] = m["x"].clip(-100, LIM), m["y"].clip(-100, LIM)
                            label_idx = set(m.sort_values("광고비_후", ascending=False).head(8).index) | set(
                                m[m["sig"].str.startswith("🔴")].sort_values("광고비증감", ascending=False).head(4).index)
                            max_cost = max(float(m["광고비_후"].max()), 1.0)
                            fig_map = go.Figure()
                            fig_map.add_shape(type="rect", x0=5, x1=LIM + 5, y0=-105, y1=-5,
                                              fillcolor="rgba(220,38,38,0.08)", line=dict(width=0), layer="below")
                            fig_map.add_hline(y=0, line_color="#CBD5E1", line_width=1)
                            fig_map.add_vline(x=0, line_color="#CBD5E1", line_width=1)
                            fig_map.add_trace(go.Scatter(
                                x=m["xc"], y=m["yc"], mode="markers+text",
                                text=[_ex_nm(r[ex_group_col]) if i in label_idx else "" for i, r in m.iterrows()],
                                textposition="top center", textfont=dict(size=10),
                                marker=dict(
                                    size=[10 + 30 * (c / max_cost) ** 0.5 for c in m["광고비_후"]],
                                    color=[SIG_COLOR.get(sg[:1], "#94A3B8") for sg in m["sig"]],
                                    opacity=0.8, line=dict(width=1, color="#fff"),
                                ),
                                customdata=list(zip(
                                    [_ex_nm(v) for v in m[ex_group_col]], m["광고비_전"].round(0), m["광고비_후"].round(0),
                                    (m["ROAS_전"] * 100).round(0), (m["ROAS_후"] * 100).round(0), m["x"].round(1), m["y"].round(1),
                                    m["sig"],
                                )),
                                hovertemplate=("<b>%{customdata[0]}</b><br>광고비 %{customdata[1]:,.0f} → %{customdata[2]:,.0f} (%{customdata[5]}%)"
                                               "<br>ROAS %{customdata[3]:,.0f}% → %{customdata[4]:,.0f}% (%{customdata[6]}%)"
                                               "<br>%{customdata[7]}<extra></extra>"),
                                showlegend=False,
                            ))
                            for _tx, _x, _y, _col in [("🔴 효율화 필요", LIM - 5, -95, "#DC2626"), ("🟢 확대 양호", LIM - 5, LIM - 5, "#16A34A"),
                                                      ("🔵 효율화 진행", -95, LIM - 5, "#2563EB"), ("🟡 점검", -95, -95, "#CA8A04")]:
                                fig_map.add_annotation(x=_x, y=_y, text=_tx, showarrow=False, font=dict(size=11, color=_col),
                                                       xanchor="right" if _x > 0 else "left")
                            fig_map.update_layout(
                                height=400, margin=dict(t=10, b=10, l=10, r=10),
                                xaxis=dict(title="광고비 증감률 (%) →", range=[-105, LIM + 5], zeroline=False),
                                yaxis=dict(title="ROAS 증감률 (%) →", range=[-105, LIM + 5], zeroline=False),
                                hovermode="closest", dragmode="pan",
                            )
                            st.plotly_chart(fig_map, use_container_width=True, key=f"adprod_ex_map_{tag}")
                            if (m["x"].abs() > LIM).any() or (m["y"] > LIM).any() or (m["y"] < -100).any():
                                st.caption("※ 범위를 벗어난 점은 가장자리에 붙여 표시했어요(정확한 값은 마우스를 올리거나 표 참고).")
                    with chart_r:
                        st.markdown(f"**몫 분해** · {ex_unit_word} 증감을 어디서 만들었나")
                        chart_df = view.reindex(view["대상증감"].abs().sort_values(ascending=False).index).head(15).iloc[::-1]
                        fig_ex = go.Figure()
                        names = chart_df[ex_group_col].map(_ex_nm)
                        if ex_has_n:
                            fig_ex.add_trace(go.Bar(y=names, x=chart_df["상품수효과"], orientation="h",
                                                    name=f"{ex_count_label} 변화 몫", marker_color="#2563EB"))
                            fig_ex.add_trace(go.Bar(y=names, x=chart_df["상품당노출효과"], orientation="h",
                                                    name=f"상품 1개당 {ex_unit_word} 변화 몫", marker_color="#F59E0B"))
                            fig_ex.update_layout(barmode="relative")
                        else:
                            fig_ex.add_trace(go.Bar(y=names, x=chart_df["대상증감"], orientation="h",
                                                    name=f"{ex_unit_word} 증감(일평균)", marker_color="#2563EB"))
                        fig_ex.update_layout(
                            height=400, margin=dict(t=10, b=10, l=10, r=10),
                            xaxis=dict(title=f"{ex_unit_word} 증감 (일평균)", tickformat=",.0f", zeroline=True),
                            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                        )
                        st.plotly_chart(fig_ex, use_container_width=True, key=f"adprod_ex_chart_{tag}")

                    # ── ③ 핵심만 담은 표 (이번 값은 음영 강조) ──
                    st.markdown(f"**{ex_group_label}별 요약** (이번 값은 파란 음영 · 상세 숫자는 아래 '상세 보기')")
                    tbl_c = pd.DataFrame({ex_group_label: view[ex_group_col].map(_ex_nm)})
                    tbl_c["효율 신호"] = view.apply(_eff_signal, axis=1)
                    tbl_c[f"{ex_unit_word}(이번)"] = view["대상_후"].apply(_fmt0)
                    tbl_c[f"{ex_unit_word} 증감"] = view["대상증감"].apply(lambda v: f"{v:+,.0f}")
                    tbl_c[f"{ex_unit_word} 기여도"] = view["대상기여도"].apply(lambda v: "-" if pd.isna(v) else f"{v:+.1f}%p")
                    tbl_c["광고비 증감률"] = [format_delta_text(pct_change(b, a) if a > 0 else None)
                                         for a, b in zip(view["광고비_전"], view["광고비_후"])]
                    tbl_c["ROAS(이번)"] = view["ROAS_후"].apply(_roas_txt)
                    tbl_c["ROAS 증감률"] = [format_delta_text(pct_change(b, a) if pd.notna(a) and pd.notna(b) and a > 0 else None)
                                         for a, b in zip(view["ROAS_전"], view["ROAS_후"])]
                    def _cnt_pct(a, b):
                        return format_delta_text(pct_change(b, a) if pd.notna(a) and pd.notna(b) and a > 0 else None)

                    tbl_c["운영 상품수(이번)"] = view["클릭상품수_후"].apply(_fmt0)
                    tbl_c["운영 상품수 증감률"] = [_cnt_pct(a, b) for a, b in zip(view["클릭상품수_전"], view["클릭상품수_후"])]
                    _hl_cols = [f"{ex_unit_word}(이번)", "ROAS(이번)", "운영 상품수(이번)"]
                    _pct_cols = ["광고비 증감률", "ROAS 증감률", "운영 상품수 증감률"]
                    if ex_target == "판매액":
                        tbl_c["클릭 증감률"] = [_cnt_pct(a, b) for a, b in zip(view["클릭수_전"], view["클릭수_후"])]
                        tbl_c["매출 상품수(이번)"] = view["매출상품수_후"].apply(_fmt0)
                        tbl_c["매출 상품수 증감률"] = [_cnt_pct(a, b) for a, b in zip(view["매출상품수_전"], view["매출상품수_후"])]
                        _hl_cols.append("매출 상품수(이번)")
                        _pct_cols += ["클릭 증감률", "매출 상품수 증감률"]
                    if ex_has_n:
                        def _verdict(r):
                            if pd.isna(r["상품수효과"]) or abs(r["대상증감"]) < 0.5:
                                return "-"
                            if abs(r["상품수효과"]) >= abs(r["상품당노출효과"]):
                                return "📦 상품수 영향" + (" (감소)" if r["상품수효과"] < 0 else " (증가)")
                            return f"🎯 상품당 {ex_unit_word} 영향" + (" (감소)" if r["상품당노출효과"] < 0 else " (증가)")
                        tbl_c["주된 원인"] = view.apply(_verdict, axis=1)
                    st.dataframe(
                        highlight_current(
                            tbl_c.style.map(_sign_color, subset=[f"{ex_unit_word} 증감", f"{ex_unit_word} 기여도"])
                            .map(delta_cell_style, subset=_pct_cols)
                            .map(_sig_style, subset=["효율 신호"]),
                            _hl_cols,
                        ),
                        use_container_width=True, hide_index=True, height=min(35 * (len(tbl_c) + 1) + 3, 520),
                        column_config={"효율 신호": st.column_config.TextColumn("효율 신호", width="large")},
                    )
                    if ex_top and n_all > ex_top:
                        st.caption(f"※ 전체 {n_all}개 중 상위 {ex_top}개만 표시했어요 — 위의 '표시 개수'를 바꾸거나 상세 Excel로 전체를 받을 수 있어요.")

                    with st.expander("📖 효율 신호 읽는 법 · 신호별 액션", expanded=False):
                        st.markdown(
                            "| 신호 | 뜻 | 액션 |\n|---|---|---|\n"
                            "| 🔴 광고비↑ ROAS↓ | 돈을 더 썼는데 매출 효율이 떨어짐 | 입찰 하향·저효율 상품 제외, 목표 ROAS 설정 |\n"
                            "| 🟢 광고비↑ ROAS 유지·↑ | 증액이 효율을 깎지 않음 | 유지하거나 추가 증액 테스트 |\n"
                            "| 🟡 광고비↓ ROAS↓ | 줄였는데도 효율이 나빠짐 | 상품·가격·재고 등 광고 외 요인 점검 |\n"
                            "| 🔵 광고비↓ ROAS 유지·↑ | 효율화가 진행됨 | 매출이 줄지 않았는지만 확인 |\n"
                            "| 🟠 광고비 유지 ROAS↓ | 같은 비용에 매출이 줄어듦 | 전환(가격·재고·이미지)·경쟁 변화 점검 |\n"
                            "| 🟢 광고비 유지 ROAS↑ | 같은 비용에 매출이 늘어남 | 증액 후보 |\n"
                            "| ⚫ 변화 미미 | ±5% 이내 | 조치 불필요 |\n\n"
                            "**읽는 순서** ① 위 타일로 전체 방향 → ② 🧭 해석·액션 → ③ 효율 지도에서 오른쪽 아래(빨강) 항목 → ④ 표에서 그 항목의 클릭·판매액·상품수 증감률로 원인 확인.\n\n"
                            "**판매액 보기에서 흐름 읽기** 클릭↑·판매액↓ = 전환 문제 / 클릭↓·판매액↓ = 노출·입찰 문제 / 운영 상품↑·매출 상품↓ = 팔리지 않는 상품이 늘어남."
                        )

                    # ── 상세: 이전 → 이번 값, 노출·클릭·CTR, 상품수·상품당 값·몫 ──
                    tbl = pd.DataFrame({ex_group_label: view[ex_group_col].map(_ex_nm)})
                    tbl[f"{ex_unit_word}(일평균)"] = [_arrow(a, b, _fmt0) for a, b in zip(view["대상_전"], view["대상_후"])]
                    tbl[f"{ex_unit_word} 증감"] = view["대상증감"].apply(lambda v: f"{v:+,.0f}")
                    tbl[f"{ex_unit_word} 기여도"] = view["대상기여도"].apply(lambda v: "-" if pd.isna(v) else f"{v:+.1f}%p")
                    tbl["광고비(일평균)"] = [_arrow(a, b, _fmt0) for a, b in zip(view["광고비_전"], view["광고비_후"])]
                    tbl["광고비 증감률"] = tbl_c["광고비 증감률"]
                    tbl["ROAS"] = [_arrow(a, b, _roas_txt) for a, b in zip(view["ROAS_전"], view["ROAS_후"])]
                    tbl["ROAS 증감률"] = tbl_c["ROAS 증감률"]
                    tbl["효율 신호"] = tbl_c["효율 신호"]
                    if ex_target != "노출":
                        tbl["노출(일평균)"] = [_arrow(a, b, _fmt0) for a, b in zip(view["노출수_전"], view["노출수_후"])]
                    if ex_target != "클릭":
                        tbl["클릭(일평균)"] = [_arrow(a, b, _fmt0) for a, b in zip(view["클릭수_전"], view["클릭수_후"])]
                    tbl["CTR"] = [_arrow(a, b, _ctr_txt) for a, b in zip(view["CTR_전"], view["CTR_후"])]
                    tbl["운영 상품수(클릭 발생)"] = [_arrow(a, b, _fmt0) for a, b in zip(view["클릭상품수_전"], view["클릭상품수_후"])]
                    if ex_target == "판매액":
                        tbl["매출 발생 상품수"] = [_arrow(a, b, _fmt0) for a, b in zip(view["매출상품수_전"], view["매출상품수_후"])]
                    if ex_has_n:
                        tbl[f"상품당 {ex_unit_word}"] = [_arrow(a, b, _fmt0) for a, b in zip(view["상품당노출_전"], view["상품당노출_후"])]
                        tbl["상품수 몫"] = view["상품수효과"].apply(lambda v: f"{v:+,.0f}")
                        tbl[f"상품당{ex_unit_word} 몫"] = view["상품당노출효과"].apply(lambda v: f"{v:+,.0f}")
                    with st.expander("상세 보기 (이전 → 이번 값 · 노출/클릭/CTR · 상품수·상품당 값·몫)", expanded=False):
                        sign_cols = [c for c in [f"{ex_unit_word} 증감", f"{ex_unit_word} 기여도", "상품수 몫", f"상품당{ex_unit_word} 몫"]
                                     if c in tbl.columns]
                        st.dataframe(
                            tbl.style.map(_sign_color, subset=sign_cols).map(delta_cell_style, subset=["광고비 증감률", "ROAS 증감률"])
                            .map(_sig_style, subset=["효율 신호"]),
                            use_container_width=True, hide_index=True, height=min(35 * (len(tbl) + 1) + 3, 560),
                        )
                    st.download_button(
                        "📥 Excel 다운로드 (상세)", data=to_excel_bytes(tbl),
                        file_name=f"{ex_unit_word}분해_{own_val}_{ex_group_label}_{ap_start_ts.date()}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key=f"dl_adprod_exposure_{tag}",
                    )
                ex_na, ex_nb = ex.attrs.get("has_counts_each", (False, False))
                _cnt_def = ("그 날 상품별 판매액 합(취소·반품 반영)이 0보다 큰 서로 다른 상품코드 수" if ex_target == "판매액"
                            else "그 날 클릭이 발생한 서로 다른 상품코드 수")
                st.caption(
                    f"📅 이번 {ap_start_ts.date()} ~ {ap_end_ts.date()} vs {ex_label} {ex_ps.date()} ~ {ex_pe.date()} · "
                    f"{ex_unit_word}·{ex_count_label}·광고비 모두 일평균 · {ex_count_label} = {_cnt_def} · "
                    "ROAS = 판매액(NBOS 매칭) ÷ 광고비, 광고비 일평균이 1,000원 미만이면 '-' · "
                    "효율 신호는 광고비·ROAS의 ±5% 초과 변화로 판단한 참고용이에요(🔴 = 광고비는 늘었는데 ROAS가 떨어져 효율화가 필요한 곳) · "
                    f"분해식: {ex_unit_word} 증감 = (상품수 변화) × (이전 상품당 {ex_unit_word}) + (이번 상품수) × (상품당 {ex_unit_word} 변화) — 파란 막대는 "
                    f"'상품이 늘고 줄어서', 주황 막대는 '상품당 {ex_unit_word}이 달라져서' 생긴 변화예요. 이전/이번 기간에 상품이 없던 항목은 "
                    "전부 상품수 몫으로 봅니다."
                    + ("" if ex_has_n else
                       f"  ⚠️ 상품수 데이터가 없는 기간이 있어(이번 {'있음' if ex_nb else '없음'} / {ex_label} "
                       f"{'있음' if ex_na else '없음'}) 상품수 분해는 표시하지 않고 증감만 보여줘요 — "
                       "상품코드가 있는 쇼핑검색리포트 원본을 변환하면 채워집니다.")
                )

            if ex_split.startswith("자사"):
                for _own in ["자사", "입점"]:
                    st.markdown(f"#### {_own}")
                    _ex_render(_own, _own)
            else:
                _ex_render(ap_own, "all")

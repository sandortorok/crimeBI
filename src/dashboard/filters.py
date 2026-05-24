"""Shared dashboard filter controls."""

import streamlit as st


DEFAULT_FILTERS = {
    "year_range": (2020, 2024),
    "states": [],
    "offense_categories": [],
}


def get_filters():
    return st.session_state.get("filters", DEFAULT_FILTERS.copy())


@st.cache_data(ttl=3600)
def _available_years(_db):
    return [r[0] for r in _db.execute(
        "SELECT DISTINCT year FROM dim_date ORDER BY year").fetchall()]


@st.cache_data(ttl=3600)
def _available_states(_db):
    return [r[0] for r in _db.execute(
        "SELECT DISTINCT state_code FROM dim_location "
        "WHERE state_code IS NOT NULL ORDER BY state_code").fetchall()]


@st.cache_data(ttl=3600)
def _offense_categories(_db):
    return [r[0] for r in _db.execute(
        "SELECT DISTINCT offense_category FROM dim_offense_type "
        "WHERE offense_category IS NOT NULL ORDER BY offense_category").fetchall()]


def render_global_filters(db):
    years = _available_years(db)
    states = _available_states(db)
    categories = _offense_categories(db)
    current = get_filters()

    min_year = int(min(years)) if years else 2020
    max_year = int(max(years)) if years else 2024
    current_range = current.get("year_range", (min_year, max_year))
    current_range = (
        max(min_year, int(current_range[0])),
        min(max_year, int(current_range[1])),
    )

    with st.sidebar:
        st.markdown("---")
        st.markdown('<p class="sidebar-title">Report filters</p>', unsafe_allow_html=True)
        year_range = st.slider(
            "Year range",
            min_value=min_year,
            max_value=max_year,
            value=current_range,
            key="global_year_range",
        )
        selected_states = st.multiselect(
            "States",
            options=states,
            default=[s for s in current.get("states", []) if s in states],
            placeholder="All states",
            key="global_states",
        )
        selected_categories = st.multiselect(
            "Offense category",
            options=categories,
            default=[c for c in current.get("offense_categories", []) if c in categories],
            placeholder="All categories",
            key="global_offense_categories",
        )

    st.session_state["filters"] = {
        "year_range": year_range,
        "states": selected_states,
        "offense_categories": selected_categories,
    }
    return st.session_state["filters"]

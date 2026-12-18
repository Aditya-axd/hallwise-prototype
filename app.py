import csv
import html
import io
import random
from collections import defaultdict

import pandas as pd
import streamlit as st

from seating import build_seating, find_conflicts

st.set_page_config(
    page_title="ExamGrid | Smart Examination Seating",
    page_icon="🧩",
    layout="wide",
)

# --------------------------- BRANDING & STYLES ---------------------------
st.markdown(
    """
    <style>
    .eg-title {font-size:2.35rem;font-weight:800;letter-spacing:-1px;margin-bottom:0;}
    .eg-subtitle {color:#64748b;font-size:1rem;margin-top:2px;}
    .hall-front {text-align:center;padding:10px;margin:8px 0 18px;
        border-radius:8px;background:#e8eef8;color:#23324a;
        font-weight:700;letter-spacing:1px;}
    .seat-card {
        border:1px solid #d8dee8;
        border-radius:9px;
        color:#111111 !important;
        padding:8px 3px;
        text-align:center;
        min-height:78px;
        margin-bottom:7px;
    }
    /* Force readable text inside every seat, even under a dark Streamlit theme. */
    .seat-card,
    .seat-card div,
    .seat-card span,
    .seat-card p {
        color:var(--text-color, #111111) !important;
        opacity:1 !important;
        -webkit-text-fill-color:var(--text-color, #111111) !important;
    }
    .seat-roll {font-size:12px;font-weight:750;overflow-wrap:anywhere;}
    .seat-branch {font-size:11px;margin-top:3px;}
    .seat-empty {
        background:#e5e7eb;
        color:#374151 !important;
    }
    .seat-card.seat-empty,
    .seat-card.seat-empty div {
        color:var(--text-color, #374151) !important;
        -webkit-text-fill-color:var(--text-color, #374151) !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Fixed seat colours for the main branches (light blue, light green, light orange).
BRANCH_COLORS = {
    "CSE": "#bfdbfe",
    "ECE": "#bbf7d0",
    "ME": "#fed7aa",
}

# Colours for any other branch codes. None of these is blue, green, orange or
# grey, so they never get confused with CSE, ECE, ME or empty seats.
FALLBACK_COLORS = [
    "#fce7f3", "#ede9fe", "#fef9c3", "#fecdd3",
]


# Text colour is set inline on every seat element. Inline styles beat page-level
# CSS, so a Streamlit theme or override cannot turn the seat text white.
SEAT_TEXT_STYLE = "color:var(--text-color, #111111) !important;-webkit-text-fill-color:var(--text-color, #111111) !important;"
EMPTY_SEAT_STYLE = "background:#e5e7eb;"


def branch_color(branch):
    """Return the seat colour for a branch. The same branch gets the same colour in every hall."""
    if branch in BRANCH_COLORS:
        return BRANCH_COLORS[branch]
    # Sum of character codes is deterministic, unlike hash(), so the colour
    # does not change between reruns or between halls.
    index = sum(ord(ch) for ch in branch) % len(FALLBACK_COLORS)
    return FALLBACK_COLORS[index]


# --------------------------- INPUT VALIDATION ---------------------------
def parse_students(uploaded_file):
    """Read and validate the department-wide student CSV."""
    try:
        df = pd.read_csv(uploaded_file, dtype=str).fillna("")
    except Exception as exc:
        raise ValueError(f"Could not read the CSV file: {exc}") from exc

    required = ["roll_no", "name", "branch"]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise ValueError("Missing required CSV column(s): " + ", ".join(missing))

    students = []
    for index, row in df.iterrows():
        roll_no = row["roll_no"].strip()
        name = row["name"].strip()
        branch = row["branch"].strip().upper()
        if not roll_no or not name or not branch:
            raise ValueError(
                f"CSV row {index + 2} has a blank roll number, name or branch."
            )
        students.append(
            {"roll_no": roll_no, "name": name, "branch": branch}
        )

    if not students:
        raise ValueError("The CSV does not contain any student records.")

    roll_numbers = [student["roll_no"] for student in students]
    if len(roll_numbers) != len(set(roll_numbers)):
        raise ValueError("Duplicate roll numbers found. Roll numbers must be unique.")

    return students


# --------------------------- MULTI-HALL DISTRIBUTION ---------------------------
def distribute_students(students, hall_capacities, seed=1):
    """
    Distribute each branch proportionally across halls.

    This avoids simply splitting consecutive CSV rows, which could put most
    students from one branch into the same hall.
    """
    total_capacity = sum(hall_capacities)
    if len(students) > total_capacity:
        raise ValueError(
            f"There are {len(students)} students, but all halls together "
            f"have only {total_capacity} seats."
        )

    rng = random.Random(seed)
    halls = [[] for _ in hall_capacities]
    branch_groups = defaultdict(list)

    for student in students:
        branch_groups[student["branch"]].append(student)

    # For each branch, calculate proportional hall quotas using the
    # largest-remainder method so all students are allocated exactly once.
    for branch in sorted(branch_groups):
        group = branch_groups[branch][:]
        rng.shuffle(group)
        exact_quotas = [
            len(group) * capacity / total_capacity
            for capacity in hall_capacities
        ]
        quotas = [int(value) for value in exact_quotas]
        remaining = len(group) - sum(quotas)

        order = sorted(
            range(len(hall_capacities)),
            key=lambda i: exact_quotas[i] - quotas[i],
            reverse=True,
        )
        for i in order[:remaining]:
            quotas[i] += 1

        position = 0
        for hall_index, quota in enumerate(quotas):
            halls[hall_index].extend(group[position:position + quota])
            position += quota

    # Shuffle within each hall so the CSV's original order is not retained.
    for hall_students in halls:
        rng.shuffle(hall_students)

    return halls


# --------------------------- CSV EXPORTS ---------------------------
def grid_to_rows(grid, hall_name):
    rows = []
    for row_index, row in enumerate(grid, start=1):
        for col_index, student in enumerate(row, start=1):
            rows.append({
                "hall": hall_name,
                "seat": f"R{row_index}-S{col_index}",
                "row": row_index,
                "column": col_index,
                "roll_no": student["roll_no"] if student else "",
                "name": student["name"] if student else "(Empty)",
                "branch": student["branch"] if student else "",
            })
    return rows


def make_csv_download(rows):
    output = io.StringIO()
    fieldnames = ["hall", "seat", "row", "column", "roll_no", "name", "branch"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8-sig")


# --------------------------- SEATING CHART ---------------------------
def render_seating_chart(grid):
    branches = sorted({
        student["branch"]
        for row in grid
        for student in row
        if student is not None
    })
    colors = {branch: branch_color(branch) for branch in branches}

    st.markdown(
        '<div class="hall-front">FRONT OF HALL · BLACKBOARD</div>',
        unsafe_allow_html=True,
    )

    for row_index, row in enumerate(grid, start=1):
        st.caption(f"ROW {row_index}")
        columns = st.columns(len(row), gap="small")
        for col_index, student in enumerate(row, start=1):
            with columns[col_index - 1]:
                if student is None:
                    st.markdown(
                        f'<div class="seat-card seat-empty" '
                        f'style="{EMPTY_SEAT_STYLE}{SEAT_TEXT_STYLE}">'
                        f'<div class="seat-roll" style="{SEAT_TEXT_STYLE}">R{row_index}-S{col_index}</div>'
                        f'<div class="seat-branch" style="{SEAT_TEXT_STYLE}">EMPTY</div></div>',
                        unsafe_allow_html=True,
                    )
                else:
                    roll = html.escape(student["roll_no"])
                    name = html.escape(student["name"])
                    branch = html.escape(student["branch"])
                    color = colors[student["branch"]]
                    st.markdown(
                        f'<div class="seat-card" '
                        f'style="background:{color};{SEAT_TEXT_STYLE}">'
                        f'<div class="seat-roll" style="{SEAT_TEXT_STYLE}">{roll}</div>'
                        f'<div class="seat-branch" style="{SEAT_TEXT_STYLE}">{branch}</div>'
                        f'<div style="font-size:10px;margin-top:3px;'
                        f'overflow-wrap:anywhere;{SEAT_TEXT_STYLE}">{name}</div></div>',
                        unsafe_allow_html=True,
                    )

    if branches:
        legend = st.columns(min(len(branches), 5))
        for index, branch in enumerate(branches):
            with legend[index % len(legend)]:
                st.markdown(
                    f'<span style="display:inline-block;width:11px;height:11px;'
                    f'background:{colors[branch]};border-radius:3px;margin-right:5px">'
                    f'</span><span style="font-size:12px">{html.escape(branch)}</span>',
                    unsafe_allow_html=True,
                )


# --------------------------- PAGE HEADER ---------------------------
st.markdown('<p class="eg-title">ExamGrid</p>', unsafe_allow_html=True)
st.markdown(
    '<p class="eg-subtitle">Smarter Seating. Smoother Exams. '
    'A product by GridMinds.</p>',
    unsafe_allow_html=True,
)
st.divider()

# --------------------------- SETUP FORM ---------------------------
st.header("1. Upload department student list")
uploaded_file = st.file_uploader(
    "Choose the department CSV file",
    type=["csv"],
    help="Required columns: roll_no, name, branch",
)

if uploaded_file is not None:
    try:
        # Parse once for a live student count. Reset pointer for later reads.
        preview_students = parse_students(uploaded_file)
        st.success(f"Student list loaded: {len(preview_students)} students detected.")
        branch_counts = pd.Series(
            [student["branch"] for student in preview_students]
        ).value_counts().rename_axis("Branch").reset_index(name="Students")
        st.dataframe(branch_counts, use_container_width=True, hide_index=True)
    except ValueError as exc:
        st.error(str(exc))
        preview_students = None
else:
    preview_students = None
    st.info("Upload one CSV containing all students from the department.")
    st.caption("CSV format: roll_no, name, branch")

st.divider()
st.header("2. Configure examination halls")

number_of_halls = st.number_input(
    "Number of examination halls",
    min_value=1,
    max_value=20,
    value=2,
    step=1,
)

hall_configs = []
hall_columns = st.columns(2)
for hall_index in range(int(number_of_halls)):
    with hall_columns[hall_index % 2]:
        with st.container(border=True):
            st.subheader(f"Hall {hall_index + 1}")
            hall_rows = st.number_input(
                f"Number of rows — Hall {hall_index + 1}",
                min_value=1,
                max_value=30,
                value=5,
                step=1,
                key=f"rows_{hall_index}",
            )
            seats_per_row = st.number_input(
                f"Seats per row — Hall {hall_index + 1}",
                min_value=1,
                max_value=20,
                value=10,
                step=1,
                key=f"cols_{hall_index}",
            )
            capacity = int(hall_rows) * int(seats_per_row)
            st.metric(f"Hall {hall_index + 1} capacity", capacity, "seats")
            hall_configs.append({
                "name": f"Hall {hall_index + 1}",
                "rows": int(hall_rows),
                "cols": int(seats_per_row),
                "capacity": capacity,
            })

total_capacity = sum(hall["capacity"] for hall in hall_configs)
left, right = st.columns(2)
left.metric("Total available seats", total_capacity)
if preview_students is not None:
    right.metric("Students uploaded", len(preview_students))
    if total_capacity >= len(preview_students):
        st.success(
            f"Capacity check passed: {total_capacity - len(preview_students)} "
            "seat(s) will remain empty."
        )
    else:
        st.error(
            f"Insufficient capacity: add {len(preview_students) - total_capacity} "
            "more seat(s) before generating the plan."
        )

seed = st.number_input(
    "Arrangement seed",
    min_value=0,
    max_value=2_000_000_000,
    value=1,
    step=1,
    help="Keep the same seed and settings to reproduce the same allocation.",
)

generate = st.button(
    "Generate department seating plan",
    type="primary",
    use_container_width=True,
    disabled=(preview_students is None or total_capacity < (
        len(preview_students) if preview_students is not None else 0
    )),
)

# --------------------------- GENERATE ALL HALLS ---------------------------
if generate:
    try:
        # Re-parse the uploaded file at generation time.
        uploaded_file.seek(0)
        students = parse_students(uploaded_file)
        hall_capacities = [hall["capacity"] for hall in hall_configs]
        distributed = distribute_students(students, hall_capacities, seed=int(seed))

        generated_results = []
        failed_halls = []

        with st.spinner("Generating and validating seating plans for all halls..."):
            for index, hall in enumerate(hall_configs):
                hall_students = distributed[index]
                hall_seed = int(seed) + index

                grid = build_seating(
                    hall_students,
                    hall["rows"],
                    hall["cols"],
                    tries=500,
                    seed=hall_seed,
                )

                if grid is None:
                    failed_halls.append(hall["name"])
                    continue

                conflicts = find_conflicts(grid)
                if conflicts:
                    failed_halls.append(hall["name"])
                    continue

                generated_results.append({
                    **hall,
                    "students": hall_students,
                    "grid": grid,
                    "conflicts": conflicts,
                })

        if failed_halls:
            st.session_state.pop("examgrid_results", None)
            st.error(
                "A valid arrangement could not be found for: "
                + ", ".join(failed_halls)
                + ". The current algorithm uses randomized attempts and may fail "
                  "even when a valid arrangement exists. Try changing the hall "
                  "dimensions or arrangement seed."
            )
        else:
            allocated_rolls = [
                student["roll_no"]
                for result in generated_results
                for student in result["students"]
            ]
            original_rolls = [student["roll_no"] for student in students]

            if (
                len(allocated_rolls) != len(original_rolls)
                or set(allocated_rolls) != set(original_rolls)
            ):
                st.session_state.pop("examgrid_results", None)
                st.error("Allocation verification failed: student records do not match.")
            else:
                st.session_state["examgrid_results"] = generated_results
                st.success(
                    f"Successfully generated and validated seating plans for "
                    f"{len(generated_results)} hall(s)."
                )
    except (ValueError, KeyError, TypeError) as exc:
        st.error(str(exc))


# --------------------------- DISPLAY RESULTS ---------------------------
results = st.session_state.get("examgrid_results")

if results:
    st.divider()
    st.header("3. Department seating results")

    total_students = sum(len(result["students"]) for result in results)
    total_seats = sum(result["capacity"] for result in results)
    metrics = st.columns(4)
    metrics[0].metric("Students allocated", total_students)
    metrics[1].metric("Halls used", len(results))
    metrics[2].metric("Total capacity", total_seats)
    metrics[3].metric("Vacant seats", total_seats - total_students)

    all_export_rows = []
    for result in results:
        all_export_rows.extend(grid_to_rows(result["grid"], result["name"]))

    st.subheader("Hall-wise summary")
    summary = pd.DataFrame([
        {
            "Hall": result["name"],
            "Students allocated": len(result["students"]),
            "Capacity": result["capacity"],
            "Vacant seats": result["capacity"] - len(result["students"]),
            "Layout": f"{result['rows']} rows × {result['cols']} seats",
            "Validation": "Passed",
        }
        for result in results
    ])
    st.dataframe(summary, use_container_width=True, hide_index=True)

    st.download_button(
        "Download combined department seating list (CSV)",
        data=make_csv_download(all_export_rows),
        file_name="examgrid_department_seating.csv",
        mime="text/csv",
        type="primary",
    )

    st.subheader("Individual hall seating charts")
    tabs = st.tabs([result["name"] for result in results])
    for tab, result in zip(tabs, results):
        with tab:
            st.write(
                f"**{len(result['students'])} students** · "
                f"{result['rows']} rows × {result['cols']} seats"
            )
            st.success("Validation passed: no same-branch students are directly adjacent.")
            render_seating_chart(result["grid"])

            hall_export_rows = grid_to_rows(result["grid"], result["name"])
            st.download_button(
                f"Download {result['name']} seating list",
                data=make_csv_download(hall_export_rows),
                file_name=f"examgrid_{result['name'].lower().replace(' ', '_')}.csv",
                mime="text/csv",
                key=f"download_{result['name']}",
            )

    st.subheader("Find a student's hall and seat")
    search_roll = st.text_input("Enter student roll number").strip()
    if search_roll:
        matches = []
        for result in results:
            for row_index, row in enumerate(result["grid"], start=1):
                for col_index, student in enumerate(row, start=1):
                    if student and student["roll_no"].casefold() == search_roll.casefold():
                        matches.append({
                            "Name": student["name"],
                            "Roll number": student["roll_no"],
                            "Branch": student["branch"],
                            "Hall": result["name"],
                            "Seat": f"R{row_index}-S{col_index}",
                        })
        if matches:
            st.dataframe(pd.DataFrame(matches), use_container_width=True, hide_index=True)
        else:
            st.warning("No student found with that roll number.")

st.divider()
st.caption(
    "ExamGrid by GridMinds · Smart examination seating arrangement. "
    "Same-branch adjacency is checked horizontally and vertically; diagonals are not checked."
)

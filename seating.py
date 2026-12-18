"""
Exam Seating Arranger
=====================
Places students in an exam hall so that no two students from the SAME
branch sit next to each other (left, right, in front, or behind).

This file uses only Python's built-in tools, so nothing needs to be installed.

How to run:
    python seating.py
    python seating.py --input students.csv --rows 4 --cols 6
"""

import argparse
import csv
import os
import random
from collections import defaultdict


# ----------------------------------------------------------------------
# STEP 1: Read the students from a CSV file
# ----------------------------------------------------------------------
def load_students(csv_path):
    """Read the student list. Each row becomes one dictionary.

    Example result: [{"roll_no": "24CSE01", "name": "Aarav", "branch": "CSE"}, ...]
    """
    students = []
    with open(csv_path, newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):  # the first line of the file holds the column names
            students.append({
                "roll_no": row["roll_no"].strip(),
                "name": row["name"].strip(),
                "branch": row["branch"].strip().upper(),  # so "cse" and "CSE" count as the same
            })
    return students


# ----------------------------------------------------------------------
# STEP 2: Sort the students into piles, one pile per branch
# ----------------------------------------------------------------------
def group_by_branch(students):
    """Return a dictionary: branch name -> list of students from that branch."""
    piles = defaultdict(list)
    for student in students:
        piles[student["branch"]].append(student)
    return dict(piles)


# ----------------------------------------------------------------------
# STEP 3: One attempt to fill the hall
# ----------------------------------------------------------------------
def try_to_fill_hall(piles, rows, cols, rng):
    """Make one attempt at a seating plan.

    Seats are filled one by one, left to right, row by row.
    For each seat we pick a student whose branch is different from:
      - the student on the seat to the left, and
      - the student on the seat above.
    If no such student exists, this attempt fails and we return None.
    """
    # Copy the piles so that a failed attempt does not change the originals.
    waiting = {branch: list(group) for branch, group in piles.items()}
    for group in waiting.values():
        rng.shuffle(group)  # random order means a different plan on each attempt

    grid = [[None] * cols for _ in range(rows)]  # an empty hall; None means "no student here"
    students_left = sum(len(group) for group in waiting.values())

    for r in range(rows):
        for c in range(cols):
            if students_left == 0:
                break  # everyone is seated; the remaining seats stay empty

            # Find the branches we are NOT allowed to use for this seat.
            not_allowed = set()
            if c > 0 and grid[r][c - 1] is not None:      # the seat on the left
                not_allowed.add(grid[r][c - 1]["branch"])
            if r > 0 and grid[r - 1][c] is not None:      # the seat above
                not_allowed.add(grid[r - 1][c]["branch"])

            # Branches that still have students waiting and are allowed here.
            options = [b for b, group in waiting.items() if group and b not in not_allowed]
            if not options:
                return None  # stuck: this attempt does not work

            # Choose the branch with the most students still waiting.
            # This stops one big branch from being left over at the end.
            most_waiting = max(len(waiting[b]) for b in options)
            best_options = [b for b in options if len(waiting[b]) == most_waiting]
            chosen = rng.choice(best_options)  # pick randomly if there is a tie

            grid[r][c] = waiting[chosen].pop()  # take one student and seat them
            students_left -= 1

    return grid


# ----------------------------------------------------------------------
# STEP 4: Try many times until a valid plan is found
# ----------------------------------------------------------------------
def build_seating(students, rows, cols, tries=500, seed=None):
    """Return a seating grid, or None if no plan was found after `tries` attempts."""
    seats = rows * cols
    if len(students) > seats:
        raise ValueError(
            f"{len(students)} students do not fit: the hall has only {seats} seats."
        )

    piles = group_by_branch(students)
    rng = random.Random(seed)  # the same seed number always gives the same plan
    for _ in range(tries):
        grid = try_to_fill_hall(piles, rows, cols, rng)
        if grid is not None:
            return grid
    return None


# ----------------------------------------------------------------------
# STEP 5: Check the plan (like checking your own homework)
# ----------------------------------------------------------------------
def find_conflicts(grid):
    """Return a list of problems. An empty list means the plan is correct."""
    rows, cols = len(grid), len(grid[0])
    problems = []
    for r in range(rows):
        for c in range(cols):
            here = grid[r][c]
            if here is None:
                continue
            # Look only at the seat on the RIGHT and the seat BELOW.
            # This checks every pair of neighbours exactly once.
            for nr, nc in [(r, c + 1), (r + 1, c)]:
                if nr < rows and nc < cols:
                    there = grid[nr][nc]
                    if there is not None and there["branch"] == here["branch"]:
                        problems.append(
                            f"{here['roll_no']} and {there['roll_no']} are both {here['branch']}"
                        )
    return problems


# ----------------------------------------------------------------------
# STEP 6: Show and save the plan
# ----------------------------------------------------------------------
def chart_text(grid):
    """Build the hall as text, so it can be printed or saved."""
    cell_width = 14
    lines = ["          FRONT OF HALL (BLACKBOARD)", ""]
    for r, row in enumerate(grid, start=1):
        cells = []
        for student in row:
            if student is None:
                label = "(empty)"
            else:
                label = f"{student['roll_no']} {student['branch']}"
            cells.append(label.center(cell_width))
        lines.append(f"Row {r:>2} |" + "|".join(cells) + "|")
    return "\n".join(lines) + "\n"


def save_seating_list(grid, csv_path):
    """Save one row per seat in a CSV file. It opens in Excel or Google Sheets."""
    with open(csv_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["seat", "row", "column", "roll_no", "name", "branch"])
        for r, row in enumerate(grid, start=1):
            for c, student in enumerate(row, start=1):
                seat = f"R{r}-S{c}"
                if student is None:
                    writer.writerow([seat, r, c, "", "(empty)", ""])
                else:
                    writer.writerow([seat, r, c, student["roll_no"],
                                     student["name"], student["branch"]])


# ----------------------------------------------------------------------
# The main program: connects all the steps above
# ----------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Arrange students so that no two from the same branch sit side by side."
    )
    parser.add_argument("--input", default="students.csv",
                        help="CSV file with the columns roll_no, name, branch")
    parser.add_argument("--rows", type=int, default=4,
                        help="number of rows of benches in the hall")
    parser.add_argument("--cols", type=int, default=6,
                        help="number of seats in each row")
    parser.add_argument("--output", default="output",
                        help="folder where the results are saved")
    parser.add_argument("--seed", type=int, default=None,
                        help="optional number; the same number gives the same seating")
    args = parser.parse_args()

    students = load_students(args.input)
    print(f"Loaded {len(students)} students from {args.input}")

    try:
        grid = build_seating(students, args.rows, args.cols, seed=args.seed)
    except ValueError as error:
        print(error)
        return

    if grid is None:
        print("No valid seating found. Try a bigger hall (more rows or columns), "
              "or check whether one branch has too many students for this hall.")
        return

    problems = find_conflicts(grid)
    if problems:
        print("Problems found:")
        for problem in problems:
            print("  -", problem)
        return

    text = chart_text(grid)
    print(text)
    print("Check passed: no two students from the same branch sit next to each other.")

    os.makedirs(args.output, exist_ok=True)
    save_seating_list(grid, os.path.join(args.output, "seating_list.csv"))
    with open(os.path.join(args.output, "seating_chart.txt"), "w", encoding="utf-8") as file:
        file.write(text)
    print(f"Saved seating_list.csv and seating_chart.txt in the folder '{args.output}'")


if __name__ == "__main__":
    main()

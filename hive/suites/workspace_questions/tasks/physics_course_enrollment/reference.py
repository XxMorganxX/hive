"""Reference answer for physics_course_enrollment: run with the task's files/ tree as the working directory.

Per registrar/README.md the department comes from courses.csv, not the course-code prefix; count
distinct Fall 2026 students with at least one enrollment in a Physics-department course.
"""

import csv

with open("registrar/courses.csv", newline="", encoding="utf-8") as handle:
    physics = {row["course_code"] for row in csv.DictReader(handle) if row["department"] == "Physics"}

with open("registrar/enrollments.csv", newline="", encoding="utf-8") as handle:
    students = {
        row["student_id"]
        for row in csv.DictReader(handle)
        if row["term"] == "Fall 2026" and row["course_code"] in physics
    }
print(len(students))

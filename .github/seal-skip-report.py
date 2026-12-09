#!/usr/bin/env python3
# Prints a compact test summary and a per-test skip report for the Travis log:
# totals from every surefire TEST-*.xml (JUnit + the Jython python suite report),
# one line per skipped test with its reason (taken from the @Ignore text or the
# python `raise Skipped(...)` / guarding condition in the test source), and the
# python test patterns upstream lists in tests/java/pythonTests.ignore.
# Python 3.5 compatible (Travis xenial).
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY_ROOT = os.path.join(ROOT, "tests", "python")
PY_REPORT = "TEST-jython-test-results.xml"


def java_source(classname):
    rel = classname.replace(".", os.sep) + ".java"
    for base in ("proton-j/src/test/java", "tests/java"):
        path = os.path.join(ROOT, base, rel)
        if os.path.isfile(path):
            return path
    return None


def java_ignore_reason(classname, method):
    path = java_source(classname)
    if not path:
        return "upstream @Ignore"
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    simple = classname.split(".")[-1]
    pattern = r"(void\s+{}\s*\(|class\s+{}\b)".format(re.escape(method), re.escape(simple))
    for idx, line in enumerate(lines):
        if re.search(pattern, line):
            for back in range(idx - 1, max(idx - 6, -1), -1):
                match = re.search(r'@Ignore(?:\("(.*)"\))?', lines[back])
                if match and match.group(1):
                    return "upstream @Ignore: " + match.group(1)
    for line in lines:
        if line.startswith("@Ignore"):
            return "upstream class-level @Ignore (IDE-only runner; the python suite runs via JythonTest)"
    return "upstream @Ignore"


def python_skip_reason(module, method):
    path = os.path.join(PY_ROOT, module.rsplit(".", 1)[0].replace(".", os.sep) + ".py")
    if not os.path.isfile(path):
        return "raise Skipped"
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    start = None
    for idx, line in enumerate(lines):
        if re.match(r"\s*def\s+{}\s*\(".format(re.escape(method)), line):
            start = idx
            break
    if start is None:
        return "raise Skipped"
    for idx in range(start + 1, min(start + 40, len(lines))):
        if re.match(r"\s*def\s+", lines[idx]):
            break
        match = re.search(r"Skipped\((.*)\)", lines[idx])
        if match:
            msg = match.group(1).strip().strip("'\"")
            guard = ""
            for back in range(idx - 1, start, -1):
                if re.match(r"\s*if\s+", lines[back]):
                    guard = lines[back].strip()
                    break
            if msg:
                return "upstream raise Skipped: " + msg
            return "upstream raise Skipped() under `{}` (not applicable to Proton-J/Jython)".format(guard)
    return "raise Skipped"


def main():
    junit = {"tests": 0, "failures": 0, "skipped": 0}
    python = {"tests": 0, "failures": 0, "skipped": 0}
    skipped = []
    pattern = os.path.join(ROOT, "**", "target", "surefire-reports", "TEST-*.xml")
    for report in sorted(glob.glob(pattern, recursive=True)):
        root = ET.parse(report).getroot()
        is_python = os.path.basename(report) == PY_REPORT
        bucket = python if is_python else junit
        for case in root.iter("testcase"):
            cls, name = case.get("classname", ""), case.get("name", "")
            bucket["tests"] += 1
            if case.find("failure") is not None or case.find("error") is not None:
                bucket["failures"] += 1
            skip = case.find("skipped")
            if skip is not None:
                bucket["skipped"] += 1
                if is_python:
                    reason = python_skip_reason(cls, name)
                elif skip.get("message"):
                    reason = "upstream @Ignore: " + skip.get("message")
                else:
                    reason = java_ignore_reason(cls, name)
                skipped.append("SKIPPED {}.{} -- {}".format(cls, name, reason))
    print("========== seal test summary ==========")
    for line in skipped:
        print(line)
    ignore_file = os.path.join(ROOT, "tests", "java", "pythonTests.ignore")
    if os.path.isfile(ignore_file):
        with open(ignore_file, encoding="utf-8") as fh:
            for entry in fh.read().split():
                print("NOT-RUN python pattern {} -- listed in upstream tests/java/pythonTests.ignore".format(entry))
    passed_junit = junit["tests"] - junit["failures"] - junit["skipped"]
    passed_py = python["tests"] - python["failures"] - python["skipped"]
    print("JUnit totals: {} tests, {} passed, {} failed, {} skipped".format(
        junit["tests"], passed_junit, junit["failures"], junit["skipped"]))
    print("Jython python-suite totals: {} tests, {} passed, {} failed, {} skipped".format(
        python["tests"], passed_py, python["failures"], python["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

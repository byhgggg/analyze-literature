"""Check a proposed selection of estimates for reuse of named source inputs."""
import argparse
import re
import sys


ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def parse_candidates(specs):
    candidates = {}
    for spec in specs:
        name, sep, value = spec.partition("=")
        if not sep or not ALIAS.fullmatch(name):
            raise ValueError(f"Expected estimate=input1,input2 in {spec!r}")
        if name in candidates:
            raise ValueError(f"Repeated estimate definition: {name}")
        inputs = value.split(",")
        if any(item != "?" and not ALIAS.fullmatch(item) for item in inputs):
            raise ValueError(f"Invalid source input in {spec!r}. Use '?' for unknown inputs.")
        if len(inputs) != len(set(inputs)):
            raise ValueError(f"Repeated input in {spec!r}")
        candidates[name] = inputs
    return candidates


def check_selection(candidates, selected, expected=None):
    if not selected:
        if expected == 0:
            return "0 selected. Document why each candidate was excluded for this target."
        raise ValueError("Empty selection: 0 selected. Confirm an intentional empty set with --expect 0.")
    if len(selected) != len(set(selected)):
        raise ValueError("An estimate was selected more than once")
    owners = {}
    unknown = []
    for name in selected:
        if name not in candidates:
            raise ValueError(f"Unknown estimate: {name}")
        for item in candidates[name]:
            if item == "?":
                unknown.append(name)
            else:
                owners.setdefault(item, []).append(name)
    shared = [f"{item} ({', '.join(names)})" for item, names in owners.items() if len(names) > 1]
    if shared:
        raise ValueError("Shared listed inputs: " + ", ".join(shared))
    if unknown and len(selected) > 1:
        raise ValueError("Cannot verify this selection. Unknown inputs for " + ", ".join(unknown))
    count = f"{len(selected)} selected ({', '.join(selected)})"
    if expected is not None and len(selected) != expected:
        raise ValueError(f"Count mismatch: {count}, expected {expected} from the answer.")
    finding = "Unknown inputs." if unknown else "No shared listed inputs."
    return f"{count}. {finding} Correlations must be assessed separately."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidates", metavar="ESTIMATE=INPUTS", nargs="+",
                        help="comma-separated source aliases, using '?' for unverified inputs")
    parser.add_argument("--use", metavar="ESTIMATE", nargs="*", required=True,
                        help="estimates proposed for the final count")
    parser.add_argument("--expect", metavar="N", type=int, help="count stated in the drafted answer")
    args = parser.parse_args()
    try:
        print(check_selection(parse_candidates(args.candidates), args.use, args.expect))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

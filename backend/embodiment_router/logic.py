"""Capability-driven configuration search and deterministic constraint checks."""
from itertools import product
from math import prod
from uuid import uuid4

from .models import Check, Configuration, Evidence, Overrides, TaskSpec, Validation
from .profiles import AssemblyProfile, VALIDATORS

MAX_MODULES = 16
MAX_CANDIDATES = 65_536
MAX_PROFILES = 4


def task_with_overrides(task: dict, overrides: Overrides | None) -> TaskSpec:
    values = dict(task)
    if overrides:
        values.update(overrides.model_dump(exclude_none=True))
    return TaskSpec.model_validate(values)


def assess(module_ids: list[str], task: TaskSpec, budget: float, modules: dict[str, dict],
           provides: dict[str, set[str]], requires: dict[str, set[str]],
           conflicts: set[frozenset[str]], profile: AssemblyProfile,
           member_ids: set[str]) -> tuple[Validation, Configuration, list[Evidence]]:
    checks: list[Check] = []

    def check(code: str, passed: bool, actual, limit, message: str, ids: list[str] | None = None):
        checks.append(Check(code=code, passed=passed, actual=actual, limit=limit,
                            message=message, module_ids=ids or []))

    known_ids = [mid for mid in module_ids if mid in modules]
    chosen = [modules[mid] for mid in known_ids]
    chosen_by_kind: dict[str, list[dict]] = {}
    for module in chosen:
        chosen_by_kind.setdefault(module["kind"], []).append(module)
    unknown = [mid for mid in module_ids if mid not in modules]
    check("known_modules", not unknown, unknown, [], "All module IDs must exist", unknown)
    duplicates = sorted({mid for mid in module_ids if module_ids.count(mid) > 1})
    check("unique_modules", not duplicates, duplicates, [], "Module IDs must be unique", duplicates)
    nonmembers = sorted(set(known_ids) - member_ids)
    check("profile_membership", not nonmembers, nonmembers, profile.id,
          "Selected modules must belong to the assembly profile", nonmembers)
    unavailable = [m["id"] for m in chosen if not m.get("available", True)]
    check("availability", not unavailable, unavailable, [], "Selected modules must be available", unavailable)

    caps = set().union(*(provides.get(mid, set()) for mid in known_ids)) if known_ids else set()
    needed = set(task.required_capabilities)
    needed.update(*(requires.get(mid, set()) for mid in known_ids))
    missing = sorted(needed - caps)
    check("capabilities", not missing, sorted(caps), sorted(needed),
          f"Missing capabilities: {', '.join(missing) if missing else 'none'}")
    evidence = [Evidence(capability_id=cid, module_ids=sorted(mid for mid in known_ids if cid in provides.get(mid, set())))
                for cid in sorted(needed)]

    exposed = set().union(*(set(m.get("interfaces", [])) for m in chosen)) if chosen else set()
    required_interfaces = set().union(*(set(m.get("requires_interfaces", [])) for m in chosen)) if chosen else set()
    missing_interfaces = sorted(required_interfaces - exposed)
    check("interfaces", not missing_interfaces, sorted(exposed), sorted(required_interfaces),
          f"Missing interfaces: {', '.join(missing_interfaces) if missing_interfaces else 'none'}")
    selected = set(known_ids)
    bad_pairs = [sorted(pair) for pair in conflicts if pair <= selected]
    check("conflicts", not bad_pairs, bad_pairs, [], "No conflicting modules may be selected",
          sorted(set().union(*map(set, bad_pairs))) if bad_pairs else [])

    dimensions = VALIDATORS[profile.validator_id](chosen, chosen_by_kind, task, check, profile)
    total_cost = sum(float(m.get("cost", 0)) for m in chosen)
    check("budget", total_cost <= budget, total_cost, budget, "Total module cost must fit budget",
          [m["id"] for m in chosen])

    config = Configuration(id="", profile_id=profile.id, profile_version=profile.version,
                           module_ids=module_ids, modules=chosen, total_cost=total_cost,
                           **dimensions)
    return Validation(valid=all(item.passed for item in checks), checks=checks), config, evidence


def search(task: TaskSpec, budget: float, modules: dict[str, dict], provides: dict[str, set[str]],
           requires: dict[str, set[str]], conflicts: set[frozenset[str]],
           profiles: list[tuple[AssemblyProfile, set[str]]]
           ) -> tuple[Validation, Configuration | None, list[Evidence], int, AssemblyProfile,
                      Configuration | None]:
    if not profiles or len(profiles) > MAX_PROFILES:
        raise ValueError(f"Assembly profile count must be between 1 and {MAX_PROFILES}")
    best = None
    best_invalid = None
    evaluated = 0
    combinations = 0
    for profile, member_ids in profiles:
        if len(member_ids) > MAX_MODULES:
            raise ValueError(f"Profile {profile.id} has {len(member_ids)} modules; limit is {MAX_MODULES}")
        groups = []
        for slot in profile.slots:
            ids = sorted(mid for mid in member_ids if mid in modules and modules[mid]["kind"] == slot.kind)
            groups.append(ids if slot.min_count else [None, *ids])
        combinations += prod(map(len, groups))
        if combinations > MAX_CANDIDATES:
            raise ValueError("Total profile candidate search limit exceeded")
        for combination in product(*groups):
            ids = [mid for mid in combination if mid is not None]
            if not ids:
                continue
            covered = set().union(*(provides.get(mid, set()) for mid in ids))
            if not set(task.required_capabilities) <= covered:
                continue
            evaluated += 1
            result = assess(ids, task, budget, modules, provides, requires, conflicts,
                            profile, member_ids)
            validation, config, evidence = result
            if validation.valid:
                rank = (config.total_cost, config.total_mass_kg, profile.id, tuple(ids))
                if best is None or rank < best[0]:
                    best = (rank, result, profile)
            else:
                failed = sum(not c.passed for c in validation.checks)
                rank = (failed, config.total_cost, profile.id, tuple(ids))
                if best_invalid is None or rank < best_invalid[0]:
                    best_invalid = (rank, result, profile)
    if best:
        validation, config, evidence = best[1]
        config.id = str(uuid4())
        return validation, config, evidence, evaluated, best[2], None
    if best_invalid:
        validation, rejected, evidence = best_invalid[1]
        return validation, None, evidence, evaluated, best_invalid[2], rejected
    # Requirements have no candidate provider; provide a concrete failed coverage check.
    profile, member_ids = profiles[0]
    validation, _, evidence = assess([], task, budget, modules, provides, requires, conflicts,
                                     profile, member_ids)
    return validation, None, evidence, evaluated, profile, None

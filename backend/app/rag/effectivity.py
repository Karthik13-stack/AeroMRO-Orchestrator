"""Effectivity (applicability) checks: MSN range, part number, modification status."""
from __future__ import annotations

from typing import Iterable

from ..core.schemas import ApplicabilityCheck


def check_effectivity(eff: dict, msn: int, part_number: str, mods: Iterable[str]) -> ApplicabilityCheck:
    mods = set(mods)
    ranges = eff.get("msn_ranges") or []
    msn_ok = (not ranges) or any(lo <= msn <= hi for lo, hi in ranges)
    pns = eff.get("part_numbers") or []
    pn_ok = (not pns) or part_number in pns
    required, excluded = set(eff.get("mods_required") or []), set(eff.get("mods_excluded") or [])
    mod_ok = required <= mods and not (excluded & mods)
    bits = []
    if not msn_ok:
        bits.append(f"MSN {msn} outside effectivity {ranges}")
    if not pn_ok:
        bits.append(f"part number {part_number} not in {pns}")
    if required - mods:
        bits.append(f"requires modification(s) {sorted(required - mods)} not embodied")
    if excluded & mods:
        bits.append(f"excluded by embodied modification(s) {sorted(excluded & mods)}")
    detail = "; ".join(bits) if bits else (
        f"MSN {msn} in effectivity; part number {part_number} effective; modification status compatible")
    return ApplicabilityCheck(msn_ok=msn_ok, part_number_ok=pn_ok, mod_status_ok=mod_ok,
                              passed=msn_ok and pn_ok and mod_ok, details=detail)

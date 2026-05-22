#!/usr/bin/env python3
"""
manuscript-scan.py
------------------
Deterministic pre-scan for Claude fiction editing skills.
Replaces AI detection of fixed, repeatable patterns with regex/string matching.
AI handles judgment; this script handles finding.

Usage:
  python manuscript-scan.py <file> --mode passive
  python manuscript-scan.py <file> --mode proofread
  python manuscript-scan.py <file> --mode ai-decontamination
  python manuscript-scan.py <file> --mode all

Output: annotated hit list with line numbers, match type, and matched text.
"""

import re
import sys
import argparse
from pathlib import Path


# ---------------------------------------------------------------------------
# PASSIVE VOICE PATTERNS
# ---------------------------------------------------------------------------

PASSIVE_PATTERNS = [
    # Core be + past participle
    (r'\b(is|are|was|were|be|been|being|am)\s+(\w+(?:ed|en))\b',
     "passive construction"),
    # Irregular past participles that don't end in -ed/-en
    (r'\b(is|are|was|were|been)\s+(made|done|given|seen|known|found|kept|'
     r'held|left|taken|told|shown|written|spoken|broken|chosen|driven|'
     r'fallen|forgotten|gone|grown|run|stood|worn|thought|brought|'
     r'built|bought|caught|felt|heard|lost|meant|met|paid|said|sent|'
     r'set|shut|slept|spent|stood|taught|understood|won|would have been)\b',
     "passive (irregular verb)"),
    # Had been + past participle
    (r'\bhad\s+been\s+\w+(?:ed|en)\b', "passive (past perfect)"),
    (r'\bhad\s+been\s+(made|done|given|seen|known|found|kept|held|left|'
     r'taken|told|shown|written|spoken|broken|chosen)\b',
     "passive (past perfect, irregular)"),
    # Will/would/could/should be + past participle
    (r'\b(will|would|could|should|might|must)\s+be\s+\w+(?:ed|en)\b',
     "passive (modal)"),
    # Get-passive
    (r'\b(get|gets|got|gotten)\s+\w+(?:ed|en)\b',
     "get-passive (review intent)"),
]

# Patterns that almost always indicate intentional passive — flag but mark KEEP
INTENTIONAL_PASSIVE_SIGNALS = [
    r'\bwas born\b',
    r'\bwere born\b',
    r'\bwas killed\b',         # victim focus is intentional
    r'\bwas murdered\b',
    r'\bwas arrested\b',
    r'\bhad been abandoned\b',
]


# ---------------------------------------------------------------------------
# PROOFREAD PATTERNS
# ---------------------------------------------------------------------------

PROOFREAD_PATTERNS = [
    # Doubled words
    (r'\b(\w{2,})\s+\1\b', "doubled word"),
    # Double spaces (not at line start)
    (r'(?<!\n)  +', "double space"),
    # Tense slip: simple present verb in past-tense prose (heuristic: "she runs/he walks" mid-paragraph)
    # Catches 3rd-person singular present: walks, runs, says, tells, asks, looks, turns, moves, smiles
    (r'\b(she|he|it)\s+(walks|runs|says|tells|asks|looks|turns|moves|smiles|'
     r'steps|reaches|stands|sits|opens|closes|pushes|pulls|grabs|holds|drops|'
     r'speaks|laughs|cries|sighs|nods|shakes|points|waves|stares|watches|'
     r'pauses|waits|starts|stops|tries|fails|leaves|stays|comes|goes)\b',
     "possible tense slip (present tense verb)"),
    # Stray lowercase 'i' (not preceded by capital or part of a word)
    (r'(?<![A-Za-z]) i (?![A-Za-z])', "stray lowercase 'i'"),
    # Sentence-ending double punctuation
    (r'[.!?]{2,}', "double end punctuation"),
    # Missing space after period (catches "word.Word")
    (r'[a-z]\.[A-Z]', "missing space after period"),
    # Unclosed quotes heuristic: odd number of double quotes on a line
    # (handled in post-processing, not regex)
    # Common wrong-word pairs
    (r'\bform\s+the\b', "possible 'from the' → 'form the'?"),
    (r'\bour\s+of\b', "possible 'out of' → 'our of'?"),
    (r'\bbare\s+(?:in\s+mind|with)\b', "possible 'bear' → 'bare'?"),
    (r'\bpeak\s+(?:my|her|his|their|your)\s+interest', "possible 'pique' → 'peak'?"),
    (r'\bphased\s+(?:by|him|her|them|it|me|you)\b', "possible 'fazed' → 'phased'?"),
    (r'\bcould\s+of\b', "should be 'could have'"),
    (r'\bwould\s+of\b', "should be 'would have'"),
    (r'\bshould\s+of\b', "should be 'should have'"),
    (r'\blaying\s+(?:on|in|down|there|here|across|against|beside|next)\b',
     "possible 'lying' → 'laying'?"),
    # its vs it's — flag both directions for review
    (r"\bit's\s+(?:own|a|the|this|that|those|these|his|her|their|our|your)\b",
     "possible 'its' → \"it's\"?"),
]


# ---------------------------------------------------------------------------
# AI-DECONTAMINATION: TIER 1 LITERAL STRINGS (physics violations)
# ---------------------------------------------------------------------------

TIER1_STRINGS = [
    # Law 5 — unearned transformation
    ("until it wasn't",         "T1 — Law 5: fake tension ('until it wasn't')"),
    ("until they weren't",      "T1 — Law 5: fake tension"),
    ("until she wasn't",        "T1 — Law 5: fake tension"),
    ("until he wasn't",         "T1 — Law 5: fake tension"),
    ("until it didn't",         "T1 — Law 5: fake tension"),
    ("until they didn't",       "T1 — Law 5: fake tension"),
    ("until she didn't",        "T1 — Law 5: fake tension"),
    ("until he didn't",         "T1 — Law 5: fake tension"),
    ("until she couldn't",      "T1 — Law 5: fake tension"),
    ("until he couldn't",       "T1 — Law 5: fake tension"),
    # Law 4 — cost-free conflict
    ("Part of her",             "T1 — Law 4: cost-free conflict split"),
    ("Part of him",             "T1 — Law 4: cost-free conflict split"),
    ("despite herself",         "T1 — Law 4: cost-free progress"),
    ("despite himself",         "T1 — Law 4: cost-free progress"),
    ("she hated how much she",  "T1 — Laws 4+5: axis state named, not earned"),
    ("he hated how much he",    "T1 — Laws 4+5: axis state named, not earned"),
    ("everything she shouldn't want",  "T1 — Laws 4+5"),
    ("everything he shouldn't want",   "T1 — Laws 4+5"),
    # Law 2 — POV cheating
    ("unreadable expression",   "T1 — Law 2: POV cheat ('unreadable')"),
    ("inscrutable gaze",        "T1 — Law 2: POV cheat"),
    ("unreadable face",         "T1 — Law 2: POV cheat"),
    ("Something in his eyes",   "T1 — Law 2: POV cheat ('something in eyes')"),
    ("Something in her eyes",   "T1 — Law 2: POV cheat"),
    ("something in his eyes",   "T1 — Law 2: POV cheat"),
    ("something in her eyes",   "T1 — Law 2: POV cheat"),
    ("What she didn't know was","T1 — Law 2: omniscient intrusion"),
    ("What he didn't know was", "T1 — Law 2: omniscient intrusion"),
    ("If only she had known",   "T1 — Law 2: omniscient intrusion"),
    ("If only he had known",    "T1 — Law 2: omniscient intrusion"),
    # Law 5 — placeholder prose
    ("her heart did something complicated", "T1 — Law 5: placeholder prose"),
    ("his heart did something complicated", "T1 — Law 5: placeholder prose"),
    # Law 1 — inert opening (caught as 'Something shifted' anywhere)
    ("Something shifted",       "T1 — Law 5: unearned transformation"),
    ("something shifted",       "T1 — Law 5: unearned transformation"),
]

# Regex-based Tier 1 patterns
TIER1_PATTERNS = [
    # "X until it/she/he wasn't/didn't/couldn't" catch-all
    (r'\buntil (it|she|he|they) (wasn\'t|weren\'t|didn\'t|couldn\'t|wouldn\'t)\b',
     "T1 — Law 5: fake tension construction"),
    # Abstract emotion as grammatical subject
    (r'\b(Guilt|Hope|Grief|Fear|Panic|Anger|Shame|Joy|Sadness|Regret|Longing|'
     r'Jealousy|Envy|Relief|Dread|Despair|Anxiety|Excitement)\s+'
     r'(settled|flickered|rolled|clawed|washed|surged|rose|flooded|crashed|'
     r'pooled|coiled|twisted|bloomed|spread|burned|ached|gnawed|crept)\b',
     "T1 — Law 5: abstract emotion as grammatical subject"),
]


# ---------------------------------------------------------------------------
# AI-DECONTAMINATION: TIER 2 LITERAL STRINGS (prose tics)
# ---------------------------------------------------------------------------

TIER2_STRINGS = [
    # Structural constructions
    ("Not X, but",              "T2 — 'Not X, but Y' construction"),
    ("not quite",               "T2 — hedging construction"),
    ("In that moment",          "T2 — temporal padding before realization"),
    ("in that moment",          "T2 — temporal padding"),
    ("Despite everything",      "T2 — lazy pivot; write the friction"),
    ("despite everything",      "T2 — lazy pivot"),
    ("Somehow,",                "T2 — causation dodge"),
    ("somehow,",                "T2 — causation dodge"),
    ("somehow she",             "T2 — causation dodge"),
    ("somehow he",              "T2 — causation dodge"),
    ("more than she cared to admit",  "T2 — hedging; refuses to commit to emotion"),
    ("more than he cared to admit",   "T2 — hedging"),
    ("more than it should have",      "T2 — hedging"),
    ("more than was probably",        "T2 — hedging"),
    # Introspection ghosts
    ("hadn't realized she'd been holding her breath", "T2 — introspection ghost"),
    ("hadn't realized he'd been holding his breath",  "T2 — introspection ghost"),
    ("let out a breath she didn't know she was holding", "T2 — introspection ghost (near-zero tolerance)"),
    ("let out a breath he didn't know he was holding",   "T2 — introspection ghost (near-zero tolerance)"),
    ("didn't know what to say", "T2 — introspection ghost; write what they do instead"),
    ("For reasons she couldn't explain", "T2 — causation dodge"),
    ("For reasons he couldn't explain",  "T2 — causation dodge"),
    ("couldn't help but",       "T2 — shields character from their own action"),
    ("couldn't help herself",   "T2 — shields character from their own action"),
    ("couldn't help himself",   "T2 — shields character from their own action"),
    ("Maybe, just maybe",       "T2 — hedged-epiphany construction"),
    # Atmospheric padding
    ("The silence stretched",   "T2 — atmospheric padding"),
    ("silence stretched between them", "T2 — atmospheric padding"),
    ("For a moment, neither of them spoke", "T2 — pre-beat padding"),
    ("The air felt thick",      "T2 — vague field-atmosphere tell"),
    ("the room felt smaller",   "T2 — vague field-atmosphere tell"),
    # Sensory defaults
    ("smell of ozone",          "T2 — AI sensory default"),
    ("scent of ozone",          "T2 — AI sensory default"),
    ("petrichor",               "T2 — AI sensory default (always named, never just 'rain')"),
    ("woodsmoke and",           "T2 — AI sensory default"),
    ("warmth spread through her chest", "T2 — AI emotional default"),
    ("warmth spread through his chest", "T2 — AI emotional default"),
    ("something warm settled",  "T2 — AI emotional default"),
    ("the wind whispered",      "T2 — personified nature (AI filler)"),
    # Body language tics (count these — flag at 3+ per chapter)
    ("jaw clenched",            "T2 — body language tic (count)"),
    ("jaw tightened",           "T2 — body language tic (count)"),
    ("muscle ticked",           "T2 — body language tic (count)"),
    ("ran a hand through",      "T2 — body language tic (count)"),
    ("swallowed hard",          "T2 — body language tic (count)"),
    ("swallowed thickly",       "T2 — body language tic (count)"),
    ("schooling her expression","T2 — body language tic (tell, not show)"),
    ("schooling his expression","T2 — body language tic (tell, not show)"),
    ("schooling their expression", "T2 — body language tic"),
    ("schooled her features",   "T2 — body language tic"),
    ("schooled his features",   "T2 — body language tic"),
    # Dialogue defaults
    ("Are you okay",            "T2 — dialogue default (count; flag 2+ per chapter)"),
    ("I'm fine",                "T2 — dialogue default (count)"),
    # Chapter tagline closers
    ("The game had only just begun", "T2 — chapter tagline closer"),
    ("she just didn't know it yet",  "T2 — chapter tagline closer"),
    ("he just didn't know it yet",   "T2 — chapter tagline closer"),
    ("The truth would",         "T2 — possible chapter tagline closer"),
]

# Regex-based Tier 2 patterns
TIER2_PATTERNS = [
    (r'\bshe realized\b',       "T2 — epiphany cluster (count; flag 2+ per chapter)"),
    (r'\bhe realized\b',        "T2 — epiphany cluster"),
    (r'\bshe understood\b',     "T2 — epiphany cluster"),
    (r'\bhe understood\b',      "T2 — epiphany cluster"),
    (r'\bfor the first time (she|he) (saw|understood|realized|felt|knew)\b',
                                "T2 — epiphany cluster"),
    (r'\ba (wave|surge|flicker|pang|twinge|knot) of\b',
                                "T2 — emotional placeholder (count; flag 3+ per chapter)"),
    (r'\bher (eyes softened|eyes searched|eyes filled|eyes widened|eyes narrowed)\b',
                                "T2 — eyes as emotional proxy"),
    (r'\bhis (eyes softened|eyes searched|eyes filled|eyes widened|eyes narrowed)\b',
                                "T2 — eyes as emotional proxy"),
    (r'\bshe moved with the (efficiency|grace|ease|care|quiet) of someone who\b',
                                "T2 — 'the [noun] of someone who' construction"),
    (r'\bhe moved with the (efficiency|grace|ease|care|quiet) of someone who\b',
                                "T2 — 'the [noun] of someone who' construction"),
    (r'\bthe kind of (silence|pain|tired|anger|fear|love|look|smile) that\b',
                                "T2 — 'the kind of X that Y' atmospheric formula"),
    (r'\bit was the kind of\b', "T2 — 'the kind of X that Y' formula"),
    (r'\bas if (she|he|it|they|the)\b',
                                "T2 — 'as if' atmospheric overuse (count; flag 2+ per chapter)"),
    (r'\bAfter a beat\b|\ba beat of silence\b|\bpause[sd]? a beat\b',
                                "T2 — screenwriting 'beat' bleed"),
    (r'\b(golden|pale morning|soft morning|morning) light (slanted|filtered|streamed|'
     r'spilled|flooded|fell|washed|bathed)\b',
                                "T2 — generic light description (possible inert opening)"),
    (r'\bmoonlight (bathed|washed|filled|flooded|spilled|streamed)\b',
                                "T2 — generic light description"),
    (r'\bshadows? (danced|played|flickered|moved) (on|across|over)\b',
                                "T2 — generic light/shadow description"),
    (r'\bwhispered?,? (she|he|they)\b|\b(she|he|they) whispered\b',
                                "T2 — whisper overuse (count; flag 3+ per chapter)"),
    (r'\bmurmured?,? (she|he|they)\b|\b(she|he|they) murmured\b',
                                "T2 — murmur overuse (count with whisper)"),
]


# ---------------------------------------------------------------------------
# SCANNER ENGINE
# ---------------------------------------------------------------------------

def load_text(filepath: str) -> list[tuple[int, str]]:
    """Returns list of (line_number, line_text) tuples."""
    path = Path(filepath)
    if not path.exists():
        print(f"ERROR: File not found: {filepath}", file=sys.stderr)
        sys.exit(1)
    with open(path, encoding="utf-8", errors="replace") as f:
        return list(enumerate(f.readlines(), start=1))


def scan_string_patterns(lines, patterns, case_sensitive=False):
    """Scan for literal string matches."""
    hits = []
    flags = 0 if case_sensitive else re.IGNORECASE
    for pattern_str, label in patterns:
        regex = re.compile(re.escape(pattern_str), flags)
        for lineno, text in lines:
            for match in regex.finditer(text):
                hits.append({
                    "line": lineno,
                    "type": label,
                    "match": match.group(0),
                    "context": text.rstrip(),
                })
    return hits


def scan_regex_patterns(lines, patterns):
    """Scan using regex patterns."""
    hits = []
    for pattern_str, label in patterns:
        regex = re.compile(pattern_str, re.IGNORECASE)
        for lineno, text in lines:
            for match in regex.finditer(text):
                hits.append({
                    "line": lineno,
                    "type": label,
                    "match": match.group(0),
                    "context": text.rstrip(),
                })
    return hits


def deduplicate(hits):
    """Remove duplicate hits at the same line for the same match."""
    seen = set()
    result = []
    for h in hits:
        key = (h["line"], h["match"].lower(), h["type"])
        if key not in seen:
            seen.add(key)
            result.append(h)
    return sorted(result, key=lambda x: x["line"])


def print_hits(hits, mode_label):
    if not hits:
        print(f"\n[{mode_label}] No hits found.\n")
        return
    print(f"\n{'='*70}")
    print(f"  {mode_label} — {len(hits)} hits")
    print(f"{'='*70}\n")
    current_line = None
    for h in hits:
        if h["line"] != current_line:
            current_line = h["line"]
            print(f"  Line {h['line']:>5}:  {h['context'][:120]}")
        print(f"           ↳ [{h['type']}] matched: \"{h['match']}\"")
    print()


def count_summary(hits):
    """Print a type-level summary for count-based T2 patterns."""
    from collections import Counter
    counts = Counter(h["type"] for h in hits)
    print("\n  COUNT SUMMARY (for threshold-based T2 patterns):")
    for label, count in sorted(counts.items(), key=lambda x: -x[1]):
        print(f"    {count:>4}x  {label}")
    print()


# ---------------------------------------------------------------------------
# MODE RUNNERS
# ---------------------------------------------------------------------------

def run_passive(lines):
    hits = scan_regex_patterns(lines, PASSIVE_PATTERNS)
    # Mark likely-intentional passives
    intentional_regex = [re.compile(p, re.IGNORECASE) for p in INTENTIONAL_PASSIVE_SIGNALS]
    filtered = []
    for h in hits:
        is_intentional = any(r.search(h["context"]) for r in intentional_regex)
        if is_intentional:
            h["type"] += " [LIKELY INTENTIONAL — review]"
        filtered.append(h)
    result = deduplicate(filtered)
    print_hits(result, "PASSIVE VOICE SCAN")
    print(f"  → {len(result)} passive constructions found.")
    print("  → Review each: convert (actor known + passivity unintentional),")
    print("    preserve (actor unknown, object focus, deliberate helplessness),")
    print("    or flag for author.\n")


def run_proofread(lines):
    hits = scan_regex_patterns(lines, PROOFREAD_PATTERNS)
    # Check for lines with odd number of double-quote characters (unclosed quotes)
    for lineno, text in lines:
        stripped = text.strip()
        if stripped.count('"') % 2 != 0 and len(stripped) > 5:
            hits.append({
                "line": lineno,
                "type": "possible unclosed double quote",
                "match": f"{stripped.count('\"')} quote chars on line",
                "context": stripped[:120],
            })
    result = deduplicate(hits)
    print_hits(result, "PROOFREAD MECHANICAL SCAN")
    print(f"  → {len(result)} mechanical issues flagged for review.")
    print("  → These are candidates only. Verify each before correcting.\n")


def run_ai_decontamination(lines):
    t1_hits = scan_string_patterns(lines, TIER1_STRINGS)
    t1_hits += scan_regex_patterns(lines, TIER1_PATTERNS)
    t1_hits = deduplicate(t1_hits)

    t2_hits = scan_string_patterns(lines, TIER2_STRINGS)
    t2_hits += scan_regex_patterns(lines, TIER2_PATTERNS)
    t2_hits = deduplicate(t2_hits)

    print_hits(t1_hits, "TIER 1 — PHYSICS VIOLATIONS (fix or escalate)")
    print_hits(t2_hits, "TIER 2 — PROSE TICS (reduce to ≤1/chapter; author decides what stays)")
    count_summary(t2_hits)

    print(f"  TOTALS:  T1 = {len(t1_hits)}   T2 = {len(t2_hits)}")
    print("  → Hand this list to the AI Decontamination pass.")
    print("  → AI reviews each T1 for fix vs escalation.")
    print("  → AI applies T2 reductions using the tier rules.\n")


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Deterministic pre-scan for Claude fiction editing skills."
    )
    parser.add_argument("file", help="Path to manuscript (.md, .txt, or extracted text)")
    parser.add_argument(
        "--mode",
        choices=["passive", "proofread", "ai-decontamination", "all"],
        default="all",
        help="Which scan to run (default: all)"
    )
    args = parser.parse_args()

    lines = load_text(args.file)
    print(f"\nScanning: {args.file}  ({len(lines)} lines)")

    if args.mode in ("passive", "all"):
        run_passive(lines)
    if args.mode in ("proofread", "all"):
        run_proofread(lines)
    if args.mode in ("ai-decontamination", "all"):
        run_ai_decontamination(lines)


if __name__ == "__main__":
    main()

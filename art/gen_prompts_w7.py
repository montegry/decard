# -*- coding: utf-8 -*-
"""Одноразовый генератор art-промптов батча W7 (subagent 3000–3019, skill 4000–4039)."""
import io, os

STYLE = ("trading card game illustration, consistent art direction, vibrant digital painting, "
         "dark gradient background, space reserved at bottom for name/stats, ornate golden frame, "
         "no text, no letters, vertical 3:4")
COMMON = "soft blue-white common glow"
UNCOMMON = "turquoise uncommon glow"

SUB = [
 (3000, "Prompt Engineer", "a focused craftsman figure carefully assembling a glowing sentence from floating word-shards, ink and light swirling around his hands"),
 (3001, "Web Researcher", "an explorer figure diving through a storm of web pages and hyperlinks, a compass of light in hand"),
 (3002, "Fact Checker", "a stern judge-like figure holding a magnifying lens that reveals truth in gold and falsehoods crumbling to ash"),
 (3003, "Editor", "a precise figure trimming a ribbon of glowing text with luminous scissors, cut fragments dissolving into sparks"),
 (3004, "UX Designer", "a designer figure shaping a floating interface mockup like clay, user-path lines glowing between wireframe blocks"),
 (3005, "Product Manager", "a conductor figure directing floating roadmaps, charts and feature cards with a glowing baton"),
 (3006, "QA Lead", "a vigilant figure scanning marching rows of code-sprites, flagging defective ones with a beam of red light"),
 (3007, "Release Manager", "a harbormaster figure guiding glowing software ships out of a cosmic dock under a constellation of version numbers"),
 (3008, "Incident Responder", "a firefighter figure in high-tech gear charging toward a blazing alarm-rune, hose of coolant-light in hand"),
 (3009, "Log Analyst", "a detective figure reading endless scrolls of log-lines, hidden anomalies lighting up under a lantern of insight"),
 (3010, "Migration Specialist", "a guide figure leading a caravan of data-crates across a glowing bridge between two floating database citadels"),
 (3011, "Integration Builder", "a blacksmith figure welding two massive API-gears together, sparks of handshake-protocols flying"),
 (3012, "Schema Designer", "an architect figure drawing glowing blueprints of tables and relations in mid-air, lines snapping into a lattice"),
 (3013, "Benchmark Runner", "a sprinter figure racing alongside metric-ghosts on a track of numbers, stopwatch of light in hand"),
 (3014, "Cost Analyst", "an accountant figure weighing coins of compute-time on golden scales, invoices floating as paper birds"),
 (3015, "Compliance Officer", "a guardian figure checking documents against a floating wall of regulation-runes, sealing approved ones with a stamp of light"),
 (3016, "Onboarding Guide", "a friendly guide figure holding a lantern, leading a newcomer silhouette along a path of glowing tutorial-steps"),
 (3017, "Ticket Triage", "a sorting officer figure rapidly routing a stream of glowing ticket-cards into labeled portals by urgency"),
 (3018, "DevOps Engineer", "an engineer figure orchestrating pipelines of flowing code-liquid through machinery of containers and gears"),
 (3019, "SRE", "a watchtower keeper figure balancing a spinning system-core on one hand, stability-runes circling the other"),
]

SKILL = [
 (4000, "Memory Management", "an abstract vault of glowing memory-cells, old ones gently dissolving while fresh ones ignite"),
 (4001, "Token Optimization", "an abstract stream of golden tokens being compressed through a crystalline lens into a denser beam"),
 (4002, "Code Review", "an abstract eye of light hovering over flowing code-rivers, impurities flaring red"),
 (4003, "Static Analysis", "an abstract lattice scanning frozen crystal structures of code, fractures highlighted in amber"),
 (4004, "Test Generation", "an abstract forge stamping out rows of glowing test-shields from raw code-metal"),
 (4005, "Refactoring Patterns", "an abstract tangle of knotted light-threads unraveling into elegant parallel braids"),
 (4006, "API Design", "an abstract gateway of interlocking geometric portals, data-streams passing through in perfect order"),
 (4007, "Database Design", "an abstract crystalline archive, tables and indexes forming a self-organizing geometric mandala"),
 (4008, "Git Workflows", "an abstract tree of light with branches merging and splitting, each node a glowing commit-orb"),
 (4009, "CI/CD", "an abstract conveyor of light carrying code-parcels through gates of testing-fire into deployment-portals"),
 (4010, "Docker Mastery", "an abstract fleet of translucent containers sailing in formation on a sea of computation"),
 (4011, "Kubernetes Ops", "an abstract conductor's podium above a swarm of container-lights arranging themselves into a living grid"),
 (4012, "Cloud Architecture", "an abstract sky-city of interlinked cloud-spires, data flowing between them as luminous weather"),
 (4013, "Security Hardening", "an abstract fortress-core being wrapped in layered shields of runic light"),
 (4014, "Penetration Testing", "an abstract phantom-key probing a luminous fortress wall, weak seams glowing where it tests"),
 (4015, "Threat Modeling", "an abstract chessboard of light where shadow-pieces of threats are being mapped before they move"),
 (4016, "Log Analysis", "an abstract river of log-symbols parting to reveal a single golden anomaly"),
 (4017, "Performance Profiling", "an abstract heartbeat-graph of light pulsing through a machine-shaped constellation"),
 (4018, "Load Testing", "an abstract dam of light holding back a rising flood of request-particles"),
 (4019, "Chaos Engineering", "an abstract storm being deliberately released into an orderly light-machine, which adapts and re-knits"),
 (4020, "Documentation", "an abstract open book of light, pages writing themselves into clear glowing diagrams"),
 (4021, "Technical Writing", "an abstract quill of light turning chaotic sparks into ordered lines of meaning"),
 (4022, "UX Writing", "an abstract interface-panel whose words bloom into friendly guiding lights"),
 (4023, "Localization QA", "an abstract globe of text-streams, phrases shifting between scripts as mismatches flash gold"),
 (4024, "Accessibility Audit", "an abstract beam of inclusive light revealing hidden ramps and symbols across a crystalline interface"),
 (4025, "SEO Audit", "an abstract lighthouse beam sweeping a dark ocean of pages, lifting the most relevant ones upward"),
 (4026, "Content Strategy", "an abstract garden of content-seeds arranged into a blooming pattern by a gardener's light"),
 (4027, "Data Cleaning", "an abstract cascade of muddy data-drops passing through a sieve of light, emerging clear"),
 (4028, "Feature Engineering", "an abstract alchemist's crucible distilling raw data-ore into gleaming feature-crystals"),
 (4029, "Model Evaluation", "an abstract arena where candidate model-spirits are weighed on scales of metrics"),
 (4030, "Prompt Optimization", "an abstract spiral of words tightening into a single radiant imperative"),
 (4031, "Chain-of-Thought", "an abstract chain of glowing reasoning-links stretching step by step toward a bright conclusion"),
 (4032, "Few-shot Prompting", "an abstract handful of example-sparks igniting a full pattern of answers"),
 (4033, "Structured Output", "an abstract freeform mist condensing into a perfect crystalline schema"),
 (4034, "JSON Mode", "an abstract cascade of symbols snapping into braces and brackets of golden light"),
 (4035, "Function Calling Patterns", "an abstract switchboard of light routing intent-signals into labeled function-sockets"),
 (4036, "Agent Planning", "an abstract map of branching futures, one path lighting up as the plan"),
 (4037, "Multi-Agent Coordination", "an abstract constellation of agent-stars exchanging beams of light in perfect synchrony"),
 (4038, "Self-Critique", "an abstract mirror of light in which a thought-form examines and refines itself"),
 (4039, "Context Compression", "an abstract press of light folding a vast scroll of context into a small radiant capsule"),
]

SUB_UNCOMMON = {3005, 3007, 3010, 3018, 3019}
SKILL_UNCOMMON = {4011, 4012, 4037}

ROOT = os.path.dirname(os.path.abspath(__file__))

def write(fname, marker, items, uncommon):
    lines = ["", marker]
    for cid, name, desc in items:
        is_unc = cid in uncommon
        lines.append(f"[{cid}] {name} — {'uncommon' if is_unc else 'common'}")
        lines.append(f"{desc}, {UNCOMMON if is_unc else COMMON}, {STYLE}")
    with io.open(os.path.join(ROOT, "prompts", fname), "a", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")

write("subagent.txt", "# --- Батч W7 (2026-12-05): id 3000–3019, каталог v0.6.0 ---", SUB, SUB_UNCOMMON)
write("skill.txt", "# --- Батч W7 (2026-12-05): id 4000–4039, каталог v0.7.0 ---", SKILL, SKILL_UNCOMMON)
print("ok")

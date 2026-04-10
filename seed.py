#!/usr/bin/env python3
"""
Seed the MongoDB database with demo users, notes, questions, and answers.
Run once after setting up your .env:

    python seed.py
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from backend.database import connect_db, disconnect_db, get_db, now_ts
from backend.ai import generate_embedding


USERS = [
    {"roll_number": "CS21B001", "name": "Aarav Sharma",  "branch": "CSE", "reputation": 145},
    {"roll_number": "CS21B002", "name": "Diya Patel",    "branch": "CSE", "reputation": 98},
    {"roll_number": "CS21B003", "name": "Rohan Iyer",    "branch": "CSE", "reputation": 76},
    {"roll_number": "EC21B010", "name": "Priya Reddy",   "branch": "ECE", "reputation": 52},
]

NOTES = [
    {
        "title": "Operating Systems — Process Scheduling",
        "subject": "Operating Systems", "unit": "Unit 2",
        "tags": "scheduling,processes,cpu,fcfs,sjf,round-robin",
        "extracted_text": (
            "Process scheduling is the activity of managing process execution on the CPU. "
            "Common algorithms include First Come First Served (FCFS), Shortest Job First (SJF), "
            "Round Robin, and Priority Scheduling. FCFS is simple but causes the convoy effect. "
            "SJF minimises average waiting time but requires knowing burst times in advance. "
            "Round Robin uses time quanta to ensure fairness in time-sharing systems. "
            "Priority scheduling assigns priorities to processes but can cause starvation, "
            "mitigated using aging."
        ),
        "summary": (
            "Process scheduling determines which process runs on the CPU. Major algorithms "
            "include FCFS (convoy effect), SJF (optimal average wait), Round Robin (fair quanta), "
            "and Priority (starvation fixed by aging). Each trades off fairness, throughput, and response time."
        ),
        "key_topics": ["FCFS","SJF","Round Robin","Priority","Convoy Effect","Starvation"],
        "exam_questions": [
            "Compare FCFS and SJF with examples.",
            "Explain Round Robin scheduling and the effect of time quantum size.",
            "What is starvation? How does aging solve it?",
            "Calculate average waiting time for given burst times using SJF.",
        ],
        "user_roll": "CS21B001",
    },
    {
        "title": "DBMS — Normalisation (1NF to BCNF)",
        "subject": "Database Systems", "unit": "Unit 3",
        "tags": "normalization,1nf,2nf,3nf,bcnf,functional-dependency",
        "extracted_text": (
            "Normalisation reduces redundancy and improves integrity. 1NF requires atomic values. "
            "2NF eliminates partial dependencies on composite keys. 3NF eliminates transitive "
            "dependencies. BCNF is stricter: every determinant must be a candidate key. "
            "Functional dependencies are the foundation of normalisation theory."
        ),
        "summary": (
            "Normalisation organises relational data to reduce redundancy. 1NF demands atomic "
            "columns. 2NF removes partial dependencies. 3NF removes transitive dependencies. "
            "BCNF strengthens 3NF by requiring every determinant to be a candidate key."
        ),
        "key_topics": ["1NF","2NF","3NF","BCNF","Functional Dependency","Redundancy"],
        "exam_questions": [
            "Define functional dependency with an example.",
            "Decompose a given relation into BCNF.",
            "Difference between 3NF and BCNF.",
            "Why is normalisation important in database design?",
        ],
        "user_roll": "CS21B002",
    },
    {
        "title": "Computer Networks — TCP vs UDP",
        "subject": "Computer Networks", "unit": "Unit 4",
        "tags": "tcp,udp,transport-layer,protocols,reliability",
        "extracted_text": (
            "TCP is a connection-oriented protocol providing reliable, ordered, error-checked delivery "
            "using a three-way handshake. UDP is connectionless with no delivery guarantees but lower "
            "overhead. TCP suits HTTP, email, file transfer. UDP suits DNS, video streaming, and gaming."
        ),
        "summary": (
            "TCP is reliable, ordered, uses a three-way handshake — ideal for HTTP, email, file transfer. "
            "UDP is connectionless and lightweight, best for DNS, streaming, gaming where latency beats reliability."
        ),
        "key_topics": ["TCP","UDP","Three-way Handshake","Transport Layer","Reliability"],
        "exam_questions": [
            "Explain the three-way handshake in TCP.",
            "When would you choose UDP over TCP?",
            "What is the structure of a TCP segment header?",
            "How does TCP handle congestion control?",
        ],
        "user_roll": "CS21B003",
    },
    {
        "title": "Data Structures — Binary Search Trees",
        "subject": "Data Structures", "unit": "Unit 5",
        "tags": "bst,trees,search,insertion,deletion,avl",
        "extracted_text": (
            "A BST is a tree where each node has at most two children, left subtree values are smaller, "
            "right subtree values are larger. Average time complexity O(log n) for balanced trees, O(n) "
            "for skewed. Self-balancing BSTs like AVL and Red-Black trees maintain logarithmic height."
        ),
        "summary": (
            "BSTs organise nodes so left children are smaller and right children larger than the parent. "
            "Average operations run O(log n) when balanced but degrade to O(n) when skewed. "
            "AVL and Red-Black trees self-balance to guarantee logarithmic height."
        ),
        "key_topics": ["BST","Tree Traversal","AVL","Red-Black","Logarithmic Height"],
        "exam_questions": [
            "Insert a sequence of values into a BST and show the tree.",
            "Explain in-order, pre-order, post-order traversal.",
            "Why do AVL trees need rotations?",
            "Compare AVL and Red-Black trees.",
        ],
        "user_roll": "CS21B001",
    },
]

QUESTIONS = [
    {
        "title": "When to use SJF vs Round Robin?",
        "body": "I keep getting confused between SJF and Round Robin. When should I use each one and why?",
        "subject": "Operating Systems", "tags": "scheduling,sjf,round-robin",
        "user_roll": "CS21B002",
        "ai_answer": (
            "SJF gives minimum average waiting time when burst times are known in advance — ideal for batch "
            "systems. Round Robin uses fixed time quanta and ensures fairness, making it the standard for "
            "interactive / time-sharing systems. In practice modern OSes combine both ideas with multilevel "
            "feedback queues: RR for interactive processes, longer slices for CPU-bound ones."
        ),
        "peer_answers": [
            {
                "body": "Adding to the AI: in practice, multilevel feedback queues combine both. "
                        "RR for interactive, longer slices for CPU-bound processes.",
                "roll": "CS21B001", "votes": 5,
            }
        ],
    },
    {
        "title": "Why is BCNF needed if we have 3NF?",
        "body": "Why exactly do we need BCNF if 3NF already handles transitive dependencies?",
        "subject": "Database Systems", "tags": "bcnf,3nf,normalization",
        "user_roll": "CS21B003",
        "ai_answer": (
            "3NF allows a non-prime attribute to determine a prime attribute, which can still cause "
            "anomalies. BCNF closes this gap by requiring every determinant to be a candidate key. "
            "Most 3NF relations are already in BCNF, but the rare exceptions are exactly the cases "
            "where BCNF eliminates redundancy that 3NF misses."
        ),
        "peer_answers": [],
    },
]

GROUPS = [
    {"name": "OS Exam Prep 2025", "description": "Going through scheduling, deadlocks, and memory management.", "roll": "CS21B001"},
    {"name": "DBMS Problem Solvers", "description": "Practising normalisation and SQL queries together.", "roll": "CS21B002"},
]

SESSIONS = [
    {
        "title": "OS Midterm Revision",
        "subject": "Operating Systems",
        "description": "Going through scheduling, deadlocks, and memory management together.",
        "meet_link": "https://meet.google.com/abc-defg-hij",
        "user_roll": "CS21B001",
    },
    {
        "title": "DBMS Normalisation Doubts",
        "subject": "Database Systems",
        "description": "Solving practice problems on 1NF through BCNF.",
        "meet_link": "https://meet.google.com/xyz-uvwx-rst",
        "user_roll": "CS21B002",
    },
]


async def seed():
    await connect_db()
    db = get_db()
    import time

    print("Seeding users...")
    uid_map = {}
    for u in USERS:
        await db.users.update_one(
            {"roll_number": u["roll_number"]},
            {"$setOnInsert": {**u, "created_at": now_ts()}},
            upsert=True,
        )
        doc = await db.users.find_one({"roll_number": u["roll_number"]})
        uid_map[u["roll_number"]] = str(doc["_id"])
    print(f"  ✓ {len(USERS)} users")

    print("Seeding notes...")
    for n in NOTES:
        uid = uid_map[n["user_roll"]]
        emb = generate_embedding(n["extracted_text"] + " " + n["summary"] + " " + n["tags"])
        await db.notes.update_one(
            {"title": n["title"], "user_id": uid},
            {"$setOnInsert": {
                "user_id": uid, "title": n["title"], "subject": n["subject"],
                "unit": n["unit"], "tags": n["tags"], "original_filename": "",
                "extracted_text": n["extracted_text"], "summary": n["summary"],
                "key_topics": n["key_topics"], "exam_questions": n["exam_questions"],
                "embedding": emb, "created_at": now_ts(),
            }},
            upsert=True,
        )
    print(f"  ✓ {len(NOTES)} notes")

    print("Seeding questions & answers...")
    for q in QUESTIONS:
        uid = uid_map[q["user_roll"]]
        emb = generate_embedding(q["title"] + " " + q["body"] + " " + q["tags"])
        existing = await db.questions.find_one({"title": q["title"]})
        if existing:
            qid = str(existing["_id"])
        else:
            result = await db.questions.insert_one({
                "user_id": uid, "title": q["title"], "body": q["body"],
                "subject": q["subject"], "tags": q["tags"], "is_anonymous": False,
                "embedding": emb, "created_at": now_ts(),
            })
            qid = str(result.inserted_id)
            await db.answers.insert_one({
                "question_id": qid, "user_id": None, "body": q["ai_answer"],
                "is_ai": True, "votes": 0, "created_at": now_ts(),
            })
            for pa in q.get("peer_answers", []):
                peer_uid = uid_map.get(pa["roll"])
                await db.answers.insert_one({
                    "question_id": qid, "user_id": peer_uid, "body": pa["body"],
                    "is_ai": False, "votes": pa.get("votes", 0), "created_at": now_ts(),
                })
    print(f"  ✓ {len(QUESTIONS)} questions with answers")

    print("Seeding study groups...")
    for g in GROUPS:
        uid = uid_map[g["roll"]]
        existing = await db.groups.find_one({"name": g["name"]})
        if not existing:
            result = await db.groups.insert_one({
                "name": g["name"], "description": g["description"],
                "created_by": uid, "is_public": True, "created_at": now_ts(),
            })
            gid = str(result.inserted_id)
            await db.group_members.update_one(
                {"group_id": gid, "user_id": uid},
                {"$setOnInsert": {"group_id": gid, "user_id": uid, "joined_at": now_ts()}},
                upsert=True,
            )
    print(f"  ✓ {len(GROUPS)} groups")

    print("Seeding study sessions...")
    for s in SESSIONS:
        uid = uid_map[s["user_roll"]]
        await db.study_sessions.update_one(
            {"title": s["title"], "user_id": uid},
            {"$setOnInsert": {
                "user_id": uid, "title": s["title"], "subject": s["subject"],
                "description": s["description"], "meet_link": s["meet_link"],
                "scheduled_at": int(time.time()) + 86400, "created_at": now_ts(),
            }},
            upsert=True,
        )
    print(f"  ✓ {len(SESSIONS)} sessions")

    await disconnect_db()
    print("\n✅  Seeding complete!")
    print("Demo logins: CS21B001 / CS21B002 / CS21B003 / EC21B010")


if __name__ == "__main__":
    asyncio.run(seed())

# Phase 4 Plan — Long-Term Candidate Memory ("The Coaching Notebook Across Sessions")

> **Goal in One Sentence:** Build a Mem0-inspired **Long-Term Memory engine** that remembers a candidate's recurring weak spots and growth across multiple mock interviews—automatically deciding whether to **`ADD`**, **`UPDATE`**, **`DELETE`**, or **`IGNORE`** observations after every session—and weaves those memories into future interviews naturally.

---

## 1. Plain-English Mental Model (Why Simple Chat History Isn't "Memory")

Suppose you practice **three mock interviews** over two weeks:
- **Monday (Session 1):** You nail Python APIs, struggle badly explaining *database indexing*, and say *"Sorry, my dog just barked."*
- **Wednesday (Session 2):** You study database indexing, explain B-tree indexes much better (`2/5` $\rightarrow$ `4/5`), and struggle with *Redis cache stampedes*.
- **Friday (Session 3):** You completely master *database indexing* (`5/5` twice in a row).

If you just dumped raw transcripts from Sessions 1, 2, and 3 into Session 4's prompt:
1. After 5 sessions, you have **40,000 words of messy transcripts** slowing down and confusing the AI.
2. Old contradicted facts stay stuck forever (*Session 1 says "weak at SQL indexing", Session 3 says "great at SQL indexing"*—which one is true?).
3. Useless noise (*"dog barked"*, *"can you hear me?"*) pollutes the prompt.

Inspired by **Mem0's memory lifecycle**, a smart human interview coach keeps a **curated 1-page notebook** instead of saving every word ever spoken. After each session, our Memory Engine compares **new observations** against **existing notebook entries** and picks one of four explicit operations for each observation:

| Operation | Plain-English Meaning | Concrete Example |
| :--- | :--- | :--- |
| **`ADD`** | Brand-new weak spot, strength, or recurring habit worth tracking. | `ADD`: *"Weak Area: Struggles to explain how distributed locks behave during network partitions (Score: 2/5)."* |
| **`UPDATE`** | Same topic already exists in the notebook, and we have new evidence (improvement, regression, or clearer detail). | `UPDATE` entry `#mem_04`: *"SQL Indexing — improved from 2/5 (Session 1) to 4/5 (Session 2); still shaky on composite index column order."* |
| **`DELETE`** | An old weak area is no longer weak (candidate proved mastery!), or a past note turned out to be mistaken. | `DELETE` (or archive as mastered) entry `#mem_04`: *"Mastered SQL Indexing (5/5 in Session 3)—stop grilling on basic indexes."* |
| **`IGNORE`** | Small talk, one-off audio hiccup, or duplicate fact that adds nothing new. | `IGNORE`: *"Candidate asked to repeat question #2 due to street noise."* |

---

## 2. Folders & Files We Will Create in Phase 4

```text
AI-Interviewer/
├── backend/
│   ├── app/
│   │   └── memory/
│   │       ├── store.py              # Local SQLite + Vector search store (zero external DB setup!)
│   │       ├── embeddings.py         # Converts memory topics into meaning-vectors so "Postgres indexes" matches "SQL B-tree"
│   │       ├── extractor.py          # Pulls candidate weak areas & habits out of session transcripts + Scorer cards
│   │       ├── reconciler.py         # Decides ADD / UPDATE / DELETE / IGNORE against existing similar memories
│   │       ├── injector.py           # Formats top relevant weak areas into a crisp 100-word briefing for Session N+1
│   │       └── schemas.py            # Data models for MemoryItem, MemoryOperation & MemoryAuditLog
│   └── tests/
│       └── test_memory_lifecycle.py  # Tests Session 1 (ADD) -> Session 2 (UPDATE) -> Session 3 (DELETE) + noise (IGNORE)
└── frontend/
    └── src/components/
        └── MemoryProfilePanel.tsx    # Visual "Your Coaching Notebook" tab showing tracked weak areas, history & manual delete button
```

---

## 3. Step-by-Step Build Approach

### Step 1: Build a Zero-Hassle Hybrid Memory Store (`store.py` & `embeddings.py`)
Why do we need **similarity search (vectors)** instead of exact keyword matching?
- In Session 1, a memory might be worded: *"Struggled with SQL query optimization and B-trees."*
- In Session 2, the new note might say: *"Explained Postgres indexing well."*
- Exact text search wouldn't realize those are the **exact same skill**! Vector similarity immediately spots that both mean *"Database Indexing"* (`similarity > 0.78`).
- We store memories locally in **SQLite** (with lightweight vector cosine similarity via `sqlite-vec` / NumPy—zero Docker containers required to get started, easily upgradable to Postgres `pgvector`!).
- Every memory row keeps clean metadata:
  - `id`, `user_id`, `category` (`weak_area` | `communication_habit` | `verified_strength`)
  - `topic`, `summary`, `latest_score`, `times_observed`, `status` (`active` | `resolved`)
  - `created_at`, `updated_at`, `source_session_id`

### Step 2: Extract Candidate Observations at Wrap-Up (`extractor.py`)
Right when an interview finishes (or in the background after `WRAP_UP`):
- Feed the session's **Scorer cards + key Q&A turns** into the Extractor (via our Phase 3 LLM Gateway!).
- Pull out atomic, evidence-backed observations—both **technical weak spots** (*"Confused eventual consistency with strong consistency"*) and **interview delivery habits** (*"Frequently rambles for >90s without stating the trade-off upfront"*).

### Step 3: Run the `ADD / UPDATE / DELETE / IGNORE` Reconciler (`reconciler.py`)
For each extracted observation:
1. Search the candidate's existing memories for the **top 5 closest matches** by meaning.
2. Hand the new observation + those 5 existing memories to the Reconciler LLM with strict JSON output (`ADD`, `UPDATE`, `DELETE`, or `IGNORE` + `target_memory_id` + `reason`).
3. Execute the decision against SQLite **and write an entry to `memory_audit_log`** so you can literally watch every decision in the UI (*"Session 2 -> UPDATED `SQL Indexing` from 2/5 to 4/5"*).

### Step 4: Feed Memories Back Into Session N+1 (`injector.py`)
When a returning candidate starts a **new** mock interview:
1. Look up their active `weak_area` and `communication_habit` memories that match the **new Job Description** (ranked by `relevance_to_jd` + `lowest_score` + `recency`).
2. Inject a short, natural **Returning-Candidate Coaching Note** into the Phase 2 Pre-Interview Planner & Interviewer Agent:
   - *Example injected note:* *"Past-Session Context: In a prior session, this candidate struggled with cache invalidation under high write load (2/5). Weave in 1 natural question or follow-up testing whether they have closed this gap—without sounding creepy or robotic."*

### Step 5: Give the User Transparency & Control (`MemoryProfilePanel.tsx`)
Good memory systems never feel like a secret black box. In the UI, the user gets a **"My Weak Areas & Progress"** drawer where they can:
- See active weak areas, improved skills, and mastered (`DELETED`/resolved) topics.
- Inspect the audit trail of *why* a memory was added, updated, or retired.
- Manually edit or delete any memory with one click.

---

## 4. Tricky Edge Cases We Will Handle

1. **Preventing "Memory Bloat":** Cap injected memories per interview to the **top 3 most relevant weak areas** (`<= 120 tokens`). Even after 50 practice sessions, the live voice prompt stays razor-fast!
2. **One Bad Question Shouldn't Erase Mastery (nor One Lucky Guess Erase a Weak Area):** Require clear evidence (or consistent `>= 4/5` demonstration on a direct probe) before `DELETE`/retiring a weak spot, rather than deleting it if the topic simply wasn't asked in Session 2!
3. **Different Target Roles:** If a candidate practices for a *Frontend React* role today after practicing *Backend Distributed Systems* last week, vector matching against the new JD prioritizes relevant memories instead of randomly quizzing a CSS interview on Raft consensus.

---

## 5. How We Know Phase 4 Is Done (Checklist)

- [x] *(Covered by `test_phase4_integration.py` over the real websocket; live-voice demo still to do by hand.)* Finish **Session 1** where you deliberately botch a question on *rate limiting* and mention random small talk (*"my cat jumped on my desk"*).
- [x] Check the **Memory Audit Log**: verify *rate limiting* triggered **`ADD`**, while the cat comment triggered **`IGNORE`**.
- [x] Run **Session 2** for a similar role: verify the Interviewer naturally brings up a scenario involving *rate limiting*, give a medium-improved answer, and verify the memory log triggers **`UPDATE`**.
- [x] Nail the *rate limiting* follow-up completely in **Session 3** and verify the Reconciler triggers **`DELETE`** (marking the weak spot resolved!).
- [x] Automated lifecycle test (`pytest backend/tests/test_memory_lifecycle.py`) passes all four operations (`ADD`, `UPDATE`, `DELETE`, `IGNORE`).

### Implementation notes (as built)

- **Embeddings:** `HashingEmbedder` is an offline, deterministic stand-in (hashed words + a small concept map), applied to the short *topic* string only (`similarity >= 0.78` = same skill). Swap in a real embedding model behind the `Embedder` protocol.
- **Extractor:** derives observations from the Scorer's structured cards (not an LLM). **Reconciler:** deterministic rules by default; set `MEMORY_USE_LLM_JUDGE=true` to let the Phase 3 gateway (`role="memory"`) decide, with invalid output falling back to the rules and a code-level guard so an LLM can never retire a weak area without evidence.
- **Identity:** no auth yet; notebooks are keyed by a `user_id` (defaults to `"local"`).
- **Persistence:** `MEMORY_DB_PATH` defaults to `:memory:` (forgets on restart); `.env.example` sets `data/memory.db`.
- **Ingestion trigger:** runs when the final scorecard is emitted, so a call dropped before wrap-up learns nothing.
- `DELETE` retires a memory as *mastered* (kept, `status=resolved`); the user's manual delete is a real delete.

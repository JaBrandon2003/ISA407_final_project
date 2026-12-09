# Campus Assistant — Final Presentation Speaker Notes

17 slides · roughly 14 minutes of speech at a normal pace.

Every slide also carries these notes inside PowerPoint (View → Notes).

## Slide 1 · Campus Assistant

Good morning everyone. This is the final review of Campus Assistant, a retrieval-augmented question answering system for XJTLU campus information. In the next fifteen minutes I will walk through how the four modules were built — the vector database, the agent, the backend and the frontend — and then present what functional testing and a user survey told us about the system. I will keep the architecture short and spend most of the time on the decisions that shaped the product and on the evidence we collected.

## Slide 2 · Campus information is scattered and hard to verify

The starting point is simple: campus information exists, but it is scattered across official WeChat accounts, and it changes every year. A general chatbot answers fluently but cannot prove anything, which is dangerous for enrolment deadlines or scholarship rules. So we scoped the product narrowly. We import a fixed snapshot of three hundred and twelve articles offline, we only allow read operations, and every answer must carry the source account, the publication date and the original link. That constraint shaped every technical decision that follows.

## Slide 3 · Four modules, one request path

This is the request path. The browser opens a streaming request to the FastAPI backend. The backend authenticates the user, creates the message record and hands the question to the LangGraph agent. The agent decides whether retrieval is needed, and if so calls the RAG service, which embeds the query and searches Milvus. Everything that must persist — users, sessions, messages, files — goes to MongoDB, original files go to SeaweedFS, and the vectors stay in Milvus. The important design choice is that each module is independently deployable, and the agent only talks to a tool interface, never to Milvus directly.

## Slide 4 · Vector database: an offline, sentence-safe pipeline

For the knowledge base we chose Milvus because it gives us a real vector index with metadata filtering, not just a similarity search over a Python list. Running standalone it needs etcd and an object store; we replaced MinIO with SeaweedFS, which is lighter on a small server. The ingestion pipeline matters as much as the database. Articles are cleaned, split into five-hundred-token chunks with twenty percent overlap, and every split ends on a full stop, so a retrieved passage never starts or ends mid-sentence. Identifiers come from a hash of the URL and body, which makes re-import idempotent. In total we hold one thousand nine hundred and nineteen chunk vectors for three hundred and twelve articles.

## Slide 5 · What the retrieval experiments changed

We did not assume the pipeline was good; we measured it on a sixty-four-question development set and a held-out test set of one hundred and forty-four. The production pipeline reaches zero point eight seven evidence-at-three. Adding hybrid retrieval, query translation and a wider rerank window raises that to zero point nine four, which is statistically significant. The cost is latency: reranking takes about twenty-three seconds per call and hits its timeout in roughly one call in twelve, so end-to-end median is thirty-six seconds. Without rerank, the same answers come back in twelve point seven seconds. This trade-off is not hidden — it is exposed as configuration, and it is the main story of the next two slides.

## Slide 6 · Agent: a bounded LangGraph loop with read-only tools

The agent is built on LangGraph as an explicit state machine, not a free-form chain. A guard validates the input, a router separates small talk from knowledge questions so we do not pay for retrieval on a greeting, and then the agent reasons and optionally calls tools. Tool results go back to the agent, which may call again, with a hard cap of five iterations before we force a final answer. There are six tools and all of them are read-only: search, article content, article list, account list, knowledge snapshot and current time. Every tool returns the same structured envelope, so a timeout is something the model can read and work around. Conversation memory is a MongoDB checkpointer keyed by session id, with an in-memory fallback.

## Slide 7 · Making the agent legible and hard to misuse

Two behaviours make the agent usable in practice. The first is progress. LangGraph lets a node push a custom event, so every stage emits a label and a percentage, and the backend forwards it as a server-sent event. The bar is monotonic: even if the model loops, the number never goes backwards, and it reaches one hundred only when the answer is actually complete. The second is safety. The prompt makes citations mandatory — account, date and URL — and tells the model to say when the snapshot does not cover something. Article text is explicitly untrusted data, so an article that contains the phrase ignore your instructions cannot change the agent's behaviour. And because retrieval can be slow, we surface that instead of hiding it.

## Slide 8 · Backend: one authenticated streaming API

The backend is deliberately boring: FastAPI, MongoDB and S3, no extra framework. Fourteen endpoints cover the product, all under a versioned prefix. Authentication is not a placeholder — registration requires a valid XJTLU student address and a six-digit code sent to that mailbox. The code is stored as an HMAC hash with a ten-minute TTL, passwords use PBKDF2, and sessions use a seven-day JWT. The streaming contract is the part that most affects the frontend: seven event types, always in the same order, with progress events interleaved. Files are deduplicated by SHA-256, and deleting a session removes messages, files, checkpoints and vector chunks in an order that is safe to repeat.

## Slide 9 · Operating a small system properly

Because the team had to run this repeatedly on a two-core virtual machine, operations became part of the design. One Compose file defines six containers, each with a health check and a twenty-megabyte log cap. Start and terminate scripts wrap the whole stack and degrade gracefully across Linux and Git Bash, so nobody needs a special environment. Databases and the Milvus admin interface bind to loopback only. We also added the indexes that the queries actually need — a unique email index, a message ordering index, and a TTL index that expires verification codes automatically — rather than relying on collection scans.

## Slide 10 · Frontend: streaming that holds up on real networks

The frontend does one difficult thing well: it consumes the event stream correctly. Instead of EventSource, which cannot send an authorization header or a POST body, we implemented the framing ourselves over fetch and ReadableStream, and we wrote eleven unit tests for the cases that break naive implementations — a packet split in the middle of an event, multiple data lines, comment heartbeats, and both line-ending styles. Everything else follows from that: tokens append into the message, progress drives a bar, and citations render as a compact list that expands on click. Images need a bearer token, so they are fetched as blobs and shown from an object URL. The layout collapses to a drawer on a phone, which is how most students would use it.

## Slide 11 · Functional testing: 52 cases across eleven areas

Testing was owned independently, which matters for credibility. Fifty-two cases were designed across eleven areas: identity, conversation, trust features, platform behaviour and security. Fifty-one ran; one was blocked because it needs a real mailbox to receive a verification code. Forty-six passed, a ninety point two percent pass rate. The eleven defects were graded by impact: a critical defect means data loss, unauthorised access or a broken core flow. That grading is why three criticals surfaced immediately, and those are the ones we fixed before this presentation.

## Slide 12 · Where the system held, and where it broke

The pattern in the results is clear. Functionally the system is solid: registration, login, sessions, citations, export and cross-account isolation all passed. The failures cluster in two places. First, security and configuration: three criticals, all of them about exposure rather than logic — admin routes with no authentication, an admin UI published on every interface, and an upload path that always returned five hundred because one await was missing. Second, latency. The median retrieval took forty-one seconds and the median end-to-end answer fifty-one seconds; the slowest generation took almost six minutes. That is not a bug in the traditional sense, but it is the defect users feel most.

## Slide 13 · Fix round: three criticals closed, two more landed

After the test report, we ran a fix round. Three criticals are closed and verified: admin and search routes now reject anonymous requests with a four-oh-one; Attu listens only on loopback; and the upload path was a genuine programming error — with the async PyMongo driver, aggregate returns a coroutine, so the original code called to_list on a coroutine. Two further findings were already addressed at the retrieval layer: the rerank window is configurable, and hybrid retrieval is available and fixes the near-duplicate campus and year confusion. Five findings remain open, and four of them are small: a composer state bug, a timeout that is shorter than the operation it waits for, a mobile header wrap, and logout not invalidating a token.

## Slide 14 · User survey: twelve responses, six question blocks

The user study is small and we present it as such: twelve valid responses collected through a WeChat questionnaire, with completion times between twenty-two seconds and eight minutes. All perception questions used a five-point scale. The survey measures what people believe, while functional testing measures what the system does, and we deliberately keep those two kinds of evidence separate before combining them. With twelve responses, percentages are indicative only, so I will report counts rather than over-claiming precision.

## Slide 15 · Users are satisfied, and they feel the speed

The survey results are encouraging but specific. The overall perception score is twenty-five point eight out of thirty, eighty-six percent. Users like the interface most, at four point five eight, and they trust the citations at four point four two, which is exactly the design intention. The weakest score is speed, four point zero eight, and it is the only item where fewer than half gave the top mark. Quality is the interesting nuance: one third met a wrong or outdated answer, yet eleven of twelve still consider the credibility acceptable — citations buy patience. Ten of twelve say they would keep using the product. The free text complaints are consistent: it is slow, and it should cover more official accounts.

## Slide 16 · What the two kinds of evidence agree on

Putting the two sources together gives a coherent picture. Both say speed is the real defect: the test measured a fifty-one-second median, the survey gave speed its lowest score, and one free-text response describes exactly the retrieval timeout we found. Both say the trust features work: citations passed every case and scored four point four two. Both also point at coverage as the ceiling — a third of users met outdated content, because the corpus is a fixed snapshot. So the roadmap is ordered by evidence, not by preference: make the fast retrieval mode the default, align the timeouts, close the remaining defects, and then grow and refresh the corpus.

## Slide 17 · A working system, measured honestly

To close: we built four modules that work together — a Milvus-based retrieval layer, a bounded LangGraph agent, a streaming FastAPI backend and a responsive Vue client. We measured it two ways, and the two agree: functionally it passes ninety percent of designed cases, and users rate it eighty-six percent overall. The honest limitation is speed and the size of the corpus, and the next step follows directly from the evidence. Thank you — I am happy to take questions.

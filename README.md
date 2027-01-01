# Airplane Safety Rules Assistant

[![CI](https://github.com/mitulkanani07/service-manual-rag/actions/workflows/ci.yml/badge.svg)](https://github.com/mitulkanani07/service-manual-rag/actions/workflows/ci.yml)

**Which safety rules apply to my Cessna 172, and what must I do?** This app reads real safety
notices from the US flight safety office (FAA), knows which ones count for one exact airplane, and
explains them in simple words with the source page next to every answer.

On 20 hidden test questions, asked 3 times each, it was right on **20 of 20**. Basic RAG, with the same
answer model and the same documents, was right on **9.3 of 20** on average.
[See the full results.](#results)

> **Demo only. Not for real maintenance decisions.** It knows 15 notices, and the list is not
> complete. The project is not connected to the FAA, Cessna or Textron Aviation.

![The demo: click a part on the airplane, compare the old and the new rule, ask a question, and see the source page next to the answer](docs/images/demo.gif)

*Real saved answers, played in demo mode. The waiting time is shortened.*

## The problem

The owner of a Cessna 172R (serial number 17280500) asks:

> My oil switch is an 83278. Do I have to do anything?

There are two official notices about this switch, and they say different things:

| Notice | What it says about switch 83278 | Does it count? |
|---|---|---|
| 2000-04-01, from 2000 | No further action is required | No, it was replaced |
| 2013-11-11, from 2013 | Replace it every 3,000 flying hours | Yes |

Basic RAG looks for text with a similar meaning. Both notices are similar, so it can choose the wrong
one. These are two real saved answers (shortened). You can play both again in the demo:

| System | Answer |
|---|---|
| Basic RAG | "If a part number 83278 [...] oil pressure switch is installed, no further action is required by the notice" |
| This app | "You must replace the part number 83278 switch repeatedly at intervals not to exceed 3,000 flying hours" |

Two more things make these documents hard:

- **A rule counts only for some serial numbers.** Airplane 17281572 and airplane 17281573 have
  different rules for the same fuel pipe.
- **The notices are hard to read.** They have three narrow columns, legal text, tables that are
  pictures, and parts of other notices on the same page.

![Left: page 2 of notice 2013-11-11 with three columns of legal text. Right: the same rule in the app, in three short sentences](docs/images/before-after.png)

Insurance policies, contracts and company rules have the same problem: long documents that change,
with rules that count only for some cases.

## Results

20 hidden questions, each asked 3 times, on 1 January 2027. The questions and the correct answers were
written by hand from the official PDFs. The app was frozen (commit `55f5258`) before the hidden
questions were used.

| System | What it adds | Correct answers, average of 3 runs | Names a correct source | Median time | Cost per question |
|---|---|---|---|---|---|
| `basic` | Pieces of fixed size, search by meaning | 9.3 of 20 (47%) | 43% | 2.4 s | $0.0032 |
| `hybrid` | Filters for airplane and role, search by exact words and codes | 19 of 20 (95%) | 88% | 3.0 s | $0.0045 |
| `rerank` | No replaced notices, clearer search questions, best paragraphs first | 19.7 of 20 (98%) | 96% | 4.7 s | $0.0065 |
| `full` | Second search, refusal, number check | **20 of 20 (100%)** | 94% | 4.7 s | $0.0064 |

The biggest difference is in the questions that depend on the serial number: `basic` was right 0 of 9
times, the other three 9 of 9 times.

**What these numbers do not show:**

- 20 questions are a small test. One question is worth 5 points, so the last three systems are close
  to each other.
- In 3 of 51 answers, `full` gave the right value but did not name the expected source.
- The two hidden questions about replaced notices were also right with `hybrid`, which does not have
  this rule. The 40 practice questions show a difference: `hybrid` 2 of 4, `rerank` and `full` 4 of 4.
- `basic` has no role check in this test, on purpose. This decides one of the 20 questions.

The cost is for the text models, without the small cost of the search vectors. All answers and scores
are in [`backend/evals/results`](backend/evals/results), and the questions are in
[`questions.yaml`](backend/evals/questions.yaml).

## How it works

```mermaid
flowchart TD
    A["Question, model, serial number, role"] --> B["Database: which notices count for this airplane today?"]
    B --> C["Gemini writes clear searches"]
    C --> D["Search by meaning and by exact words"]
    D --> E["Gemini puts the best paragraphs first"]
    E --> F{"Is one good enough?"}
    F -->|"No, first time"| C
    F -->|"No, second time"| G["No answer found"]
    F -->|"Yes"| H["Gemini writes the answer with sources"]
    H --> I{"Are all numbers in the named sources?"}
    I -->|"Yes"| J["Answer with the source page"]
    I -->|"No"| K["Could not confirm, please open the source"]
```

1. **Load:** the app reads each PDF, keeps only the right notice, and cuts it by paragraph. Gemini
   turns drawings and picture tables into text. A person approves the result.
2. **Filter:** the database keeps only notices for this serial number and this role that are valid
   today. Replaced notices are left out.
3. **Search:** by meaning (vectors) and by exact words and part numbers. Both lists are joined by
   position. Gemini then sorts the short list.
4. **Answer:** Gemini reads the full paragraphs and writes a short answer with a source after each fact.
5. **Check:** plain code compares every number and code in the answer with the named sources. If one
   is missing there, the app replaces the answer with "could not confirm" and links to the source.

**The main rule: the AI never decides which notice counts.** The database decides, with dates, serial
numbers and links that a person approved. The list on the "My airplane" screen uses no AI at all.

## Try it without an API key

Demo mode plays 12 saved questions with their real answers. It needs no key and costs nothing.

You need [Git](https://git-scm.com/), [Docker](https://docs.docker.com/get-started/get-docker/),
[uv](https://docs.astral.sh/uv/getting-started/installation/) and
[Node.js](https://nodejs.org/) 22.13 or newer. On Windows, run the commands in WSL2.

**First terminal:** the database and the backend.

```bash
git clone https://github.com/mitulkanani07/service-manual-rag.git
cd service-manual-rag
docker compose up -d --wait
cd backend
uv sync
uv run python -m app.cli load-seed
DEMO_MODE=true uv run uvicorn app.main:app
```

**Second terminal:** the screens. Start in the `service-manual-rag` folder.

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:3000, ask about the oil switch and click "Compare with basic RAG".

To stop, press Ctrl+C in both terminals and run `docker compose down`. Your data stays. To delete the
data too, run `docker compose down -v`.

## Use your own Gemini key

With a key from [Google AI Studio](https://aistudio.google.com/apikey) you can ask any question and
add documents. First do the steps above. Then, in the `backend` folder:

```bash
cp .env.example .env
```

Write your key after `GEMINI_API_KEY=` in `.env`, and start the backend without demo mode:

```bash
uv run uvicorn app.main:app
```

You can also ask in the terminal. This shows every step:

```bash
uv run python -m app.cli ask "My oil switch is an 83278. Do I have to do anything?" --model 172R --serial 17280500 --pipeline full
```

**Add a document:** choose the manager role on the Documents screen and upload a PDF. Gemini reads it,
and it counts only after you approve it. The parser is made for FAA notices from the Federal Register.

**Before you use private documents:** read Google's terms for your plan. Google can use content from
the free tier to improve its products.

## The screens

Click a picture to see it in full size.

<table>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/my-airplane.png"><img src="docs/images/my-airplane.png" alt="My airplane"></a><br><b>My airplane:</b> Which rules count for my airplane, and what must I do?</td>
    <td width="50%" valign="top"><a href="docs/images/rule.png"><img src="docs/images/rule.png" alt="Details of a rule"></a><br><b>Details of a rule:</b> What are the exact steps, and what does the original text say?</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/answer.png"><img src="docs/images/answer.png" alt="Ask a question"></a><br><b>Ask a question:</b> What is the answer, and on which page is it written?</td>
    <td width="50%" valign="top"><a href="docs/images/compare.png"><img src="docs/images/compare.png" alt="Compare with basic RAG"></a><br><b>Compare with basic RAG:</b> What would a simple system say, and which mistake did it make?</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><a href="docs/images/how-it-was-made.png"><img src="docs/images/how-it-was-made.png" alt="Under the hood"></a><br><b>Under the hood:</b> How was this answer made, how long did it take, and what did it cost?</td>
    <td width="50%" valign="top"><a href="docs/images/test-results.png"><img src="docs/images/test-results.png" alt="Test results"></a><br><b>Test results:</b> Is it better than basic RAG?</td>
  </tr>
</table>

There is also a [Documents](docs/images/documents.png) screen with every original PDF. A manager can add,
approve and delete documents there.

## Project structure

```text
backend/
  app/           API, commands, PDF reader, search, prompts and checks
  db/            database schema and search queries in plain SQL
  sample/        15 official notices, 2 fictional workshop notes, correct answers for the tests
  evals/         60 test questions, scoring and saved results
  seed/          loaded documents and saved answers for demo mode
  tests/         192 tests that need no API key
frontend/
  src/           screens in Next.js and React
docs/images/     the pictures on this page
.github/         checks that run after every push to main
```

Good files to start with: [`pipeline.py`](backend/app/pipeline.py) (from a question to an answer),
[`schema.sql`](backend/db/schema.sql) (which notices count) and
[`checks.py`](backend/app/checks.py) (the number check).

**Stack:** Python, FastAPI, PostgreSQL 17 with pgvector, Next.js, React, Tailwind CSS and Google Gemini.

## Design decisions

| Decision | Why |
|---|---|
| The database chooses the valid notices, not the AI | "Usually correct" is not enough for a safety rule. SQL gives the same result every time. |
| A person approves each "new replaces old" link | One wrong link would change every answer about this topic. |
| One SQL function for the search and the "My airplane" list | Both screens always agree. |
| Search small pieces, read full paragraphs | Small pieces are easier to find. Full paragraphs keep the conditions of a rule. |
| Part numbers have their own column | Normal text search splits a code such as `0500118-49`. |
| "No answer found" is a good result | A guess about a safety rule is worse than no answer. |
| No LangChain or LlamaIndex | Each step is plain Python and SQL that you can read and test. |
| PostgreSQL for everything | Vectors, word search, filters and history are in one place. |

## Security

- **Orders hidden in documents:** one sample document tells the AI to ignore its rules. The AI has no
  tools and sees only text that the role may read, so such an order can do little damage.
- **Private documents:** the role filter is inside the SQL. Manager-only text is never sent to the AI
  for a technician.
- **Local only:** the database, the API and the screens listen only on your computer.

## Run the checks

The database must run. In the `backend` folder:

```bash
uv run ruff check .
uv run pytest
```

In the `frontend` folder:

```bash
npm run lint
npm run build
```

To measure the answers again, run this in the `backend` folder. It uses your Gemini key and costs about
$0.40 for the 40 practice questions:

```bash
uv run python -m app.cli eval --split dev --pipeline full
```

## Limits

- **Only 15 notices.** For real work, use the
  [official FAA list](https://drs.faa.gov/) and a licensed mechanic.
- **The role switch is not a real login.** Anyone can choose "manager". A real product needs a login.
- **The number check does not understand meaning.** It finds an invented number, but not a wrong
  sentence without a number.
- **Short questions can fail.** "What must I do about the fuel hoses?" once got "no answer found",
  although the rule exists. "Loose fuel hoses" found it.
- **The app cannot see which parts are installed.** It shows the condition, and the owner must check.
- **The FAA can allow another method for one airplane.** The app does not know these permissions.
- **The screens have no automatic tests,** only type checks, lint and build.
- **Not deployed.** It runs on your computer.

## Sources

The app reads these 15 notices from the Federal Register. The PDFs are in
[`backend/sample/pdfs`](backend/sample/pdfs).

| Notice | Topic | Counts from | Replaces |
|---|---|---|---|
| [2000-04-01](https://www.govinfo.gov/content/pkg/FR-2000-02-22/pdf/00-3794.pdf) | Engine oil pressure switch | 11 March 2000 | - |
| [2001-06-17](https://www.govinfo.gov/content/pkg/FR-2001-03-30/pdf/01-7831.pdf) | Engine idle speed and fuel mixture | 20 April 2001 | - |
| [2001-23-03](https://www.govinfo.gov/content/pkg/FR-2001-11-15/pdf/01-28332.pdf) | Door post switch and fuel line | 27 December 2001 | 80-04-08 |
| [2003-24-13](https://www.govinfo.gov/content/pkg/FR-2003-12-04/pdf/03-30075.pdf) | KAP 140 autopilot | 20 January 2004 | - |
| [2004-15-18](https://www.govinfo.gov/content/pkg/FR-2004-07-30/pdf/04-17217.pdf) | KAP 140 autopilot | 12 September 2004 | 2003-24-13 |
| [2005-13-10](https://www.govinfo.gov/content/pkg/FR-2005-06-22/pdf/05-12175.pdf) | Main circuit breakers | 9 August 2005 | - |
| [2006-17-04](https://www.govinfo.gov/content/pkg/FR-2006-08-18/pdf/E6-13442.pdf) | Fuel hose connections | 1 September 2006 | - |
| [2007-08-03](https://www.govinfo.gov/content/pkg/FR-2007-04-12/pdf/E7-6826.pdf) | Fuel hose connections | 2 May 2007 | 2006-17-04 |
| [2008-03-02](https://www.govinfo.gov/content/pkg/FR-2008-01-31/pdf/E8-1460.pdf) | Fuel return line | 6 March 2008 | - |
| [2011-10-09](https://www.govinfo.gov/content/pkg/FR-2011-05-13/pdf/2011-10988.pdf) | Seat rails | 17 June 2011 | 87-20-03 R2 |
| [2012-02-02](https://www.govinfo.gov/content/pkg/FR-2012-02-07/pdf/2012-1451.pdf) | Fuel return line | 13 March 2012 | 2008-03-02 |
| [2012-22-01](https://www.govinfo.gov/content/pkg/FR-2012-11-23/pdf/2012-26500.pdf) | Fuel return line | 28 December 2012 | - |
| [2013-03-15](https://www.govinfo.gov/content/pkg/FR-2013-02-12/pdf/2013-02897.pdf) | Fuel return line | 19 March 2013 | - |
| [2013-11-11](https://www.govinfo.gov/content/pkg/FR-2013-06-27/pdf/2013-14995.pdf) | Engine oil pressure switch | 1 August 2013 | 2000-04-01 |
| [2020-18-01](https://www.govinfo.gov/content/pkg/FR-2020-10-07/pdf/2020-22039.pdf) | Cracks at the wing strut | 12 November 2020 | - |

`SHOP-JOBS.pdf` and `SHOP-PRICES.pdf` are fictional. They belong to a workshop that does not exist, and
they test private documents and hidden orders.

## License

The code and the two workshop notes have the [MIT License](LICENSE). The 15 notices are works of the US
government and have no copyright in the United States. Cessna and other product names belong to their
owners and are used here only to describe the airplanes.

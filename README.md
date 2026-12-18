# Dirhami

**The AI audit and financial operations agent for UAE finance teams.** Dirhami reads scattered financial documents, reconciles them, checks UAE VAT, finds what does not add up, explains every finding with the records behind it, and drafts the audit summary and the claim letter. In English and Arabic.

Built for the Create AI Agents Championship (Grand Finale, Dubai, 6 May 2027).

## What it does

| Capability | What happens |
|---|---|
| Document intelligence | Reads PDF statements, Excel and CSV ledgers, invoice registers, single tax invoices and payment-provider settlement reports in English or Arabic. Recognises each file from its contents, normalises dates, amounts (Arabic-Indic digits too) and currencies, and keeps the file, page and row of every record. |
| Reconciliation | Bank vs ledger, customer invoices vs receipts, supplier invoices vs payments, card payouts vs deposits, invoice documents vs registers. Every match records the rule that made it. |
| UAE VAT | Treatment by date from versioned rules (`dirhami/rules/uae_vat.json`, including Cabinet Decision No. 149 of 2026): standard-rated by emirate, zero-rated exports, exempt, reverse charge on imports, blocked input tax, tax-invoice checks, draft VAT201 with the working for every line. |
| Audit | Engagements per client and period, evidence-linked findings with explainable risk scores, statuses and reviewer notes, risk-based sampling, a hash-chained audit trail. |
| Financial analysis | Cash flow, receivables ageing, revenue and spending breakdowns, a 30-day forecast with every assumption written out, health indicators. |
| Reporting and letters | Audit summary (PDF), workpapers (Excel), and evidence-based claim, refund, enquiry and VAT letters (PDF, Word) in English and Arabic, with a maker-checker approval. Nothing is ever sent automatically. |
| Team | An admin invites people by a one-time link (shared by WhatsApp or email) as Administrator, Auditor, Reviewer or Viewer. Roles can be changed or removed at any time, and every change is in the audit trail. A letter must be approved by someone other than its drafter. |

## How the agents work

![Dirhami architecture](docs/architecture/dirhami-architecture.png)

Dirhami is a team of specialised agents sharing one case file (`dirhami/agents.py`):

| Agent | Job | Tools it uses |
|---|---|---|
| Orchestrator | Reads the request and the documents, decides which agents are needed (only those), passes work between them, combines the result | planning |
| Document | Reads each file, recognises what it is, normalises dates, amounts and currencies, keeps the file, page and row of every record | `ingest.py` |
| Reconciliation | Bank vs ledger, invoices vs payments, card payouts vs deposits | `recon.py` |
| VAT | UAE VAT treatment and the draft VAT201 | `vat.py` |
| Analysis | Cash flow, receivables, forecast | `analysis.py` |
| Discrepancy | Investigates what does not add up, including payments made twice; answers the Verifier's questions | `findings.py`, `payments.py` |
| Verifier | Independent. Re-reads the original rows for every finding, confirms, downgrades or rejects, records why, and asks the Discrepancy agent when unsure | `payments.verify`, `agent.validate` |
| Report | Risk-based audit sample, summary and proposed next steps | `findings.sample`, `agent.decide_next` |

**An example of the agents working together** (a supplier payments register): the Discrepancy agent proposes payments that may have been made twice. The Verifier re-reads each pair from the original rows. When the same amount went to the same supplier twice without a shared invoice number, the Verifier asks the Discrepancy agent whether the supplier is paid that amount regularly; the Discrepancy agent checks the whole register and answers, and the Verifier then rejects the pair (monthly rent) or keeps it as a possible issue. A repeat that was later refunded, or one invoice split across two budget lines, is rejected with the reason recorded. Each finding ends as **likely duplicate**, **possible issue** or **needs human review**, never "fraud", with the rows that prove it.

**Where the AI comes in** (`dirhami/ai.py`, `dirhami/llm.py`). With a language model connected, three agents use it, and each step is tagged **AI** with the model's name in the trace:

- the **Orchestrator** explains in plain words why it chose these agents for this request;
- the **Verifier** gives a second opinion on the findings a person reads first, from the original rows, and can say *unsure, check first*. It can only add caution: it never removes a finding, raises one or changes an amount;
- the **Report** agent writes a short briefing for the person who decides, in their language.

Every number a model writes is checked against the records first; an answer with a figure that is not in its sources is thrown away. Models are tried in order and the next one answers when one fails or is out of quota: set `GEMINI_API_KEY` and `GROQ_API_KEY` (and optionally `ANTHROPIC_API_KEY` or any OpenAI-compatible endpoint). With no model, or `DIRHAMI_AI_AGENTS=off`, the agents run on their rules alone and give the same findings, without the AI text.

Every step and hand-off is shown to the user as the trace. Nothing runs on its own: the person chooses **Reconcile**, **Audit**, **Check VAT**, **Analyse** or **Do everything**, and nothing the agents propose happens without a person. Questions can be asked at any time in Ask Dirhami; with a language model connected, the model chooses the tools itself in a tool-use loop, under the figure guard below.

## Data used in the demonstration

The demonstration runs on a **real published payments register**: UK councils publish every supplier payment over £500 under the Open Government Licence. Croydon Council's August and September 2026 files are in `demo/croydon/` (see `SOURCE.md` there): only the published sheet, values unchanged, saved as CSV so a small server reads them with little memory. The home page's **See the real Croydon check** loads them, replays September as a payment run not yet paid, and checks it against August. Dirhami does not change the data or present it as anything else. The small register in `tests/test_agents.py` is a test fixture written for the tests and is labelled as such. The older sample company (Rimal Trading LLC) is fictional and is kept only for the product tour.

## The rule that matters

**Numbers are computed by deterministic code; the language model never produces a figure.** The agent chooses tools, runs them and explains results. If a language model is connected and phrases an answer, every number in that answer is compared with the tool results and the answer is withheld if anything does not match (`agent.verify_numbers`). Before results are shown, an independent validation step recomputes them a second way.

## Run it

```bash
pip install -r requirements.txt          # pdfplumber, openpyxl, cryptography, playwright (for PDFs)
python -m dirhami.server                 # http://localhost:8080
```

Create an account, then tell Dirhami what you are: a small or medium business, a large enterprise (a group with several companies or branches) or an audit or accounting firm. The workspace is set up to match: a business gets its company and a first month-end close, an enterprise one entry per company, and a firm starts by adding clients. To see it work at once, choose **Load the sample company**, then **Run analysis**.

With Docker: `docker build -t dirhami . && docker run -p 8080:8080 -v $PWD/data:/app/data dirhami`. On Bash Cloud, connect the repository; it is detected from the Dockerfile. Give it a disk so data survives deploys.

### Settings

| Variable | Purpose |
|---|---|
| `PORT` | HTTP port (default 8080) |
| `DIRHAMI_DATA_DIR` | Where the database and documents live (falls back to `BASHCLOUD_DISK_PATH`, then `./data`) |
| `DIRHAMI_DATA_KEY` | 32-byte base64 master key for encryption at rest. Without it a key file is created next to the data; set it in production. |
| `ANTHROPIC_API_KEY`, `DIRHAMI_MODEL` | Optional: a language model for open questions (Anthropic Messages API with tool use) |
| `DIRHAMI_LLM_BASE_URL`, `DIRHAMI_LLM_KEY` | Optional: any OpenAI-compatible endpoint instead, such as an ObeyMe gateway |
| `DIRHAMI_CHROMIUM` | Path to Chromium for PDF rendering (set in the Dockerfile) |
| `DIRHAMI_IDLE_MINUTES` | Session idle timeout (default 30) |

## Demo videos

The website's "Watch the demo" button asks for English or Arabic, then plays `web/media/demo-en.mp4` or `web/media/demo-ar.mp4`. Both are recorded in the real product (`media/record-demo.js`) and narrated with open text-to-speech models: Kokoro for English, and the Piper ar_JO voice for Arabic, driven by a rule-based reader of fully vowelled Arabic (`media/ar_tts.py`). The narration is synthetic and says so on the site.

## Tests

```bash
python -m unittest tests.test_e2e tests.test_agents -v
```

Covers the full journey over HTTP (sample company, analysis, agent in English and Arabic, letters, exports), isolation between organisations, team invites and roles, maker-checker, role limits, file validation, account lockout, the figure guard and VAT recoverability.

## Layout

```
dirhami/money.py      exact decimal money, fils rounding, CBUAE peg, rate tables
dirhami/ingest.py     reading and classifying documents, normalising records
dirhami/recon.py      deterministic reconciliation
dirhami/vat.py        UAE VAT engine and draft VAT201 (rules in rules/uae_vat.json)
dirhami/findings.py   evidence-linked findings, risk scores, audit sampling
dirhami/analysis.py   cash flow, ageing, forecast, indicators
dirhami/letters.py    evidence-based letters in EN/AR/FR
dirhami/agents.py     the agent team: orchestrator, specialised agents, verifier
dirhami/payments.py   payments made twice: candidates, verification, recurrence
dirhami/agent.py      tools, trace, validation, questions, figure guard
dirhami/llm.py        optional language model (Anthropic or OpenAI-compatible)
dirhami/reports.py    Excel, Word and PDF exports
dirhami/store.py      SQLite, AES-256-GCM encryption at rest, chained audit trail
dirhami/auth.py       scrypt passwords, sessions, lockout, roles
dirhami/service.py    engagement operations with permission checks
dirhami/server.py     HTTP server, security headers, API
web/                  the website and app (no build step), i18n/en|ar.json
demo/make_demo.py     the synthetic Dubai sample company
```

## Honest limits

Dirhami is a prototype. It is not approved by the Federal Tax Authority and does not file returns. Its output assists professionals and is not an audit opinion. Live bank and payment-provider connections, continuous monitoring and e-invoicing (PINT AE) ingestion are on the roadmap, not in this version. The sample company and everything in it are fictional.

## Sources for the UAE rules

- Federal Decree-Law No. 8 of 2017 on VAT and its Executive Regulation, as amended by Cabinet Decision No. 149 of 2026 ([KPMG summary](https://kpmg.com/ae/en/insights/tax-insights/Cabinet-Decision-149-of-2026-aending-certain-provisions-of-the-vat-executive-regulation.html))
- VAT201 return boxes ([Oracle NetSuite UAE VAT report guide](https://docs.oracle.com/en/cloud/saas/netsuite/ns-online-help/section_1525341408.html), [FTA](https://tax.gov.ae/en/content/filing.vat.returns.and.making.payments.aspx))
- Tax invoice contents ([Xero UAE guide](https://www.xero.com/ae/guides/uae-vat-invoice-requirements/)); blocked input tax ([Tally guide](https://tallysolutions.com/mena/uae-vat/blocked-input-vat-uae/))
- Phased e-invoicing from 1 January 2027 ([KPMG](https://kpmg.com/us/en/taxnewsflash/news/2026/07/tnf-uae-phased-implementation-of-e-invoicing-beginning-january-1-2027.html))

Fonts: IBM Plex Sans and IBM Plex Sans Arabic, SIL Open Font License (`web/fonts/OFL.txt`).

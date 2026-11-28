# Manual testing

A checklist for trying RagNex in the browser: before a release, after a change to the web
app, or to get to know the product. Each step says what you should see. The automated
tests cover the API and the components; this covers what they can't: the screens working
together, against real models.

A full pass takes about an hour. After a small change, run [Setup](#setup), the
[Smoke test](#smoke-test) and the section for the area you changed.

When something doesn't match, note the step, what you saw, and the request ID: every API
response carries an `X-Request-ID` header (browser developer tools, Network tab), and the
API's log lines carry the same ID.

## Setup

Start RagNex as described in [development.md](development.md#setting-up): the data stores,
the API, a worker and the web app at http://localhost:5173. Check:

- [ ] http://localhost:8000/health/ready shows `"ok": true`, and each of postgres, redis,
      minio and opensearch ok.
- [ ] The worker's log lists, under `[tasks]` at startup, five `backend.app.tasks...`
      tasks: parse, embed, index, purge document, purge workspace.

**Models.** Indexing and search need the embedding model (`bge-m3` in Ollama by default).
For chat, a real model on a CPU takes about a minute per answer. To test the screens
quickly, use the stand-in model in `loadtest/`, which streams a fixed answer at once:

```bash
python loadtest/fake_llm.py      # http://localhost:8099
```

and in `.env` set `LLM_PROVIDER=vllm`, `VLLM_BASE_URL=http://localhost:8099/v1` and
`LLM_MODEL=fake`, then restart the API. Its answers don't depend on the question; use a
real model for [Answer quality](#answer-quality).

**Two accounts.** Some steps need a second user. Use a private browser window for it, so
both stay signed in.

**Test files.** RagNex's own `docs/` folder works as a corpus: Markdown files with facts
you can ask about. For the format steps, have at hand one of each of PDF, DOCX, PPTX, XLSX,
CSV, HTML, TXT and JSON, plus an empty file, a `.doc` or `.exe`, and a file larger than
`MAX_UPLOAD_SIZE_MB` (100 MB by default).

## Smoke test

The shortest path through the product. If this fails, stop here.

- [ ] **Register** a new account. You land on the dashboard, signed in, in a workspace of
      your own.
- [ ] **New knowledge base**, template General. It appears on the dashboard.
- [ ] **Upload** `docs/user-guide.md`. Its status goes from `pending` through `parsing`,
      `done` and `indexing` to `indexed`, without reloading the page.
- [ ] **Chat**: tick the knowledge base, **New**, ask "Which file types are supported?".
      The answer appears word by word, and shows its citations.
- [ ] Click a citation. The passage opens, and it's about supported files.
- [ ] **Sign out**, then sign in again. The knowledge base and the chat are still there.

## Accounts and sign-in

- [ ] Register with an email that already has an account: an error, no second account.
- [ ] Register with a password under 8 characters, or an invalid email: the form says
      what's wrong.
- [ ] Sign in with a wrong password: "Invalid credentials". It doesn't say whether the
      email exists.
- [ ] Stay on a page for more than 30 minutes (`ACCESS_TOKEN_EXPIRES_MINUTES`), then use
      it: it keeps working; the web app renews the login by itself.
- [ ] Sign out, then use the browser's Back button: you get the sign-in page, not the
      workspace's data.
- [ ] Open a page's address (e.g. a knowledge base) while signed out: you're sent to sign
      in.
- [ ] With `REGISTRATION_ENABLED=false` (restart the API): the Register link is gone, and
      registering through the API says "Sign-up is closed". Existing users still sign in.
- [ ] Sign in with a wrong password more than 20 times in a minute: an error (HTTP 429,
      sign-in is rate limited), and it works again a minute later.

## Knowledge bases

- [ ] Create knowledge bases with each template: General, Laws, Paper.
- [ ] Create one with an empty name, and one with a very long name: the form refuses
      both.
- [ ] Names with accents, Cyrillic, Chinese and emoji are saved and shown as typed.
- [ ] **Settings** of a knowledge base: rename it and change its description. The new name
      shows on the dashboard and in the chat's list.
- [ ] Change its template: documents uploaded afterwards use the new one; existing ones
      don't change until reprocessed.
- [ ] Delete a knowledge base that has documents: it and its documents disappear, and
      search and chat no longer find their text (see [Deleting](#deleting)).

## Documents

**Uploading**

- [ ] Upload one file of each supported format. Each reaches `indexed`; open each and check
      its passages hold the file's text.
- [ ] A two-column PDF (e.g. a paper): open it; the passages read column by column, not
      across the columns.
- [ ] A `.doc` or `.exe` file: refused at once with "Unsupported file type", listing the
      supported ones. Nothing is added to the list.
- [ ] An empty file: refused with "The file is empty".
- [ ] A file over the size limit: refused with "File too large".
- [ ] A scanned PDF (images, no text): it fails or ends with no passages, and the list says
      why, unless OCR is enabled on the server.
- [ ] A corrupt file (rename a `.txt` to `.docx`): status `failed`, with a reason, within
      seconds; it doesn't hang in `parsing`.

**Working with documents**

- [ ] Open a document: its status, and its passages. Search within the passages; open one
      to read it in full.
- [ ] **Download**: the file you uploaded, byte for byte (compare sizes, or open it).
- [ ] Stop the worker, upload a file, start the worker: the document waits in `pending`,
      then goes through processing. The list updates by itself.
- [ ] Make a document fail (e.g. stop Ollama while it's indexing), fix the cause, then
      **Reprocess**: it reaches `indexed`. With several failed, **Reprocess N failed**
      handles them all.

## Chat

- [ ] Start a chat with two knowledge bases ticked. Ask something only the second one
      answers: the citations point into the second.
- [ ] Ask a follow-up that only makes sense with the previous question ("and what about
      the API keys?"): it's answered in context.
- [ ] Send with Ctrl+Enter. Try to send an empty message: nothing is sent.
- [ ] While an answer is being written, switch to another chat, then come back: the
      answer is there, complete.
- [ ] While an answer is being written, close the tab. Open the chat again: the answer was
      finished and saved.
- [ ] Reload the page: the chat list and every message are still there, with citations.
- [ ] Delete a chat: it's gone from the list, and stays gone after a reload.
- [ ] Delete the only knowledge base of a chat, then open the chat: you can read it, a
      banner says the knowledge base was deleted, and the message box is disabled.
- [ ] Stop the chat model (or point it at a wrong address): asking shows an error in the
      chat, not a spinner that never ends. Earlier messages are intact.
- [ ] A long chat (about 20 questions): it keeps working, and still knows what the start
      of the conversation was about.

## Answer quality

With a real chat model and real documents. These need judgement, not just a pass/fail.

- [ ] Ask about facts that are in the documents: the answers are right and cite the
      passages they come from.
- [ ] Ask something the documents don't contain. The model is told to answer only from
      the retrieved passages: it should say it can't answer from them, rather than answer
      from general knowledge. Note what it does; small models follow this less well.
- [ ] Ask using different words than the document uses: does it still find the passage?
      (Search combines keywords and meaning.)
- [ ] With a Laws knowledge base: a citation's passage starts with or includes the
      article it belongs to.
- [ ] With a Paper knowledge base: passages don't mix sections (Methods with Results).

## Settings

**Models** (as the workspace owner)

- [ ] **LLM** tab: empty fields show the server's defaults, greyed out. Change the model,
      save, ask in a chat: the new model answers (check the API log).
- [ ] Enter a provider API key, save: it's never shown again, only that a key is set.
      Replace it with a new one.
- [ ] **Embeddings** tab in a workspace with indexed documents: the model can't be
      changed, and the page says why. In a new, empty workspace it can.

**API keys**

- [ ] Create a key with read only. It's shown once; copy it. Close the dialog: it can't be
      shown again.
- [ ] Use it (see [Using the API](#using-the-api)): search works; uploading is refused.
- [ ] Create a key with write: uploading works.
- [ ] Revoke a key: requests with it are refused at once.

**Workspace and members** (needs the second account)

- [ ] Add the second account by email as a member. In the private window, the workspace
      menu appears; switch to the workspace: the knowledge bases are there.
- [ ] As the member: you can upload and chat. Model settings and members are shown but
      can't be changed.
- [ ] Add an email with no account: "No account uses that email. They need an account
      first".
- [ ] Make the member an owner, then demote yourself: allowed. Try to demote or remove the
      last owner: refused, with "make someone else an owner first".
- [ ] Remove the member: in their window, the workspace is gone from the menu after a
      reload, and its addresses no longer work.
- [ ] Create a second workspace and switch between them: each shows only its own knowledge
      bases, documents and chats.

## Deleting

- [ ] Delete a document that a chat cited: it disappears from the list, from search and
      from new answers at once. Old answers keep their text; the citation can't open the
      deleted passage any more.
- [ ] Delete a knowledge base: the same for all its documents.
- [ ] Delete a workspace. The web app has no button for this; as its owner, use the API:
      `DELETE /api/v1/tenants/<id>` (see [Using the API](#using-the-api)). It's gone from
      every member's workspace menu after a reload. Within a minute its search index and
      stored files are gone too: in OpenSearch Dashboards (http://localhost:5601) there's
      no `chunks_<id>` index (the ID without dashes), and in the MinIO console
      (http://localhost:9001) no `tenant-<id>` bucket.

## Isolation

What one workspace has must never show in another. With the two accounts in separate
workspaces:

- [ ] Copy a knowledge base's address (`/knowledgebases/<id>`) from one account and open
      it in the other: not found, never the content.
- [ ] Through the API, as the second account in its own workspace, request a document
      from the first workspace by its ID (`GET /api/v1/documents/<id>`): 404. Then send
      the first workspace's ID as `X-Tenant-ID`: 403, not a member.
- [ ] Search and ask in one workspace about a word that only exists in the other's
      documents: nothing is found.

## Using the API

Some steps above use the API directly. [api.md](api.md) shows how, with `curl`: sign in for
a token, or use an API key, and send the workspace's ID as `X-Tenant-ID` (list your
workspaces and their IDs with `GET /api/v1/tenants`). Through the web app's address, the
API is at http://localhost:5173/api/v1/.

- [ ] http://localhost:5173/api/docs, the interactive reference, opens and lists the
      endpoints. It can't send `X-Tenant-ID`, so only calls that don't need a workspace
      work from it: `POST /api/v1/auth/login` returns a token; with
      `Bearer <token>` in the `authorization` field, `GET /api/v1/tenants` lists your
      workspaces.

## Browsers and screen sizes

- [ ] The smoke test in Chrome, Firefox and Edge (and Safari, if available).
- [ ] At phone width (developer tools, device toolbar): pages fit without scrolling
      sideways, and chat is usable.
- [ ] Keyboard only: the sign-in form, uploading and sending a message work with Tab and
      Enter.

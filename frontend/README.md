# Frontend

The screens of the Airplane Safety Rules Assistant, built with Next.js, React, Tailwind CSS and
react-pdf.

| Address | Screen | What it answers |
|---|---|---|
| `/` | My airplane | Which rules count for my airplane, and what must I do? |
| `/ask` | Ask a question | What is the answer, and on which page is it written? |
| `/runs/[id]` | Under the hood | How was this answer made, how long did it take, what did it cost? |
| `/lab` | Test results | Is it better than basic RAG? |
| `/documents` | Documents | Where do the answers come from? A manager can add, approve and delete here. |

## Start

The backend must run on port 8000 first. Then:

```bash
npm install
```

```bash
npm run dev
```

Open http://localhost:3000. For a backend at another address, set `NEXT_PUBLIC_API_URL`. That backend
must also allow this page: set its `FRONTEND_ORIGIN`.

## Where things are

| Folder | What is in it |
|---|---|
| `src/app` | One small file for each address |
| `src/components` | The screens and their parts |
| `src/lib` | API calls, the conversation, the shared values and small helpers |
| `src/app/globals.css` | The only CSS file: colors, sizes and window widths for Tailwind, and the plain elements. All other styles are Tailwind classes in the components. |

`npm run dev` and `npm run build` first copy the picture decoders of pdf.js to `public/pdfjs`. The
drawings in the notices stay empty without them.

The rules for the look and the words are in [DESIGN.md](DESIGN.md).

## Check

```bash
npm run lint
```

```bash
npm run build
```

# Design rules

The screens must look made for this one subject. If a screen would still make sense after you swap
airplanes for invoices, it is not finished.

## The idea

A cutaway drawing of the airplane shows where each rule applies. You see the part and its name, you
click it, you read what to do.

## Clear first

The first version looked good but confused people. These rules come before the look:

1. **One job for each screen.** My airplane: what must I do? Ask: what is the answer, and where is it
   written? Test results: is it better than basic RAG? Documents: where do the answers come from?
   Under the hood: how was this answer made?
2. **The title gives the answer**, not the topic: "This airplane has 2 safety rules to follow."
3. **Names, not numbers.** A label shows the name of the part. Nobody has to match a number with a list.
4. **Short first, details on click.** One plain sentence for each rule. The legal steps, the old rule,
   the steps of the AI and the middle test rows are closed at the start.
5. **One name for one thing** on every screen. "Fuel pipe" is never "fuel return line assembly" without
   the plain name above it.
6. **Say what to click**, in words: "Click a label", "Click a block", "Open PDF", "Details".
7. **Never a dead end.** After every answer the next question can be typed. Every error says what to do
   next.
8. **No dead links.** A page that does not exist yet is not in the menu.

## Colors

| Token | Value | Use |
|---|---|---|
| `--color-field` | `#c3c862` | Main surface. The green-yellow primer found inside airplane skins. |
| `--color-ink` | `#1b2418` | Text, the ground under the airplane, buttons |
| `--color-quiet` | `#4c5644` | Quiet text, on white or tint only (4.32:1 on `--color-field` is too low) |
| `--color-paper` / `--color-tint` | `#ffffff` / `#f1f3e0` | Reading areas |
| `--color-must` | `#c4200f` | Only "you must do this" and "wrong answer". Never decoration. |

The paint of each sample airplane (blue, wine, black, brown) stays on the airplane and its small tail
icon. One light theme, no dark mode.

## Type

B612 for everything, a typeface made for cockpit screens. B612 Mono only for notice and document
numbers. Titles 29 to 46 px, text 16 to 17 px, nothing under 13 px. Sentence case everywhere.

## Parts of the system

- **Label:** the name of the part, joined to it by a line. Red means the rule must be followed. White
  with a dashed border means only if this part is installed. The border style carries the meaning, not
  only the color, and the screen explains both.
- **Airplane form:** "Your airplane ... Change" at the top right of "My airplane" and "Ask". It opens two
  fields, model and serial number, and the sample airplanes below them. A wrong number stays in the
  form with the message of the API under it. The chosen airplane is kept on every screen.
- **Ask bar:** the dark band. On "My airplane" it is the ground that the wheels stand on. On "Ask" it
  stays at the bottom of the window, and after the first answer it says "Ask a follow-up question".
- **Conversation:** each question is a title with its answer below, one after another with a line
  between them. A follow-up shows "Understood as: ..." in quiet text, so a wrong understanding is seen.
  The source view always belongs to the question that was opened last. "Start a new question" clears
  the conversation. Another airplane clears it too, because other rules count for it.
- **Rule row:** name, what to do, how often, "Details". Two groups: "What you must do" and "Only if you
  have this part".
- **Source view:** the used paragraph stays white, the rest of the page is tinted, and the numbers from
  the answer are marked. A line joins the source button to the paragraph. On a phone the page comes
  right after the answer.
- **Results grid:** two rows at the start, basic RAG and this system. One block for each question. A
  wrong answer has a diagonal line, so it is clear without color.
  When each question was asked several times, a block works like a fuel gauge: the dark part shows how
  often it was right. The title says "On average", and the result of each run stands under the score.
  Three buttons show only the interesting questions. The other blocks fade, they do not disappear, so
  the total stays visible.
- **Role switch:** Technician or Manager, on "Ask" and "Documents". It shows what this person may read.
  The buttons to add, approve and delete exist only for a manager.
- **Comparison with basic RAG:** opens below an answer. It says in one sentence what the basic answer
  did wrong, for example that it used an old notice.
- **Under the hood:** one row for each step, with a bar that starts where the step before ended. So the
  longest wait is easy to see. On a phone each row becomes a block with the name before each number.
- **Decision:** what Gemini read stands next to a link to the PDF. Problems come first, in red. A button
  says what it does: "Everything is correct", "Yes, it replaces it", "Delete it". A delete asks first,
  and the safe choice "Keep it" has the focus.
- **Document list:** notices that count today, old notices that were replaced, workshop papers. Similar
  notices show their serial numbers, because nothing else tells them apart.
- **Demo mode:** saved answers, no API key. The line above the menu says "and saved answers". "Ask" offers
  only questions that have a saved answer, also those of the other sample airplanes. One click changes
  the airplane and asks. Any other question gets one calm message with the saved questions below it. The
  details of a saved answer show its real date, time and price. Buttons that need Gemini do not exist.
- **Lines and corners:** 2 px ink lines separate things. Corners are 4 px at most.

## Do not use

Gradients on the interface, soft shadows, card grids, large rounded corners, pill badges, small
capital labels above titles, emoji or icon sets, a chat bubble layout, Inter or Geist. Shading is
allowed only in the drawing.

## Words

Never say that an airplane is safe. Every screen shows, above the menu: "Demo with 15 notices. Not
complete. Not for real maintenance."

The short sentence of a rule must not hide a duty. Every number in it must be in the notice, and a
one-time rule tells the owner to look in the logbook.

"No answer found" never says that the notices have no answer. The search can miss one, so the screen
says that the app found none and offers the documents to read. A suggested question must be tested
first: it has to find its notice.

"The AI is slow right now" appears after 12 seconds. A normal answer takes about 6.

## Movement

One moment only: a newly chosen airplane rolls in. No other entrance effects except a short fade when
a rule opens. All movement is off for people who ask for less motion.

## Sizes that must work

1440, 1280, 1024, 820, 600 and 375 px wide, with no sideways scroll. Click targets are at least 24 px apart.

## How to write styles

Use Tailwind classes in the component. Write CSS in `src/app/globals.css` only if Tailwind has no class
for it.

- **Values** come from `@theme` in that file: `bg-field`, `text-quiet`, `px-pad`. One step of spacing is
  4 px, so `p-3` is 12 px.
- **Text sizes** are our own, and `text-xs` (13 px) is the smallest: `xs` 13, `sm` 14, `md` 15, `base` 16,
  `lg` 17, `xl` 18, `2xl` 19. Plain `h1`, `h2` and `h3` already have their size.
- **Small windows:** write the wide window first, then `max-wide:` (up to 1340 px), `max-desktop:` (1240),
  `max-laptop:` (1180), `max-tablet:` (900) and `max-phone:` (720). `sm:`, `md:` and `lg:` do not exist.
- **Shared looks:** `btn` and `link`. A class next to them wins: `btn min-h-13`. If several elements
  repeat together, make a component, such as `PageHead`, `Remark`, `QuestionRows`, `AskBar` or `Swatch`.
- **`data-proof`** marks the elements that the line on "Ask" needs. It is not a style, so do not remove it.

## Limits

- The drawing shows a high-wing airplane like the 172. The places are approximate.
- For other models the screen says "The drawing shows a Cessna 172."
- A notice without a known place appears in the list, without a label on the drawing.
